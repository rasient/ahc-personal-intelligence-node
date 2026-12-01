import pathlib, tempfile, unittest, os, json, sys
from development.orchestrator.governance import Governance
from development.orchestrator.executor import Executor
from development.orchestrator.common import GovernanceViolation, OrchestratorError
from development.orchestrator.providers import OpenAICompatible, NoRedirect
from development.orchestrator.private import read_private

class R3(unittest.TestCase):
    def test_sibling_prefix_denied(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); ws=p/'ws'; ws.mkdir(); state=p/'state'; state.mkdir(); sibling=p/'state-other'; sibling.mkdir()
            g=Governance(ws,state); x=Executor(g,ws,state/'logs')
            with self.assertRaises(GovernanceViolation): x.run([sys.executable,'-m','pytest'],cwd=sibling)
            with self.assertRaises(GovernanceViolation): g.check_command(['git','worktree','remove','--force',str(state/'worktrees-other'/'x')])
    def test_approval_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            g=Governance(d); h='a'*64; g.record_approval('x',h,g.approval_phrase('x',h),True)
            self.assertTrue(g.has_approval('x',h)); p=g.approvals/'x.json'; data=json.loads(p.read_text()); data['ts']='changed'; p.write_text(json.dumps(data)); self.assertFalse(g.has_approval('x',h))
    def test_url_and_redirect(self):
        self.assertEqual(OpenAICompatible('http://localhost:1234/v1','m').url,'http://127.0.0.1:1234/v1')
        for url in ['http://user@127.0.0.1/v1','http://example.com/v1','http://127.0.0.1/v1?x=1']:
            with self.assertRaises(OrchestratorError): OpenAICompatible(url,'m')
        with self.assertRaises(OrchestratorError): NoRedirect().redirect_request(None,None,302,'',{},'https://example.com')
    @unittest.skipUnless(os.name=='posix','POSIX permissions')
    def test_private_file_permissions(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'key'; p.write_bytes(b'x'); p.chmod(0o644)
            with self.assertRaises(GovernanceViolation): read_private(p)
