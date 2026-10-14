"""Pure routing/promotion/retirement predicates. No provider or Git mutations."""
import re
KINDS={'feature','fix','release','hotfix'}
def sha(value,n=40):return isinstance(value,str) and bool(re.fullmatch('[0-9a-f]{'+str(n)+'}',value))
def release_tuple(record):
 if not isinstance(record,dict) or record.get('accepted') is not True or not sha(record.get('commit')) or not sha(record.get('certificate_sha256'),64):raise ValueError('accepted release tuple unresolved')
 if not isinstance(record.get('version'),str) or not re.fullmatch(r'\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?',record['version']):raise ValueError('release version unresolved')
 return record

def route(plan):
 if not isinstance(plan,dict) or plan.get('kind') not in KINDS:raise ValueError('explicit task kind required')
 kind=plan['kind'];release=release_tuple(plan.get('accepted_release')) if kind=='hotfix' else None
 if kind=='hotfix':
  source='refs/heads/main';targets=['main','develop']
  if plan.get('expected_fetched_commit')!=release['commit']:raise ValueError('hotfix must start from exact released main')
 else:
  source='refs/heads/develop';targets=['develop'] if kind in ('feature','fix') else ['main','develop']
 if not sha(plan.get('expected_fetched_commit')):raise ValueError('exact fetched base required')
 branch=plan.get('work_branch','')
 if not branch.startswith(('feature/' if kind=='fix' else kind+'/')) or '..' in branch or any(x in branch for x in ['~','^',':','\\',' ', '@{']):raise ValueError('explicit kind-owned branch required')
 if plan.get('source_ref')!=source or plan.get('integration_targets')!=targets:raise ValueError('source/PR target policy mismatch')
 if kind=='release' and not re.fullmatch(r'release/\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?',branch):raise ValueError('release version branch required')
 return source,targets

def retire_eligible(resource,evidence,*,receipt=None,verify_receipt=None):
 if resource.get('persistent') is not False or resource.get('name') in ('main','develop') or resource.get('specialist_workspace') is not False:return False
 if not isinstance(receipt,dict) or receipt.get('decision')!='EVIDENCE_COMPLETE_FOR_OWNER_DISPOSITION' or not callable(verify_receipt):return False
 try:
  subject=receipt['subject']
  return verify_receipt(receipt) is True and subject['head']==resource.get('head')==evidence.get('observed_head') and subject['resource_path']==resource.get('path') and subject.get('persistent') is False and subject.get('specialist_workspace') is False
 except Exception:return False

"""Managed-client Gitflow predicates. Source-stage only; caller executes effects."""
import hashlib,json,re
from functools import partial
from copy import deepcopy

def canonical_sha(value):
 return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def verify_review(record,review,current,*,expected_reviewer,expected_revision,received_review_receipt_sha256,authenticator=None):
 """Inputs selected by the existing trusted owner, never by a review payload."""
 try:
  candidate=record['candidate']
  fields={'repository','repository_id','issue_id','generation','pr_number','head_sha','head_tree','target_ref','target_sha','target_tree','author_identity','claim_id','source_sha256','artifact_sha256','criterion_sha256'}
  if set(candidate)!=fields or type(candidate['repository_id']) is not int or candidate['repository_id']<=0 or type(candidate['pr_number']) is not int or candidate['pr_number']<=0:return False
  if any(not sha(candidate[k]) for k in ['head_sha','head_tree','target_sha','target_tree']) or any(not sha(candidate[k],64) for k in ['source_sha256','artifact_sha256','criterion_sha256']):return False
  if candidate['target_ref'] not in ['refs/heads/main','refs/heads/develop'] or record.get('phase') not in ['review_pending','review_accepted','handoff_ready']:return False
  stop=record.get('closure',{})
  if stop.get('claim_id')!=candidate['claim_id'] or stop.get('generation')!=candidate['generation'] or any(stop.get(k) is not True for k in ['task_down','os_reaped','complete_local_registry']) or stop.get('unknown_external_effects') is not False:return False
  return (record['candidate_sha256']==canonical_sha(candidate)
   and candidate==current
   and record['author']==candidate['author_identity']
   and isinstance(expected_reviewer,str) and bool(expected_reviewer)
   and expected_reviewer!=record['author']
   and review['reviewer']==expected_reviewer
   and review['candidate_sha256']==record['candidate_sha256']
   and review['verdict']=='PASS' and review['received'] is True
   and sha(expected_revision,64) and review['evidence_revision']==expected_revision
   and sha(received_review_receipt_sha256,64)
   and review['review_receipt_sha256']==received_review_receipt_sha256
   and callable(authenticator) and authenticator(deepcopy(record),deepcopy(review),deepcopy(current)) is True)
 except Exception:return False

