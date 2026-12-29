# Phase 6D | Evidence-based root-cause diagnosis

PhoenixAI now checks an explanation against observations from the same failure.
It keeps the observed symptom, the possible explanation, the test, the verdict
and the affected dependencies separate. A diagnosis grants no execution rights.
The module does not choose or apply repairs. Existing supervised repairs still
require their own approval.

## Upgrade from 6C

Keep the Changes ZIP in Downloads. Use the current project and active virtual environment.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase6D_Changes.zip"
~~~

The installer adds eight files. It updates two Python files, README.md and
SHA256SUMS.txt. It checks hashes, backs up files it replaces in a sibling
directory and stops on conflicting edits. It rolls back a caught write failure.
A second install is a no-op. Use the Full ZIP only for a separate clean copy.
Neither archive contains personal data, history or a virtual environment.
There are no new package dependencies.

## See the difference in one minute

~~~powershell
$report = "phase6d_$(Get-Date -Format yyyyMMdd_HHmmss_fff).json"
python PhoenixAI_6D_Demo.py --report $report
$result = Get-Content -Raw $report | ConvertFrom-Json
$result.summary
$result.incidents | Format-Table domain, code, status, diagnosis_confirmed
$result.incidents[3].assessments | Format-List key, verdict, checks
~~~

The demo uses real local operations, fixture approvals and temporary storage.
The first four failures have a specific observable explanation. The fifth is
deliberately inconclusive. Both search failures return QUERY_NOT_FOUND. Only
the first document contains the query after normalizing spacing. With the
second search the system cannot distinguish missing content from different
wording. No ticket leaves the process.

| Domain | Test on the observed input | Limit |
| --- | --- | --- |
| Data Science | Compare the absent requested target with the full bounded header under case and whitespace normalization | Ambiguous matches and possibly truncated headers cannot establish a unique difference |
| Software Engineering | Match the parser line with an unclosed delimiter in the token stream of a snippet or module | Other syntax errors remain unresolved. No code is executed |
| Research Assistant | Compare a failed literal search with normalized Unicode and whitespace within each line | No cross-line or semantic inference |
| Business Automation | Compare a missing category with policy keys under hyphen and underscore normalization | No guess about an intended queue or category |

A confirmed mechanism describes what happened to the observed input. It cannot
prove the user's intended target, the author of a change or a deeper cause outside
the recorded workflow. An exact match after a narrow transformation never replaces
an argument. The demo also checks that a reviewed category change succeeded with
identical policy bytes at both observations. The policy revision explanation is
then contradicted for those endpoints. If both the policy and field change, the
result is confounded. A verified retry does not by itself identify a lock holder.
The supervisor's retry cap is checked independently of the triggering tool failure.

## Check an existing 6B and 6C pair

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$history = "phase6b_evidence.json"
$prior = "phase6c_$stamp.json"
python -m phoenix.hypotheses $history --output $prior
python -m phoenix.root_cause $history --hypotheses $prior --output "diagnosis_$stamp.json"
~~~

Use a saved Phase 6B failure_evidence report, or create one with the 6B demo.
The optional --hypotheses file must match the regenerated 6C report using
the installed registry. Omitting it regenerates the candidates internally.
This offline command never runs tools or reads files named in a report.
An older report lacks private source text, policy keys and header values.
The standard 6B demo therefore yields four insufficient_evidence verdicts.
This is expected. Imported reports are checked for internal consistency.
The format does not authenticate their origin.

## Diagnose a real reviewed workflow

Append these options to the existing, reviewed phoenix.domains command that
would normally execute the saved plan. The two destinations must be distinct
new JSON files outside the configured workspace.

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
# Use your own reviewed request, saved plan path and approved digest.
python -m phoenix.domains "$request" --plan-file "$planFile" --expected-sha256 "$approvedDigest" --execute --evidence-file "events_$stamp.json" --diagnosis-file "diagnosis_$stamp.json"
~~~

Keep any required step approvals or dependency review flags for that plan.
Use --diagnosis-file alone when a separate 6B file is unnecessary. A preview
alone has no dispatched step to analyze. The exit code still reflects the
workflow result. A diagnostic report may exist for a failed workflow. Inspect
the original outcome before considering any new execution.

## Report and integration contract

- The report kind is root_cause_diagnosis, schema version 1. The top-level
  execution_authorized flag is always false. The summary counts incidents
  separately from events, failed attempts and downstream skips.
- Each incident has a status of confirmed, insufficient_evidence, confounded
  or conflicting_evidence. Only confirmed incidents have a non-null cause.
  Each assessment keeps its 6C key, possibility, next check, verdict and
  supporting or contrary observations. A supported explanation can remain
  inconclusive. No numerical confidence is invented.
- References point into the paired 6B record. A timeline check can be
  reproduced from that record. A local_check additionally uses the trusted
  in-process observation. Sensitive material is deliberately absent from the
  exported report, so offline replay cannot recover it.
- Use a fresh phoenix.diagnostic_session.DiagnosticSession per sequential
  workflow. Pass its service to the normal planner and coordinator. Call
  record(phase, result, plan) in workflow order and diagnose() to obtain the
  report. Only supply trusted coordinator outputs to record. Use
  RootCauseEngine.diagnose for saved reports.
- The optional local read observer sees the already loaded text on a failed
  operation. It stores the verdict and private comparison digests, never the
  text. Step and version checks precede attribution. The hook is opt-in.
  Documents above 262144 characters, lines above 1000 characters for normalized
  checks, and Python above 65536 characters can remain unresolved. No input
  is reopened. The original plan, permissions, retry policy and memory are
  unchanged. Standard CLI output retains its normal contents.
- Extensions use the 6C contract-scoped registration interface. New candidates
  without a discriminating check remain unresolved. No executable rule is
  accepted from a report or model response.

## Verification

~~~powershell
python -m pytest tests/test_root_cause.py -q
python checks/verify_phase6d.py
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python checks/verify_phase6d.py --live
~~~

The live command first runs every gate through Phase 6C. It then runs five
6D checks with Qwen2.5:3b through Ollama. Four compare the same planned
operation on two different inputs with identical failure codes. The fifth
checks a multi-domain plan and independently reviewed correction. These
checks use temporary data and fixture approvals.

Release verification used Python 3.12.16 on Linux. The unchanged 6C baseline
had 1214 passes and one disabled live integration test. The updated offline
suite had 1294 passes, including 80 new tests, one disabled live integration
test and the same third-party anyio pytest deprecation warning. The five
6D fixtures were also exercised using explicit plans offline. Live Ollama
verification remains separate and was unavailable on the build host.
