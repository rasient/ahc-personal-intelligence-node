"""Owner-only, atomic import and explicitly confirmed logical purge."""
from .. import audit, validation as v
from ..errors import Forbidden, ValidationFailed, Conflict, NotFound
from ..security import permissions as perm, governance as gov
from ..util import new_id, utc_now, canonical_json
from .base import BaseService
from .memory import _dump_tags, _insert_version, metadata, _META
from .export import verify_export_document

class LifecycleService(BaseService):
    def _owner(self, conn, ctx):
        if ctx.actor_id != 'owner' or ctx.actor_type != 'HUMAN':
            raise Forbidden(reason='owner_required')
        perm.clearance(conn, ctx, 'admin', 'manage')

    def import_memories(self, ctx, doc):
        with self._guard(ctx, 'memory.import', 'memory'):
            with self.db.write() as conn:
                self._owner(conn, ctx)
                ceiling = perm.clearance(conn, ctx, 'memory', 'write')
                if not isinstance(doc, dict) or len(canonical_json(doc)) > 8_000_000 or not verify_export_document(doc) or doc.get('format_version') != 1:
                    raise ValidationFailed('invalid export')
                data = doc['data']
                if not isinstance(data, dict) or not isinstance(data.get('memories'), list) or len(data['memories']) > 100:
                    raise ValidationFailed('invalid memory batch')
                if data.get('decisions') or data.get('decision_versions'):
                    raise ValidationFailed('decision import unsupported; remove decisions and regenerate checksum explicitly')
                ids=[]; seen=set()
                for item in data['memories']:
                    if not isinstance(item, dict): raise ValidationFailed('invalid memory')
                    original=item.get('id')
                    if not isinstance(original,str) or not original or len(original)>64 or original in seen: raise ValidationFailed('invalid or duplicate source id')
                    seen.add(original)
                    title=v.clean_title(item.get('title')); content=v.clean_content(item.get('content')); category=v.clean_category(item.get('category')); tags=v.clean_tags(item.get('tags',[])); sensitivity=v.clean_sensitivity(item.get('sensitivity'))
                    if sensitivity>ceiling: raise Forbidden(reason='sensitivity_above_clearance')
                    cls=gov.server_min_class(category)
                    if cls==gov.CONSTITUTIONAL: raise Forbidden(reason='constitutional_import')
                    mid=new_id(); now=utc_now()
                    meta=metadata(ctx, source='import', provenance={'original_id':original,'imported_unverified':True}, memory_type='HUMAN_CLAIM')
                    conn.execute('INSERT INTO memories (id,title,content,category,tags,sensitivity,governance_class,confirmation_status,version,created_by,created_at,updated_by,updated_at) VALUES (?,?,?,?,?,?,?,?,1,?,?,?,?)',(mid,title,content,category,_dump_tags(tags),sensitivity,cls,'AI_PROPOSED',ctx.actor_id,now,ctx.actor_id,now))
                    conn.execute('UPDATE memories SET '+','.join(k+'=?' for k in _META)+' WHERE id=?',('UNKNOWN', *meta[1:],mid))
                    conn.execute('INSERT INTO imported_memories VALUES (?,?)',(mid,now))
                    _insert_version(conn,conn.execute('SELECT * FROM memories WHERE id=?',(mid,)).fetchone(),'CREATE',ctx)
                    ids.append(mid)
                audit.append(conn,ctx,'memory.import','memory',None,detail={'count':len(ids)})
                return {'ids':ids,'review_required':True,'history_imported':False}

    def purge(self, ctx, memory_id, *, expected_version, confirmation):
        with self._guard(ctx,'memory.purge','memory',memory_id):
            with self.db.write() as conn:
                self._owner(conn,ctx)
                ceiling=perm.clearance(conn,ctx,'memory','delete')
                row=conn.execute('SELECT * FROM memories WHERE id=?',(memory_id,)).fetchone()
                if row is None or row['sensitivity']>ceiling: raise NotFound()
                if row['deleted_at'] is None or confirmation != 'PURGE:'+memory_id: raise ValidationFailed('explicit purge confirmation and soft deletion required')
                if row['version'] != v.clean_version(expected_version): raise Conflict()
                if row['governance_class']==gov.CONSTITUTIONAL: raise Forbidden(reason='constitutional_purge')
                conn.execute('INSERT INTO memory_tombstones VALUES (?,?,?)',(memory_id,utc_now(),ctx.actor_id))
                conn.execute('DELETE FROM memory_versions WHERE memory_id=?',(memory_id,))
                conn.execute('DELETE FROM memories WHERE id=?',(memory_id,))
                audit.append(conn,ctx,'memory.purge','memory',memory_id,detail={'version':expected_version})
                return {'id':memory_id,'purged':True,'physical_erasure_guaranteed':False}
