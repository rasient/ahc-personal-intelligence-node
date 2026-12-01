"""Format 2: explicit closed graph snapshots, staged in the existing encrypted inbox."""
import hashlib, re
from .distributed import canon
from .errors import ValidationFailed, Forbidden, Conflict
from .security import permissions as perm, governance as gov
from . import validation as v
from .services.tasks import TaskService, clean_due, clean_priority, _desc
from .services.decisions import DecisionService
from .services.links import LinkService, RELATIONS

FIELDS={'project':('title','description','due_at','sensitivity'), 'task':('title','description','due_at','priority','sensitivity','project_id'), 'decision':('title','rationale','category','sensitivity','decision_class'), 'link':('src_kind','src_id','dst_kind','dst_id','relation','note')}
TABLE={'project':'projects','task':'tasks','decision':'decisions','link':'links'}
RESOURCE={'project':'task','task':'task','decision':'decision'}
def digest(x): return hashlib.sha256(canon(x)).hexdigest()
def ident(x):
    if not isinstance(x,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',x): raise ValidationFailed('invalid record id')
    return x

def validate(records):
    if not isinstance(records,list) or not 1<=len(records)<=50: raise ValidationFailed('bundle size')
    index={}
    for r in records:
        if not isinstance(r,dict) or set(r)!={'kind','id','version','data','deps'} or r['kind'] not in FIELDS: raise ValidationFailed('invalid record')
        k=r['kind']; key=(k,ident(r['id'])); v.clean_version(r['version']);
        if r['version']>2**63-1: raise ValidationFailed('version too large')
        d=r['data']
        if key in index or not isinstance(d,dict) or set(d)!=set(FIELDS[k]): raise ValidationFailed('invalid fields')
        index[key]=r
        if k!='link': v.clean_title(d['title']); v.clean_sensitivity(d['sensitivity'])
        if k in ('project','task'): _desc(d['description']); clean_due(d['due_at'])
        if k=='task': clean_priority(d['priority']);
        if k=='decision':
            v.clean_content(d['rationale'],allow_empty=False); v.clean_category(d['category'])
            if d['decision_class'] not in (gov.HUMAN_REQUIRED,gov.AUTONOMOUS_ALLOWED) or gov.server_min_class(d['category'])==gov.CONSTITUTIONAL: raise ValidationFailed('constitutional decision excluded')
        if not isinstance(r['deps'],list) or len(r['deps'])>50 or (k!='task' and r['deps']): raise ValidationFailed('invalid dependencies')
        for dep in r['deps']: ident(dep)
        if len(set(r['deps']))!=len(r['deps']): raise ValidationFailed('duplicate dependency')
    for (k,i),r in index.items():
        d=r['data']; refs=[]
        if k=='task':
            refs=[('task',x) for x in r['deps']]
            if d['project_id'] is not None: refs.append(('project',ident(d['project_id'])))
        if k=='link':
            refs=[(d['src_kind'],ident(d['src_id'])),(d['dst_kind'],ident(d['dst_id']))]
            if any(x[0] not in RESOURCE for x in refs) or refs[0]==refs[1] or d['relation'] not in RELATIONS or (d['note'] is not None and (not isinstance(d['note'],str) or len(d['note'])>500)): raise ValidationFailed('invalid link')
        if any(x not in index for x in refs): raise ValidationFailed('missing dependency or endpoint')
    # bounded graph; use memoization to avoid exponential traversal
    done=set()
    def walk(key,path):
        if key in path: raise ValidationFailed('dependency cycle')
        if key in done: return
        for dep in index[key]['deps']: walk(('task',dep),path|{key})
        done.add(key)
    for key in index: walk(key,set())
    return index

def clearance(c,ctx,records,action):
    for r in records:
        if r['kind'] in RESOURCE and r['data']['sensitivity']>perm.clearance(c,ctx,RESOURCE[r['kind']],action): raise Forbidden(reason='sensitivity_above_clearance')

def collect(c,ctx,selection):
    if not isinstance(selection,list) or not 1<=len(selection)<=50: raise ValidationFailed('invalid selection')
    records=[]
    for item in selection:
        if not isinstance(item,dict) or set(item)!={'kind','id'} or item['kind'] not in TABLE: raise ValidationFailed('invalid selection')
        k=item['kind']; i=ident(item['id']); row=c.execute('SELECT * FROM '+TABLE[k]+' WHERE id=?',(i,)).fetchone()
        if not row or (k=='link' and row['revoked_at'] is not None): raise ValidationFailed('record unavailable')
        d={f:row[f] for f in FIELDS[k]}; deps=[]
        if k=='task': deps=[x[0] for x in c.execute('SELECT depends_on FROM task_deps WHERE task_id=? ORDER BY depends_on',(i,))]
        records.append({'kind':k,'id':i,'version':row['version'],'data':d,'deps':deps})
    records.sort(key=lambda r:(r['kind'],r['id'])); validate(records); clearance(c,ctx,records,'read'); return records

def apply(db,c,ctx,records):
    validate(records); clearance(c,ctx,records,'write'); tasks=TaskService(db); decisions=DecisionService(db); links=LinkService(db); mapping={}
    for kind in ('project','task','decision','link'):
        for r in records:
            if r['kind']!=kind: continue
            d=dict(r['data']); key=(kind,r['id'])
            if kind=='project': result=tasks.create_project(ctx,**d)
            elif kind=='task':
                d['project_id']=mapping[('project',d['project_id'])] if d['project_id'] else None
                result=tasks.create(ctx,**d,origin='AI_SUGGESTED',ai_source='device-sync')
            elif kind=='decision':
                d.pop('decision_class'); result=decisions.create(ctx,**d,requested_class=gov.HUMAN_REQUIRED)
            else:
                for side in ('src','dst'): d[side+'_id']=mapping[(d[side+'_kind'],d[side+'_id'])]
                result=links.create(ctx,**d)
            mapping[key]=result['id']
    for r in records:
        for dep in r['deps']: tasks.add_dependency(ctx,mapping[('task',r['id'])],depends_on=mapping[('task',dep)])
    return [{'kind':k,'source':i,'local':local} for (k,i),local in mapping.items()]


def undo(db,c,ctx,message,records):
    """Compensating transitions only; never erase history or overwrite local edits."""
    clearance(c,ctx,records,'write')
    rows=c.execute('SELECT * FROM bundle_undo_baseline WHERE message=?',(message,)).fetchall()
    if len(rows)!=len(records): raise Conflict('no complete undo baseline')
    ids={r['local_id'] for r in rows}
    for r in rows:
        k,i=r['kind'],r['local_id']
        current=c.execute('SELECT * FROM '+TABLE[k]+' WHERE id=?',(i,)).fetchone()
        if current is None or current['version']!=r['version']: raise Conflict('local record changed')
        if k!='link':
            for x in c.execute('SELECT id FROM links WHERE revoked_at IS NULL AND ((src_kind=? AND src_id=?) OR (dst_kind=? AND dst_id=?))',(k,i,k,i)):
                if x[0] not in ids: raise Conflict('external link exists')
        if k=='project':
            if any(x[0] not in ids for x in c.execute('SELECT id FROM tasks WHERE project_id=?',(i,))): raise Conflict('external task exists')
        if k=='task':
            if any(x[0] not in ids for x in c.execute('SELECT task_id FROM task_deps WHERE depends_on=?',(i,))): raise Conflict('external dependency exists')
        if k=='decision':
            for table in ('decision_options','decision_reviews','decision_followups'):
                if c.execute('SELECT 1 FROM '+table+' WHERE decision_id=?',(i,)).fetchone(): raise Conflict('local decision evidence exists')
    tasks=TaskService(db); decisions=DecisionService(db); links=LinkService(db)
    for kind in ('link','task','decision','project'):
        for r in rows:
            if r['kind']!=kind: continue
            i,version=r['local_id'],r['version']
            if kind=='link': links.revoke(ctx,i)
            elif kind=='task': tasks.transition(ctx,i,expected_version=version,to_status='CANCELLED')
            elif kind=='decision': decisions.transition(ctx,i,expected_version=version,to_status='WITHDRAWN')
            else: tasks.update_project(ctx,i,expected_version=version,status='ARCHIVED')
