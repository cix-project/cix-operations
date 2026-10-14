"""Owner-bound, detached evidence receipts; no cleanup/restart/claim executor."""
from copy import deepcopy
from datetime import datetime
import hashlib,json,math,re

def digest(value):
 return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def detached(value):return json.loads(json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False))
def pin(v,n=64):return isinstance(v,str) and re.fullmatch('[0-9a-f]{'+str(n)+'}',v) is not None
def moment(v):
 try:
  t=datetime.fromisoformat(v.replace('Z','+00:00'))
  return t if t.tzinfo is not None else None
 except (AttributeError,TypeError,ValueError):return None
def _clock(adapter):
 if adapter is None or not callable(getattr(adapter,'observe_current',None)) or not callable(getattr(adapter,'verify_observation',None)):raise ValueError('trusted current owner adapter unavailable')
 c=detached(adapter.observe_current())
 if adapter.verify_observation(deepcopy(c)) is not True:raise ValueError('actual observation/policy/phase unverified')
 for k in ['phase_id','boot_id','original_t0_utc','early_cutoff_utc','effects_cutoff_utc','hard_cutoff_utc','now_utc']:
  if not isinstance(c.get(k),str) or not c[k]:raise ValueError('clock identity missing:'+k)
 times=[moment(c[k]) for k in ['original_t0_utc','early_cutoff_utc','effects_cutoff_utc','hard_cutoff_utc']]
 now=moment(c['now_utc'])
 if now is None or any(t is None for t in times) or not times[0]<times[1]<times[2]<times[3] or not times[0]<=now<times[1]:raise ValueError('original UTC effects window unavailable')
 for k in ['now_monotonic','early_cutoff_monotonic','effects_cutoff_monotonic','hard_cutoff_monotonic','freshness_seconds']:
  if type(c.get(k)) not in (float,int) or not math.isfinite(c[k]):raise ValueError('monotonic/policy unknown')
 if not c['now_monotonic']<c['early_cutoff_monotonic']<c['effects_cutoff_monotonic']<c['hard_cutoff_monotonic'] or c['freshness_seconds']<=0:raise ValueError('original monotonic window unavailable')
 return c
def _fresh(stamp,c):
 t=moment(stamp);now=moment(c['now_utc'])
 return t is not None and 0<=(now-t).total_seconds()<=c['freshness_seconds']
def _auth(adapter,kind,subject,item,c):
 method=getattr(adapter,'verify_evidence',None)
 return callable(method) and method(kind,deepcopy(subject),deepcopy(item),deepcopy(c)) is True
def _pages(item,subject):
 pages=item.get('pages')
 if item.get('query_repository')!=subject['repository'] or not isinstance(pages,list) or not pages:return False
 cursor=None;seen=set()
 for i,p in enumerate(pages):
  if not isinstance(p,dict) or p.get('requested_cursor')!=cursor or p.get('read_succeeded') is not True or not pin(p.get('page_sha256')):return False
  more=p.get('has_next_page')
  if type(more) is not bool or more!=(i<len(pages)-1):return False
  if more:
   cursor=p.get('end_cursor')
   if not isinstance(cursor,str) or not cursor or cursor in seen:return False
   seen.add(cursor)
 return item.get('pagination_exhausted') is True
def safe_detached(value):
 try:return detached(value)
 except Exception:return {'unretained_noncanonical_input':True}
def receipt_valid(receipt,adapter):
 try:
  r=detached(receipt);claimed=r.pop('receipt_sha256')
  if digest(r)!=claimed:return False
  c=_clock(adapter)
  obs=r.get('observation',{})
  keys=['phase_id','boot_id','original_t0_utc','early_cutoff_utc','effects_cutoff_utc','hard_cutoff_utc']
  return all(obs.get(k)==c.get(k) for k in keys) and _fresh(obs.get('now_utc'),c) and callable(getattr(adapter,'verify_receipt',None)) and adapter.verify_receipt(deepcopy(r),deepcopy(c)) is True
 except Exception:return False
