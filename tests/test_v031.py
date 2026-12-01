from tests import test_v030
from ahc_node.errors import Conflict, ValidationFailed
from ahc_node.backup import create_backup, restore_backup
class Security(test_v030.DeviceFixture):
    def test_sealed(self):
        with self.node.db.read() as c:
            r=c.execute('SELECT * FROM device_identity').fetchone()
            self.assertTrue(r['exchange_key'].startswith(b'AHC1'))
            self.assertEqual(len(r["sign_key"]),64)
    def test_rotate(self):
        with self.assertRaises(ValidationFailed): self.y.rotate(self.b,'')
        packet=self.packet(); new=self.y.rotate(self.b,'ROTATE:DEVICE')
        self.assertNotEqual(new,self.bid)
        with self.assertRaises(ValidationFailed): self.y.receive(self.b,packet)
    def test_purge(self):
        p=self.packet(); m=self.y.receive(self.b,p)['message']
        with self.assertRaises(Conflict): self.y.purge(self.b,m,'PURGE:'+m)
        self.y.resolve(self.b,m,'discard'); self.y.purge(self.b,m,'PURGE:'+m)
        self.assertEqual(self.y.inbox(self.b),[])
        with self.assertRaises(Conflict): self.y.receive(self.b,p)
    def test_restore(self):
        archive,_=create_backup(self.other.db,self.other.db.path.parent/'backups')
        p=self.packet(); self.y.receive(self.b,p)
        restore_backup(archive,self.other.db.path)
        self.assertNotEqual(self.y.identify(self.b),self.bid)
        with self.assertRaises(ValidationFailed): self.y.receive(self.b,p)
