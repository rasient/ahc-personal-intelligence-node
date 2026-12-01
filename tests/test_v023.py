from unittest.mock import patch
from fastapi.testclient import TestClient
from ahc_node.api.app import create_app
from ahc_node.ai import generate, ProviderError
from .helpers import NodeTestCase

class ValidationTests(NodeTestCase):
    def setUp(self):
        super().setUp()
        self.client=TestClient(create_app(self.settings,self.node),base_url='http://localhost:8765')
        self.headers={'Authorization':'Bearer '+self.owner_token}
    def test_body_limit(self):
        r=self.client.post('/v1/ai/chat',content=b'x'*(2*1024*1024+1),headers=self.headers)
        self.assertEqual(r.status_code,413)
    def test_chunked_limit(self):
        r=self.client.post('/v1/ai/chat',content=iter([b'x'*1048576]*3),headers=self.headers)
        self.assertEqual(r.status_code,413)
    def test_validation_no_echo(self):
        r=self.client.post('/v1/ai/chat',json={'provider':'ollama','model':'x','prompt':{'secret':'PRIVATE_MARKER'}},headers=self.headers)
        self.assertEqual(r.status_code,422)
        self.assertNotIn('PRIVATE_MARKER',r.text)
    @patch('ahc_node.ai.urllib.request.build_opener')
    def test_blank_model_answer(self, opener):
        opener.return_value.open.return_value.__enter__.return_value.read.return_value=b'{"message":{"content":"  "}}'
        with self.assertRaises(ProviderError): generate('ollama','x',[])
    @patch('ahc_node.ai.urllib.request.build_opener')
    def test_provider_transport(self, opener):
        opener.return_value.open.return_value.__enter__.return_value.read.return_value=b'{"message":{"content":"answer"}}'
        self.assertEqual(generate('ollama','x',[]),'answer')
        req=opener.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url,'http://127.0.0.1:11434/api/chat')
        self.assertEqual(opener.call_args.args[0].proxies,{})
