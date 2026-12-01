import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from relate_tap.server import create_app
from relate_tap.recall_chyron import recalled_queries


class RecallChyronTest(unittest.TestCase):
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
