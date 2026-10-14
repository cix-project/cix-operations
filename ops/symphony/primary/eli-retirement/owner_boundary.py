"""Bind existing owner Guard and authenticated native getters; no new service."""
from copy import deepcopy
from datetime import datetime,timezone
import time
from retained_retirement import digest,pin

class ExistingOwnerBoundary:
 def __init__(self,guard,principals,native_evidence_lookup,recovery_identity_verifier=None,remote_outcome_verifier=None):
  if guard.owner!='Eli' or not callable(native_evidence_lookup):raise ValueError('current admitted integration owner/native getter required')
  self.guard=guard;self.principals=deepcopy(principals);self.lookup=native_evidence_lookup
  self.recovery_verifier=recovery_identity_verifier;self.remote_verifier=remote_outcome_verifier
 def observe_current(self):
  self.guard.check(120);p=self.guard.phase;b=self.guard.boot_checkpoint
  return {'phase_id':p['identity'],'boot_id':b['boot_id'],'original_t0_utc':p['t0_utc'],'early_cutoff_utc':p['early_effects_cutoff_utc'],'effects_cutoff_utc':p['effects_cutoff_utc'],'hard_cutoff_utc':p['hard_deadline_utc'],'now_utc':datetime.now(timezone.utc).isoformat(),'now_monotonic':time.monotonic(),'early_cutoff_monotonic':b['derived_monotonic_deadlines']['early_effects_cutoff'],'effects_cutoff_monotonic':b['derived_monotonic_deadlines']['effects_cutoff'],'hard_cutoff_monotonic':b['derived_monotonic_deadlines']['hard_deadline'],'freshness_seconds':5}
 def verify_observation(self,observation):
  self.guard.check(120);fresh=self.observe_current()
  keys=['phase_id','boot_id','original_t0_utc','early_cutoff_utc','effects_cutoff_utc','hard_cutoff_utc','early_cutoff_monotonic','effects_cutoff_monotonic','hard_cutoff_monotonic','freshness_seconds']
  return all(observation.get(k)==fresh[k] for k in keys) and 0<=fresh['now_monotonic']-observation['now_monotonic']<=5
 def verify_subject(self,subject,observation):
  self.guard.check(120)
  raw=self.lookup('subject',subject.get('resource_path'))
  return isinstance(raw,dict) and raw==subject and self.verify_observation(observation)
 def verify_evidence(self,category,subject,item,observation):
  self.guard.check(120)
  # Getter is supplied by the existing authenticated native owner, never JSON.
  raw=self.lookup(category,item.get('locator'))
  return isinstance(raw,dict) and raw==item and raw.get('actor')==self.principals.get(category) and pin(raw.get('evidence_revision')) and self.verify_observation(observation)
 def verify_recovery_identity(self,old,current,observation):
  return callable(self.recovery_verifier) and self.recovery_verifier(deepcopy(old),deepcopy(current),deepcopy(observation)) is True
 def verify_remote_outcome(self,old,current,item,observation):
  return callable(self.remote_verifier) and self.remote_verifier(deepcopy(old),deepcopy(current),deepcopy(item),deepcopy(observation)) is True
 def verify_receipt(self,payload,observation):
  from retained_retirement import retirement_receipt
  from recovery_receipt import recovery_receipt
  if payload.get('kind')=='retirement_evidence_receipt':new=retirement_receipt(payload['subject'],payload['evidence'],self)
  elif payload.get('kind')=='recovery_evidence_receipt':
   s=payload['subject'];new=recovery_receipt(s['interrupted'],s['current'],payload['evidence'],self)
  else:return False
  return new['decision']==payload.get('decision') and not new['reasons']
