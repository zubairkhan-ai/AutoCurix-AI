"""Explicit, same-plan recovery for the supervised executor.

Policy belongs to an approval. Repeatability is an independent assertion by
the trusted adapter. Neither a model nor a tool result supplies either one.
"""
from dataclasses import dataclass
from uuid import UUID

from .verification import key


@dataclass(frozen=True)
class RecoveryPolicy:
    """Exact approved read steps sharing a run-wide limit on extra calls."""

    step_ids: tuple[str, ...]
    max_retries: int = 1

    def __post_init__(self):
        ids = self.step_ids
        if (type(ids) is not tuple or not ids or len(ids) > 48
                or any(type(s) is not str or not s or len(s) > 160 for s in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("Supply distinct step IDs for recovery")
        if type(self.max_retries) is not int or not 1 <= self.max_retries <= 3:
            raise ValueError("Recovery allows 1 to 3 retries per run")


def _transient(step, outcome):
    """Only the project's explicit, coherent transient failure envelope qualifies."""
    if not (outcome.get("status") == "tool_failed" and "result" not in outcome
            and outcome.get("tool") == step["capability"]
            and type(outcome.get("schema_version")) is int and outcome["schema_version"] == 1
            and outcome.get("failure_code") == "TEMPORARY_EXECUTION"
            and outcome.get("retryable") is True and outcome.get("category") == "EXECUTION"
            and outcome.get("stage") == "execution"
            and type(outcome.get("evidence")) is dict
            and outcome.get("recovery_candidates") in ([], ["retry_temporary"])
            and type(outcome.get("failure_id")) is str):
        return False
    try:
        return str(UUID(outcome["failure_id"])) == outcome["failure_id"]
    except ValueError:
        return False


class RecoveryAgent:
    """Decide whether a failure justifies repeating precisely the reviewed call."""

    def __init__(self, repeatable_reads=()):
        self._reads = frozenset(repeatable_reads)

    def supports(self, step):
        return (step["permission"] == "read" and step["approval_required"] is False
                and key(step) in self._reads)

    def eligible(self, step, outcome):
        return self.supports(step) and _transient(step, outcome)

    @staticmethod
    def delay(retries_used):
        # The global cap bounds the default waits to 0.2 + 0.4 + 0.8 seconds.
        return 0.2 * (2 ** retries_used)
