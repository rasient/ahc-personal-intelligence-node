from tests import test_v030
from ahc_node.errors import Conflict, ValidationFailed
from ahc_node.backup import create_backup, restore_backup
from unittest.mock import patch

class Hardening(test_v030.DeviceFixture):
    def test_inbox_encrypted_rotation(self):
        msg=self.y.receive(self.b,self.packet())['message']
        with self.other.db.read() as c:
            before=c.execute('SELECT payload FROM device_inbox').fetchone()[0]
        self.assertTrue(before.startswith('AHCI1:'))
        self.assertNotIn('private sample',before)
        with self.assertRaises(ValidationFailed): self.y.rotate_vault(self.b,'')
        self.y.rotate_vault(self.b,'ROTATE:VAULT')
        self.assertEqual(self.y.identify(self.b),self.bid)
        self.assertEqual(self.y.inbox(self.b)[0]['data']['content'],'private sample')
        with self.other.db.read() as c:
            self.assertNotEqual(before,c.execute('SELECT payload FROM device_inbox').fetchone()[0])
    def test_rotation_failure(self):
        self.y.receive(self.b,self.packet())
        with patch.object(self.y,'pack_payload',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError): self.y.rotate_vault(self.b,'ROTATE:VAULT')
        self.assertEqual(self.y.identify(self.b),self.bid)
        self.assertEqual(len(self.y.inbox(self.b)),1)
    def test_restore_failure_before_swap(self):
        archive,_=create_backup(self.other.db,self.other.db.path.parent/'backups')
        with patch('ahc_node.backup.os.replace',side_effect=OSError):
            with self.assertRaises(OSError): restore_backup(archive,self.other.db.path)
        self.assertEqual(self.y.identify(self.b),self.bid)
    def test_restore_resets_before_swap(self):
        p=self.packet(); self.y.receive(self.b,p)
        archive,_=create_backup(self.other.db,self.other.db.path.parent/'backups')
        with patch('ahc_node.db.Database.initialize',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError): restore_backup(archive,self.other.db.path)
        with self.other.db.read() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM device_identity').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT payload FROM device_inbox').fetchone()[0],'null')
        with self.assertRaises(ValidationFailed): self.y.receive(self.b,p)
    def test_legacy_migration(self):
        import json
        self.y.receive(self.b,self.packet())
        data=self.y.inbox(self.b)[0]['data']
        with self.other.db.write() as c: c.execute('UPDATE device_inbox SET payload=?',(json.dumps(data),))
        self.other.db.initialize()
        with self.other.db.read() as c: self.assertTrue(c.execute('SELECT payload FROM device_inbox').fetchone()[0].startswith('AHCI1:'))
    def test_vault_permissions(self):
        import os
        if os.name=='nt': self.skipTest('POSIX only')
        p=self.other.db.path.with_suffix('.device-key'); p.chmod(0o644)
        with self.assertRaises(Conflict): self.y.identify(self.b)
        p.chmod(0o600)
    def test_inbox_tamper(self):
        self.y.receive(self.b,self.packet())
        with self.other.db.write() as c: c.execute('UPDATE device_inbox SET version=version+1')
        with self.assertRaises(Conflict): self.y.inbox(self.b)
