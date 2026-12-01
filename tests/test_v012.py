from .helpers import NodeTestCase
from ahc_node.auth import authenticate
from ahc_node.errors import AuthenticationFailed, ConfigError
from ahc_node.security.transport import valid_host, Bucket
from ahc_node.security.anchor import checkpoint
from ahc_node import bootstrap
try:
    from fastapi.testclient import TestClient
    from ahc_node.api.app import create_app
except ImportError:  # 0.1.3: allow collection where fastapi/httpx are not installable; API tests then SKIP (not pass)
    import unittest as _ut

    def TestClient(*a, **k):
        raise _ut.SkipTest("fastapi/httpx not installed")

    def create_app(*a, **k):
        raise _ut.SkipTest("fastapi/httpx not installed")

class Security012(NodeTestCase):
    def test_host(self):
        allowed={'localhost','127.0.0.1','[::1]'}
        for h in [b'localhost',b'LOCALHOST:8765',b'[::1]:8765',b'127.0.0.1:8765']:
            self.assertTrue(valid_host([h],allowed,8765),h)
        for h in [b'localhost.',b'localhost:0',b'[::1]:9999',b'[::1',b'localhost:8765,evil',b'localhost ',b'localhost@evil',b'::1:8765',b'localhost:abc',b'localhost%00']:
            self.assertFalse(valid_host([h],allowed,8765),h)
        self.assertFalse(valid_host([b'localhost',b'localhost'],allowed,8765))
    def test_expiry_recovery(self):
        with self.node.db.write() as c:
            c.execute("UPDATE tokens SET expires_at='2000-01-01T00:00:00.000000Z'")
        with self.assertRaises(AuthenticationFailed): authenticate(self.node.db,self.owner_token,'test')
        self.assertEqual(authenticate(self.node.db,bootstrap.reset_owner_token(self.node.db),'test').actor_id,'owner')
    def test_revoke(self):
        a=self.node.admin.create_actor(self.owner,name='agent',actor_type='AI')
        self.node.admin.revoke_tokens(self.owner,a['actor']['id'])
        with self.assertRaises(AuthenticationFailed): authenticate(self.node.db,a['token'],'test')
    def test_bucket(self):
        b=Bucket(); self.assertTrue(b.take('a',1)); self.assertFalse(b.take('a',1))
    def test_anchor_extension(self):
        checkpoint(self.node.db,True)
        bootstrap.reset_owner_token(self.node.db)
        checkpoint(self.node.db)
    def test_anchor_mismatch(self):
        checkpoint(self.node.db,True)
        self.node.db.path.with_suffix('.anchor.json').write_text('{"seq":999,"hash":"bad"}')
        with self.assertRaises(ConfigError): checkpoint(self.node.db)
    def test_api_rate(self):
        with TestClient(create_app(self.settings,self.node)) as c:
            for _ in range(120): self.assertEqual(c.get('/v1/health').status_code,200)
            r=c.get('/v1/health'); self.assertEqual(r.status_code,429); self.assertIn('Retry-After',r.headers)
    def test_api_bad_host(self):
        with TestClient(create_app(self.settings,self.node)) as c:
            self.assertEqual(c.get('/v1/health',headers={'Host':'localhost:bad'}).status_code,400)
