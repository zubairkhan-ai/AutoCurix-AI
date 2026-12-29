# PhoenixAI 4C.4 — Plan validation and consistency

## Using this checkpoint

All files are already included. For a fresh installation, follow README.md.

The previous planning and dependency commands keep their existing behavior.
Use the validation entry point below to apply the new checks. No capability
handler runs. The validator never issues approval or authorizes execution.

## Try the included example offline

Run in the project folder with the virtual environment active.

```powershell
$request = "Clean dataset invoices.csv and save as tidy.csv and train a classifier on tidy.csv with target paid."
python -m phoenix.validation_demo $request --plan-file examples/validation_preview.json
```

The example was generated with simulated model responses. It does not require
any CSV files. Expect review_required for a write approval and a dependency
review. The reader depends on the writer through tidy.csv.

## Verify on Windows with Ollama running

```powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python -m pytest -q -rs
python -m pytest checks/dependency_live.py checks/validation_live.py -q --tb=short
python -m phoenix.understanding_gate --repeat 3 --output "phase4c4_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

With the previous 485-test setup the targets are 559 pytest passes, 8 separate
live checks and 36 understanding checks. The live checks cover a read-only
request, shared and unrelated resources, explicit sequencing across domains
and an unsupported objective. A blocked unsupported objective is a passing case.

To see the report for your own live request:

```powershell
python -m phoenix.validation_demo "Train a classifier on leads.csv with target converted and then check Python syntax of y = 2."
```

For a saved raw preview use UTF-8 JSON, including on Windows PowerShell 5.1.

```powershell
python -m phoenix.dependency_demo $request | Set-Content -Encoding utf8 preview.json
python -m phoenix.validation_demo $request --plan-file preview.json
```

## Interpret results

- valid means the static checks passed with no remaining review flags.
- review_required means the plan passed static checks but requires attention.
  Check reviews for approval, constraints, possible omissions or ordering.
  All multi-step previews retain the previous dependency-review requirement.
- blocked means the report has no plan. Check reason and detail for the first
  failed check. Upstream failures stay blocked.
- The CLI returns 0 for either successful preview and 1 for a blocked result.
  No result permits execution. A zero exit code is never an approval.

## API and scope

PlanValidator.validate(plan, objective=request) accepts a schema-v1 dependency
preview and the original request from a separate, trusted source. The report
contains a detached snapshot and plan_sha256 for successful validation.
Compare against a previously trusted digest with expected_sha256 or CLI
--expected-sha256. The digest detects changes and is not a signature. On the
CLI pass the raw dependency preview, not a validation report or a planning_demo
envelope.

The validator checks source coverage, task-local literal arguments, explicit
labels, contract fingerprints and versions, approval flags, type/range rules,
dependency cycles and order. It rebuilds edges from empty parent lists using
trusted artifact roles and task order. It rejects unsupported edges, ambiguous
producers and duplicate declared outputs. Custom callers must provide the
same trusted roles used during dependency inference. For a new domain, supply
a registry and optionally a pure policy keyed by domain. It receives the
capability name, copied arguments and task source and returns None or a short
error code. The CLI includes a data-science policy for static filename,
destination and identifier checks.

The wording checks are conservative English heuristics. They cannot establish
complete semantic intent, reconstruct lost model history, detect every
possible restriction or guarantee execution safety. Filesystem existence,
symlinks, runtime permissions, data quality and result verification remain
outside this preview. No data files are opened by the validator. Input plans
are bounded to 2 MB of canonical JSON and 32 nesting levels.

## Rollback

Restore a saved 4C.3.2 checkpoint in a separate directory to compare versions.
Keep any local files and reports in the current working directory intact.

## Build verification

Applied to a clean 4C.3.2 source checkpoint on Python 3.12.16. All 82 original
file checksums matched. 558 tests passed, 1 Ollama integration test skipped,
and the AnyIO pytest plugin emitted a deprecation warning. The 74 new tests
include a systematic check of 648 single-field substitutions in the offline
example. All five new live-check scenarios also passed controlled replay
with simulated responses. The subsequent Windows live run passed all eight checks. See README.md.
