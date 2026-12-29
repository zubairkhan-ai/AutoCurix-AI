# Phase 8B | Evidence-based recovery strategy selection

When a read fails, should the reviewer consider a particular correction, clarify the intent or investigate an earlier failure? Phase 8B answers that question using current evidence and local recovery history. It gives advice at the existing human review point. The original coordinator owns all tool calls, limits, approvals and final verification.

## Install over Phase 8A

Use the existing virtual environment. Download the ZIP into Downloads, leave it zipped and run it from the PhoenixAI project directory.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase8B.zip"
~~~

A clean update installs nine new project files and updates README.md and SHA256SUMS.txt. The installer verifies required files, stops on conflicting local changes and backs up replaced files in a sibling folder. Repeating the install is safe. The archive also contains a complete source directory for a separate clean copy. No new packages, database migration or changes to earlier Python files are required.

## Inspect the decisions

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
python PhoenixAI_8B_Demo.py --report "phase8b_$stamp.json" --html "phase8b_$stamp.html"
Start-Process ".\phase8b_$stamp.html"
~~~

The demo builds a temporary graph with 36 workflows using real local tools, scripted approvals and simulated busy reads. It shows 18 examples, including 16 proposal reviews. Seven proposals receive a recommendation and nine require inspection, clarification or investigation. A recommendation describes the evidence at review time. The outcome records what happened afterward. The demo does not populate the active graph.

- Compare **Data Science / first case**, **Four repeats / one context** and **Data Science / supported**. The target correction first needs manual inspection. Repeating the same evidence four times remains insufficient. A verified case with a dependent read supplies a second context. Later recommendations also require a match to the current context.
- In **Edit size vs citation count**, the smaller edit has fewer citations. Even with prior support, PhoenixAI asks the operator to clarify which phrase was intended.
- In **Four-domain sequence**, an inspected module precedes a document search, local ticket routing and classifier training. The first two corrections have unfamiliar downstream dependencies. Three separate fixture approvals and seven tool calls produce three verified local effects.
- In **Operator declined** and **Changed policy after advice**, a supported option remains in the review log. No revised call occurs. The current advice is to stop.
- **Conflicting retry evidence** contains a verified retry and an exhausted retry budget in earlier workflows. No additional retry is granted.

## Decision rules

The optional StrategyFlow extends the Phase 8A CausalFlow. A pending review has already passed the existing plan, read permission and ranking checks. The strategy observer never creates a new edit or substitutes a value from a past task.

1. Match the tool failure, original step ID, active contract, diagnosis, review digest, permitted field, renumbered remaining plan and protected inputs. Require an eligible read and an existing proof contract.
2. Reconstruct eligible alternatives using the versioned generator. Apply the same local condition to the original input and each alternative. Verify cost, edit distance and supporting lines. The comparison is a preflight check. Phase 8A can establish a local effect only after the actual workflow verifies.
3. Compare earlier workflows using the exact Phase 7C group, including domain, capability, version, contract, diagnosis and strategy. Recheck the snapshot identity. A changed or corrupt snapshot cannot support a recommendation. Earlier workflow outcomes show associations. They cannot establish the effect of this particular value.
4. Retain vetoes from earlier failures, contradictory diagnoses and incomplete verification, even when a smaller window excludes them. Use the existing 7C threshold of four resolved workflows, a Wilson lower score of at least 0.50 and two verified contexts. The score summarizes evidence strength and carries no forecast of success.
5. Require at least one earlier verified instance with the current redacted facts and downstream contracts. These facts can coincide across different inputs. They establish a context match only. A unique option must do at least as well on every comparison axis and better on at least one axis versus each rival. Ties, tradeoffs and multiple attempts prevent endorsement.
6. Present the strategy and option number for separate review. Never send a ticket, edit a file, execute supplied Python, grant a retry or resume the workflow on the basis of a recommendation.

| Domain | Local condition | Reviewer checks |
|---|---|---|
| Data Science | Target exists in the same header for classification, regression, preprocessing or AutoML | Confirm the intended target column |
| Software Engineering | Bounded inline source parses with the same static parser | Inspect expression semantics. Broken modules require manual review |
| Research Assistant | Literal matches on the protected document and citations can be reconstructed | Compare exact wording and supporting lines |
| Business Automation | Exact key exists and a local route can be reconstructed | Confirm the policy category and queue. Dispatch stays disabled |

