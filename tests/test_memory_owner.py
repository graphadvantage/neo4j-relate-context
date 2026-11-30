import os
import unittest
from unittest.mock import patch

from memory_graph import exchange, save_note


class MemoryOwnerTest(unittest.TestCase):
    def test_docker_conversation_and_note_use_forwarded_account_without_runtime_lookup(self):
        with patch.dict(os.environ,{'RELATE_TAP_MANAGED_AURA':'1','RELATE_TAP_CLIENT_USERNAME':'kumarss'}), \
             patch('relate_tap.os_user.os_username',side_effect=AssertionError('No Docker account lookup')):
            data=exchange('project','claude-desktop',{'session':'s','turn':'t','prompt':'p','response':'r'})
            self.assertEqual(data['username'],'kumarss')
            calls=[]
            save_note(lambda q,p,**kw:(calls.append(p) or [{'id':'verified'}]),'project','claude-desktop',{'title':'title','body':'body'})
            self.assertEqual(calls[0]['username'],'kumarss')

    def test_missing_forwarded_account_blocks_both_writers(self):
        with patch.dict(os.environ,{'RELATE_TAP_MANAGED_AURA':'1','RELATE_TAP_CLIENT_USERNAME':''}):
            with self.assertRaisesRegex(ValueError,'must be forwarded'):
                exchange('project','codex',{'session':'s','turn':'t','prompt':'p','response':'r'})
            with self.assertRaisesRegex(ValueError,'must be forwarded'):
                save_note(lambda *a,**kw:None,'project','codex',{'title':'title','body':'body'})

    def test_root_is_rejected_as_an_owner(self):
        with patch.dict(os.environ,{'RELATE_TAP_MANAGED_AURA':'1','RELATE_TAP_CLIENT_USERNAME':'root'}):
            with self.assertRaisesRegex(ValueError,'root cannot be'):
                exchange('project','codex',{'session':'s','turn':'t','prompt':'p','response':'r'})
