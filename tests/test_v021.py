from unittest.mock import patch
from tests.helpers import NodeTestCase
from ahc_node.conversation import proposal, semantic
from ahc_node.errors import Forbidden

class ConversationTests(NodeTestCase):
    def setUp(self):
        NodeTestCase.setUp(self)
        from fastapi.testclient import TestClient
        from ahc_node.api.app import create_app
        self.client=TestClient(create_app(self.settings,self.node),base_url="http://localhost:8765")
        self.headers={"Authorization":"Bearer "+self.owner_token}
        self.body={"provider":"ollama","model":"test","prompt":"orchard"}
    @patch('ahc_node.ai.generate',return_value='answer')
    def test_history(self,g):
        history=[{'role':'user','content':'first'},{'role':'assistant','content':'reply'}]
        r=self.client.post('/v1/ai/chat',json={**self.body,'history':history},headers=self.headers)
        self.assertEqual(r.status_code,200,r.text); self.assertIn(history[0],g.call_args.args[2])
        r=self.client.post('/v1/ai/chat',json={**self.body,'history':[{'role':'system','content':'bad'}]},headers=self.headers)
        self.assertEqual(r.status_code,422)
        with patch.dict('os.environ',{'AHC_ENABLE_EXTERNAL_AI':'1'}):
            r=self.client.post('/v1/ai/chat',json={**self.body,'history':history,'provider':'openai','allow_external':True},headers=self.headers)
            self.assertEqual(r.status_code,403)
    def test_proposals(self):
        for kind in ('memory','decision'):
            r=self.client.post('/v1/ai/proposals',json={'kind':kind,'title':'Draft','content':'Unverified'},headers=self.headers)
            self.assertEqual(r.status_code,201,r.text)
            self.assertEqual(r.json().get('confirmation_status',r.json().get('status')), 'AI_PROPOSED' if kind=='memory' else 'PROPOSED')
        with self.assertRaises(Forbidden): proposal(self.node,self.make_ai(),'memory','x','y')
    @patch('ahc_node.conversation.embed',return_value=[[1,0],[1,0]])
    def test_semantic(self,g):
        item=self.node.memory.create(self.owner,title='fruit',content='apple',category='general',sensitivity=1)
        self.node.memory.create(self.owner,title='secret',content='secret',category='general',sensitivity=3)
        self.assertEqual(semantic(self.node,self.owner,'orchard')[0]['id'],item['id'])
        self.assertNotIn('secret',str(g.call_args))