def _reviewed_actions(plan,evidence,context=None,*,receiving=False):
 """First merge only; issued/unknown effects require authoritative receiving."""
 evidence=deepcopy(evidence);plan=deepcopy(plan)
 _,targets=route(plan)
 if not isinstance(context,dict):raise ValueError('selected independent review context required')
 record=evidence.get('binding');review=evidence.get('review');current=evidence.get('current_candidate')
 if not isinstance(record,dict) or not isinstance(review,dict) or not isinstance(current,dict):raise ValueError('complete immutable candidate/review/current binding required')
 if record.get('phase') not in ['review_accepted','handoff_ready'] or record.get('review')!=review:raise ValueError('independent review must be retained before effects')
 if not verify_review(record,review,current,
  expected_reviewer=context.get('expected_reviewer'),expected_revision=context.get('expected_revision'),
  received_review_receipt_sha256=context.get('received_review_receipt_sha256'),authenticator=context.get('authenticate_review')):raise ValueError('independent exact-current review not received')
 if not receiving and evidence.get('merge_effect_state')!='NOT_ISSUED':raise ValueError('merge already issued or unknown; readback-only, no retry')
 c=record['candidate']
 if c['repository']!=context.get('repository') or c['repository_id']!=context.get('repository_id') or c['pr_number']!=context.get('pr_number'):raise ValueError('repository/PR identity differs')
 if c['claim_id']!=context.get('claim_id') or c['generation']!=context.get('generation'):raise ValueError('current actor claim differs')
 if evidence.get('actual_tests_pass') is not True or context.get('owner_claim_current') is not True or context.get('merge_writer_exclusive') is not True:raise ValueError('tests/current exclusive integration writer unresolved')
 if c['target_ref']!='refs/heads/'+targets[0] or c['target_sha']!=evidence.get('current_targets',{}).get(targets[0]):raise ValueError('target advanced or route differs')
 if any(not sha(evidence.get('current_targets',{}).get(t)) for t in targets):raise ValueError('all actual targets required')
 if evidence.get('pr_base')!=targets[0] or evidence.get('pr_head')!=c['head_sha']:raise ValueError('PR target/head changed')
 source=evidence.get('source_observation',{})
 if source.get('repository')!=c['repository'] or source.get('ref')!=plan['source_ref'] or source.get('commit')!=plan['expected_fetched_commit'] or not sha(source.get('tree')) or source.get('fetch_succeeded') is not True or source.get('received') is not True or context.get('source_observation_current') is not True:raise ValueError('appropriate actually-fetched current source unresolved')
 if evidence.get('head_descends_from_selected_source') is not True:raise ValueError('candidate ancestry unresolved')
 actions=[{'operation':'merge_reviewed','method':'merge','repository':c['repository'],'pr':c['pr_number'],'target':targets[0],'expected_target':c['target_sha'],'expected_head':c['head_sha'],'expected_tree':c['head_tree'],'force':False,'administrator_bypass':False,'requires_verified_receiving':True}]
 if plan['kind'] in ('release','hotfix'):
  cert=evidence.get('release_certificate',{})
  if cert.get('candidate_sha256')!=record['candidate_sha256'] or cert.get('received') is not True or cert.get('accepted') is not True or not sha(cert.get('certificate_sha256'),64) or context.get('received_certificate_sha256')!=cert.get('certificate_sha256'):raise ValueError('exact independently received release certification required')
  version=cert.get('version');tag='v'+str(version)
  if not re.fullmatch(r'v\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?',tag) or evidence.get('tag_observed_absent') is not True:raise ValueError('unused immutable version tag unresolved')
  actions.extend([{'operation':'create_immutable_tag_after_merged_tree_receiving','tag':tag,'force':False,'certificate_sha256':cert['certificate_sha256']},{'operation':'merge_returned_fixes','target':'develop','expected_target':evidence['current_targets']['develop'],'requires_current_exact_review':True,'requires_verified_receiving':True}])
 return actions

