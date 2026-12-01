import shutil, subprocess, unittest
from ahc_node.client_access import JS, proof_message
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

class BrowserProof(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node unavailable')
    def test_webcrypto_protocol(self):
        script = '''const {webcrypto:c}=require('node:crypto'); (async()=>{const k=await c.subtle.generateKey('Ed25519',false,['sign','verify']);if(k.privateKey.extractable)throw Error('extractable');const m=new TextEncoder().encode('AHC-client-read-v1:'+ 'a'.repeat(32)+':memory:'+ 'b'.repeat(64));console.log(Buffer.from(await c.subtle.exportKey('raw',k.publicKey)).toString('hex'));console.log(Buffer.from(await c.subtle.sign('Ed25519',k.privateKey,m)).toString('hex'));})();'''
        key,sig=subprocess.check_output(['node','-e',script],text=True).splitlines()
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(bytes.fromhex(sig),proof_message('a'*32,'memory','b'*64))
        subprocess.run(['node','--check'],input=JS,check=True)
