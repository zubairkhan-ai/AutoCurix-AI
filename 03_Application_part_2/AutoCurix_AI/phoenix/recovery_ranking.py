"""6F. Validate and order current, grounded options. No dispatch or approval here."""
from dataclasses import dataclass
from typing import Callable

from .ingestion import DatasetStore, FORMATS
from .local_inputs import safe_name
from .recovery_strategies import StrategySession
from .reviewed_repair import _require
from .strategy_rules import RULES
from .verification import Artifact, key
from .work_adapters import READS, _routing_rules


class Observations(StrategySession):
    """Retain failure-time fingerprints in this workflow only."""

    def __init__(self, *args, **kwargs):
        self.fingerprints = {}
        super().__init__(*args, **kwargs)

    def _capture(self, contract, text, content, args, failure_id, code, line):
        super()._capture(contract, text, content, args, failure_id, code, line)
        if failure_id in self._pending:
            self.fingerprints[failure_id] = content


@dataclass(frozen=True)
class Evidence:
    choices: tuple = ()
    text: str | None = None
    artifact: Artifact | None = None


def _dataset(config, args, observed):
    _require(observed is not None and observed.unchanged(), "input_changed")
    frame, _ = DatasetStore(config).load(args["file_name"])
    _require(observed.unchanged(), "input_changed")
    return Evidence(tuple(frame.columns), artifact=observed)


def _inline(config, args, observed):
    return Evidence()


def _local(reader):
    def load(config, args, observed):
        text, artifact = reader._load(config.workspace, args)
        _require(artifact.sha256 == observed, "input_changed")
        choices = tuple(sorted(_routing_rules(text))) if reader.fixed_file else ()
        return Evidence(choices, text, artifact)
    return load


def dataset_pin(config, step):
    """Only after the original plan is authorized, just before a tabular read."""
    name = step["arguments"].get("file_name")
    if key(step) not in _TABULAR or not safe_name(name, FORMATS):
        return None
    path = config.workspace / "datasets" / name
    if path.stat().st_nlink != 1:
        return None
    return Artifact.inspect(path, config.dataset_max_bytes)


@dataclass(frozen=True)
class ReviewCheck:
    load: Callable
    proof: str
    risk: str
    validate_local: Callable | None = None


_TABULAR = {("data_science", name, 1): ReviewCheck(_dataset, proof, "label_change")
            for name, proof in (("train_classifier", "classification_holdout"),
                                ("train_regressor", "regression_holdout"),
                                ("preprocess_dataset", "training_split"),
                                ("automl_search", "search_holdout"))}
CHECKS = {
    **_TABULAR,
    ("software_engineering", "check_python_syntax", 1): ReviewCheck(_inline, "syntax_tree", "source_edit"),
    **{reader.key: ReviewCheck(_local(reader), reader.proof,
                              "label_change" if reader.fixed_file else "literal_change", reader.check)
       for reader in READS},
}


def _distance(old, new):
    """Bounded Levenshtein distance. An appended syntax suffix takes linear time."""
    if new.startswith(old):
        return len(new) - len(old)
    row = list(range(len(new) + 1))
    for i, left in enumerate(old, 1):
        following = [i]
        for j, right in enumerate(new, 1):
            following.append(min(row[j] + 1, following[-1] + 1, row[j-1] + (left != right)))
        row = following
    return row[-1]


def _support(evidence, check, args, field, value):
    if check.validate_local is None:
        return 1
    # Reconstruct the local citation or route with the independent adapter.
    payload = check.validate_local(evidence.text, {**args, field: value})
    return payload.get("matching_lines", 1)


def rank(observations, repair, config, pin):
    """Return a redacted decision, private proposal and its local input binding."""
    plan, result = repair._plan, repair._initial
    pos = repair._index
    step, outcome = plan["steps"][pos], result["steps"][pos]["outcome"]
    report = {"status": "withheld", "execution_authorized": False, "options": [],
              "prior_verified_corrections": result.get("memory", {}).get("input", {}).get(
                  "verified_corrections", 0)}

    def stop(reason):
        report["reason"] = reason
        return report, None, None

    diagnosis = observations.diagnose()
    last = f"#/records/{diagnosis['summary']['records'] - 1}/events/"
    matches = [case for case in observations.strategies(include_values=True)["incidents"]
               if case.get("step_id") == step["id"] and case["code"] == outcome["failure_code"]
               and case["evidence_refs"][0].startswith(last)]
    if len(matches) != 1:
        return stop("no_paired_diagnosis")
    case, = matches
    report.update(code=case["code"], evidence_refs=case["evidence_refs"], domain=step["domain"])
    if case["status"] != "suggested":
        return stop(repair._offer.get("reason", case["reason"]) if case["diagnosis_status"] == "confirmed"
                    else case["reason"])
    rule = RULES.get((*key(step), case["code"]))
    check = CHECKS.get(key(step))
    if not rule or not check or case["diagnosis_status"] != "confirmed":
        return stop("no_trusted_check")
    if rule.manual:
        return stop("manual_source_review")
    args = step["arguments"]
    observed = observations.fingerprints.get(outcome["failure_id"], pin)
    evidence = check.load(config, args, observed)
    if rule.choices_key:
        _require(evidence.choices == tuple(outcome["evidence"][rule.choices_key]), "choices_changed")
    old = args[rule.field]
    values = rule.generate(old, evidence.choices, evidence.text)
    _require(values and tuple(o["proposed_value"] for o in case["options"]) == values,
             "options_changed")
    feasible = []
    for i, value in enumerate(values, 1):
        item = {"option": i, "action": rule.action, "expected_check": rule.expected,
                "risk": check.risk, "status": "rejected"}
        report["options"].append(item)
        try:
            hits = _support(evidence, check, args, rule.field, value)
        except ValueError:
            item["reason"] = "unverifiable_option"
            continue
        preview = repair.propose(value)
        if preview["status"] != "review_required":
            item["reason"] = preview["reason"]
            continue
        cost = len(preview["remaining_plan"]["steps"])
        edits = _distance(old, value)
        item.update(status="eligible", required_calls=cost, edit_distance=edits,
                    supporting_lines=hits if rule.needs_text else None)
        # All options concern the same rule and risk. Never use option order
        # or field-level history as evidence for a particular replacement.
        feasible.append(((cost, edits, -hits), item, preview))
    if not feasible:
        return stop("no_valid_revision")
    feasible.sort(key=lambda row: row[0])
    for score, item, _ in feasible:
        item["rank"] = 1 + sum(other < score for other, _, _ in feasible)
    if len(feasible) > 1 and feasible[0][0] == feasible[1][0]:
        return stop("ambiguous_ranking")
    _, best, preview = feasible[0]
    report.update(status="recommended", option=best["option"], proof=check.proof,
                  reason="unique_best_valid_revision", field=rule.field)
    return report, preview, evidence.artifact
