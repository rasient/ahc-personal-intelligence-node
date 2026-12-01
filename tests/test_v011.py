from .helpers import NodeTestCase
from ahc_node.errors import ValidationFailed, NotFound

class MetadataTests(NodeTestCase):
    def test_fact_and_ai_edit(self):
        ai=self.make_ai()
        m=self.node.memory.create(self.owner,title='fact',content='x',category='note',sensitivity=1,memory_type='VERIFIED_FACT',provenance={'evidence_refs':['source-1']},confidence=.8)
        self.assertEqual(m['memory_type'],'VERIFIED_FACT')
        with self.assertRaises(ValidationFailed):
            self.node.memory.create(ai,title='fake',content='x',category='note',memory_type='VERIFIED_FACT',provenance={'evidence_refs':['x']})
        n=self.node.memory.update(ai,m['id'],expected_version=1,content='new')
        self.assertEqual(n['memory_type'],'AI_INFERENCE')
        self.assertEqual(n['confirmation_status'],'AI_MODIFIED')
        self.assertEqual(self.node.memory.versions(self.owner,m['id'])[0]['memory_type'],'VERIFIED_FACT')
    def test_deleted_history(self):
        ai=self.make_ai()
        m=self.node.memory.create(ai,title='note',content='x',category='note',sensitivity=1)
        self.node.memory.delete(ai,m['id'],expected_version=1)
        with self.assertRaises(NotFound): self.node.memory.versions(ai,m['id'])
        self.assertEqual(len(self.node.memory.versions(self.owner,m['id'])),2)
    def test_delegated(self):
        ai=self.make_ai()
        d=self.node.decisions.create(ai,title='Refactor',rationale='Simplify code',category='technical-delegated',sensitivity=1)
        self.assertEqual(d['governance_level'],'DELEGATED_DOCUMENTED')
        with self.assertRaises(ValidationFailed): self.node.decisions.transition(ai,d['id'],expected_version=1,to_status='APPROVED')
        self.node.decisions.transition(ai,d['id'],expected_version=1,to_status='APPROVED',note='Reversible refactor')
    def test_invalid_metadata(self):
        for meta in ({'confidence':2},{'valid_from':'2020-01-01'},{'memory_type':'VERIFIED_FACT'}):
            with self.assertRaises(ValidationFailed): self.node.memory.create(self.owner,title='x',content='x',category='note',**meta)
    def test_export_anchor(self):
        doc=self.node.export.export(self.owner)
        self.assertEqual(doc['audit_anchor']['seq'],self.audit_rows()[-1]['seq'])
