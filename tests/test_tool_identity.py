import unittest
from relate_tap.tool_identity import tool_identity
from relate_tap.intent_model import source_from_tool


class ToolIdentityTest(unittest.TestCase):
    def test_remote_device_namespace_is_not_the_domain_source(self):
        name='mcp__remote-devices__neo4j-mcp-wam__read-cypher'
        self.assertEqual(tool_identity(name),{'canonical_name':'read-cypher','mcp_source_id':'neo4j-mcp-wam'})
        self.assertEqual(source_from_tool(name),'neo4j-mcp-wam')
        self.assertEqual(tool_identity(name,'explicit')['mcp_source_id'],'explicit')
        self.assertEqual(tool_identity('mcp__com.neo4j__read-cypher')['mcp_source_id'],'com.neo4j')
        self.assertEqual(tool_identity('read-cypher')['mcp_source_id'],None)
        self.assertEqual(tool_identity('mcp__risk__read-cypher')['canonical_name'],'read-cypher')
