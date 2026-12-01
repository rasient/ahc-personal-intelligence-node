from pathlib import Path
from fastapi.testclient import TestClient
from ahc_node.api.app import create_app
from ahc_node.platform_adapter import adapter, architecture, capabilities
from .helpers import NodeTestCase


def test_platform_paths():
    home=Path('/home/example')
    assert adapter('win32','nt').data_dir({'LOCALAPPDATA':'custom'},home)==Path('custom/AHC')
    assert adapter('darwin','posix').data_dir({},home)==home/'Library/Application Support/AHC'
    assert adapter('linux','posix').data_dir({'XDG_DATA_HOME':'custom'},home)==Path('custom/ahc')
    assert adapter('android','posix').family=='android'
    assert adapter('unknown','unknown').lock_backend=='unsupported'


def test_architecture_aliases():
    for raw, expected in [('AMD64','x86_64'),('aarch64','arm64'),('i686','x86'),('armv7l','arm'),('riscv64','other')]:
        assert architecture(raw)==expected


def test_capabilities_no_secrets(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','secret-test-value')
    c=capabilities()
    assert c['runtime']['fts5']
    assert c['runtime']['gpu']=='not_probed'
    assert 'secret-test-value' not in str(c)
    assert not any(c['policy'].values())


class ProtocolTests(NodeTestCase):
    def test_authenticated_contract(self):
        client=TestClient(create_app(self.settings,self.node),base_url='http://localhost:8765')
        assert client.get('/v1/capabilities').status_code==401
        r=client.get('/v1/capabilities',headers={'Authorization':'Bearer '+self.owner_token})
        assert r.status_code==200
        assert r.json()['protocol']['major']==1
        assert r.headers['cache-control']=='no-store'
        assert self.owner_token not in r.text
        assert str(self.settings.data_dir) not in r.text

    def test_ai_denied(self):
        actor=self.node.admin.create_actor(self.owner,name='agent',actor_type='AI')
        client=TestClient(create_app(self.settings,self.node),base_url='http://localhost:8765')
        assert client.get('/v1/capabilities',headers={'Authorization':'Bearer '+actor['token']}).status_code==403