The observer adds bounded local evidence reads, graph checks and comparison time. Existing execution limits still apply. Use a new flow for each workflow. No extra model prompts or tool dispatches are needed for advice.

## Run a real supervised example

In a separate PowerShell terminal, activate the current environment and start from the project directory. Keep local Ollama running. This example uses a separate workspace with a sample dataset.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
$env:PHOENIX_MODEL = "qwen2.5:3b"
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$env:PHOENIX_WORKSPACE = Join-Path $PWD "practice8b_$stamp"
New-Item -ItemType Directory -Path "$env:PHOENIX_WORKSPACE\datasets" | Out-Null
Copy-Item .\examples\customers.csv "$env:PHOENIX_WORKSPACE\datasets\customers.csv"
$objective = "Train a classifier on customers.csv with target Purchased"
$planFile = "practice_plan_$stamp.json"
python -m phoenix.domains "$objective" --save-plan "$planFile"
~~~

Read the preview. Expect exactly one train_classifier read with capitalized Purchased, while the example header is lowercase. Stop if the plan differs. If you approve this exact plan, enter the displayed plan_sha256.

~~~powershell
$digest = Read-Host "Reviewed plan_sha256"
python -m phoenix.strategy_selection "$objective" --plan-file "$planFile" --expected-sha256 "$digest" --execute --report "case_$stamp.json" --html "case_$stamp.html"
~~~

On a fresh history the normal route is inspect_candidate. Check the proposed old and new values and the remaining plan independently. Only enter review_sha256 to approve that exact revision. Blank input or a mismatched token declines. The existing supervised flow allows a human to decide when the advisor withholds endorsement. An expired budget, changed input or invalid plan still stops execution.

The private terminal preview and saved plan contain real values. The JSON and HTML omit argument values, raw documents, code, approval tokens and plan digests. Treat incident IDs, evidence references and graph identifiers as operational data. Use new output files outside the active workspace. Only the original redacted graph records persist. The exported report keeps the sequence of recommendations for this session. The practice files remain on disk when you close the terminal.

For multiple tasks use --review-dependencies only after checking their order. The defaults remain one reviewed revision, 12 calls, 300 seconds, no retry permission and a window of 128 workflows. The existing switches --max-replans, --max-calls, --max-seconds, --retry-step, --max-retries and --memory are available. A smaller --window cannot erase old negative evidence. CLI exit codes are 0 for a verified workflow with available reporting, 1 for a blocked preview, 2 for a usage error or unverified result, and 3 for an export error or unavailable advice on a verified run. Inspect the result before considering a repeat.

## Integration contract

~~~python
from phoenix.strategy_selection import StrategyFlow

flow = StrategyFlow(config, max_replans=1)
result = flow.start(plan, objective=objective, approval=approval)
if result["status"] == "review_required":
    guidance = result["strategy_selection"]["advice"]
    # Display guidance alongside the original private review.
    # Retain this flow for a separate human decision.
~~~

Use flow.decline() on refusal or flow.resume(reviewed_sha256=reviewed_digest) only after explicit approval. A blocked call can have no strategy report. The advice field contains the current route and an optional recommendation. Reviews preserve detached, pre-decision snapshots. Outcomes link incident IDs to the 8A assessment. A completed or stopped workflow has no active recommendation. Decisions cannot be imported as approvals.

## Verify

~~~powershell
python -m pytest tests/test_strategy_selection.py -q --tb=short
python checks/verify_phase8b.py
~~~

For complete live verification, keep Ollama running with qwen2.5:3b installed.

~~~powershell
python checks/verify_phase8b.py --live
~~~

The runner invokes the 8A regression and live gates first. Seven additional checks use Qwen to select real plans, then test the evidence and supervisor on isolated inputs. Combined cases specify the order of individually validated choices. Any failing group stops the runner. The archive's verification folder separates offline results and explicit-task rehearsals from live verification.
