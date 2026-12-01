import json
from .helpers import NodeTestCase
from ahc_node import audit
from ahc_node.auth import system_context
from ahc_node.security.anchor import checkpoint
from ahc_node.backup import create_backup, restore_backup

class Reliability(NodeTestCase):
    def test_periodic_anchor(self):
        checkpoint(self.node.db)
        path=self.node.db.path.with_suffix('.anchor.json')
        before=json.loads(path.read_text())['seq']
        for i in range(100):
            with self.node.db.write() as c:
                audit.append(c,system_context(),'test')
        self.assertEqual(json.loads(path.read_text())['seq'],before+100)
    def test_export_anchor(self):
        doc=self.node.export.export(self.owner)
        self.assertEqual(json.loads(self.node.db.path.with_suffix('.anchor.json').read_text()),doc['audit_anchor'])
    def test_restore_preserves_previous_head(self):
        checkpoint(self.node.db)
        path,_=create_backup(self.node.db,self.settings.backup_dir)
        self.node.memory.create(self.owner,title='later',content='later',category='note')
        with self.node.db.read() as c: old=audit.head(c)
        result=restore_backup(path,self.node.db.path)
        with self.node.db.read() as c:
            detail=json.loads(c.execute('SELECT detail FROM audit_log ORDER BY seq DESC LIMIT 1').fetchone()[0])
        self.assertEqual(detail['previous_head_hash'],old[1])
        from pathlib import Path
        self.assertTrue(Path(result['previous_db']+'.anchor.json').exists())
        checkpoint(self.node.db)
