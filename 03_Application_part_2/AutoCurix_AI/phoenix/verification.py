"""Contracts between trusted, read-only outcome checks and the coordinator."""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Callable


class Rejected(ValueError):
    """A check found a specific inconsistency. Use a static, non-sensitive code."""


def require(condition, code):
    if not condition:
        raise Rejected(code)


@dataclass(frozen=True)
class Artifact:
    """Local evidence held by the supervisor. Paths are never read from tool output."""
    path: Path
    limit: int
    sha256: str
    size: int

    @classmethod
    def inspect(cls, path, limit):
        path = path.absolute()
        require(path.resolve() == path and not path.is_symlink() and path.is_file(),
                "artifact_unavailable")
        size = path.stat().st_size
        require(0 < size <= limit, "artifact_size_invalid")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            remaining = size
            while remaining:
                block = stream.read(min(remaining, 65536))
                require(block, "artifact_changed")
                digest.update(block)
                remaining -= len(block)
            require(not stream.read(1), "artifact_changed")
        return cls(path, limit, digest.hexdigest(), size)

    def unchanged(self):
        try:
            return self == self.inspect(self.path, self.limit)
        except (OSError, ValueError, RuntimeError):
            return False


@dataclass(frozen=True)
class Verified:
    check: str
    artifact: Artifact | None = None


Check = Callable[[dict, dict], Verified]
Key = tuple[str, str, int]  # domain, capability, contract version


def key(step) -> Key:
    return step["domain"], step["capability"], step["contract_version"]


def _safe_code(value):
    return (value if type(value) is str and re.fullmatch("[a-z][a-z0-9_]{0,79}", value)
            else "verifier_error")


class VerifierAgent:
    """Only the trusted application supplies checks. A missing check blocks dispatch."""

    def __init__(self, checks: dict[Key, Check]):
        self._checks = dict(checks)

    def supports(self, step):
        return callable(self._checks.get(key(step)))

    def verify(self, step, payload):
        try:
            check = self._checks[key(step)]
            proof = check(deepcopy(step["arguments"]), deepcopy(payload))
            if (type(proof) is not Verified or _safe_code(proof.check) == "verifier_error"
                    or (proof.artifact is not None and type(proof.artifact) is not Artifact)):
                raise Rejected("invalid_verifier_response")
            verdict = {"status": "passed", "code": proof.check}
            if proof.artifact is not None:
                verdict.update(sha256=proof.artifact.sha256, bytes=proof.artifact.size)
            return verdict, proof.artifact
        except Rejected as exc:
            code = _safe_code(str(exc))
        except (TypeError, KeyError, IndexError, OverflowError, AttributeError):
            code = "invalid_result"
        except Exception:
            # A failed verifier grants no authority to continue. Avoid leaking
            # exception messages, which can include local paths or source data.
            code = "verifier_error"
        return {"status": "failed", "code": code}, None
