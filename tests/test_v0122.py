from .helpers import NodeTestCase
from ahc_node.errors import Forbidden, ValidationFailed, Conflict, NotFound
from ahc_node.security.envelope import encrypt,decrypt
from ahc_node.util import canonical_json,sha256_hex
try:
    from fastapi.testclient import TestClient
    from ahc_node.api.app import create_app
except ImportError:  # 0.1.3: allow collection where fastapi/httpx are not installable; API tests then SKIP (not pass)
    import unittest as _ut

    def TestClient(*a, **k):
        raise _ut.SkipTest("fastapi/httpx not installed")

    def create_app(*a, **k):
        raise _ut.SkipTest("fastapi/httpx not installed")

class LifecycleTests(NodeTestCase):
    def doc(self):
        self.node.memory.create(self.owner,title='árvíztűrő',content='secret',category='note')
        return self.node.export.export(self.owner)
    def test_import_pending_and_explicit_confirmation(self):
        doc=self.doc(); mid=self.node.lifecycle.import_memories(self.owner,doc)['ids'][0]
        row=self.node.memory.get(self.owner,mid)
        self.assertEqual(row['confirmation_status'],'AI_PROPOSED')
        row=self.node.memory.update(self.owner,mid,expected_version=1,title='edited')
        self.assertEqual(row['confirmation_status'],'AI_PROPOSED')
        self.assertEqual(self.node.memory.confirm(self.owner,mid,expected_version=2)['confirmation_status'],'HUMAN_CONFIRMED')
    def test_import_denial_and_atomicity(self):
        doc=self.doc(); ai=self.make_ai()
        with self.assertRaises(Forbidden): self.node.lifecycle.import_memories(ai,doc)
        doc['data']['memories'].append({'id':'bad'})
        doc['data_sha256']=sha256_hex(canonical_json(doc['data']))
        with self.assertRaises(ValidationFailed): self.node.lifecycle.import_memories(self.owner,doc)
        self.assertEqual(len(self.node.memory.list(self.owner)['items']),1)
    def test_purge(self):
        mid=self.node.memory.create(self.owner,title='erase',content='secret',category='note')['id']
        with self.assertRaises(ValidationFailed): self.node.lifecycle.purge(self.owner,mid,expected_version=1,confirmation='PURGE:'+mid)
        self.node.memory.delete(self.owner,mid,expected_version=1)
        with self.assertRaises(Forbidden): self.node.lifecycle.purge(self.make_ai(),mid,expected_version=2,confirmation='PURGE:'+mid)
        with self.assertRaises(Conflict): self.node.lifecycle.purge(self.owner,mid,expected_version=1,confirmation='PURGE:'+mid)
        self.node.lifecycle.purge(self.owner,mid,expected_version=2,confirmation='PURGE:'+mid)
        with self.node.db.read() as c:
            self.assertEqual(c.execute('select count(*) from memory_versions where memory_id=?',(mid,)).fetchone()[0],0)
            self.assertEqual(c.execute('select count(*) from memories where id=?',(mid,)).fetchone()[0],0)
        self.assertFalse(self.node.memory.search(self.owner,'erase'))
    def test_envelope(self):
        password='long test passphrase'; blob=encrypt(b'secret',password)
        self.assertEqual(decrypt(blob,password),b'secret')
        for bad,pw in [(blob,'wrong passphrase'),(blob[:-1]+bytes([blob[-1]^1]),password)]:
            with self.assertRaises(ValueError): decrypt(bad,pw)
    def test_api_import(self):
        doc=self.doc()
        with TestClient(create_app(self.settings,self.node)) as client:
            r=client.post('/v1/import/memories',json=doc,headers={'Authorization':'Bearer '+self.owner_token})
            self.assertEqual(r.status_code,200,r.text)
