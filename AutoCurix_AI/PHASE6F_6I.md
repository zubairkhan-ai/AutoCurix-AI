# PhoenixAI 6F–6I | Reviewed recovery across four domains

One installer adds strategy selection, bounded replanning, final verification
and a paired experiment. The existing tool contracts, model prompts,
approval rules and commands remain unchanged. The new workflow is opt-in.

## Install over the verified 6E project

Keep the ZIP in Downloads. In the activated Python environment run the following.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase6F_6I.zip"
~~~

The installer checks the eight additions and two updated files before writing.
It backs up README.md and SHA256SUMS.txt beside the project, checks each
installed file and rolls back caught write failures. A local conflict stops
installation. Repeating an unchanged installation is safe. Keep backups.
The ZIP also contains a full PhoenixAI folder for a **separate** clean copy
and a verification folder with the offline results. There is no need to
merge that folder with an existing project. No new packages are required.

## Reproduce the experiment

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$file = "phase6i_$stamp.json"
python PhoenixAI_6F_6I_Demo.py --repeat 3 --report $file
$run = Get-Content -Raw $file | ConvertFrom-Json
$run.metrics
$run.pairs | Select-Object -First 12 | Format-Table case, reason, calls, retries, replans
$chain = $run.pairs | Where-Object case -eq "four_domains" | Select-Object -First 1
$chain.audit.checks | Format-Table step_id, proof, corrected, status
$chain.rankings[0].options | Format-Table option, status, rank, edit_distance, supporting_lines
~~~

Use a new report path for each run. Every pair creates two isolated workspaces
with identical input fixtures. Each control receives the same validated plan
with the original approvals and no permission to retry or revise. The second
arm uses the reviewed flow. The demo uses explicit tasks and separate fixture
approvals. It simulates only the busy reads. No ticket leaves the workspace.

## 6F · Validate and rank available strategies

After an authorized failure, the flow records the 6B evidence, checks 6C
hypotheses, requires a 6D confirmation and takes the corresponding 6E options
from this in-memory session. The adapter key includes domain, capability and
contract version. An imported report cannot be used to request execution.

For each option PhoenixAI regenerates the candidate against current evidence,
checks the independent domain preconditions, and asks the original 6A proposal
validator to build both the full revision and its remaining read plan. It
rejects stale inputs, ambiguous replacements, changes to other arguments,
unsupported writes and insufficient budgets. All options for a single failure
share the same risk class. It ranks feasible options by fewer remaining tool
calls, then fewer character edits, then more matching citation lines. Tied
leaders cause an explicit stop. The rank is an ordering, never a probability.
Optional 5C history reports earlier verified corrections for this field. It
cannot identify the correct current value or grant permission.

| Domain | Correctable case | Evidence needed at the end |
| --- | --- | --- |
| Data Science | Unique column after case and whitespace comparison | Original file identity, actual target, verified preprocessing, classification, regression or AutoML output |
| Software Engineering | Close delimiters in an inline expression after parser and tokenizer agreement | Fresh syntax tree and node count. A broken source file remains manual review only |
| Research Assistant | An observed literal phrase with a spacing or normalization difference | Reconstructed line numbers and quotes from unchanged document bytes |
| Business Automation | Unique policy category that differs by a hyphen or underscore | Ticket ID, category, queue and response time match the policy. Dispatch remains false |

In the research fixture the first option adds two spaces. The second adds
one. Both match one line, so the second ranks first. In the ambiguity fixture
two different phrases need the same edit count and have equal support. The
system stops without selecting either one.

## 6G · Bound the repair loop

1. Validate the independently supplied objective, plan digest, dependency
   review and any original write grants using the existing execution engine.
2. Stop on the first unsuccessful step. A coherent temporary failure may retry
   only a named, repeatable read with an explicit grant. A persistent or
   unclassified error never receives extra retry authority.
3. For a confirmed input correction, preview one literal change, the complete
   revised plan, the remaining read plan, the ID mapping and retained proofs.
   Recheck the original contract, dependencies and evidence for every revision.
4. Pause for the exact new review digest. Declining, closing the terminal or
   submitting the previous digest cannot dispatch the revision. A digest binds
   a decision to a particular pending review. The decision comes from the
   trusted operator, so protect access to the terminal.
5. After approval recheck the elapsed time and protected files. Reuse only
   locally verified artifacts, and execute the remaining reads in order.
   Previously completed writes are never repeated. Recheck protected inputs at
   dispatch, retry and verification boundaries.
6. A different later failure may receive its own review up to the limit.
   A repeated correction to the same step, missing proof, changed input,
   unresolved review or exhausted limit stops the workflow.

