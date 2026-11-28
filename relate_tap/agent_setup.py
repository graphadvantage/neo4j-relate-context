"""Preview or apply host agent configuration for the Docker package, with backups."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import tomllib

MARKER_START='<!-- relate-docker-memory:start -->'
MARKER_END='<!-- relate-docker-memory:end -->'
INSTRUCTION='''When relate-memory-mcp is connected, use the relate-tap-memory skill to recall
repository context at chat start and record_turn after each completed exchange.
Use the MCP tools; the Relate runtime lives in Docker. Accept the discovered
Git-origin project default. Keep one session ID per chat and stable turn IDs
for retries. Report capture failures, honor pause/exclusion requests, keep live
Git authoritative, and save standalone project notes only when requested.'''


def launcher(checkout, platform, agent):
    if platform=='windows':
        script=str(PureWindowsPath(checkout)/'scripts'/'relate-mcp.ps1')
        return {'command':'powershell.exe','args':['-NoProfile','-ExecutionPolicy','Bypass','-File',script,'memory','--agent',agent]}
    script=str(Path(checkout)/'scripts/relate-mcp.sh')
    return {'command':'/bin/bash','args':[script,'memory','--agent',agent]}


def toml_value(value):
    if isinstance(value,dict):
        return '{ '+', '.join(json.dumps(k)+' = '+toml_value(v) for k,v in value.items())+' }'
    if isinstance(value,list):
        return '['+', '.join(toml_value(v) for v in value)+']'
    if isinstance(value,(str,int,float,bool)):
        return json.dumps(value)
    raise ValueError('Unsupported value in existing MCP configuration')


def codex_config(text, connection):
    parsed=tomllib.loads(text)
    existing=parsed.get('mcp_servers',{}).get('relate-memory-mcp',{})
    entry={**existing,**connection,'startup_timeout_sec':30}
    # Replace only this MCP server's tables; preserve all unrelated configuration.
    blocks=re.split(r'(?=^\[)',text,flags=re.M)
    kept=[]
    for block in blocks:
        header=block.splitlines()[0] if block.startswith('[') else ''
        if re.fullmatch(r'\[mcp_servers\.(?:relate-memory-mcp|"relate-memory-mcp")(?:\.[^\]]+)?\]\s*',header):
            continue
        kept.append(block)
    result=''.join(kept).rstrip()+'\n\n[mcp_servers.relate-memory-mcp]\n'
    result+=''.join(key+' = '+toml_value(value)+'\n' for key,value in entry.items())
    tomllib.loads(result)
    return result


def instruction(text):
    block=MARKER_START+'\n'+INSTRUCTION+'\n'+MARKER_END
    if MARKER_START in text:
        if MARKER_END not in text:
            raise ValueError('Incomplete managed memory instruction block')
        return re.sub(re.escape(MARKER_START)+r'.*?'+re.escape(MARKER_END),lambda _:block,text,flags=re.S)
    return text.rstrip()+'\n\n'+block+'\n'


def plan(home, checkout, platform, agents=None):
    home=Path(home)
    changes={}
    selected=set(agents or ('claude-desktop','claude-code','codex'))
    desktop=home/('AppData/Roaming/Claude' if platform=='windows' else 'Library/Application Support/Claude')/'claude_desktop_config.json'
    clients=[]
    skipped=[]
    # Any one existing file can be non-UTF-8 or malformed; skip that agent rather
    # than aborting configuration for every other agent on the host. A skipped
    # agent keeps its existing (possibly native) registration, so record it.
    for agent,path in [('claude-desktop',desktop),('claude-code',home/'.claude.json')]:
        if agent not in selected:
            continue
        if not path.exists() and not (path.parent.exists() if agent == 'claude-desktop' else (home/'.claude').exists()):
            continue
        try:
            data=json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
        except (OSError,ValueError,UnicodeDecodeError):
            skipped.append(agent)
            continue
        servers=data.setdefault('mcpServers',{})
        servers['relate-memory-mcp']={**servers.get('relate-memory-mcp',{}),**launcher(checkout,platform,agent)}
        changes[path]=json.dumps(data,indent=2)+'\n'
        clients.append(agent)
    codex=home/'.codex/config.toml'
    if 'codex' in selected and (codex.exists() or codex.parent.exists()):
        try:
            changes[codex]=codex_config(codex.read_text() if codex.exists() else '',launcher(checkout,platform,'codex'))
            clients.append('codex')
        except (OSError,ValueError,UnicodeDecodeError):
            skipped.append('codex')
    for agent,root,global_file in [('claude-code',home/'.claude','CLAUDE.md'),('codex',home/'.codex','AGENTS.md')]:
        if agent not in clients:
            continue
        skill=root/'skills/relate-tap-memory/SKILL.md'
        if not skill.exists():
            changes[skill]=(Path(__file__).parent/'skills/relate-tap-memory/SKILL.md').read_text().replace('__AGENT__',agent)
        instructions=root/global_file
        if agent=='codex' and (root/'AGENTS.override.md').exists():
            instructions=root/'AGENTS.override.md'
        try:
            changes[instructions]=instruction(instructions.read_text() if instructions.exists() else '')
        except (OSError,ValueError,UnicodeDecodeError):
            pass
    # The existing host tap forwards to Docker; no host .rl writer is started.
    # The writer switch is host-wide, so only flip it once every selected agent
    # migrated: flipping it while an agent still holds a native registration would
    # make the remote-mode guard reject that agent's native memory launcher.
    if not skipped:
        config=home/'.relate-tap/config.json'
        try:
            existing=json.loads(config.read_text()) if config.exists() else {}
        except (OSError,ValueError):
            existing={}
        existing.update({'writer':'remote','console_url':'http://127.0.0.1:'+os.environ.get('RELATE_CONSOLE_PORT','8080')})
        if os.environ.get('RELATE_CONSOLE_TOKEN'):
            existing['console_token']=os.environ['RELATE_CONSOLE_TOKEN']
        changes[config]=json.dumps(existing,indent=2)+'\n'
    planned={}
    for path,text in changes.items():
        try:
            unchanged=path.exists() and path.read_text(encoding='utf-8-sig')==text
        except (OSError,UnicodeDecodeError):
            unchanged=False
        if not unchanged:
            planned[path]=text
    return planned,clients,skipped


def apply(changes):
    timestamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backups=[]
    for path,text in changes.items():
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists():
            backup=path.with_name(path.name+'.before-docker-'+timestamp+'.bak')
            shutil.copy2(path,backup)
            backups.append(str(backup))
        temporary=path.with_name(path.name+'.docker-setup.tmp')
        try:
            with temporary.open('x',encoding='utf-8') as output:
                output.write(text)
                output.flush(); os.fsync(output.fileno())
            temporary.chmod(0o600)
            os.replace(temporary,path)
        finally:
            temporary.unlink(missing_ok=True)
    return backups


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home',type=Path,default=Path('/host-home'))
    parser.add_argument('--checkout',required=True,help='Absolute checkout path as seen by the host')
    parser.add_argument('--platform',required=True,choices=['macos','linux','windows'])
    parser.add_argument('--agent',action='append',choices=['claude-desktop','claude-code','codex'],help='Configure only this agent; repeat to select several')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    changes,clients,skipped=plan(args.home,args.checkout,args.platform,args.agent)
    # A skipped selected agent means the host-wide writer was left unchanged to keep
    # that agent working; surface it rather than reporting a clean success.
    if skipped and args.apply:
        print(json.dumps({'applied':False,'clients':clients,'skipped':skipped,
                          'error':'Could not migrate every selected agent; writer left unchanged'}))
        raise SystemExit(1)
    backups=apply(changes) if args.apply else []
    # Never print config contents: existing files can contain credentials.
    print(json.dumps({'applied':args.apply,'clients':clients,'skipped':skipped,
                      'files':[str(p) for p in changes],'backups':backups}))


if __name__=='__main__':main()
