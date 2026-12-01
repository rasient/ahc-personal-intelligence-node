from tests.test_v043 import ClientFixture
from tests.test_v042 import BundleFixture
from ahc_node import client_access as ca
from ahc_node.errors import AuthenticationFailed, Conflict
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

class Proof(ClientFixture):
    def test_proof_and_replay(self):
        key=Ed25519PrivateKey.generate(); pub=key.public_key().public_bytes_raw().hex()
        s=ca.issue(self.node.db,self.owner_token,'127.0.0.1','memory','ALLOW:127.0.0.1:memory:0:'+pub,pub)
        args=(self.node.db,s['token'],'127.0.0.1','memory')
        with self.assertRaises(AuthenticationFailed): ca.read(*args)
        ch=ca.challenge(*args); n=ch['nonce']; msg=ca.proof_message(ch['session'],'memory',n)
        with self.assertRaises(AuthenticationFailed): ca.read(*args,n,Ed25519PrivateKey.generate().sign(msg).hex())
        ch=ca.challenge(*args); n=ch['nonce']; msg=ca.proof_message(ch['session'],'memory',n)  # 0.4.6: a failed proof burns the challenge
        sig=key.sign(msg).hex(); ca.read(*args,n,sig)
        with self.assertRaises(AuthenticationFailed): ca.read(*args,n,sig)
        ch=ca.challenge(*args); n=ch['nonce']; sig=key.sign(ca.proof_message(ch['session'],'memory',n)).hex()
        ca.revoke(self.node.db,self.owner_token,s['id'])
        with self.assertRaises(AuthenticationFailed): ca.read(*args,n,sig)

class Undo(BundleFixture):
    def test_followup_blocks_undo(self):
        msg=self.y.receive(self.b,self.bundle(self.graph()))['message']; result=self.y.resolve(self.b,msg,'keep_bundle')
        d=next(r['local'] for r in result['mapping'] if r['kind']=='decision')
        with self.other.db.write() as c:
            c.execute('INSERT INTO decision_followups VALUES (?,?,?,?)',(d,'2030-01-01T00:00:00Z','owner','2026-01-01T00:00:00Z'))
        with self.assertRaises(Conflict): self.y.resolve(self.b,msg,'undo_bundle','UNDO:'+msg)
