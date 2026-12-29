# Phase 6E | Dynamic recovery strategy generation

PhoenixAI can now show specific changes that a reviewer may consider after
a confirmed failure. Suggestions use the observed inputs of the current run.
The model still plans the original request. The generator runs locally with
no additional model or tool calls. It has no authority to retry a step,
change a plan, write source code, dispatch a ticket or approve a repair.

## Install over Phase 6D

Use the activated project environment. Leave the Changes ZIP in Downloads.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase6E_Changes.zip"
~~~

The installer adds eight files, updates the command line in phoenix/domains.py
and refreshes README.md and SHA256SUMS.txt. It checks the affected file hashes,
backs up existing files beside the project, refuses conflicting edits and
rolls back caught write failures. Repeating the installer is safe.
Use the Full ZIP in a separate folder for a clean copy. There are no new dependencies.

## Try it with temporary data

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$file = "phase6e_evidence_$stamp.json"
python PhoenixAI_6E_Demo.py --report $file
$demo = Get-Content -Raw $file | ConvertFrom-Json
$demo.scenarios | Format-Table reviewed_fixture_verified, prior_proofs_reused, verified_reads
$demo.scenarios[3].suggestions.incidents[0].review_context
~~~

The demo prints fixture values and saves a redacted report. It creates real
local failures, uses five generated options across four domains and selects
four of them under separate fixture approvals. The fifth scenario deliberately
has no supported edit. It also tries the old approval before approving each
revised plan and checks that the old approval is refused.

| Scenario | Evidence and generated option | Outcome to check |
| --- | --- | --- |
| Data Science | The header differs only in case. Offer its original spelling. | A separately reviewed classifier run verifies. |
| Software Engineering | Two nested delimiters are open. Offer the syntactically complete snippet. | The syntax verifier checks the snippet without running it. |
| Research Assistant | Two different spacing variants exist in the failed document. | A reviewer chooses one of two exact phrases and gets a verified citation. |
| Four-domain workflow | A business policy key differs from the category by a separator. | Recheck module and search proofs, verify local routing and train the classifier. No ticket is sent. |
| Insufficient evidence | The requested topic has no matching phrase. | No replacement is generated. |

## Use it with a real workflow

The two optional flags belong on an existing, approved phoenix.domains execution.
The original behavior is unchanged when both flags are absent.

- `--show-strategies` prints local values on standard error before an optional
  repair prompt. These values may include source snippets, column names, policy
  keys or exact document phrases. Keep that terminal output private.
- `--strategies-file` saves a separate JSON report without replacement values.
  The report preserves evidence references, status, action, review scope and
  expected checks. Use it with `--evidence-file` and `--diagnosis-file` to keep
  the matching timeline and diagnosis. Use distinct fresh destinations outside
  the configured workspace. Standard workflow output retains its normal contents.
- `--repair` enables the existing manual review. Enter a replacement only
  after checking it, inspect the revised plan and separately approve its
  digest if appropriate. A blank response declines the correction.

An example for an existing local document follows. First review the saved plan,
including the exact file and query. The second command executes that reviewed
read. Replace the illustrative request with one that suits your workspace.

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$request = "Search document playbook.md for payment terms"
$plan = "plan_$stamp.json"
python -m phoenix.domains $request --save-plan $plan
~~~

~~~powershell
$digest = Read-Host "Paste the plan_sha256 you reviewed"
python -m phoenix.domains $request --plan-file $plan --expected-sha256 $digest --execute --show-strategies --strategies-file "options_$stamp.json" --evidence-file "events_$stamp.json" --diagnosis-file "diagnosis_$stamp.json" --repair
~~~

A successful search needs no suggestion. A literal miss can produce options
when the approved text contains a spacing or Unicode variant. Other requests
may still require their usual approval flags. A failed tool retains its normal
exit status if you decline a correction. Report generation never repeats a call.

## What qualifies

The session validates a 6B timeline and regenerates 6C hypotheses and the 6D
diagnosis. An option needs a current, confirmed local observation, matching
domain, capability, contract version, failure code and field. Argument changes
also require an active correction offer. Suggestions are proposals, not
guarantees of success. The separate repair layer checks the revised plan,
available budget, proof reuse and user approval again.

- Target corrections use a single observed header under case and whitespace
  normalization. Classifier, regressor, preprocessing and AutoML reads are
  supported. Ambiguous and possibly truncated observations are withheld.
- Ticket category corrections require exactly one observed policy key under
  hyphen and underscore comparison. The local routing operation sends nothing.
- Python suggestions use lexical nesting and a static parse. At most eight
  missing closers can be appended. Inline edits must be single-line printable
  text within the correction limit. Module inspection can give a line and
  suffix for manual review only. It never replaces the module filename.
- Document options are exact printable substrings of the failed read with
  matching whole whitespace-delimited words after normalization. The bound is
  three distinct variants per step. More than three causes abstention. The
  search respects the 6D analysis bounds and the 160-character query limit.
- Suggestions are unranked. Conflicting evidence, ambiguous causes, permission
  failures, exhausted budgets and transient retries cannot create a new
  executable action. Existing retry and memory rules are unchanged.

## Developer integration

Create one `phoenix.recovery_strategies.StrategySession(config)` per sequential
workflow. Use its `service` with the existing `domains.repair_session`. Pass
trusted coordinator events to `record(phase, result, plan)` in order. Call
`strategies()` for a detached redacted report and
`strategies(include_values=True)` immediately after an execution for local review.
Only the current execution retains proposed values. Recording another event
withdraws them. A verified continuation marks the original failure resolved.
The file saved after review describes that final state.

The original evidence and diagnosis reports omit private inputs. They cannot
reconstruct concrete edits offline. A saved JSON file cannot grant permissions
or inject a replacement. The optional observer uses the same text read by the
operation and never reopens a path to generate advice. A proposal reflects the
observed snapshot. Reviewers must check current conditions if inputs have changed.
Trusted generators are registered by version in phoenix/strategy_rules.py.

## Verification

~~~powershell
python -m pytest tests/test_recovery_strategies.py -q
python checks/verify_phase6e.py
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python checks/verify_phase6e.py --live
~~~

The live runner calls the full 6D verifier first and stops on any failed gate.
It then runs five 6E tests. Four compare the same Qwen plan on workspaces with
different evidence. The fifth combines two Qwen-selected reads in a host-defined
order and checks that changed evidence blocks a repair.

The build host used Linux and Python 3.12.16. Offline baseline was 1294 passed
and one skipped. The 6E regression suite passed 1394 tests including 100 new
tests, with one skipped live integration test. The same third-party anyio pytest
deprecation warning appeared in both runs. The five new live fixtures were
also exercised locally with explicit plans. Ollama was unavailable on the build
host. The live result must be checked separately.
