"""Pure manager DTO for author STOP -> exact independent review -> current handoff.
No source/provider/Git/state/claim effects. Caller verifies authoritative observations.
Metadata is deliberately separate from CompletionIntent/ReceiverInputBinding's ABI.
"""
from copy import deepcopy
import hashlib
import json
import re

FIELDS = ("repository", "repository_id", "issue_id", "generation", "pr_number",
          "head_sha", "head_tree", "target_ref", "target_sha", "target_tree",
          "author_identity", "claim_id", "source_sha256", "artifact_sha256", "criterion_sha256")
HEX40 = ("head_sha", "head_tree", "target_sha", "target_tree")
HEX64 = ("source_sha256", "artifact_sha256", "criterion_sha256")
CLOSURE_FIELDS = ("generation", "claim_id", "task_down", "os_reaped",
                  "complete_local_registry", "unknown_external_effects")

class Hold(ValueError):
    """No effects. Owner MUST retain supplied invalidation before any continuation."""
    def __init__(self, message, *, retained_record=None, expected_record_sha256=None):
        super().__init__(message)
        self.retained_record = deepcopy(retained_record)
        self.expected_record_sha256 = expected_record_sha256

def _outcome_hold(message, previous, current):
    return Hold(message, retained_record=current,
                expected_record_sha256=_digest(previous))

def _text(value):
    return isinstance(value, str) and bool(value.strip())

def _hex(value, size):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{%d}" % size, value) is not None

def _canonical(value):
    if isinstance(value, dict):
        return all(isinstance(k, str) and _canonical(k) and _canonical(v) for k, v in value.items())
    if isinstance(value, list):
        return all(_canonical(v) for v in value)
    if isinstance(value, str):
        try:
            value.encode("utf-8")
            return True
        except UnicodeError:
            return False
    return value is None or type(value) in (int, bool)

def _digest(value):
    if not _canonical(value):
        raise Hold("noncanonical retained metadata")
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()

def _candidate(value):
    if not isinstance(value, dict) or set(value) != set(FIELDS):
        raise Hold("exact candidate binding unsupplied")
    if not _canonical(value):
        raise Hold("noncanonical candidate")
    if not all(_text(value[k]) for k in ("repository", "issue_id", "generation", "author_identity", "claim_id")):
        raise Hold("repository/issue/generation unsupplied")
    if not all(type(value[k]) is int and value[k] > 0 for k in ("repository_id", "pr_number")):
        raise Hold("repository/PR identity unsupplied")
    if not all(_hex(value[k], 40) for k in HEX40) or not all(_hex(value[k], 64) for k in HEX64):
        raise Hold("immutable source/target/criterion binding unsupplied")
    if value["target_ref"] not in ("refs/heads/develop", "refs/heads/main"):
        raise Hold("explicit integration target unsupplied")
    return deepcopy(value)

def _closure(stop, candidate):
    if not isinstance(stop, dict) or not all(k in stop for k in CLOSURE_FIELDS):
        raise Hold("producer closure incomplete")
    if stop["generation"] != candidate["generation"] or stop["claim_id"] != candidate["claim_id"] or any(stop[k] is not True for k in
            ("task_down", "os_reaped", "complete_local_registry")) or stop["unknown_external_effects"] is not False:
        raise Hold("producer closure unconfirmed")
    if not _canonical(stop):
        raise Hold("noncanonical producer closure")
    return deepcopy(stop)

def _review_shape(record, review):
    required = {"candidate_sha256", "reviewer", "verdict", "evidence_revision",
                "review_receipt_sha256", "received"}
    if not isinstance(review, dict) or set(review) != required or not _canonical(review):
        raise Hold("exact review receipt unsupplied")
    if review["candidate_sha256"] != record["candidate_sha256"] or review["verdict"] != "PASS" or review["received"] is not True:
        raise Hold("exact passing review not received")
    if not _text(review["reviewer"]) or review["reviewer"] == record["author"]:
        raise Hold("independent reviewer required")
    if not _text(review["evidence_revision"]) or not _hex(review["review_receipt_sha256"], 64):
        raise Hold("immutable review evidence unsupplied")

def _handoff_shape(record, receipt):
    required = {"candidate_sha256", "review_receipt_sha256", "route_receipt_sha256",
                "owner_claim_current", "target_current", "received",
                "review_verified", "reviewer", "evidence_revision"}
    if not isinstance(receipt, dict) or set(receipt) != required or not _canonical(receipt):
        raise Hold("root handoff receiving unsupplied")
    if receipt["candidate_sha256"] != record["candidate_sha256"] or receipt["review_receipt_sha256"] != record["review"]["review_receipt_sha256"]:
        raise Hold("handoff identity changed")
    if (receipt["reviewer"] != record["review"]["reviewer"] or
            receipt["evidence_revision"] != record["review"]["evidence_revision"] or
            receipt["review_verified"] is not True):
        raise Hold("stored independent review not freshly authenticated")
    if not _hex(receipt["route_receipt_sha256"], 64) or any(receipt[k] is not True for k in
            ("owner_claim_current", "target_current", "received")):
        raise Hold("current route/claim/target not received")

