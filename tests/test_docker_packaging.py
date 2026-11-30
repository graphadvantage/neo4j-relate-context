import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from memory_graph import direct_query
from relate_tap.bootstrap import database_for
from relate_tap.docker_mcp import host_project
from relate_tap.managed_sync import ManagedSync
from relate_tap.sources import Sources
from relate_tap.volume_init import import_snapshots


class DockerPackagingTest(unittest.TestCase):
    def test_import_preserves_original_and_never_overwrites_volume(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder); seed = base/'seed'; seed.mkdir()
            source = seed/'codex.rl'
            direct_query(source,'CREATE (:Seed {id:1})',{},read_only=False)
            original = source.read_bytes()
            receipts = import_snapshots(seed,base/'agents',per_agent=True)
            target = base/'agents/codex/codex.rl'
            self.assertEqual(receipts[0]['nodes'],1)
            self.assertEqual(target.read_bytes(),original)
            direct_query(target,'CREATE (:NewTurn)',{},read_only=False)
            current = target.read_bytes()
            self.assertEqual(import_snapshots(seed,base/'agents',True)[0]['state'],'existing_preserved')
            self.assertEqual(target.read_bytes(),current)
            self.assertEqual(source.read_bytes(),original)

    def test_corrupt_seed_does_not_publish_database(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder); seed=base/'seed'; seed.mkdir()
            (seed/'codex.rl').write_bytes(b'not a Relate database')
            with self.assertRaises(Exception):
                import_snapshots(seed,base/'agents',True)
            self.assertFalse((base/'agents/codex/codex.rl').exists())

    def test_host_origin_and_no_origin_keep_canonical_identity(self):
        env={'RELATE_TAP_CLIENT_ORIGIN':'git@github.com:GraphAdvantage/Repo.git',
             'RELATE_TAP_CLIENT_GIT_DIR':'/host/repo/.git','RELATE_TAP_CLIENT_HOST':'host-a','RELATE_TAP_CLIENT_USERNAME':'person'}
        self.assertEqual(host_project(env),'git:github.com/graphadvantage/repo')
        env.pop('RELATE_TAP_CLIENT_ORIGIN')
        first = host_project(env)
        self.assertTrue(first.startswith('git-local:'))
        self.assertEqual(first,host_project(env))
        self.assertEqual(first,host_project({**env,'RELATE_TAP_CLIENT_HOST':'host-b'}))
        self.assertNotEqual(first,host_project({**env,'RELATE_TAP_CLIENT_USERNAME':'other'}))
        self.assertIsNone(host_project({}))

    def test_each_agent_has_its_own_volume_directory_and_inventory(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,{
            'RELATE_TAP_DATABASE_DIR':folder,'RELATE_TAP_DATABASE_LAYOUT':'per-agent'}):
            source = database_for('codex')
            self.assertEqual(source,Path(folder)/'codex/codex.rl')
            source.parent.mkdir(); direct_query(source,'RETURN 1',{},read_only=False)
            sources=Sources(Path(folder)/'capture.rl',extra_directory=folder)
            codex=next(x for x in sources.public() if x['name']=='codex.rl')
            # Even before route registration, playground queries acquire the DB lock.
            with patch('relate_tap.sources.DatabaseLock') as lock:
                result=sources.query(codex['id'],'RETURN 1 AS n',{})
            lock.assert_called_once_with(str(source))
            self.assertEqual(result['rows'],[{'n':1}])

    def test_managed_flush_queues_request_without_starting_a_push_worker(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,{
            'RELATE_TAP_SPOOL':folder,'AURA_URI':'neo4j+s://example',
            'AURA_USERNAME':'neo4j','AURA_PASSWORD':'fixture'},clear=True):
            self.assertTrue(ManagedSync('codex').flush()['queued'])
            self.assertIn('requested_at',json.loads((Path(folder)/'codex.flush.json').read_text()))
        with patch.dict(os.environ,{},clear=True):
            self.assertFalse(ManagedSync('codex').flush()['queued'])

class AgentSetupTest(unittest.TestCase):
    def test_preview_preserves_other_servers_and_apply_is_idempotent(self):
        from relate_tap.agent_setup import plan, apply
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            codex=home/'.codex'; codex.mkdir()
            config=codex/'config.toml'
            config.write_text('model = "existing"\n[mcp_servers.other]\ncommand = "unchanged"\n[mcp_servers.relate-memory-mcp]\ncommand = "old"\nargs = []\n')
            claude=home/'.claude.json'; claude.write_text(json.dumps({'mcpServers':{'other':{'command':'keep'}},'preferences':{'keep':True}}))
            before=config.read_bytes()
            changes,clients,_=plan(home,'/host/package','macos')
            self.assertEqual(config.read_bytes(),before)
            self.assertIn('codex',clients)
            backups=apply(changes)
            self.assertTrue(backups)
            self.assertEqual(json.loads(claude.read_text())['mcpServers']['other']['command'],'keep')
            self.assertIn('command = "unchanged"',config.read_text())
            self.assertEqual(plan(home,'/host/package','macos')[0],{})
            self.assertTrue(any(Path(p).read_bytes()==before for p in backups))

    def test_existing_neo4j_domain_connection_is_untouched(self):
        from relate_tap.agent_setup import plan, apply
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            path=home/'Library/Application Support/Claude/claude_desktop_config.json'
            path.parent.mkdir(parents=True)
            existing={'command':'/usr/local/bin/relate-tap',
                      'args':['--name','existing-neo4j','--','neo4j-mcp'],
                      'env':{'NEO4J_URI':'neo4j+s://existing.example',
                             'NEO4J_READ_ONLY':'true','NEO4J_DATABASE':'existing'}}
            path.write_text(json.dumps({'mcpServers':{'existing-neo4j':existing}}))
            changes,_,_=plan(home,'/host/package','macos')
            apply(changes)
            servers=json.loads(path.read_text())['mcpServers']
            self.assertEqual(servers['existing-neo4j'],existing)
            self.assertIn('relate-memory-mcp',servers)

    def test_selecting_codex_does_not_change_other_agent_settings(self):
        from relate_tap.agent_setup import plan
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            (home/'.claude.json').write_text('{"mcpServers":{}}')
            codex=home/'.codex'; codex.mkdir()
            (codex/'config.toml').write_text('')
            changes,clients,_=plan(home,'/host/package','macos',['codex'])
            self.assertEqual(clients,['codex'])
            self.assertNotIn(home/'.claude.json',changes)
            self.assertNotIn(home/'.claude/CLAUDE.md',changes)

    def test_windows_launcher_uses_powershell_without_bash(self):
        from relate_tap.agent_setup import launcher
        connection=launcher('C:\\Users\\Example\\package','windows','codex')
        self.assertEqual(connection['command'],'powershell.exe')
        self.assertIn('C:\\Users\\Example\\package\\scripts\\relate-mcp.ps1',connection['args'])


if __name__=='__main__': unittest.main()
