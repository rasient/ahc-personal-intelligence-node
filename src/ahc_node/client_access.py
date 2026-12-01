"""Explicit, private, read-only HTTPS client gateway. No owner credentials on the wire."""
import datetime, json, ssl, threading, socket, secrets, re
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from http.server import HTTPServer, BaseHTTPRequestHandler
from . import audit
from .auth import authenticate, ActorContext
from .distributed import Distributed
from .connected import address, cutoff
from .errors import AHCError, ValidationFailed, AuthenticationFailed, Forbidden
from .security.tokens import generate_token, hash_token
from .security.permissions import clearance
from .security.transport import Bucket
from .util import new_id, utc_now

# Deliberately narrow projections: no linked IDs, provenance, credentials or constitutional records.
QUERIES = {
 'memory': "SELECT id,title,content,version FROM memories WHERE sensitivity=0 AND deleted_at IS NULL AND governance_class<>'CONSTITUTIONAL' AND confirmation_status='HUMAN_CONFIRMED' ORDER BY seq DESC LIMIT 20",
 'task': "SELECT id,title,description,status,version FROM tasks WHERE sensitivity=0 AND confirmation_status='HUMAN_CONFIRMED' ORDER BY seq DESC LIMIT 20",
 'project': "SELECT id,title,description,status,version FROM projects WHERE sensitivity=0 ORDER BY seq DESC LIMIT 20",
 'decision': "SELECT id,title,rationale,status,version FROM decisions WHERE sensitivity=0 AND decision_class<>'CONSTITUTIONAL' ORDER BY seq DESC LIMIT 20",
}
_deny_lock = threading.Lock()
_last_deny = [0.0]


def _deny(reason, sid=None):
    """AuthenticationFailed that carries a reason CODE (never request content) for auditing outside the rolled-back transaction."""
    e = AuthenticationFailed()
    e.reason, e.sid = reason, sid
    return e


def _audit_denial(db, e, resource):
    """Failed client authentication is audited (rate limited to 1/s globally so noise cannot flood the log)."""
    import time
    with _deny_lock:
        now = time.monotonic()
        if now - _last_deny[0] < 1.0:
            return
        _last_deny[0] = now
    sid = getattr(e, 'sid', None) or 'unknown'
    audit.record_denial(db, ActorContext(None, 'UNKNOWN', 'remote-client', sid), 'client.auth_failed', 'client_session', getattr(e, 'sid', None),
                        getattr(e, 'reason', 'invalid_credentials'))


def private_ip(value):
    if not isinstance(value,str): raise ValidationFailed('private IPv4 required')
    return address(value)

def issue(db, owner_token, peer, resource, confirmation, public_key=None):
    peer=private_ip(peer)
    if public_key is not None and (not isinstance(public_key,str) or not re.fullmatch(r'[0-9a-f]{64}',public_key)): raise ValidationFailed('invalid public key')
    expected=f'ALLOW:{peer}:{resource}:0'+(':'+public_key if public_key else '')
    if not isinstance(resource,str) or resource not in QUERIES or confirmation != expected: raise ValidationFailed('explicit scope confirmation required')
    with db.write() as c:
        owner=authenticate(db,owner_token,'client-admin'); Distributed(db).owner(c,owner)
        clearance(c,owner,'task' if resource=='project' else resource,'read')
        now=utc_now()
        if c.execute("SELECT COUNT(*) FROM client_sessions WHERE revoked_at IS NULL AND expires_at>?",(now,)).fetchone()[0]>=32: raise ValidationFailed("active session limit reached")
        expiry=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
        sid=new_id(); token="client_"+generate_token()[4:]
        c.execute('INSERT INTO client_sessions VALUES (?,?,?,?,?,?,NULL,?)',(sid,hash_token(token),peer,resource,now,expiry,public_key))
        audit.append(c,owner,'client.issue','client_session',sid,detail={'resource':resource,'max_sensitivity':0})
    return {'id':sid,'token':token,'expires_at':expiry,'resource':resource,'peer':peer}

def revoke(db, owner_token, sid):
    with db.write() as c:
        owner=authenticate(db,owner_token,'client-admin'); Distributed(db).owner(c,owner)
        c.execute('UPDATE client_sessions SET revoked_at=COALESCE(revoked_at,?) WHERE id=?',(utc_now(),sid))
        audit.append(c,owner,'client.revoke','client_session',sid)

def sessions(db, owner_token):
    with db.read() as c:
        Distributed(db).owner(c,authenticate(db,owner_token,'client-admin'))
        return [dict(r) for r in c.execute('SELECT id,peer,resource,created_at,expires_at,revoked_at FROM client_sessions ORDER BY created_at DESC LIMIT 100')]

def challenge(db, token, peer, resource):
    try: return _challenge(db,token,peer,resource)
    except AuthenticationFailed as e: _audit_denial(db,e,resource); raise