def receive_merge(plan,evidence,context,observed):
 """Only an actual provider/Git receiving adapter can supply this observation."""
 actions=_reviewed_actions(plan,evidence,context,receiving=True)
 c=evidence['binding']['candidate']
 required={'repository':c['repository'],'repository_id':c['repository_id'],'pr_number':c['pr_number'],'head_sha':c['head_sha'],'target_ref':c['target_ref']}
 if any(observed.get(k)!=v for k,v in required.items()) or observed.get('received') is not True or observed.get('merged') is not True or observed.get('state')!='closed':raise ValueError('actual PR merge receiving unresolved')
 if not sha(observed.get('merge_sha')) or observed.get('merge_tree')!=c['head_tree'] or observed.get('merge_parents')!=[c['target_sha'],c['head_sha']]:raise ValueError('actual merged commit/tree/parents differ from reviewed content')
 if observed.get('actor')!=context.get('integration_actor') or not sha(observed.get('receiving_sha256'),64) or not callable(context.get('authenticate_receiving')) or context['authenticate_receiving'](observed) is not True:raise ValueError('attributable actual merge receipt unresolved')
 payload={'status':'VERIFIED_NORMAL_MERGE_RECEIPT','candidate_sha256':evidence['binding']['candidate_sha256'],'review_receipt_sha256':evidence['review']['review_receipt_sha256'],'merge_sha':observed['merge_sha'],'merge_tree':observed['merge_tree'],'provider_receiving_sha256':observed['receiving_sha256'],'actions':actions,'installed_cycle_proved':False}
 return {**payload,'receipt_sha256':canonical_sha(payload)}

def verify_handoff(record,current,*,plan,context,evidence,receiving):
 if not verify_review(record,record.get('review',{}),current,expected_reviewer=context.get('expected_reviewer'),expected_revision=context.get('expected_revision'),received_review_receipt_sha256=context.get('received_review_receipt_sha256'),authenticator=context.get('authenticate_review')):raise ValueError('review/current binding invalidated')
 if evidence.get('binding')!=record or evidence.get('current_candidate')!=current:raise ValueError('handoff candidate mismatch')
 integration_actions(plan,evidence,context)
 if receiving.get('candidate_sha256')!=record['candidate_sha256'] or receiving.get('received') is not True or not sha(receiving.get('route_receipt_sha256'),64) or context.get('received_route_sha256')!=receiving.get('route_receipt_sha256'):raise ValueError('actual handoff receiving unresolved')
 return {'candidate_sha256':record['candidate_sha256'],'review_receipt_sha256':record['review']['review_receipt_sha256'],'route_receipt_sha256':receiving['route_receipt_sha256'],'owner_claim_current':True,'target_current':True,'received':True,'review_verified':True,'reviewer':record['review']['reviewer'],'evidence_revision':record['review']['evidence_revision']}

def next_claim_eligible(previous,next_task,context):
 """Data eligibility only, after current controller closes the previous claim."""
 try:
  if previous['status']!='VERIFIED_NORMAL_MERGE_RECEIPT':return False
  if not callable(context.get('authenticate_previous_result')) or context['authenticate_previous_result'](deepcopy(previous)) is not True:return False
  if not callable(context.get('authenticate_next_claim')) or context['authenticate_next_claim'](deepcopy(next_task)) is not True:return False
  payload={k:v for k,v in previous.items() if k!='receipt_sha256'}
  if canonical_sha(payload)!=previous['receipt_sha256']:return False
  if any(context.get(k) is not True for k in ('prior_task_down','prior_os_reaped','prior_claim_closed','durable_result_received','next_dependencies_complete','next_capacity_fit','next_claim_current')):return False
  return next_task['issue_id']!=context['prior_issue_id'] and next_task['claim_id']==context['next_claim_id'] and next_task['generation']==context['next_generation'] and next_task['owner']==context['next_owner'] and sha(next_task['fetched_base']) and next_task['fetched_base']==context['next_fetched_base']
 except Exception:return False

def integration_actions(plan,evidence,context=None):
 return _reviewed_actions(plan,evidence,context,receiving=False)

def retain_reconciliation(adapter,record,current,existing_owner):
 """Existing owner serializes/CAS-receives DATA before any effect consumer."""
 import copy
 previous=canonical_sha(record)
 try:new=adapter.reconcile(record,current)
 except adapter.Hold as hold:
  new=hold.retained_record
  if new is None or hold.expected_record_sha256!=previous:raise ValueError('invalidation unavailable; STOP') from hold
 if not callable(getattr(existing_owner,'compare_and_retain',None)) or existing_owner.compare_and_retain(previous,copy.deepcopy(new)) is not True:raise ValueError('durable CAS/receiving unknown; STOP')
 return copy.deepcopy(new)

