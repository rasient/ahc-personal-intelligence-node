"""Explicit private IPv4 TLS 1.3 transport; existing signed packets remain authoritative."""
import threading
import datetime, hashlib, hmac, http.client, ipaddress, json, re, socket, ssl, tempfile
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from .auth import authenticate
from .distributed import Distributed, canon
from .errors import AHCError, ValidationFailed, Conflict
from .security.vault import atomic_private

MAX=1_500_000
DEADLINE=15
_outbound=threading.BoundedSemaphore(2)
def cutoff(sock):
    try: sock.shutdown(socket.SHUT_RDWR)
    except OSError: pass

NETWORKS=tuple(ipaddress.ip_network(n) for n in ('127.0.0.0/8','10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10'))
def address(value):
    try:
        ip=ipaddress.IPv4Address(value)
        if not any(ip in n for n in NETWORKS): raise ValueError()
        return str(ip)
    except (ValueError, TypeError): raise ValidationFailed('private IPv4 required') from None

def tls_context(server=False):
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version=ctx.maximum_version=ssl.TLSVersion.TLSv1_3
    if server: ctx.num_tickets=0
    else:
        ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE # mandatory pin before sending
    return ctx

def receiver(db, token, host, port, allowed, confirmation):
    host=address(host); allowed=address(allowed)
    if confirmation!='LISTEN:'+host+':'+allowed: raise ValidationFailed('explicit listen confirmation required')
    svc=Distributed(db)
    with db.read() as c: svc.owner(c,authenticate(db,token,'network-start'))
    key=ec.generate_private_key(ec.SECP256R1()); name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'AHC ephemeral receiver')]); now=datetime.datetime.now(datetime.timezone.utc)
    cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(minutes=1)).not_valid_after(now+datetime.timedelta(hours=8)).sign(key,hashes.SHA256())
    ctx=tls_context(True)
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp); atomic_private(p/'key',key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())); atomic_private(p/'cert',cert.public_bytes(serialization.Encoding.PEM)); ctx.load_cert_chain(p/'cert',p/'key')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_POST(self):
            try:
                if self.path!='/sync' or self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1: raise ValidationFailed()
                n=int(self.headers['Content-Length'])
                if not 0<n<=MAX: raise ValidationFailed()
                packet=json.loads(self.rfile.read(n)); actor=authenticate(db,token,'network-receive'); result=svc.receive(actor,packet)
                status=200
            except AHCError as e: status=e.http_status; result={'error':e.code}
            except Exception: status=400; result={'error':'invalid_request'}
            body=canon(result); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
    class Server(HTTPServer):
        def get_request(self):
            sock,addr=super().get_request(); sock.settimeout(5)
            tls=None; timer=None
            try:
                if addr[0]!=allowed: raise OSError('source denied')
                tls=ctx.wrap_socket(sock,server_side=True,do_handshake_on_connect=False)
                timer=threading.Timer(DEADLINE,cutoff,args=(tls,)); timer.daemon=True; timer.start()
                self.timer=timer
                tls.do_handshake()
                return tls,addr
            except Exception:
                if timer: timer.cancel()
                if tls: tls.close()
                sock.close(); raise OSError('connection rejected') from None
        def shutdown_request(self,request):
            self.timer.cancel()
            super().shutdown_request(request)
    server=Server((host,port),Handler); return server,cert.fingerprint(hashes.SHA256()).hex()

def deliver(host,port,pin,packet):
    if not _outbound.acquire(False): raise Conflict("network capacity reached")
    try: return _deliver(host,port,pin,packet)
    finally: _outbound.release()

def _deliver(host,port,pin,packet):
    host=address(host)
    if type(port) is not int or not 1<=port<=65535 or not isinstance(pin,str) or not re.fullmatch('[0-9a-f]{64}',pin): raise ValidationFailed('invalid port or certificate pin')
    body=canon(packet)
    if len(body)>MAX: raise ValidationFailed('packet too large')
    try:
        with socket.create_connection((host,port),timeout=5) as raw:
            with tls_context().wrap_socket(raw,server_hostname=host,do_handshake_on_connect=False) as sock:
                timer=threading.Timer(DEADLINE,cutoff,args=(sock,)); timer.daemon=True; timer.start()
                try:
                    sock.do_handshake()
                    if not hmac.compare_digest(hashlib.sha256(sock.getpeercert(binary_form=True)).hexdigest(),pin): raise Conflict('receiver certificate mismatch')
                    sock.sendall(f'POST /sync HTTP/1.1\r\nHost: {host}:{port}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode()+body)
                    response=http.client.HTTPResponse(sock); response.begin(); result=json.loads(response.read(4097))
                    if len(canon(result))>4096 or response.status!=200 or not isinstance(result,dict) or result.get('message')!=packet['message'] or result.get('review_required') is not True: raise Conflict('receiver rejected packet')
                    return result
                finally: timer.cancel()
    except AHCError: raise
    except Exception: raise Conflict('network delivery failed') from None

def send(db,ctx,body):
    svc=Distributed(db); host=address(body.get('host')); port=body.get('port'); pin=body.get('pin'); peer=body.get('peer'); mid=body.get('memory')
    if not all(isinstance(v,str) for v in (pin,peer,mid)) or body.get('confirmation')!=f'CONNECT:{host}:{port}:{pin}:{peer}:{mid}': raise ValidationFailed('explicit network send confirmation required')
    packet=svc.send(ctx,peer,mid,'SEND:'+peer+':'+mid)
    return deliver(host,port,pin,packet)
