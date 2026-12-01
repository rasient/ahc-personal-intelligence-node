import datetime, ipaddress, ssl, socket, threading, http.client
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from tests.helpers import NodeTestCase
from ahc_node import client_access as ca, bootstrap
from ahc_node.errors import AuthenticationFailed, ValidationFailed
from ahc_node.auth import authenticate

class ClientFixture(NodeTestCase):
    def issue(self): return ca.issue(self.node.db,self.owner_token,'127.0.0.1','memory','ALLOW:127.0.0.1:memory:0')

class ClientAccess(ClientFixture):
    def test_scope_and_revocation(self):
        s=self.issue(); token=s['token']; self.assertNotIn(token,str(ca.sessions(self.node.db,self.owner_token)))
        for t,p,r in [(token,'127.0.0.2','memory'),(token,'127.0.0.1','task'),(self.owner_token,'127.0.0.1','memory')]:
            with self.assertRaises(AuthenticationFailed): ca.read(self.node.db,t,p,r)
        with self.assertRaises(AuthenticationFailed): authenticate(self.node.db,token,'local')
        ca.revoke(self.node.db,self.owner_token,s['id'])
        with self.assertRaises(AuthenticationFailed): ca.read(self.node.db,token,'127.0.0.1','memory')
    def test_expiry_and_reset(self):
        s=self.issue()
        with self.node.db.write() as c: c.execute("UPDATE client_sessions SET expires_at='2000' WHERE id=?",(s['id'],))
        with self.assertRaises(AuthenticationFailed): ca.read(self.node.db,s['token'],'127.0.0.1','memory')
        s=self.issue(); bootstrap.reset_owner_token(self.node.db)
        with self.assertRaises(AuthenticationFailed): ca.read(self.node.db,s['token'],'127.0.0.1','memory')
    def test_explicit_private(self):
        for peer,confirm in [('8.8.8.8','ALLOW:8.8.8.8:memory:0'),('127.0.0.1','')]:
            with self.assertRaises(ValidationFailed): ca.issue(self.node.db,self.owner_token,peer,'memory',confirm)
    def test_filter(self):
        for title,sens in [('visible',0),('secret',3)]: self.node.memory.create(self.owner,title=title,content=title,category='general',sensitivity=sens)
        s=self.issue(); result=ca.read(self.node.db,s['token'],'127.0.0.1','memory')
        self.assertEqual([x['title'] for x in result['items']],['visible'])
        self.assertEqual(self.audit_rows()[-1]['action'],'client.read')
    def test_other_scopes(self):
        self.node.tasks.create_project(self.owner,title='project',sensitivity=0)
        self.node.tasks.create(self.owner,title='task',sensitivity=0)
        self.node.decisions.create(self.owner,title='decision',rationale='reason',category='general',sensitivity=0)
        for resource in ('project','task','decision'):
            s=ca.issue(self.node.db,self.owner_token,'127.0.0.1',resource,f'ALLOW:127.0.0.1:{resource}:0')
            self.assertEqual(ca.read(self.node.db,s['token'],'127.0.0.1',resource)['items'][0]['title'],resource)
    def test_restore_revokes(self):
        from ahc_node.backup import create_backup, restore_backup
        s=self.issue(); path,_=create_backup(self.node.db,Path(self._tmp)/'backup')
        restore_backup(path,self.node.db.path)
        with self.assertRaises(AuthenticationFailed): ca.read(self.node.db,s['token'],'127.0.0.1','memory')
    def test_real_tls(self):
        key=ec.generate_private_key(ec.SECP256R1()); name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'test')]); now=datetime.datetime.now(datetime.timezone.utc)
        cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(minutes=1)).not_valid_after(now+datetime.timedelta(hours=1)).add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),False).sign(key,hashes.SHA256())
        p=Path(self._tmp); (p/'cert').write_bytes(cert.public_bytes(serialization.Encoding.PEM)); (p/'key').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        from ahc_node.security.fileperms import protect_file
        protect_file(p/"key")
        with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
        srv=ca.server(self.node.db,self.owner_token,'127.0.0.1',port,'127.0.0.1',p/'cert',p/'key',f'LISTEN-CLIENT:127.0.0.1:{port}:127.0.0.1')
        th=threading.Thread(target=srv.serve_forever,daemon=True); th.start()
        try:
            ctx=ssl.create_default_context(cafile=str(p/'cert')); ctx.minimum_version=ssl.TLSVersion.TLSv1_3
            def req(path,token=None,method='GET'):
                conn=http.client.HTTPSConnection('127.0.0.1',port,context=ctx,timeout=5)
                try:
                    conn.request(method,path,headers={'Authorization':'Bearer '+token} if token else {}); res=conn.getresponse(); return res.status,res.read()
                finally: conn.close()
            s=self.issue(); self.assertEqual(req('/')[0],200); self.assertEqual(req('/v1/client/memory')[0],401)
            self.assertEqual(req('/v1/client/memory',s['token'])[0],200); self.assertEqual(req('/v1/admin/actors',s['token'])[0],404)
            self.assertEqual(req('/v1/client/memory',s['token'],'POST')[0],405)
            ca.revoke(self.node.db,self.owner_token,s['id']); self.assertEqual(req('/v1/client/memory',s['token'])[0],401)
        finally: srv.shutdown(); srv.server_close(); th.join(5)