The default is one reviewed revision. The supported range is zero to three.
The default budget covers 12 tool calls and 300 seconds including review time.
Retries are off by default. Explicitly named reads can share one to three
extra attempts within the same total call budget. Any remaining retry scope
must be reviewed with the new plan. These limits apply across segments. Time
checks occur at workflow boundaries and do not interrupt a running tool.
File checks compare observations at those boundaries. Use a trusted local
workspace without concurrent writers. A stop preserves already completed work.

## 6H · Verify the complete result

A successful tool response is only an intermediate result. The final check
reconstructs each approved one-field change, validates revision digests,
checks every failed boundary and skipped descendant, matches segment IDs and
retry grants, reconciles call counts and verifies the final dependency order.
It reruns trusted outcome checkers on the returned results with the full
plan's typed arguments. It rereads protected inputs and compares the proofs
without dispatching the tools again. Use the top-level verified flag to decide
whether the workflow passed. The individual runs are historical records.

Optional memory can record a pending failure. It links a positive correction
only after final verification of a single reviewed field change without mixed
retry evidence. Multi-change success remains visible in the audit without
attributing that success to any single correction. A prior success never
authorizes another run. There is no automatic editing of source files, sending
of tickets, model fine-tuning or relaxation of write permissions.

## 6I · Measure recovery and safe stops

The control and reviewed arms run in that order. Each repetition has six
recoverable cases, five safety controls and one healthy control. A safety
control only passes when the expected stop reason and call count both match.
The optional report stores timings in milliseconds, tool calls, retries,
approved revision counts, redacted evidence and per-step checks. Event
references are relative to the evidence object for that pair. Local elapsed
times include verification and simulated retry waits. They exclude planning
and real human decision time. The experiment measures this fixed set of cases.
Repeated fixtures are not independent examples of general model accuracy.

| Offline outcome | Three repetitions |
| --- | --- |
| Paired comparisons | 36 |
| Recoverable inputs completed with recovery disabled | 0 of 18 |
| Recoverable inputs with verified recovery | 18 of 18 |
| Required stops | 15 of 15 |
| Healthy controls completed | 3 of 3 |
| Old approval attempts refused | 27 |
| Additional tool calls across all pairs | 33 |

The cross-domain case inspects a module once, corrects a phrase, corrects a
local routing category and finally corrects a training target. Each repair
gets a new fixture approval. Four verified steps take seven total calls.
Three prior artifacts are reused before the last dispatch.

## Use the opt-in workflow outside the experiment

Preview a request through the existing Ollama command. For example, with
playbook.md available in the configured documents directory, try the following.

~~~powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$request = "Search document playbook.md for payment terms"
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$plan = "plan_$stamp.json"
python -m phoenix.domains $request --save-plan $plan
~~~

Inspect the validated plan. If it is appropriate, use the displayed
plan_sha256 and the original request for the next command.

~~~powershell
$digest = Read-Host "Reviewed original plan_sha256"
python -m phoenix.recovery_flow $request --execute --plan-file $plan --expected-sha256 $digest --max-replans 1 --report "audit_$stamp.json"
~~~

An exact phrase may succeed immediately. A normalized match can trigger a
review. An unrelated document must lead to a stop. Inspect the proposed
change, residual scope and budgets. Paste the new review_sha256 only if
you intend to authorize the displayed revision. Press Enter to decline.
The terminal displays private plan values and tool results. The report
omits raw results, replacement values and approval digests. Choose a new
JSON filename outside the configured workspace.

Use --review-dependencies only for a reviewed dependency order. The original
plan still needs --approve-step for each required write. Use --retry-step
with an exact original read ID and --max-retries for an approved transient
retry. Enable 5C storage with --memory. For access from Python use
phoenix.recovery_flow.RecoveryFlow.start and resume in one process.
A stopped session cannot resume from a saved JSON file.

## Verification

~~~powershell
python -m pytest tests/test_recovery_flow.py -q --tb=short
python checks/verify_phase6i.py
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python checks/verify_phase6i.py --live
~~~

The last command includes the regression suite and the full existing chain
through 6E. It stops on failure. Five additional tests then obtain plans from
Qwen. Four compare matched and unmatched local evidence. The fifth combines
four live selections in an explicit host-defined order. Only fixtures grant
the approvals in those tests.

Linux, Python 3.12.16, offline build verification yielded 1,394 passing tests
on 6E and 1,469 passing tests after this update, including 75 new tests.
The live integration test was skipped. The same third-party anyio pytest
deprecation warning appeared in both runs. The five new fixture paths also
ran with explicit plans. Ollama was unavailable on the build host.
Live verification on the target installation is still required.
