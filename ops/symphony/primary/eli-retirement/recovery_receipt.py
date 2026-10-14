"""Existing-owner recovery evidence; never restarts or retries."""
from retained_retirement import detached,digest,pin,moment,_clock,_fresh,_auth,_finish

def recovery_receipt(interrupted,current,evidence,adapter=None):
 problems=[];c={}
 try:
  old=detached(interrupted);new=detached(current);proof=detached(evidence);c=_clock(adapter)
  for obj,prefix in [(old,'interrupted'),(new,'current')]:
   for k in ['task_id','task_state','claim_id','generation','phase_id','boot_id','owner']:
    if not isinstance(obj.get(k),str) or not obj[k]:problems.append(prefix+':identity_missing:'+k)
  for k in ['receipt_sha256','output_sha256','inventory_digest']:
   if not pin(old.get(k)):problems.append('original_pin_missing:'+k)
  if not isinstance(old.get('receipt_locator'),str) or not old['receipt_locator'] or type(old.get('receipt_bytes')) is not int or old['receipt_bytes']<0:problems.append('original_receipt_identity_missing')
  for k in ['original_t0_utc','early_cutoff_utc','effects_cutoff_utc','hard_cutoff_utc']:
   if old.get(k)!=c[k]:problems.append('original_clock_changed:'+k)
  if old.get('phase_id')!=c['phase_id'] or new.get('phase_id')!=c['phase_id'] or old.get('task_id')!=new.get('task_id') or old.get('claim_id')!=new.get('claim_id'):problems.append('task_claim_phase_join_missing')
  if new.get('boot_id')!=c['boot_id'] or not _fresh(new.get('observed_utc'),c):problems.append('current_boot_observation_unverified')
  if not callable(getattr(adapter,'verify_recovery_identity',None)) or adapter.verify_recovery_identity(detached(old),detached(new),detached(c)) is not True:problems.append('original_receipt_output_or_transition_unverified')
  for category,flags in {'current_exclusion':['old_generation_fenced','no_active_writer','no_active_consumer','no_active_work','no_current_lease'],'retained_output':['complete_custody_verified','common_git_inventory_current'],'remote_disposition':[],'owner_disposition':['reviewed']}.items():
   item=proof.get(category)
   if not isinstance(item,dict):problems.append(category+':missing');continue
   if item.get('interrupted_digest')!=digest(old) or item.get('current_digest')!=digest(new) or item.get('boot_id')!=new.get('boot_id') or item.get('generation')!=new.get('generation') or not pin(item.get('evidence_revision')):problems.append(category+':identity_mismatch')
   if not _fresh(item.get('observed_utc'),c) or not _auth(adapter,category,{'interrupted':old,'current':new},item,c):problems.append(category+':authentic_current_proof_unverified')
   if any(item.get(f) is not True for f in flags):problems.append(category+':exclusion_unproved')
   if category=='remote_disposition':
    if item.get('state') not in ['CONFIRMED_NO_EFFECT','CONFIRMED_EFFECT_RECONCILED'] or any(not pin(item.get(k)) for k in ['intent_sha256','outcome_sha256','owner_reconciliation_sha256']):problems.append('remote_outcome_unknown')
    method=getattr(adapter,'verify_remote_outcome',None)
    if not callable(method) or method(detached(old),detached(new),detached(item),detached(c)) is not True:problems.append('actual_remote_intent_outcome_reconciliation_unverified')
  return _finish('recovery_evidence_receipt',{'interrupted':old,'current':new},proof,c,problems,'HOLD' if problems else 'EVIDENCE_COMPLETE_FOR_OWNER_DISPOSITION')
 except Exception as exc:
  problems.append(type(exc).__name__+':'+str(exc))
  return _finish('recovery_evidence_receipt',{'interrupted':interrupted if isinstance(interrupted,dict) else {},'current':current if isinstance(current,dict) else {}},evidence if isinstance(evidence,dict) else {},c,problems,'HOLD')