def _record(record):
    if not isinstance(record, dict) or set(record) != {
            "version", "candidate", "candidate_sha256", "author", "closure", "phase",
            "review", "handoff", "history"}:
        raise Hold("retained binding malformed")
    if type(record["version"]) is not int or record["version"] != 1 or not _text(record["author"]) or not isinstance(record["history"], list):
        raise Hold("retained binding malformed")
    candidate = _candidate(record["candidate"])
    if record["author"] != candidate["author_identity"]:
        raise Hold("retained author changed")
    if record["candidate_sha256"] != _digest(candidate):
        raise Hold("retained candidate changed")
    _closure(record["closure"], candidate)
    if record["phase"] not in ("review_pending", "review_accepted", "review_invalidated", "handoff_ready"):
        raise Hold("retained phase unknown")
    if not _canonical(record):
        raise Hold("noncanonical retained binding")
    if record["phase"] in ("review_accepted", "handoff_ready"):
        _review_shape(record, record["review"])
    elif record["review"] is not None:
        raise Hold("review attached to unaccepted phase")
    if record["phase"] != "handoff_ready" and record["handoff"] is not None:
        raise Hold("handoff attached before receiving")
    if record["phase"] == "handoff_ready":
        _handoff_shape(record, record["handoff"])
    return deepcopy(record)

def freeze_handoff(candidate, closure, author):
    """Freeze supplied immutable author output only after actual STOP proof.
    PR number is explicit; this can bind an existing draft PR before review.
    Repository/task/claim/source truth is established by the manager, not hashes.
    """
    candidate = _candidate(candidate)
    if not _text(author) or author != candidate["author_identity"]:
        raise Hold("author identity unsupplied or changed")
    return {"version": 1, "candidate": candidate, "candidate_sha256": _digest(candidate),
            "author": author, "closure": _closure(closure, candidate),
            "phase": "review_pending", "review": None, "handoff": None, "history": []}

def reconcile(record, current):
    """Invalidate on ANY bound input drift, preserving all historical evidence.
    Malformed current observations raise HOLD, never infer a reviewed new head.
    An invalidated record must be replaced with a freshly closed/frozen record;
    binding another verdict to it is forbidden.
    """
    out = _record(record)
    try:
        current = _candidate(current)
    except Hold as exc:
        if out["phase"] != "review_invalidated":
            out["history"].append({"kind": "invalidated", "previous_phase": out["phase"],
                "candidate_sha256": out["candidate_sha256"], "review": out["review"],
                "handoff": out["handoff"], "observed_candidate_sha256": None,
                "reason": "current_binding_unconfirmed"})
        out.update(phase="review_invalidated", review=None, handoff=None)
        raise _outcome_hold("current binding unconfirmed; retain invalidation", record, out) from exc
    if current != out["candidate"]:
        if out["phase"] != "review_invalidated":
            out["history"].append({"kind": "invalidated", "previous_phase": out["phase"],
                "candidate_sha256": out["candidate_sha256"], "review": out["review"],
                "handoff": out["handoff"], "observed_candidate_sha256": _digest(current)})
        out.update(phase="review_invalidated", review=None, handoff=None)
    return out

def bind_review(record, review, current, verify_review):
    """Accept an exact, author-distinct verdict only after the ROOT gate verifies it.
    The callback must re-read/verify principal, immutable revision and receiving.
    True is a caller assertion, not authentication implemented by this module.
    On Hold, the existing owner must CAS-retain retained_record against
    expected_record_sha256 before retry/continuation. No payload means STOP.
    It must serialize reconcile/retention with all handoff/effect consumers;
    unknown retention must HOLD, never use the previous accepted record.
    """
    out = reconcile(record, current)
    if out["phase"] != "review_pending":
        raise _outcome_hold("fresh review-pending freeze required", record, out)
    _review_shape(out, review)
    try:
        approved = verify_review(deepcopy(out), deepcopy(review), deepcopy(current))
    except Exception as exc:
        raise Hold("review gate outcome unknown") from exc
    if approved is not True:
        raise Hold("root review gate did not verify")
    out.update(phase="review_accepted", review=deepcopy(review), handoff=None)
    return out

def handoff(record, current, verify_handoff):
    """Return ready DATA after a fresh root-owned route/claim/target gate.
    Root MUST freshly authenticate stored reviewer/verdict/revision/receiving
    against trusted selected context, not merely shape/route/claim/target.
    Returned review_verified/reviewer/evidence_revision attest that ROOT gate.
    Root performs ordinary provider/merge effects and receives actual results.
    Hold carries changed/unknown-input invalidation: the existing owner MUST
    CAS-retain it against expected_record_sha256 before any continuation.
    Retention failure/unknown means STOP; previous acceptance cannot be reused.
    This pure module supplies outcome data, not a persistence implementation.
    Sage's custody/retirement and Rowan's next-claim admission stay separate.
    No eligible payload means no state advancement or automatic next worker.
    """
    out = reconcile(record, current)
    if out["phase"] != "review_accepted" or not isinstance(out["review"], dict):
        raise _outcome_hold("current independent acceptance required", record, out)
    try:
        receipt = verify_handoff(deepcopy(out), deepcopy(current))
    except Exception as exc:
        raise Hold("handoff gate outcome unknown") from exc
    _handoff_shape(out, receipt)
    out.update(phase="handoff_ready", handoff=deepcopy(receipt))
    return out
