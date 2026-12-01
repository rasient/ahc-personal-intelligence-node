import os
import threading
from unittest import mock
from tests.test_v040 import NodeTestCase
from ahc_node import workflows, ai
from ahc_node.errors import BudgetExceeded, Forbidden

class Reliability(NodeTestCase):
    def setUp(self):
        super().setUp()
        self.m = self.node.memory.create(self.owner,title='source',content='content',category='note')

    def test_derive_rollback(self):
        with mock.patch.object(self.node.links,'create',side_effect=RuntimeError('injected')):
            with self.assertRaises(RuntimeError):
                workflows.derive(self.node,self.owner,src_kind='memory',src_id=self.m['id'],dst_kind='task')
        with self.node.db.read() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_log WHERE action='task.create'").fetchone()[0],0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_log WHERE action='workflow.derive' AND outcome='DENIED'").fetchone()[0],1)

    def test_budget_parallel(self):
        entered, release = threading.Event(), threading.Event()
        errors=[]
        def generate(*args):
            entered.set(); release.wait(5); return '- test task'
        def run():
            try: self.suggest()
            except Exception as e: errors.append(e)
        with mock.patch.dict(os.environ,{'AHC_AI_RUNS_PER_DAY':'1'}), mock.patch.object(ai,'generate',generate):
            t=threading.Thread(target=run); t.start()
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaises(BudgetExceeded): self.suggest()
            finally: release.set(); t.join(10)
        self.assertFalse(t.is_alive()); self.assertEqual(errors,[])
        with self.node.db.read() as c: self.assertEqual(workflows.runs_today(c),1)

    def suggest(self):
        return workflows.suggest_tasks(self.node,self.owner,source_kind='memory',source_id=self.m['id'],provider='ollama',model='a')

    def test_failure_consumes_budget(self):
        with mock.patch.dict(os.environ,{'AHC_AI_RUNS_PER_DAY':'1'}), mock.patch.object(ai,'generate',side_effect=ai.ProviderError()):
            with self.assertRaises(ai.ProviderError): self.suggest()
            with self.assertRaises(BudgetExceeded): self.suggest()
        with self.node.db.read() as c:
            self.assertEqual(workflows.runs_today(c),1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM ai_runs').fetchone()[0],0)

    def test_suggestion_rollback(self):
        with mock.patch.object(ai,'generate',return_value='- test task'), mock.patch.object(self.node.links,'create',side_effect=RuntimeError('injected')):
            with self.assertRaises(RuntimeError): self.suggest()
        with self.node.db.read() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM ai_runs').fetchone()[0],0)
            self.assertEqual(workflows.runs_today(c),1)

    def test_ai_cannot_reactivate_revoked_link(self):
        d=self.node.decisions.create(self.owner,title='d',rationale='r',category='note')
        args=dict(src_kind='decision',src_id=d['id'],dst_kind='memory',dst_id=self.m['id'],relation='relates')
        lid=self.node.links.create(self.owner,**args)['id']; self.node.links.revoke(self.owner,lid)
        bot=self.make_ai([('decision','write',3),('memory','read',3)])
        with self.assertRaises(Forbidden): self.node.links.create(bot,**args)

    def test_source_changed_during_inference(self):
        from ahc_node.errors import InvalidTransition
        def generate(*args):
            self.node.memory.update(self.owner,self.m['id'],expected_version=1,content='changed')
            return '- stale task'
        with mock.patch.object(ai,'generate',generate):
            with self.assertRaises(InvalidTransition): self.suggest()
        with self.node.db.read() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],0)

    def test_protocol_does_not_advertise_disabled_schema(self):
        from ahc_node.platform_adapter import capabilities
        self.assertIsNone(capabilities()['protocol']['schema'])
