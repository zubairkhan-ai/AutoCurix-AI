# Phase 6C | Root-cause hypotheses

PhoenixAI can now explain which causes are consistent with a recorded failure
and what to check to tell them apart. This is an optional analysis step. It
reads a Phase 6B report, uses the registered capability contracts and returns
an advisory JSON document. It performs no tool calls, approvals, retries,
edits, model calls or memory updates.

## Install on an existing Phase 6B project

Keep the Changes ZIP in Downloads. In the activated PowerShell environment run
the installer from the project that contains the `phoenix`, `tests` and
`checks` folders.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase6C_Changes.zip"
~~~

The installer checks file hashes, backs up changed files in a sibling folder
and stops on conflicts. A caught write failure triggers rollback. It adds eight
files and replaces only README.md and SHA256SUMS.txt. All prior Python files
are retained. Use the Full ZIP in a separate folder for a clean installation.
It does not contain your personal workspace, virtual environment or run history.

## Analyze your existing report

Use an evidence report from the 6B demo or the `--evidence-file` option of
`python -m phoenix.domains`. The report from the understanding gate has a
different purpose and schema.

~~~powershell
$out = "phase6c_$(Get-Date -Format yyyyMMdd_HHmmss_fff).json"
python -m phoenix.hypotheses phase6b_evidence.json --output $out
$result = Get-Content -Raw $out | ConvertFrom-Json
$result.summary
$result.incidents | Format-Table domain, code, occurrences, follow_up
$result.incidents | ForEach-Object {
    Write-Host $_.code
    $_.candidates | Format-List possibility, check
}
~~~

Omit `--output` to print the report without saving it. The output must use a
new JSON filename outside the configured agent workspace. No existing file is
overwritten. A malformed or contradictory input returns a nonzero exit status.
An internally consistent report with insufficient evidence can be analyzed
successfully and yield no candidates.

## Run the practical demo

~~~powershell
python PhoenixAI_6C_Demo.py
~~~

The demo runs the original 6B exercise with temporary files, fixture approvals
and real local tools, then analyzes the resulting observations. It covers all
four domains. The optional `--report` flag saves the hypotheses. Use the
previous section to analyze a saved report without repeating the exercise.

| Domain | Observation | What to distinguish |
| --- | --- | --- |
| Data Science | Target missing from the observed columns | Label difference, input revision or a possible delimiter problem if only one column was read |
| Software Engineering | Python parser reported a source line | Incomplete expression, snippet boundaries or module compatibility |
| Research Assistant | Zero matching lines | Different wording or document scope |
| Business Automation | Category absent from the loaded rules | Typo, alias or policy coverage, with follow-up evidence if a reviewed correction succeeded |

In the demo, ticket routing blocks training. A separate 6B review corrects the
category and verifies the remaining steps. 6C records the later success against
the original incident. A successful correction alone cannot prove why the
first attempt failed. Check for concurrent changes before reaching a diagnosis.

## Read the output

- Each entry in `incidents` describes an observation or a supervisory stop.
  Its `evidence_refs` and `context_refs` are JSON pointers into the original
  Phase 6B document. Preserve the original document alongside the output.
- Candidates contain a stable key, a possible explanation and a check that
  can distinguish alternatives. The order is descriptive. No confidence
  percentage or root-cause confirmation is implied.
- Consecutive transient events with the same I/O condition on the same step
  share one entry. Every attempt retains its reference. Different conditions,
  steps and runs remain separate. A budget stop has its own entry.
- `downstream_skips` lists dependents that could not run. Independent skipped
  work is excluded. `step_verified_after_retry` describes one step even if a
  later operation failed. `verified_correction` requires a linked successful
  continuation, a matching remaining sequence and a verified reused prefix.
- The analyzer abstains with `insufficient_evidence` for unknown observations
  and cases without a supported explanation. Healthy runs add no incidents.
  Both `diagnosis_confirmed` and `execution_authorized` are always false.
- Local rules use normalized fields, attempts, outcomes and verified follow-up
  records. Free text and unrecognized extras do not become explanations.
  Validating structure and consistency does not authenticate an edited report.
  The reader accepts schema version 1, at most 2,000,000 bytes per input file
  and at most 128 phase records. Keep operational metadata private.

## Integration for developers

~~~python
from phoenix.hypotheses import HypothesisEngine

engine = HypothesisEngine(service.executor.validator.registry)
report = engine.generate(recorder.snapshot())
~~~

Use a trusted registry matching the evidence. New capabilities can supply
`extensions` keyed by `(domain, capability, version)`, then failure code. Each
entry pairs the Phase 6B `Rule` with one to three trusted `Candidate` objects.
Use a distinct extension code and the same rule in the 6B recorder. See the
inventory adapter test in `tests/test_hypotheses.py`. The extension hook only
adds explanations and cannot replace built-in rules. Domain-specific wording
lives in `phoenix/hypothesis_rules.py`. Contract checks and timeline validation
are in `phoenix/hypothesis_input.py`.

## Verification

~~~powershell
python -m pytest tests/test_hypotheses.py -q --tb=short
python checks/verify_phase6c.py
~~~

For the complete live run with Ollama running, use the existing model.

~~~powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python checks/verify_phase6c.py --live
~~~

The live command runs every prior gate first. Four new checks use each Qwen
plan in two isolated workspaces. Only the faulty workspace should yield a
failure hypothesis. A fifth check follows a separately reviewed cross-domain
correction. The model handles the natural-language planning. Hypothesis
generation is deterministic, so the same evidence produces the same output.

### Release checks on 23 December 2026

Linux, Python 3.12.16, pytest 9.2.0. The original 6B suite passed 1,134 tests
offline. The updated suite passed 1,214 including all 80 new tests. Both runs
skipped the Ollama smoke test and reported a third-party anyio deprecation
warning. The saved 6B demo report yielded four incidents, with one linked
verified correction. The five new live test scenarios were exercised offline
using explicit tasks. Live Qwen verification of this release is pending.