def managed_merge(plan,evidence,context,provider,existing_owner):
 """One existing-client merge boundary. No dispatcher or persistence platform.

Provider and existing-owner adapters must be bound by the authenticated current
launcher. They are UNBOUND in the installed runtime; fake adapters prove staged
composition only. Unknown effects are readback-only and never reissued here.
"""
 if provider is None or existing_owner is None:raise ValueError('installed existing-client adapters unavailable; HOLD')
 if not callable(getattr(existing_owner,'verify_current_owner',None)) or existing_owner.verify_current_owner(context) is not True:raise ValueError('current admitted owner unverified')
 key=evidence['binding']['candidate_sha256']
 state=existing_owner.effect_state(key)
 if state!='NOT_ISSUED':
  # No mutation after any issued/unknown/received intent.
  observed=provider.read_merge(context['repository'],context['pr_number'])
  receipt=receive_merge(plan,evidence,context,observed)
  if existing_owner.receive_result(receipt) is not True:raise ValueError('prior merge result receiving unknown; STOP')
  return receipt
 actions=integration_actions(plan,evidence,context)
 action=actions[0]
 if provider.read_head(action['repository'],action['pr'])!=action['expected_head'] or provider.read_target(action['repository'],action['target'])!=action['expected_target']:raise ValueError('effect-boundary head/target changed; HOLD')
 intent={'candidate_sha256':key,'action':action,'review_receipt_sha256':evidence['review']['review_receipt_sha256']}
 if existing_owner.receive_intent(intent) is not True:raise ValueError('durable intent receiving unknown; no merge')
 try:provider.merge(action['repository'],action['pr'],expected_head=action['expected_head'],method='merge')
 except Exception:
  # Retain unknown; never invoke merge again. Only supported receiving may resolve.
  existing_owner.mark_unknown(key)
  observed=provider.read_merge(context['repository'],context['pr_number'])
 else:observed=provider.read_merge(context['repository'],context['pr_number'])
 receipt=receive_merge(plan,evidence,context,observed)
 if existing_owner.receive_result(receipt) is not True:raise ValueError('actual merge result receiving unknown; STOP')
 return receipt

def managed_release_followup(plan,evidence,context,merged,provider,existing_owner,backmerge):
 """Receive each release effect separately; ambiguous outcomes never retry."""
 if plan.get('kind') not in ('release','hotfix'):raise ValueError('release/hotfix followup only')
 actions=_reviewed_actions(plan,evidence,context,receiving=True)
 if merged.get('candidate_sha256')!=evidence['binding']['candidate_sha256'] or merged.get('status')!='VERIFIED_NORMAL_MERGE_RECEIPT':raise ValueError('main merge not received')
 if canonical_sha({k:v for k,v in merged.items() if k!='receipt_sha256'})!=merged.get('receipt_sha256'):raise ValueError('merge receipt changed')
 tag=actions[1]['tag'];commit=merged['merge_sha'];key='tag:'+tag
 if provider is None or existing_owner is None or existing_owner.verify_current_owner(context) is not True:raise ValueError('existing release owner/provider unavailable')
 observed=provider.read_tag(context['repository'],tag)
 state=existing_owner.effect_state(key)
 if state=='NOT_ISSUED' and observed is not None:raise ValueError('tag already exists without this received intent; HOLD')
 if state=='NOT_ISSUED' and observed is None:
  if existing_owner.receive_intent({'key':key,'tag':tag,'commit':commit,'certificate_sha256':actions[1]['certificate_sha256']}) is not True:raise ValueError('tag intent receiving unknown; HOLD')
  try:provider.create_tag(context['repository'],tag,commit)
  except Exception:existing_owner.mark_unknown(key)
  observed=provider.read_tag(context['repository'],tag)
 if observed!=commit:raise ValueError('immutable tag outcome unresolved or changed; no overwrite/retry')
 if not callable(context.get('authenticate_tag')) or context['authenticate_tag'](tag,commit) is not True:raise ValueError('actual tag receiving unverified')
 if existing_owner.receive_result({'tag':tag,'commit':commit,'certificate_sha256':actions[1]['certificate_sha256']}) is not True:raise ValueError('tag result receiving unknown; HOLD')
 # Fresh separately reviewed returned-fix candidate; no reset of develop.
 if not isinstance(backmerge,dict) or backmerge.get('plan',{}).get('kind')!='fix' or backmerge.get('evidence',{}).get('pr_base')!='develop':raise ValueError('fresh returned-fix review required')
 returned=managed_merge(backmerge['plan'],backmerge['evidence'],backmerge['context'],provider,existing_owner)
 return {'main_merge':merged,'immutable_tag':tag,'tag_commit':commit,'develop_backmerge':returned,'installed_cycle_proved':False}