def _finish(kind,subject,evidence,observation,problems,decision):
 payload={'version':2,'kind':kind,'subject':safe_detached(subject),'evidence':safe_detached(evidence),'observation':safe_detached(observation),'decision':decision,'reasons':list(problems),'deletion_authorized':False,'restart_authorized':False,'retry_authorized':False,'next_claim_granted':False,'writer_lease_granted':False}
 return {**payload,'receipt_sha256':digest(payload)}
def retirement_receipt(subject,evidence,adapter=None):
 problems=[];c={}
 try:
  s=detached(subject);e=detached(evidence);c=_clock(adapter)
  for k in ['resource_path','resource_type','repository','common_git','worktree_identity','owner','phase_id','task_id','claim_id','generation']:
   if not isinstance(s.get(k),str) or not s[k]:problems.append('subject_missing:'+k)
  for k,n in [('head',40),('head_tree',40),('index',64),('inventory_digest',64)]:
   if not pin(s.get(k),n):problems.append('subject_pin:'+k)
  if type(s.get('persistent')) is not bool:problems.append('persistence_unknown')
  if s.get('phase_id')!=c['phase_id'] or s.get('boot_id')!=c['boot_id'] or not _fresh(s.get('observed_utc'),c):problems.append('subject_currentness_unknown')
  if type(s.get('specialist_workspace')) is not bool:problems.append('specialist_classification_unknown')
  verify_subject=getattr(adapter,'verify_subject',None)
  if not callable(verify_subject) or verify_subject(deepcopy(s),deepcopy(c)) is not True:problems.append('authentic_current_subject_unverified')
  kind=s.get('resource_type');ref=s.get('ref')
  if kind not in ['branch','worktree','retained_output','pull_request','tag']:problems.append('resource_type_unknown')
  if kind in ['branch','tag']:
   prefix='refs/heads/' if kind=='branch' else 'refs/tags/'
   if not isinstance(ref,str) or not ref.startswith(prefix) or not ref[len(prefix):] or any(x in ref for x in ['..','@{',':','~','^','\\','?','*','[']) or any(ord(ch)<33 or ord(ch)==127 for ch in ref) or any(not part or part.startswith('.') or part.endswith(('.','.lock')) for part in ref.split('/')):problems.append('canonical_ref_missing')
  protected=s.get('persistent') is True or s.get('specialist_workspace') is True or kind=='tag' or ref in ['refs/heads/main','refs/heads/develop']
  if protected:return _finish('retirement_evidence_receipt',s,e,c,problems,'KEEP_PERSISTENT')
  checks={'integration':['exact_content_integrated'],'custody':['complete_current_inventory_retained','recoverability_verified','common_git_inventory_current','dirty_untracked_ignored_unique_preserved'],'activity':['no_active_writer','no_active_consumer','no_active_work','no_current_lease'],'dependencies':['no_open_pr_dependency','no_dependent_ref','no_linked_worktree_dependency','no_transitive_dependency'],'owner_disposition':['disposition_reviewed']}
  snap=digest(s)
  for category,flags in checks.items():
   item=e.get(category)
   if not isinstance(item,dict):problems.append(category+':missing');continue
   if item.get('snapshot_digest')!=snap or not pin(item.get('evidence_revision')) or not isinstance(item.get('locator'),str) or not item['locator'] or not isinstance(item.get('actor'),str) or not item['actor']:problems.append(category+':identity_missing')
   if not _fresh(item.get('observed_utc'),c):problems.append(category+':stale_or_future')
   if not _auth(adapter,category,s,item,c):problems.append(category+':authentic_current_proof_unverified')
   if any(item.get(f) is not True for f in flags):problems.append(category+':exclusion_or_custody_unproved')
   if category=='dependencies' and not _pages(item,s):problems.append('dependencies:page_query_unproved')
  return _finish('retirement_evidence_receipt',s,e,c,problems,'HOLD' if problems else 'EVIDENCE_COMPLETE_FOR_OWNER_DISPOSITION')
 except Exception as exc:
  problems.append(type(exc).__name__+':'+str(exc))
  return _finish('retirement_evidence_receipt',subject if isinstance(subject,dict) else {},evidence if isinstance(evidence,dict) else {},c,problems,'HOLD')