def _challenge(db, token, peer, resource):
    with db.write() as c:
        row=_session(c,token,peer,resource)
        if not row['public_key']: raise _deny('no_key_bound',row['id'])
        c.execute('DELETE FROM client_challenges WHERE expires_at<=? OR session_id=?',(utc_now(),row['id']))
        nonce=secrets.token_hex(32)
        expiry=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(seconds=60)).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
        c.execute('INSERT INTO client_challenges VALUES (?,?,?)',(nonce,row['id'],expiry))
        return {'nonce':nonce,'session':row['id'],'resource':resource}

def _session(c,token,peer,resource):
    if not isinstance(token,str) or not token.startswith('client_') or len(token)>256 or resource not in QUERIES: raise _deny('malformed_credentials')
    row=c.execute('SELECT * FROM client_sessions WHERE token_hash=? AND peer=? AND resource=? AND revoked_at IS NULL AND expires_at>?',(hash_token(token),peer,resource,utc_now())).fetchone()
    if row is None: raise _deny('invalid_session')
    return row

def proof_message(session,resource,nonce):
    return ('AHC-client-read-v1:'+session+':'+resource+':'+nonce).encode('ascii')

def read(db, token, peer, resource, nonce=None, signature=None):
    try:
        result=_read(db,token,peer,resource,nonce,signature)
        if isinstance(result,AuthenticationFailed): raise result  # returned (not raised) so the burned challenge is committed
        return result
    except AuthenticationFailed as e: _audit_denial(db,e,resource); raise

def _read(db, token, peer, resource, nonce, signature):
    if not isinstance(token,str) or not token.startswith("client_") or len(token)>256 or resource not in QUERIES: raise _deny('malformed_credentials')
    with db.write() as c:
        row=_session(c,token,peer,resource)
        if row['public_key']:
            if not isinstance(nonce,str) or not re.fullmatch(r'[0-9a-f]{64}',nonce) or not isinstance(signature,str) or not re.fullmatch(r'[0-9a-f]{128}',signature): raise _deny('proof_missing',row['id'])
            if not c.execute('SELECT 1 FROM client_challenges WHERE nonce=? AND session_id=? AND expires_at>?',(nonce,row['id'],utc_now())).fetchone(): raise _deny('challenge_invalid',row['id'])
            try: Ed25519PublicKey.from_public_bytes(bytes.fromhex(row['public_key'])).verify(bytes.fromhex(signature),proof_message(row['id'],resource,nonce))
            except (ValueError,InvalidSignature):
                c.execute('DELETE FROM client_challenges WHERE nonce=?',(nonce,))  # a failed proof burns the challenge
                return _deny('proof_invalid',row['id'])
            c.execute('DELETE FROM client_challenges WHERE nonce=?',(nonce,))
        # A revoked owner grant also closes the delegated read scope.
        owner=ActorContext('owner','HUMAN','owner',row['id'])
        Distributed(db).owner(c,owner)
        clearance(c,owner,'task' if resource=='project' else resource,'read')
        items=[dict(r) for r in c.execute(QUERIES[resource])]
        audit.append(c,ActorContext(None,'UNKNOWN','remote-client',row['id']),'client.read','client_session',row['id'],detail={'resource':resource,'count':len(items)})
        return {'protocol':'1.0','items':items}

HTML=b'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AHC private client</title><style>body{font:1rem system-ui;max-width:42rem;margin:auto;padding:1rem}label,button{display:block;margin:.7rem 0}input,select,button{max-width:100%;font:inherit}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>AHC private client / Priv\xc3\xa1t kliens</h1><p>Read only / Csak olvas\xc3\xa1s. Never use the owner token.</p><button id="generate">Generate session key / Munkamenetkulcs l\xc3\xa9trehoz\xc3\xa1sa</button><p>Public key / Nyilv\xc3\xa1nos kulcs:</p><pre id="pub"></pre><p>Ask the owner to issue a client token bound to this public key. Keep this page open. / K\xc3\xa9rj a nyilv\xc3\xa1nos kulcshoz k\xc3\xb6t\xc3\xb6tt tokent. Tartsd nyitva az oldalt.</p><label>Client token / Kliens token <input id="token" type="password" autocomplete="off"></label><label>Scope / Hat\xc3\xb3k\xc3\xb6r <select id="scope"><option>memory</option><option>task</option><option>project</option><option>decision</option></select></label><label><input id="proof" type="checkbox" checked> Signed request / Al\xc3\xa1\xc3\xadrt k\xc3\xa9r\xc3\xa9s</label><button id="load">Read / Olvas\xc3\xa1s</button><button id="clear">Clear keys and token / Kulcsok \xc3\xa9s token t\xc3\xb6rl\xc3\xa9se</button><pre id="result" role="status"></pre><script src="/client.js"></script></html>'
JS=b'"use strict";\nconst t=document.getElementById("token"),r=document.getElementById("result"),s=document.getElementById("scope"),pub=document.getElementById("pub"),proof=document.getElementById("proof"),load=document.getElementById("load"),generate=document.getElementById("generate");\nlet generation=0, keys=null;\nfor(const el of [t,s,proof])el.addEventListener("change",()=>{generation++;r.textContent="";});\nconst hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,"0")).join("");\nconst request=async(path,headers)=>{const x=await fetch(path,{headers,cache:"no-store",redirect:"error"});if(!x.ok)throw Error("request");return x.json();};\ndocument.getElementById("clear").onclick=()=>{generation++;keys=null;t.value="";pub.textContent="";r.textContent="";};\ngenerate.onclick=async()=>{const g=++generation;keys=null;pub.textContent="";generate.disabled=true;t.value="";r.textContent="";try{const k=await crypto.subtle.generateKey({name:"Ed25519"},false,["sign","verify"]);const p=hex(await crypto.subtle.exportKey("raw",k.publicKey));if(g===generation){keys=k;pub.textContent=p;}}catch{if(g===generation)r.textContent="Ed25519 unavailable / Nem el\xc3\xa9rhet\xc5\x91";}finally{generate.disabled=false;}};\nload.onclick=async()=>{const g=++generation,token=t.value,scope=s.value,k=keys,signed=proof.checked;r.textContent="";load.disabled=true;try{if(!token.startsWith("client_"))throw Error("token");const headers={Authorization:"Bearer "+token};if(signed){if(!k)throw Error("key");const c=await request("/v1/challenge/"+scope,headers);if(g!==generation)return;if(c.resource!==scope||! /^[0-9a-f]{64}$/.test(c.nonce)||! /^[0-9a-f]{32}$/.test(c.session))throw Error("challenge");const msg=new TextEncoder().encode("AHC-client-read-v1:"+c.session+":"+scope+":"+c.nonce);headers["X-AHC-Nonce"]=c.nonce;headers["X-AHC-Signature"]=hex(await crypto.subtle.sign("Ed25519",k.privateKey,msg));}if(g!==generation)return;const data=await request("/v1/client/"+scope,headers);if(g===generation)r.textContent=JSON.stringify(data,null,2);}catch{if(g===generation)r.textContent="Request failed / Sikertelen k\xc3\xa9r\xc3\xa9s";}finally{load.disabled=false;}};'

