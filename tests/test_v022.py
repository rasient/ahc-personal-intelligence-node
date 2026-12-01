from unittest.mock import patch
from fastapi.testclient import TestClient
from ahc_node.api.app import create_app
from ahc_node.orchestration import orchestrate
from ahc_node.errors import Forbidden
from ahc_node.ai import ProviderError
from .helpers import NodeTestCase

class OrchestrationTests(NodeTestCase):
    def setUp(self):
        super().setUp()
        self.client=TestClient(create_app(self.settings,self.node),base_url='http://localhost:8765')
        self.headers={'Authorization':'Bearer '+self.owner_token}
        self.body={'task':'private task','agents':{r:{'provider':'ollama','model':m} for r,m in [('solver','a'),('reviewer','b'),('synthesizer','a')]}}
    def post(self): return self.client.post('/v1/ai/orchestrate',json=self.body,headers=self.headers)
    @patch('ahc_node.ai.generate',side_effect=['draft','critique','synthesis'])
    def test_pipeline(self,g):
        r=self.post(); self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['answer'],'synthesis'); self.assertEqual(r.json()['status'],'AI_PROPOSED')
        self.assertEqual(g.call_count,3); self.assertIn('draft',str(g.call_args_list[1])); self.assertIn('critique',str(g.call_args_list[2])); self.assertNotIn('private task',str(self.audit_rows()))
    @patch('ahc_node.ai.generate')
    def test_external_denied_before_any_call(self,g):
        self.body['agents']['synthesizer']['provider']='openai'; self.assertEqual(self.post().status_code,422);g.assert_not_called()
    @patch('ahc_node.ai.generate')
    def test_same_reviewer_denied(self,g):
        self.body['agents']['reviewer']=self.body['agents']['solver'];self.assertEqual(self.post().status_code,422);g.assert_not_called()
    @patch('ahc_node.ai.generate')
    def test_agent_denied(self,g):
        with self.assertRaises(Forbidden): orchestrate(self.node,self.make_ai(),**self.body)
        g.assert_not_called()
    @patch('ahc_node.ai.generate',side_effect=['draft',ProviderError()])
    def test_failure_stops(self,g):
        self.assertEqual(self.post().status_code,502);self.assertEqual(g.call_count,2)
    @patch('ahc_node.ai.generate')
    def test_unauthenticated(self,g):
        self.assertEqual(self.client.post('/v1/ai/orchestrate',json=self.body).status_code,401);g.assert_not_called()
