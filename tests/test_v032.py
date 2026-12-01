import threading
from tests import test_v030
from ahc_node.connected import receiver, deliver, send, address
from ahc_node.errors import ValidationFailed, Conflict, Forbidden
from ahc_node import bootstrap

class Network(test_v030.DeviceFixture):
    def test_tls_exchange(self):
        token=bootstrap.reset_owner_token(self.other.db)
        server,pin=receiver(self.other.db,token,'127.0.0.1',0,'127.0.0.1','LISTEN:127.0.0.1:127.0.0.1')
        thread=threading.Thread(target=server.serve_forever); thread.start()
        try:
            packet=self.packet(); port=server.server_port
            with self.assertRaises(Conflict): deliver('127.0.0.1',port,'0'*64,packet)
            self.assertEqual(self.y.inbox(self.b),[])
            self.assertEqual(deliver('127.0.0.1',port,pin,packet)['message'],packet['message'])
            with self.assertRaises(Conflict): deliver('127.0.0.1',port,pin,packet)
        finally: server.shutdown(); thread.join(); server.server_close()
    def test_private_only(self):
        for host in ['0.0.0.0','8.8.8.8','localhost','::1','169.254.169.254']:
            with self.assertRaises(ValidationFailed): address(host)
    def test_explicit_network(self):
        with self.assertRaises(ValidationFailed): send(self.node.db,self.owner,{'host':'127.0.0.1'})
        with self.assertRaises(ValidationFailed): receiver(self.node.db,self.owner_token,'127.0.0.1',0,'127.0.0.1','')
