"""Local-only ephemeral history and explicitly saved unverified proposals."""
import json, math, urllib.request
from . import audit, validation as v
from .errors import Forbidden, ValidationFailed
from .security import permissions as perm, governance as gov
from .services.memory import _dump_tags, _insert_version, metadata, _META
from .util import new_id, utc_now

def owner(ctx):
    if ctx.actor_id != 'owner' or ctx.actor_type != 'HUMAN':
        raise Forbidden(reason='owner_required')

def history_messages(history):
    if not isinstance(history,list) or len(history)>12 or len(history)%2:
        raise ValidationFailed('Invalid history.')
    for i, item in enumerate(history):
        if not isinstance(item,dict) or set(item)!= {'role','content'} or item['role'] != ('user' if i%2==0 else 'assistant') or not isinstance(item['content'],str) or not 0<len(item['content'])<=8000:
            raise ValidationFailed('Invalid history.')
    if sum(len(x['content']) for x in history)>24000: raise ValidationFailed('History too large.')
    return history

def embed(texts):
    from .ai import NoRedirect, ProviderError
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        req=urllib.request.Request('http://127.0.0.1:11434/api/embed',json.dumps({'model':'nomic-embed-text','input':texts}).encode(),{'Content-Type':'application/json'})
        with opener.open(req,timeout=30) as r: raw=r.read(4000001)
        if len(raw)>4000000: raise ValueError()
        vectors=json.loads(raw)['embeddings']
        if len(vectors)!=len(texts): raise ValueError()
        dim=len(vectors[0]); result=[]
        if not 1<=dim<=4096: raise ValueError()
        for vec in vectors:
            if len(vec)!=dim or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in vec): raise ValueError()
            norm=math.hypot(*vec)
            if not norm or not math.isfinite(norm): raise ValueError()
            result.append([x/norm for x in vec])
        return result
    except Exception: raise ProviderError() from None

def semantic(node,ctx,q):
    owner(ctx)
    if not isinstance(q,str) or not q.strip() or len(q)>8000: raise ValidationFailed('Invalid query.')
    with node.db.read() as c:
        ceiling=min(1,perm.clearance(c,ctx,'memory','read'))
        rows=c.execute("SELECT id,version,title,content FROM memories WHERE deleted_at IS NULL AND sensitivity<=? AND confirmation_status='HUMAN_CONFIRMED' AND (valid_from IS NULL OR julianday(valid_from)<=julianday(?)) AND (valid_until IS NULL OR julianday(valid_until)>julianday(?)) ORDER BY seq DESC LIMIT 100",(ceiling,utc_now(),utc_now())).fetchall()
    if not rows: return []
    vectors=embed([q]+[r['title'][:200]+' '+r['content'][:1200] for r in rows])
    ranked=sorted(zip(rows,vectors[1:]),key=lambda p:sum(a*b for a,b in zip(vectors[0],p[1])),reverse=True)
    return [dict(r) | {'score':sum(a*b for a,b in zip(vectors[0],vec))} for r,vec in ranked[:5]]

def proposal(node,ctx,kind,title,content):
    owner(ctx)
    title=v.clean_title(title); content=v.clean_content(content,allow_empty=False)
    if kind=='decision':
        return node.decisions.create(ctx,title=title,rationale=content,category='ai-proposal',sensitivity=3,requested_class='HUMAN_REQUIRED')
    if kind!='memory': raise ValidationFailed('Invalid proposal kind.')
    with node.db.write() as c:
        if perm.clearance(c,ctx,'memory','write')<3: raise Forbidden(reason='sensitivity_above_clearance')
        mid=new_id(); now=utc_now(); category='ai-proposal'
        meta=metadata(ctx,memory_type='AI_INFERENCE',source='user-submitted AI proposal',provenance={'unverified':True})
        c.execute('INSERT INTO memories (id,title,content,category,tags,sensitivity,governance_class,confirmation_status,version,created_by,created_at,updated_by,updated_at) VALUES (?,?,?,?,?,?,?,?,1,?,?,?,?)',(mid,title,content,category,_dump_tags([]),3,gov.server_min_class(category),'AI_PROPOSED',ctx.actor_id,now,ctx.actor_id,now))
        c.execute('UPDATE memories SET '+','.join(k+'=?' for k in _META)+' WHERE id=?',(*meta,mid))
        c.execute('INSERT INTO imported_memories VALUES (?,?)',(mid,now))
        _insert_version(c,c.execute('SELECT * FROM memories WHERE id=?',(mid,)).fetchone(),'CREATE',ctx)
        audit.append(c,ctx,'memory.ai_proposal','memory',mid,detail={'version':1,'status':'AI_PROPOSED'})
    return node.memory.get(ctx,mid)
