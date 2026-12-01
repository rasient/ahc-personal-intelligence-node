"""Owner-operated encrypted, signed, versioned exchange. No network listener.
Pairing cards MUST be compared over an authenticated out-of-band channel.
"""
import base64, json, os, hashlib, uuid, sqlite3
from .security import fileperms
from cryptography.hazmat.primitives.asymmetric import x25519, ed25519
from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, PublicFormat, NoEncryption
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from .errors import Forbidden, ValidationFailed, Conflict, NotFound
from . import audit, validation as v
from .security import permissions as perm, governance as gov
from .util import utc_now, new_id
from .services.memory import _dump_tags, _insert_version, metadata, _META

def enc(b): return base64.b64encode(b).decode('ascii')
def dec(s): return base64.b64decode(s, validate=True)
def canon(x): return json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()
def raw(k): return k.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
def pub(k): return enc(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
def fingerprint(card): return hashlib.sha256(canon(card)).hexdigest()

class Distributed:
    def __init__(self, db): self.db=db
    def owner(self,c,ctx):
        if ctx.actor_id!='owner' or ctx.actor_type!='HUMAN': raise Forbidden(reason='owner_required')
        perm.clearance(c,ctx,'admin','manage')
    def vault(self, create=False):
        from .security.vault import Vault
        return Vault(self.db.path.with_suffix('.device-key'),create)
    def pack_payload(self,message,sender,source,version,data):
        nonce=os.urandom(12)
        aad=canon(['inbox',message,sender,source,version])
        return 'AHCI1:'+enc(nonce+self.vault(create=True).encrypt(nonce,canon(data),aad))
    def unpack_payload(self,r):
        value=r['payload']
        if value=='null': return None
        if not value.startswith('AHCI1:'): return json.loads(value)
        blob=dec(value[6:]); aad=canon(['inbox',r['message'],r['sender'],r['source_id'],r['version']])
        return json.loads(self.vault().decrypt(blob[:12],blob[12:],aad))
    def migrate_payloads(self,c):
        for r in c.execute("SELECT * FROM device_inbox WHERE payload!='null'").fetchall():
            if not r['payload'].startswith('AHCI1:'):
                c.execute('UPDATE device_inbox SET payload=? WHERE message=?',(self.pack_payload(r['message'],r['sender'],r['source_id'],r['version'],self.unpack_payload(r)),r['message']))
    def rotate_vault(self,ctx,confirmation):
        with self.db.write() as c:
            self.owner(c,ctx)
            if confirmation!='ROTATE:VAULT': raise ValidationFailed('explicit vault rotation required')
            identity=self.identity(c)
            self.vault().rotate()
            for role in ('exchange_key','sign_key'):
                c.execute('UPDATE device_identity SET '+role+'=? WHERE id=?',(self.seal(identity[role],identity['id'],role),identity['id']))
            for r in c.execute("SELECT * FROM device_inbox WHERE payload!='null'").fetchall():
                c.execute('UPDATE device_inbox SET payload=? WHERE message=?',(self.pack_payload(r['message'],r['sender'],r['source_id'],r['version'],self.unpack_payload(r)),r['message']))
            audit.append(c,ctx,'device.vault_rotate','device',identity['id'])
            return {'rotated':True}
    def retire_vault(self,ctx,confirmation):
        from .security.maintenance import lease
        from .security.vault import atomic_private
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        with lease(self.db.path):
            with self.db.write() as c:
                self.owner(c,ctx)
                if confirmation!='RETIRE:OLD-VAULT-KEYS': raise ValidationFailed('explicit retirement required')
                vault=self.vault(); current=AESGCM(vault.keys[0])
                try:
                    for r in c.execute('SELECT * FROM device_identity'):
                        for role in ('exchange_key','sign_key'):
                            b=r[role]; 
                            if not b.startswith(b'AHC1'): raise ValueError()
                            current.decrypt(b[4:16],b[16:],canon([r['id'],role]))
                    for r in c.execute("SELECT * FROM device_inbox WHERE payload!='null'"):
                        if not r['payload'].startswith('AHCI1:'): raise ValueError()
                        b=dec(r['payload'][6:]); current.decrypt(b[:12],b[12:],canon(['inbox',r['message'],r['sender'],r['source_id'],r['version']]))
                except Exception: raise Conflict('rotate successfully before retirement') from None
                audit.append(c,ctx,'device.vault_retire','device',None)
            retired=len(vault.keys)-1; vault.keys=[vault.keys[0]]; vault.save()
            return {'retired':retired}
    def seal(self, key, ident, role):
        nonce=os.urandom(12)
        return b'AHC1'+nonce+self.vault(create=True).encrypt(nonce,key,canon([ident,role]))
    def identity(self,c):
        r=c.execute('SELECT * FROM device_identity').fetchone()
        if not r:
            ident=uuid.uuid4().hex
            c.execute('INSERT INTO device_identity VALUES (?,?,?)',(ident,self.seal(raw(x25519.X25519PrivateKey.generate()),ident,'exchange_key'),self.seal(raw(ed25519.Ed25519PrivateKey.generate()),ident,'sign_key')))
            r=c.execute('SELECT * FROM device_identity').fetchone()
        r=dict(r)
        for role in ('exchange_key','sign_key'):
            value=r[role]
            if len(value)==32:
                value=self.seal(value,r['id'],role)
                c.execute('UPDATE device_identity SET '+role+'=? WHERE id=?',(value,r['id']))
            try:
                if not value.startswith(b'AHC1'): raise ValueError()
                r[role]=self.vault().decrypt(value[4:16],value[16:],canon([r['id'],role]))
            except Exception: raise Conflict('device vault unavailable; rotate identity') from None
        return r
    def rotate(self,ctx,confirmation):
        with self.db.write() as c:
            self.owner(c,ctx)
            if confirmation!='ROTATE:DEVICE': raise ValidationFailed('explicit rotation required')
            c.execute('DELETE FROM device_identity')
            c.execute('UPDATE device_peers SET revoked=1')
            card=self.card(self.identity(c))
            audit.append(c,ctx,'device.rotate','device',card['id'])
            return {'card':card,'fingerprint':fingerprint(card)}
    def peers(self,ctx):
        with self.db.read() as c:
            self.owner(c,ctx)
            return [{'id':r['id'],'revoked':bool(r['revoked']),'fingerprint':fingerprint(json.loads(r['card']))} for r in c.execute('SELECT * FROM device_peers')]
    def purge(self,ctx,message,confirmation):
        with self.db.write() as c:
            self.owner(c,ctx)
            if not isinstance(message,str) or confirmation!='PURGE:'+message: raise ValidationFailed('explicit purge required')
            r=c.execute('SELECT * FROM device_inbox WHERE message=?',(message,)).fetchone()
            if not r: raise NotFound()
            if not r['discarded'] or r['payload']=='null': raise Conflict('discard first')
            if self.unpack_payload(r)['sensitivity']>perm.clearance(c,ctx,'memory','write'): raise Forbidden()
            c.execute("UPDATE device_inbox SET payload='null' WHERE message=?",(message,))
            audit.append(c,ctx,'device.purge','device',r['sender'])
            return {'purged':True}
    def card(self,r):
        return {'id':r['id'],'exchange':pub(x25519.X25519PrivateKey.from_private_bytes(r['exchange_key'])),'sign':pub(ed25519.Ed25519PrivateKey.from_private_bytes(r['sign_key']))}
    def identify(self,ctx):
        with self.db.write() as c:
            self.owner(c,ctx); card=self.card(self.identity(c)); return {'card':card,'fingerprint':fingerprint(card)}
    def pair(self,ctx,card,confirmation):
        try:
            if set(card)!={'id','exchange','sign'} or uuid.UUID(hex=card['id']).hex!=card['id']: raise ValueError()
            x25519.X25519PublicKey.from_public_bytes(dec(card['exchange'])); ed25519.Ed25519PublicKey.from_public_bytes(dec(card['sign']))
            if confirmation!='PAIR:'+fingerprint(card): raise ValueError()
        except Exception: raise ValidationFailed('invalid pairing card or fingerprint') from None
        with self.db.write() as c:
            self.owner(c,ctx); r=self.identity(c)
            if card['id']==r['id']: raise ValidationFailed('cannot pair self')
            if c.execute('SELECT 1 FROM device_peers WHERE id=?',(card['id'],)).fetchone(): raise Conflict('peer already registered; revoked identities cannot be reused')
            try: self.key(r,card)
            except ValueError: raise ValidationFailed('invalid exchange key') from None
            c.execute('INSERT INTO device_peers VALUES (?,?,0)',(card['id'],canon(card).decode()))
            audit.append(c,ctx,'device.pair','device',card['id']); return {'id':card['id']}
    def peer(self,c,p):
        if not isinstance(p,str) or len(p)!=32: raise ValidationFailed("invalid peer")
        r=c.execute('SELECT * FROM device_peers WHERE id=? AND revoked=0',(p,)).fetchone()
        if not r: raise NotFound()
        return json.loads(r['card'])
    def revoke(self,ctx,p):
        with self.db.write() as c:
            self.owner(c,ctx); self.peer(c,p); c.execute('UPDATE device_peers SET revoked=1 WHERE id=?',(p,)); audit.append(c,ctx,'device.revoke','device',p)
        return {'revoked':True}
    def key(self,r,card):
        shared=x25519.X25519PrivateKey.from_private_bytes(r['exchange_key']).exchange(x25519.X25519PublicKey.from_public_bytes(dec(card['exchange'])))
        return HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=canon(['AHC-sync-v1',*sorted([r['id'],card['id']])])).derive(shared)
    def send(self,ctx,p,mid,confirmation):
        if not isinstance(mid,str) or len(mid)>64: raise ValidationFailed("invalid memory id")
        with self.db.write() as c:
            self.owner(c,ctx); peer=self.peer(c,p); r=self.identity(c)
            if confirmation!='SEND:'+p+':'+mid: raise ValidationFailed('explicit send confirmation required')
            ceiling=perm.clearance(c,ctx,'memory','read')
            m=c.execute('SELECT * FROM memories WHERE id=? AND deleted_at IS NULL',(mid,)).fetchone()
            if not m or m['sensitivity']>ceiling: raise NotFound()
            if m['governance_class']==gov.CONSTITUTIONAL or m['confirmation_status']!='HUMAN_CONFIRMED': raise Forbidden(reason='sync_record_not_eligible')
            data={k:m[k] for k in ('id','version','title','content','category','sensitivity')}; data['tags']=json.loads(m['tags'])
            header={'format':1,'sender':r['id'],'recipient':p,'message':uuid.uuid4().hex}; nonce=os.urandom(12)
            cipher=AESGCM(self.key(r,peer)).encrypt(nonce,canon(data),canon(header))
            packet={**header,'nonce':enc(nonce),'ciphertext':enc(cipher)}; packet['signature']=enc(ed25519.Ed25519PrivateKey.from_private_bytes(r['sign_key']).sign(canon(packet)))
            audit.append(c,ctx,'device.send','device',p,detail={'version':m['version']}); return packet
    def bundle_send(self,ctx,p,selection,confirmation):
        from . import bundles
        with self.db.write() as c:
            self.owner(c,ctx); peer=self.peer(c,p); r=self.identity(c)
            records=bundles.collect(c,ctx,selection); digest=bundles.digest(records)
            if confirmation!='BUNDLE:'+p+':'+digest:
                if confirmation is None: return {'digest':digest,'confirmation':'BUNDLE:'+p+':'+digest,'records':records}
                raise ValidationFailed('explicit snapshot confirmation required')
            data={'id':digest,'version':1,'records':records,'sensitivity':max((x['data'].get('sensitivity',0) for x in records),default=0)}
            header={'format':2,'sender':r['id'],'recipient':p,'message':uuid.uuid4().hex}; nonce=os.urandom(12)
            packet={**header,'nonce':enc(nonce),'ciphertext':enc(AESGCM(self.key(r,peer)).encrypt(nonce,canon(data),canon(header)))}
            packet['signature']=enc(ed25519.Ed25519PrivateKey.from_private_bytes(r['sign_key']).sign(canon(packet)))
            if len(canon(packet))>1_500_000: raise ValidationFailed('packet too large')
            audit.append(c,ctx,'device.bundle_send','device',p,detail={'count':len(records)}); return packet

    def receive(self,ctx,packet):
        with self.db.write() as c:
            self.owner(c,ctx); r=self.identity(c)
            try:
                if not isinstance(packet.get('message'),str) or uuid.UUID(hex=packet['message']).hex!=packet['message'] or len(canon(packet))>1_500_000 or set(packet)!={'format','sender','recipient','message','nonce','ciphertext','signature'} or type(packet['format']) is not int or packet['format'] not in (1,2) or packet['recipient']!=r['id']: raise ValueError()
                peer=self.peer(c,packet['sender']); signed={k:v for k,v in packet.items() if k!='signature'}
                ed25519.Ed25519PublicKey.from_public_bytes(dec(peer['sign'])).verify(dec(packet['signature']),canon(signed))
                header={k:packet[k] for k in ('format','sender','recipient','message')}
                data=json.loads(AESGCM(self.key(r,peer)).decrypt(dec(packet['nonce']),dec(packet['ciphertext']),canon(header)))
                if packet['format']==2:
                    from . import bundles
                    if set(data)!={'id','version','records','sensitivity'} or data['id']!=bundles.digest(data['records']) or type(data['version']) is not int or data['version']!=1: raise ValueError()
                    bundles.validate(data['records']); sensitivity=v.clean_sensitivity(data['sensitivity']); version=1
                    if sensitivity!=max((x['data'].get('sensitivity',0) for x in data['records']),default=0): raise ValueError()
                else:
                    if set(data)!={'id','version','title','content','category','tags','sensitivity'} or not isinstance(data['id'],str) or len(data['id'])>64: raise ValueError()
                    version=v.clean_version(data['version']); title=v.clean_title(data['title']); content=v.clean_content(data['content']); category=v.clean_category(data['category']); tags=v.clean_tags(data['tags']); sensitivity=v.clean_sensitivity(data['sensitivity'])
                    if gov.server_min_class(category)==gov.CONSTITUTIONAL: raise ValueError()
            except Exception: raise ValidationFailed('invalid encrypted packet') from None
            if packet['format']==2: bundles.clearance(c,ctx,data['records'],'write')
            if sensitivity>perm.clearance(c,ctx,'memory','write'): raise Forbidden(reason='sensitivity_above_clearance')
            if c.execute('SELECT 1 FROM device_inbox WHERE message=? OR (sender=? AND source_id=? AND version>=?)',(packet['message'],peer['id'],data['id'],version)).fetchone(): raise Conflict('replay or stale version')
            if packet['format']==2:
                for item in data['records']:
                    old=c.execute('SELECT version,digest FROM bundle_versions WHERE sender=? AND kind=? AND source_id=?',(peer['id'],item['kind'],item['id'])).fetchone()
                    fingerprint=bundles.digest(item)
                    if old and (old[0]>item['version'] or (old[0]==item['version'] and old[1] not in (None,fingerprint))): raise Conflict('stale or conflicting bundle record')
                    c.execute('INSERT INTO bundle_versions(sender,kind,source_id,version,digest) VALUES (?,?,?,?,?) ON CONFLICT(sender,kind,source_id) DO UPDATE SET version=excluded.version,digest=excluded.digest',(peer['id'],item['kind'],item['id'],item['version'],fingerprint))
            c.execute('INSERT INTO device_inbox VALUES (?,?,?,?,?,NULL,0)',(packet['message'],peer['id'],data['id'],version,self.pack_payload(packet['message'],peer['id'],data['id'],version,data)))
            audit.append(c,ctx,'device.receive','device',peer['id'],detail={'version':version}); return {'message':packet['message'],'review_required':True}
    def bundle_visible(self,c,ctx,data):
        from . import bundles
        try:
            if 'records' in data: bundles.clearance(c,ctx,data['records'],'read')
            return True
        except Forbidden: return False
    def inbox(self,ctx):
        with self.db.read() as c:
            self.owner(c,ctx); ceiling=perm.clearance(c,ctx,'memory','read')
            return [{'message':r['message'],'sender':r['sender'],'version':r['version'],'data':self.unpack_payload(r),'local_id':r['local_id'],'discarded':bool(r['discarded']), **({'copies':[dict(x) for x in c.execute('SELECT kind,source_id,local_id FROM bundle_copies WHERE message=?',(r['message'],))]} if 'records' in self.unpack_payload(r) else {})} for r in c.execute('SELECT * FROM device_inbox ORDER BY rowid DESC LIMIT 100') if r['payload']!='null' and self.unpack_payload(r)['sensitivity']<=ceiling and self.bundle_visible(c,ctx,self.unpack_payload(r))]
    def resolve(self,ctx,message,action,confirmation=None):
        if not isinstance(message,str) or len(message)!=32: raise ValidationFailed("invalid message")
        with self.db.write() as c:
            self.owner(c,ctx); r=c.execute('SELECT * FROM device_inbox WHERE message=?',(message,)).fetchone()
            if not r: raise NotFound()
            self.peer(c,r['sender']); d=self.unpack_payload(r)
            if d is None: raise Conflict('purged')
            if d['sensitivity']>perm.clearance(c,ctx,'memory','write'): raise Forbidden()
            if action=='discard': c.execute('UPDATE device_inbox SET discarded=1 WHERE message=?',(message,))
            elif action=='reopen': c.execute('UPDATE device_inbox SET discarded=0 WHERE message=?',(message,))
            elif action=='undo_bundle':
                if confirmation!='UNDO:'+message: raise ValidationFailed('explicit undo confirmation required')
                from . import bundles
                if 'records' not in d or r['local_id']!=message or r['discarded']: raise Conflict('not an active imported bundle')
                bundles.undo(self.db,c,ctx,message,d['records'])
                c.execute('UPDATE device_inbox SET discarded=1 WHERE message=?',(message,))
            elif action=='keep_bundle':
                from . import bundles
                if r['local_id'] or r['discarded'] or 'records' not in d: raise Conflict()
                for item in d['records']:
                    latest=c.execute('SELECT version,digest FROM bundle_versions WHERE sender=? AND kind=? AND source_id=?',(r['sender'],item['kind'],item['id'])).fetchone()
                    if latest and (latest[0]>item['version'] or (latest[0]==item['version'] and latest[1] not in (None,bundles.digest(item)))): raise Conflict('stale or conflicting bundle record')
                mapping=bundles.apply(self.db,c,ctx,d['records'])
                c.executemany('INSERT INTO bundle_copies VALUES (?,?,?,?)',[(message,x['kind'],x['source'],x['local']) for x in mapping])
                for x in mapping:
                    version=c.execute('SELECT version FROM '+bundles.TABLE[x['kind']]+' WHERE id=?',(x['local'],)).fetchone()[0]
                    c.execute('INSERT INTO bundle_undo_baseline VALUES (?,?,?,?)',(message,x['kind'],x['local'],version))
                c.execute('UPDATE device_inbox SET local_id=? WHERE message=?',(message,message))
                audit.append(c,ctx,'device.bundle_apply','device',message,detail={'count':len(mapping)})
                return {'message':message,'mapping':mapping}
            elif action=='keep_copy':
                if 'records' in d: raise ValidationFailed('use keep_bundle')
                if r['local_id'] or r['discarded']: raise Conflict()
                mid=new_id(); now=utc_now(); cls=gov.server_min_class(d['category'])
                c.execute('INSERT INTO memories (id,title,content,category,tags,sensitivity,governance_class,confirmation_status,version,created_by,created_at,updated_by,updated_at) VALUES (?,?,?,?,?,?,?,?,1,?,?,?,?)',(mid,d['title'],d['content'],d['category'],_dump_tags(d['tags']),d['sensitivity'],cls,'AI_PROPOSED',ctx.actor_id,now,ctx.actor_id,now))
                meta=metadata(ctx,source='device-sync',provenance={'sender':r['sender'],'source_id':r['source_id'],'source_version':r['version']})
                c.execute('UPDATE memories SET '+','.join(k+'=?' for k in _META)+' WHERE id=?',('UNKNOWN',*meta[1:],mid)); c.execute('INSERT INTO imported_memories VALUES (?,?)',(mid,now)); _insert_version(c,c.execute('SELECT * FROM memories WHERE id=?',(mid,)).fetchone(),'CREATE',ctx)
                c.execute('UPDATE device_inbox SET local_id=? WHERE message=?',(mid,message))
            else: raise ValidationFailed('invalid resolution')
            audit.append(c,ctx,'device.resolve','device',r['sender'],detail={'action':action,'version':r['version']}); return {'action':action,'message':message}
