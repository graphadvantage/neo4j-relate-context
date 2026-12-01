import tempfile
from pathlib import Path
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from fastapi.testclient import TestClient
from relate_tap.server import create_app
from relate_tap.recall_chyron import recalled_queries, recalled_code, text_preview, preview_limit


class RecallChyronTest(unittest.TestCase):
    def test_in_flight_code_recall_is_identified_before_empty_response_completes(self):
        started, release = Event(), Event()

        def recall(*args):
            started.set()
            if not release.wait(5):
                raise TimeoutError('Test did not release recall')
            return {'state': 'ready', 'scope': {'context_kind': 'Code'}, 'matches': []}

        with tempfile.TemporaryDirectory() as directory, \
             patch('relate_tap.server.IntentRecall.request', side_effect=recall), \
             patch('relate_tap.server.IntentRecall.enabled', return_value=False):
            root = Path(directory)
            with TestClient(create_app(root/'data', root/'spool')) as client, ThreadPoolExecutor() as executor:
                request = executor.submit(client.post, '/api/memory/recall', json={
                    'project': 'repo', 'context_kind': 'Code', '_client': {'agent': 'codex', 'host': 'host'}})
                try:
                    self.assertTrue(started.wait(5))
                    pending = client.get('/api/topology').json()['recalls'][-1]
                    self.assertEqual(pending['context_kind'], 'Code')
                    self.assertEqual(pending['state'], 'running')
                    self.assertNotIn('finished_at', pending)
                    self.assertNotIn('recalled_code', pending)
                finally:
                    release.set()
                self.assertEqual(request.result(timeout=5).status_code, 200)
                completed = client.get('/api/topology').json()['recalls'][-1]
                self.assertEqual(completed['state'], 'ready')
                self.assertTrue(completed['finished_at'])
                self.assertEqual(completed['recalled_code'], [])

    def test_preview_boundaries_unicode_whitespace_and_redaction(self):
        for size in (149, 150, 151):
            preview = text_preview('😀' * size, 150)
            self.assertEqual(len(preview['text']), min(size, 150))
            self.assertEqual(preview['omitted_chars'], max(0, size - 150))
        self.assertEqual(text_preview('  first\n\t second  ', 150), {'text': 'first second', 'omitted_chars': 0})
        self.assertNotIn('privatevalue', str(text_preview('API_KEY=privatevalue', 150)))
        self.assertEqual(text_preview('<script>text</script>', 150)['text'], '<script>text</script>')

    def test_preview_limit_is_validated(self):
        with patch.dict('os.environ', {'RELATE_CHYRON_PREVIEW_CHARS': '80'}):
            self.assertEqual(preview_limit(), 80)
        for invalid in ('', '0', '-1', 'abc', '1.5'):
            with patch.dict('os.environ', {'RELATE_CHYRON_PREVIEW_CHARS': invalid}):
                with self.assertRaisesRegex(ValueError, 'positive integer'):
                    preview_limit()

    def test_code_previews_expose_only_returned_turns_and_label_partial_and_pending(self):
        result = {'matches': [{'turn_id': 'one', 'session_key': 'session', 'agent': 'claude-code',
                  'prompt': 'a' * 151, 'response': 'b' * 200, 'evidence_truncated': True}],
                  'sessions': [{'id': 'not-a-returned-turn'}],
                  'pending_local': [{'record_type': 'matches', 'turn_id': 'two', 'agent': 'codex',
                      'prompt': 'pending prompt', 'response': 'pending response', 'state': 'pending_replication'}],
                  'evidence': [{'turn_id': 'three', 'role': 'assistant', 'kind': 'tool_call', 'body': 'not context'},
                               {'turn_id': 'three', 'role': 'user', 'kind': 'prompt', 'body': 'partial'}]}
        rows = recalled_code(result, 150)
        self.assertEqual([row['turn_id'] for row in rows], ['one', 'two', 'three'])
        self.assertEqual(rows[0]['prompt']['omitted_chars'], 1)
        self.assertEqual(rows[0]['response']['omitted_chars'], 50)
        self.assertTrue(rows[0]['evidence_truncated'])
        self.assertEqual(rows[1]['state'], 'pending_replication')
        self.assertTrue(rows[2]['partial_turn'])
        self.assertEqual(rows[2]['response']['text'], '')

    def test_code_receipt_uses_startup_limit_and_preserves_source_dates(self):
        result = {'state': 'ready', 'scope': {'project': 'repo', 'context_kind': 'Code'},
                  'matches': [{'turn_id': 'one', 'session': 'old-session', 'session_key': 'key',
                    'agent': 'claude-code', 'prompt': 'a' * 200, 'response': 'b' * 220,
                    'session_first_seen': '2026-11-27T10:00:00Z', 'session_last_seen': '2026-11-28T11:00:00Z'}]}
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict('os.environ', {'RELATE_CHYRON_PREVIEW_CHARS': '150'}), \
             patch('relate_tap.server.IntentRecall.request', return_value=result), \
             patch('relate_tap.server.IntentRecall.enabled', return_value=False):
            root = Path(directory)
            app = create_app(root/'data', root/'spool')
            with patch.dict('os.environ', {'RELATE_CHYRON_PREVIEW_CHARS': '10'}), TestClient(app) as client:
                client.post('/api/memory/recall', json={'project': 'repo', 'context_kind': 'Code',
                    '_client': {'agent': 'codex', 'host': 'host'}})
                receipt = client.get('/api/topology').json()['recalls'][-1]
            self.assertEqual(receipt['context_kind'], 'Code')
            self.assertEqual(receipt['agent'], 'codex')
            turn = receipt['recalled_code'][0]
            self.assertEqual(turn['agent'], 'claude-code')
            self.assertEqual(len(turn['prompt']['text']), 150)
            self.assertEqual(turn['session_last_seen'], '2026-11-28T11:00:00Z')
            self.assertNotIn('recalled_queries', receipt)

    def test_only_returned_full_queries_are_displayed_and_secrets_are_redacted(self):
        query={'id':'q','cypher':'RETURN 1'}
        result={'scope':{'mcp_source_id':'risk'},'matches':[{'question':'API_KEY=privatevalue','queries':[
            query,query,{'id':'omitted','retrieval_required':True},
            {'id':'incomplete','cypher':'description','reusable':False,'integrity':'not_cypher'}]}]}
        rows=recalled_queries(result)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['source'],'risk')
        self.assertNotIn('privatevalue',rows[0]['question'])

    def test_live_receipt_exposes_matched_question_and_returned_query(self):
        result={'state':'ready','receipt_id':'returned','scope':{'project':'risk','mcp_source_id':'risk'},
                'matches':[{'question':'Stored question','queries':[{'id':'q','cypher':'RETURN 1'}]},
                           {'question':'Second question','queries':[{'id':'q2','cypher':'RETURN 2'}]},
                           {'question':'Third question','queries':[{'id':'q3','cypher':'RETURN 3'}]}]}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with patch('relate_tap.server.IntentRecall.request',return_value=result), \
                 patch('relate_tap.server.IntentRecall.enabled',return_value=False):
                with TestClient(create_app(root/'data',root/'spool')) as client:
                    response=client.post('/api/memory/recall',json={'project':'risk','query':'Incoming question',
                        'mcp_source_id':'risk','_client':{'agent':'claude-desktop','host':'host','username':'person'}})
                    receipt=client.get('/api/topology').json()['recalls'][-1]
                    self.assertEqual(receipt['result_receipt_id'],'returned')
                    self.assertEqual(receipt['recalled_queries'][0]['question'],'Stored question')
                    self.assertEqual(receipt['recalled_queries'][0]['cypher'],'RETURN 1')
                    self.assertEqual(receipt['recalled_queries'],recalled_queries(response.json()))
                    self.assertEqual([q['id'] for q in receipt['recalled_queries']],['q','q2','q3'])
