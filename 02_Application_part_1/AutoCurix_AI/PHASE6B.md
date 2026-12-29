# Phase 6B | Failure classification and contextual evidence

Phase 6B records the evidence PhoenixAI already observes during planning, supervised
execution, review and continuation. It can tell a failed read from an exhausted
retry budget, preserve the original failure after recovery and identify blocked
dependents. It does not diagnose new root causes, choose fixes, grant approvals
or change retry policy. The new report is optional.

## Install on the verified 6A.1 business fix

Keep the Changes ZIP in Downloads. With the existing virtual environment active,
run these commands from the same PowerShell terminal.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase6B_Changes.zip"
~~~

Check the installer output before continuing. The installer checks the expected
files and hashes, makes a sibling backup of files it replaces, checks the
written bytes and rolls back on a caught update error. It stops on conflicting
local edits. It leaves your workspace, personal scripts and virtual environment
alone. The Full ZIP contains a clean project for a separate directory. Use one
installation method. Keep the original project and local history when upgrading.

## Run the isolated walkthrough

~~~powershell
$report = "phase6b_$(Get-Date -Format yyyyMMdd_HHmmss_fff).json"
python PhoenixAI_6B_Demo.py --report $report
$run = Get-Content -Raw $report | ConvertFrom-Json
$run.event_counts
$run.records | ForEach-Object { $_.events } | Format-Table step_id, category, code, attempt
$run.records[-1].steps | Format-Table original_step_id, step_id, verified
~~~

The demo uses temporary copies of local examples and fixture approvals. No
Ollama call is needed. It runs independent negative cases and one four-domain
workflow. The first three errors are deliberately introduced to check reporting.

| Domain | Observed failure | Evidence retained |
| --- | --- | --- |
| Data Science | Missing target | Column count and absence check |
| Software Engineering | Malformed Python | Syntax line number |
| Research Assistant | No matching passage | Zero matches |
| Business Automation | Unknown ticket category | Number of valid categories and absence check |

The workflow inspects a module, checks a handbook and tries local ticket routing.
A category error stops training. A separately reviewed correction reuses the two
verified inputs, reruns routing and trains the classifier. Nothing is sent.
The report should contain three input events and one syntax event, a downstream
skip in the failed run and a verified correction linked to that run.

## Capture a real workflow

Save evidence to a **new** JSON file outside the configured agent workspace.
Use separate files for preview and execution. The existing plan review and
approval process is unchanged. For example, with Qwen running and a local
module in the configured sources folder, preview the read first.

~~~powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$request = "Inspect module intake.py"
python -m phoenix.domains $request --save-plan inspect.json --evidence-file inspect_preview.json
~~~

Review the plan and the digest printed in the console. If you approve the
exact read, supply that digest. A missing module will give a real input failure.

~~~powershell
$digest = Read-Host "Enter the reviewed plan_sha256"
python -m phoenix.domains $request --plan-file inspect.json --expected-sha256 $digest --execute --evidence-file inspect_result.json
~~~

For eligible workflows, the existing `--repair` switch lets the operator review
one correction. The revised plan requires its own approval. The observer never
adds a retry, changes a field, contacts the model or invokes a capability.
It refuses existing, redirected and conflicting destinations before dispatch.
If saving fails after dispatch, the original CLI result and exit status stand.
Read the warning and consult the journal before considering any rerun.

## Read the report

- Schema version 1 uses `kind=failure_evidence`. The report grants no execution
  authority. A verified step can still belong to a failed workflow.
- `records` preserves phase order. A step reference such as
  `#/steps/0/prior_failures/0` points into the coordinator result for that
  run. A verification failure refers to the verifier verdict.
- `event_counts` counts observations, including repeated attempts and a separate
  terminal stop when present. It is not a count of independent root causes.
- `downstream` follows declared dependency edges transitively. `not_reached`
  means execution stopped earlier with no demonstrated dependency.
- `recovered_after_retry` requires a verified run after a transient failure.
  `verified_correction` links the earlier failed run, verified prefix and
  original step IDs to a successful continuation. A correction preview alone
  does not establish recovery.
- A trusted catalog and explicit rules determine which labels and numeric
  facts can appear. Unrecognized or contradictory tool evidence stays unknown.
  A mismatched plan, step binding or success record becomes incomplete.
  Some domain codes have only a category and stage. Large or truncated column
  lists cannot establish absence.
- Treat reports as local operational metadata. They include run IDs, capability
  names, step relationships, timings, budgets and selected counts. They omit
  raw argument values, error text, source code, document passages, ticket
  identifiers, plan digests and approvals. The existing console, saved plan and
  execution journal retain their own formats. Do not share those as redacted reports.

## Programmatic use

~~~python
from phoenix.evidence import EvidenceRecorder

recorder = EvidenceRecorder(service.executor.validator.registry)
recorder.record("preview", preview)
recorder.record("execution", result, preview["plan"])
report = recorder.snapshot()
~~~

Supply the actual validated plan and its matching coordinator result. In a
repair session also record `repair_preview` and `continuation`, passing the
reviewed remaining plan for the continuation. Record only trusted in-process
results. Digest matching catches mismatches and does not authenticate imported
logs. Use one recorder per workflow. Extra trusted adapters can register
`Rule` entries through `extra_rules` keyed by domain, name and contract version.
Existing built-in rules and transient handling cannot be overridden.

## Verification

~~~powershell
python -m pytest tests/test_failure_evidence.py -q --tb=short
python checks/verify_phase6b.py
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python checks/verify_phase6b.py --live
~~~

The full live command runs the earlier domain verification first. It then
checks four model-planned reads with deliberately faulty local inputs. Each
test checks the precise intended read before dispatch, then requires the
expected failure evidence. A failed model plan fails the check.

**Offline release tests, 23 December 2026** on Linux with Python 3.12.16 and
pytest 9.2.0. The original 6A.1 business-fix suite had 1,070 passes. The
updated suite had 1,134 passes including 64 new cases. Both runs skipped the
Ollama smoke test and reported one third-party anyio deprecation warning.
The 5C, 6A, multi-domain and 6B demos passed. All four new fixture paths were
exercised with explicit tasks offline. Live Qwen results for 6B remain pending.
