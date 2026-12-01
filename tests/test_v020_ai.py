from unittest.mock import patch
from fastapi.testclient import TestClient
from ahc_node.api.app import create_app
from ahc_node.ai import chat, ProviderError
from ahc_node.errors import Forbidden
from .helpers import NodeTestCase

class AIIntegration(NodeTestCase):
    def setUp(self):
        super().setUp()
        self.client = TestClient(create_app(self.settings,self.node),base_url='http://localhost:8765')
        self.headers={'Authorization':'Bearer '+self.owner_token}
        self.body={'provider':'ollama','model':'test','prompt':'orchard'}

    @patch('ahc_node.ai.generate',return_value='unverified answer')
    def test_real_api_and_context(self, gen):
        public=self.node.memory.create(self.owner,title='orchard',content='apple orchard',category='general',sensitivity=1)
        self.node.memory.create(self.owner,title='orchard secret',content='secret orchard',category='general',sensitivity=3)
        r=self.client.post('/v1/ai/chat',json={**self.body,'use_memory':True},headers=self.headers)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['sources'],[{'id':public['id'],'version':1}])
        self.assertNotIn('secret orchard',str(gen.call_args))
        self.assertEqual(r.json()['status'],'AI_PROPOSED')
        self.assertNotIn('orchard',str(self.audit_rows()))

    @patch('ahc_node.ai.generate')
    def test_external_default_deny(self, gen):
        with patch.dict('os.environ',{'AHC_ENABLE_EXTERNAL_AI':'0'}):
            r=self.client.post('/v1/ai/chat',json={**self.body,'provider':'openai','allow_external':True},headers=self.headers)
        self.assertEqual(r.status_code,403); gen.assert_not_called()

    @patch('ahc_node.ai.generate',return_value='answer')
    def test_external_no_memory(self, gen):
        with patch.dict('os.environ',{'AHC_ENABLE_EXTERNAL_AI':'1'}):
            for flags in ({'allow_external':False},{'allow_external':True,'use_memory':True}):
                r=self.client.post('/v1/ai/chat',json={**self.body,'provider':'openai',**flags},headers=self.headers)
                self.assertEqual(r.status_code,403)
            gen.assert_not_called()
            r=self.client.post('/v1/ai/chat',json={**self.body,'provider':'openai','allow_external':True},headers=self.headers)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()['sources'],[])

    @patch('ahc_node.ai.generate')
    def test_ai_actor_denied(self, gen):
        with self.assertRaises(Forbidden): chat(self.node,self.make_ai(),**self.body)
        gen.assert_not_called()

    def test_auth_and_invalid_provider(self):
        self.assertEqual(self.client.post('/v1/ai/chat',json=self.body).status_code,401)
        self.assertEqual(self.client.post('/v1/ai/chat',json={**self.body,'provider':'http://evil'},headers=self.headers).status_code,422)
        self.assertEqual(self.client.post('/v1/ai/chat',json={**self.body,'allow_external':'true'},headers=self.headers).status_code,422)

    @patch('ahc_node.ai.generate',side_effect=ProviderError())
    def test_provider_failure(self,gen):
        r=self.client.post('/v1/ai/chat',json=self.body,headers=self.headers)
        self.assertEqual(r.status_code,502)
        self.assertEqual(self.audit_rows()[-1]['outcome'],'DENIED')
