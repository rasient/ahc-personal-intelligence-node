from tests.test_v042 import BundleFixture
from ahc_node.errors import Conflict, ValidationFailed

class Consistency(BundleFixture):
    def test_dependency_versions(self):
        s=self.graph(); t=self.node.tasks; i=s[2]['id']; j=s[1]['id']
        self.assertEqual(t.get(self.owner,i)['version'],2)
        t.add_dependency(self.owner,i,depends_on=j)
        self.assertEqual(t.get(self.owner,i)['version'],2)
        t.remove_dependency(self.owner,i,depends_on=j)
        self.assertEqual(t.get(self.owner,i)['version'],3)
    def test_link_versions(self):
        s=self.graph(); i=s[-1]['id']; self.node.links.revoke(self.owner,i)
        self.node.links.create(self.owner,src_kind='task',src_id=s[2]['id'],dst_kind='decision',dst_id=s[3]['id'],relation='source')
        with self.node.db.read() as c: self.assertEqual(c.execute('SELECT version FROM links WHERE id=?',(i,)).fetchone()[0],3)
    def test_equivocation(self):
        s=self.graph(); self.y.receive(self.b,self.bundle(s))
        with self.node.db.write() as c: c.execute('UPDATE projects SET title=? WHERE id=?',('different',s[0]['id']))
        with self.assertRaises(Conflict): self.y.receive(self.b,self.bundle(s))
    def test_undo(self):
        msg=self.y.receive(self.b,self.bundle(self.graph()))['message']; result=self.y.resolve(self.b,msg,'keep_bundle')
        with self.assertRaises(ValidationFailed): self.y.resolve(self.b,msg,'undo_bundle')
        self.y.resolve(self.b,msg,'undo_bundle','UNDO:'+msg)
        for r in result['mapping']:
            if r['kind']=='task': self.assertEqual(self.other.tasks.get(self.b,r['local'])['status'],'CANCELLED')
            if r['kind']=='decision': self.assertEqual(self.other.decisions.get(self.b,r['local'])['status'],'WITHDRAWN')
            if r['kind']=='project': self.assertEqual(self.other.tasks.get_project(self.b,r['local'])['status'],'ARCHIVED')
        with self.assertRaises(Conflict): self.y.resolve(self.b,msg,'undo_bundle','UNDO:'+msg)
    def test_undo_local_edit(self):
        msg=self.y.receive(self.b,self.bundle(self.graph()))['message']; result=self.y.resolve(self.b,msg,'keep_bundle')
        p=next(r['local'] for r in result['mapping'] if r['kind']=='project'); self.other.tasks.update_project(self.b,p,expected_version=1,title='local edit')
        with self.assertRaises(Conflict): self.y.resolve(self.b,msg,'undo_bundle','UNDO:'+msg)
