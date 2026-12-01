import subprocess, sys, os, threading, socket, time
from unittest.mock import patch
from tests import test_v030
from ahc_node.errors import Conflict, ValidationFailed
from ahc_node.security.maintenance import lease
from ahc_node.connected import receiver, deliver, _outbound
from ahc_node import bootstrap

class Reliability(test_v030.DeviceFixture):
    def test_cross_process_lock(self):
        with lease(self.other.db.path):
            code='from pathlib import Path; from ahc_node.security.maintenance import lease; from ahc_node.errors import Conflict; import sys\ntry:\n with lease(Path(sys.argv[1]),wait=0): pass\nexcept Conflict: sys.exit(42)'
            env=dict(os.environ,PYTHONPATH=os.path.abspath('src'))
            self.assertEqual(subprocess.run([sys.executable,'-c',code,str(self.other.db.path)],env=env,timeout=10).returncode,42)
    def test_retire(self):
        self.y.receive(self.b,self.packet()); self.y.rotate_vault(self.b,'ROTATE:VAULT')
        with self.assertRaises(ValidationFailed): self.y.retire_vault(self.b,'')
        self.assertEqual(self.y.retire_vault(self.b,'RETIRE:OLD-VAULT-KEYS')['retired'],1)
        self.assertEqual(len(self.y.vault().keys),1)
        self.assertEqual(self.y.identify(self.b),self.bid)
        self.assertEqual(len(self.y.inbox(self.b)),1)
    def test_retire_refuses_old_ciphertext(self):
        self.y.receive(self.b,self.packet()); self.y.vault().rotate()
        with self.assertRaises(Conflict): self.y.retire_vault(self.b,'RETIRE:OLD-VAULT-KEYS')
        self.assertEqual(len(self.y.vault().keys),2)
    def test_capacity(self):
        _outbound.acquire(); _outbound.acquire()
        try:
            with self.assertRaises(Conflict): deliver('127.0.0.1',1,'0'*64,{})
        finally: _outbound.release(); _outbound.release()
    def test_stalled_tls(self):
        token=bootstrap.reset_owner_token(self.other.db)
        with patch('ahc_node.connected.DEADLINE',.25):
            server,pin=receiver(self.other.db,token,'127.0.0.1',0,'127.0.0.1','LISTEN:127.0.0.1:127.0.0.1')
            thread=threading.Thread(target=server.serve_forever); thread.start()
            try:
                with socket.create_connection(('127.0.0.1',server.server_port),timeout=2) as sock:
                    self.assertEqual(sock.recv(1),b'')
                packet=self.packet()
                with patch('ahc_node.connected.DEADLINE',5):
                    self.assertEqual(deliver('127.0.0.1',server.server_port,pin,packet)['message'],packet['message'])
            finally: server.shutdown(); thread.join(); server.server_close()
