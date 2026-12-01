import os
import sqlite3
from pathlib import Path
from unittest.mock import patch
from .helpers import NodeTestCase
from ahc_node.backup import _carry_over_security_state
from ahc_node.private_backup import create_private_backup, open_private_backup
from ahc_node.errors import BackupError, ConfigError

class StorageTests(NodeTestCase):
    def test_encrypted_mode_refuses_plaintext(self):
        with patch.dict(os.environ, {'AHC_STORAGE_MODE':'sqlcipher'}):
            with self.assertRaises(ConfigError):
                with self.node.db.read(): pass

    def test_backup_roundtrip_and_authentication(self):
        password = 'a sufficiently long test password'
        path, manifest = create_private_backup(self.node.db, Path(self._tmp)/'private', password)
        self.assertTrue(path.read_bytes().startswith(b'AHCENC1'))
        self.assertEqual(open_private_backup(path,password)['db_sha256'],manifest['db_sha256'])
        with self.assertRaises(BackupError):
            open_private_backup(path,'incorrect test password',target=self.node.db.path)
        self.node.memory.create(self.owner,title='after backup',content='x',category='note')
        open_private_backup(path,password,target=self.node.db.path)
        with self.node.db.read() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM memories').fetchone()[0],0)
        blob=bytearray(path.read_bytes()); blob[-1]^=1; path.write_bytes(blob)
        with self.assertRaises(BackupError): open_private_backup(path,password)

    def test_backup_only_actor_is_disabled(self):
        ai=self.make_ai()
        stage=sqlite3.connect(':memory:')
        try:
            with self.node.db.read() as c: c.backup(stage)
            with self.node.db.write() as c:
                c.execute('DELETE FROM grants WHERE actor_id=?',(ai.actor_id,))
                c.execute('DELETE FROM tokens WHERE actor_id=?',(ai.actor_id,))
                c.execute('DELETE FROM actors WHERE id=?',(ai.actor_id,))
            with self.node.db.read() as c: _carry_over_security_state(c,stage)
            self.assertEqual(stage.execute('SELECT status FROM actors WHERE id=?',(ai.actor_id,)).fetchone()[0],'DISABLED')
            self.assertEqual(stage.execute('SELECT count(*) FROM grants WHERE actor_id=?',(ai.actor_id,)).fetchone()[0],0)
        finally: stage.close()
