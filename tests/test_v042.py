from tests.test_v030 import DeviceFixture
from ahc_node.errors import Conflict, ValidationFailed, Forbidden
from unittest.mock import patch

class BundleFixture(DeviceFixture):
    """Graph/bundle helpers only (no tests)."""
    def graph(self):
        t=self.node.tasks; a=self.owner
        p=t.create_project(a,title='project'); x=t.create(a,title='first',project_id=p['id']); y=t.create(a,title='second',project_id=p['id']); t.add_dependency(a,y['id'],depends_on=x['id'])
        d=self.node.decisions.create(a,title='decision',rationale='reason',category='general'); l=self.node.links.create(a,src_kind='task',src_id=y['id'],dst_kind='decision',dst_id=d['id'],relation='source')
        return [{'kind':k,'id':r['id']} for k,r in [('project',p),('task',x),('task',y),('decision',d),('link',l)]]
    def bundle(self,selection):
        p=self.bid['card']['id']; preview=self.x.bundle_send(self.owner,p,selection,None); return self.x.bundle_send(self.owner,p,selection,preview['confirmation'])

class Bundles(BundleFixture):
    def test_graph(self):
        selection=self.graph(); packet=self.bundle(selection); self.assertNotIn('project',str(packet)); msg=self.y.receive(self.b,packet)['message']; self.y.resolve(self.b,msg,'discard'); self.y.resolve(self.b,msg,'reopen'); result=self.y.resolve(self.b,msg,'keep_bundle'); self.assertEqual(len(result['mapping']),5)
        for r in result['mapping']:
            if r['kind']=='task': self.assertEqual(self.other.tasks.get(self.b,r['local'])['confirmation_status'],'AI_PROPOSED')
            if r['kind']=='decision': self.assertEqual(self.other.decisions.get(self.b,r['local'])['status'],'PROPOSED')
        with self.assertRaises(Conflict): self.y.receive(self.b,self.bundle(selection))
        with self.assertRaises(Conflict): self.y.resolve(self.b,msg,'keep_bundle')
    def test_missing_dependency(self):
        with self.assertRaises(ValidationFailed): self.bundle(self.graph()[1:])
    def test_rollback(self):
        msg=self.y.receive(self.b,self.bundle(self.graph()))['message']
        with patch('ahc_node.services.links.LinkService.create',side_effect=RuntimeError('injected')):
            with self.assertRaises(RuntimeError): self.y.resolve(self.b,msg,'keep_bundle')
        with self.other.db.read() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],0)
        self.assertEqual(len(self.y.resolve(self.b,msg,'keep_bundle')['mapping']),5)
    def test_bundle_auth(self):
        with self.assertRaises(Forbidden): self.x.bundle_send(self.make_ai(),self.bid['card']['id'],self.graph(),None)
    def test_confirmation_changed(self):
        s=self.graph(); p=self.bid['card']['id']; preview=self.x.bundle_send(self.owner,p,s,None); self.node.tasks.update_project(self.owner,s[0]['id'],expected_version=1,title='changed')
        with self.assertRaises(ValidationFailed): self.x.bundle_send(self.owner,p,s,preview['confirmation'])
    def test_stale(self):
        s=self.graph(); old=self.bundle(s); self.node.tasks.update_project(self.owner,s[0]['id'],expected_version=1,title='new'); self.y.receive(self.b,self.bundle(s))
        with self.assertRaises(Conflict): self.y.receive(self.b,old)
