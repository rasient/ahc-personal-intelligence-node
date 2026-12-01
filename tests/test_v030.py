from pathlib import Path
from tests.helpers import NodeTestCase
from ahc_node.node import Node
from ahc_node.config import Settings
from ahc_node import bootstrap
from ahc_node.auth import authenticate
from ahc_node.distributed import Distributed
from ahc_node.errors import ValidationFailed, Conflict, Forbidden

class DeviceFixture(NodeTestCase):
    """Two paired nodes (self.node/self.other). Fixture only: contains no tests, so subclasses do not re-run any."""
    def setUp(self):
        super().setUp()
        n=Node(Settings(data_dir=Path(self._tmp)/'other')); n.initialize()
        self.other=n; self.b=authenticate(n.db,bootstrap.ensure_owner(n.db),'other-session')
        self.x=Distributed(self.node.db); self.y=Distributed(n.db)
        self.aid=self.x.identify(self.owner); self.bid=self.y.identify(self.b)
        for svc,ctx,card in [(self.x,self.owner,self.bid),(self.y,self.b,self.aid)]: svc.pair(ctx,card['card'],'PAIR:'+card['fingerprint'])
        self.mid=self.node.memory.create(self.owner,title='test',content='private sample',category='general')['id']
    def packet(self):
        p=self.bid['card']['id']; return self.x.send(self.owner,p,self.mid,'SEND:'+p+':'+self.mid)

class Devices(DeviceFixture):
    def test_exchange_review(self):
        packet=self.packet(); self.assertNotIn('private sample',str(packet)); msg=self.y.receive(self.b,packet)['message']
        self.y.resolve(self.b,msg,'discard'); self.y.resolve(self.b,msg,'reopen'); self.y.resolve(self.b,msg,'keep_copy')
        row=self.y.inbox(self.b)[0]; self.assertEqual(self.other.memory.get(self.b,row['local_id'])['confirmation_status'],'AI_PROPOSED')
        with self.assertRaises(Conflict): self.y.resolve(self.b,msg,'keep_copy')
    def test_replay(self):
        self.y.receive(self.b,self.packet())
        with self.assertRaises(Conflict): self.y.receive(self.b,self.packet())
    def test_tamper(self):
        p=self.packet(); p['ciphertext']='AAAA'
        with self.assertRaises(ValidationFailed): self.y.receive(self.b,p)
    def test_revoke(self):
        p=self.packet(); self.y.revoke(self.b,self.aid['card']['id'])
        with self.assertRaises(ValidationFailed): self.y.receive(self.b,p)
    def test_ai_denied(self):
        with self.assertRaises(Forbidden): self.x.identify(self.make_ai())
    def test_version(self):
        p=self.packet(); self.node.memory.update(self.owner,self.mid,expected_version=1,content='new'); self.y.receive(self.b,self.packet())
        with self.assertRaises(Conflict): self.y.receive(self.b,p)
    def test_api(self):
        from fastapi.testclient import TestClient
        from ahc_node.api.app import create_app
        client=TestClient(create_app(self.settings,self.node))
        self.assertEqual(client.post('/v1/devices/identity').status_code,401)
        h={'Authorization':'Bearer '+self.owner_token}
        self.assertEqual(client.post('/v1/devices/identity',headers=h).json(),self.aid)
        self.assertEqual(client.get('/v1/devices/inbox',headers=h).json(),[])
    def test_explicit_send(self):
        with self.assertRaises(ValidationFailed): self.x.send(self.owner,self.bid['card']['id'],self.mid,'')
