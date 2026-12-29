"""8A. Explain local failure conditions separately from whole-workflow outcomes."""
from copy import deepcopy

from .causal_checks import paired_check
from .failure_ontology import _ID, _LABEL, observe, require
from .graph_consolidation import ConsolidatedFlow
from .graph_maintenance import snapshot
from .graph_store import FailureGraph


def _report(source, status, rows=(), **fields):
    return dict(schema_version=1, kind="causal_evidence", source=source, status=status,
                execution_authorized=False, incidents=list(rows),
                counts={v: sum(row["verdict"] == v for row in rows)
                        for v in ("local_effect", "association_only", "withheld")}, **fields)


def _observation(case):
    return dict(id=case.id, domain=case.domain, capability=case.capability, step=case.step,
                segment=case.segment, origin=case.origin, code=case.code, condition=case.condition,
                diagnosis=case.diagnosis, cause=case.cause, mechanism=case.mechanism,
                evidence_refs=list(case.references), action=case.strategy, attempted=case.attempted,
                outcome=case.outcome, proof=case.verification, blocked_count=len(case.blocked),
                prior=None, contrast=None, impact=None, verdict="withheld")


def _impact(flow, case):
    """Follow only declared dependencies to skipped steps in the actual failed segment."""
    if not case.blocked:
        return []
    run = flow._runs[case.segment]
    local = ({s["id"]: s["id"] for s in flow._original["steps"]} if case.segment == 0
             else flow._changes[case.segment - 1]["step_mapping"])
    skipped = {r["step_id"] for r in run["steps"] if r["status"] == "skipped"}
    ancestors = {case.step: [case.step]}
    impact, roles = [], []
    for step in flow._original["steps"]:
        sid = step["id"]
        if local.get(sid) not in skipped:
            continue
        paths = [ancestors[p] for p in step["depends_on"] if p in ancestors]
        if paths:
            path = min(paths, key=len) + [sid]
            ancestors[sid] = path
            impact.append(dict(step=sid, domain=step["domain"], path=path,
                               relation="direct" if len(path) == 2 else "transitive"))
            roles.append((step["domain"], step["capability"], step["contract_version"],
                          step["contract_hash"]))
    require(tuple(roles) == case.blocked)
    return impact


def _unresolved(case, result):
    if case.outcome == "declined":
        return "review_declined"
    if result["reason"] in ("artifact_changed", "input_changed", "source_changed"):
        return "resource_changed"
    if case.outcome == "unverified" or case.attempted:
        return "incomplete_verification"
    if result["status"] == "review_required":
        return "approval_pending"
    if result["reason"] in ("ambiguous_ranking", "manual_source_review", "replan_limit"):
        return result["reason"]
    if case.diagnosis != "confirmed":
        return "insufficient_diagnosis"
    return "no_reviewed_change"


def _explain(flow, case, result, prior):
    row = _observation(case)
    row["prior"] = deepcopy(prior.get(case.id))
    row["impact"] = _impact(flow, case)
    if case.origin != "tool":
        row["reason"] = "control_event"
    elif case.code == "TEMPORARY_EXECUTION":
        if case.outcome == "verified_retry":
            row.update(verdict="association_only", reason="elapsed_time_uncontrolled")
        else:
            row["reason"] = "no_verified_retry"
    elif case.outcome != "verified_revision" or result["status"] != "verified":
        row["reason"] = _unresolved(case, result)
    else:
        try:
            contrast = paired_check(flow, case)
        except Exception:
            # Optional analysis may fail after a successful dispatch. No raw exception or values.
            row["reason"] = "comparison_unavailable"
        else:
            if contrast is None:
                row.update(verdict="association_only", reason="other_attempts_present")
            else:
                row.update(verdict="local_effect", reason="one_field_changed_test_result",
                           contrast=contrast)
    return row


class CausalFlow(ConsolidatedFlow):
    """Opt-in diagnostic observer. The base flow owns approvals, dispatch and graph storage."""

    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self._prior_quality = {}

    def _attach(self, result):
        current = super()._attach(result)
        if not current.get("runs"):
            return current
        try:
            cases = observe(self._flow, current)
            if current["status"] == "review_required":
                review = current["review"]
                candidate, = (c for c in cases if c.step == review["change"]["step_id"]
                              and c.segment == review["revision_number"] - 1
                              and c.code == review["failure_code"] and c.origin == "tool")
                # Keep the pre-decision view. The current workflow must never vote for itself.
                self._prior_quality[candidate.id] = deepcopy(current["graph"]["consolidation"])
            rows = [_explain(self._flow, c, current, self._prior_quality) for c in cases]
            report = _report("session", "checked" if rows else "no_incidents", rows,
                             workflow_verified=current["verified"], graph_status=current["graph"]["status"],
                             calls=current["calls"], retries=current["retries"], replans=current["replans"])
        except Exception:
            report = _report("session", "unavailable")
        return dict(current, causal_evidence=report)


class CausalHistory:
    """Inspect one retained incident. Persisted evidence cannot reconstruct a controlled pair."""

    def __init__(self, config):
        self.graph = FailureGraph(config)

    def _read(self, *, uid=None, domain=None, code=None):
        data = snapshot(self.graph)
        for _, batch in data.workflows:
            for case, bucket, witness in reversed(batch):
                if ((uid and uid != case.id) or (domain and domain != case.domain)
                        or (code and code != case.code)):
                    continue
                row = _observation(case)
                row.update(reason="stored_observation_only", classification=bucket, witness=witness)
                if case.verification:
                    row["verdict"] = "association_only"
                return _report("retained_graph", "checked", [row], snapshot_sha256=data.digest)
        return _report("retained_graph", "no_matching_incident", snapshot_sha256=data.digest)

    def latest(self, *, domain=None, code=None):
        for value in (domain, code):
            require(value is None or (type(value) is str and _LABEL.fullmatch(value)))
        return self._read(domain=domain, code=code)

    def explain(self, uid):
        require(type(uid) is str and _ID.fullmatch(uid))
        return self._read(uid=uid)


if __name__ == "__main__":
    from .causal_cli import main
    raise SystemExit(main())