def server(db, owner_token, host, port, peer, cert, key, confirmation):
    host,peer=private_ip(host),private_ip(peer)
    if type(port) is not int or not 1<=port<=65535 or confirmation!=f'LISTEN-CLIENT:{host}:{port}:{peer}': raise ValidationFailed('explicit listener confirmation required')
    with db.read() as c: Distributed(db).owner(c,authenticate(db,owner_token,'client-start'))
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.minimum_version=ssl.TLSVersion.TLSv1_3; ctx.num_tickets=0
    from pathlib import Path
    from .security.fileperms import check_private
    if not Path(key).is_file() or check_private(Path(key)): raise ValidationFailed("TLS private key must be protected")
    ctx.load_cert_chain(cert,key)
    bucket=Bucket()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,status,body,ctype='application/json'):
            self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            try:
                if self.headers.get_all('Host') != [f'{host}:{port}'] or self.headers.get('Transfer-Encoding') or self.headers.get_all('Content-Length',[]) not in ([],['0']): raise ValidationFailed()
                if not bucket.take(peer,30): return self.reply(429,b'{"error":"rate_limit"}')
                if self.path=='/': return self.reply(200,HTML,'text/html; charset=utf-8')
                if self.path=='/client.js': return self.reply(200,JS,'application/javascript')
                if self.path not in [prefix+k for k in QUERIES for prefix in ('/v1/client/','/v1/challenge/')]: return self.reply(404,b'{"error":"not_found"}')
                auth=self.headers.get_all('Authorization',[])
                if len(auth)!=1 or not auth[0].startswith('Bearer '): raise _deny('missing_credentials')
                resource=self.path.rsplit('/',1)[1]
                if self.path.startswith('/v1/challenge/'): data=challenge(db,auth[0][7:],peer,resource)
                else:
                    n=self.headers.get_all('X-AHC-Nonce',[]); s=self.headers.get_all('X-AHC-Signature',[])
                    if len(n)>1 or len(s)>1: raise AuthenticationFailed()
                    data=read(db,auth[0][7:],peer,resource,n[0] if n else None,s[0] if s else None)
                self.reply(200,json.dumps(data).encode())
            except AHCError as e: self.reply(e.http_status,json.dumps({'error':e.code}).encode())
            except (OSError,ValueError): pass
            except Exception: self.reply(500,b'{"error":"internal_error"}')
        def do_POST(self): self.reply(405,b'{"error":"read_only"}')
        do_PUT=do_PATCH=do_DELETE=do_OPTIONS=do_POST
    class Server(HTTPServer):
        def get_request(self):
            raw,addr=super().get_request(); raw.settimeout(5); tls=None; timer=None
            try:
                if addr[0]!=peer: raise OSError()
                tls=ctx.wrap_socket(raw,server_side=True,do_handshake_on_connect=False)
                timer=threading.Timer(15,cutoff,args=(tls,)); timer.daemon=True; timer.start(); tls.do_handshake(); self.timer=timer
                return tls,addr
            except Exception:
                if timer: timer.cancel()
                if tls: tls.close()
                raw.close(); raise OSError('connection rejected') from None
        def shutdown_request(self,request):
            self.timer.cancel(); super().shutdown_request(request)
    return Server((host,port),Handler)
