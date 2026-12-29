# PhoenixAI 8D | Recovery alternatives

Which changes address the observed failure, and which would change the evidence a user sees? The optional AlternativeFlow generates local drafts, checks the unchanged condition and each eligible revision, and compares the results before the operator decides. It follows the existing supervised 8B path. The separate 8C preapproval workflow keeps its existing behavior.

## Install over 8C

Keep your current virtual environment and download the ZIP into Downloads. Leave it zipped.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase8D.zip"
~~~

The installer checks the required 8C files, refuses conflicting changes, backs up replaced files in a sibling directory and verifies installed bytes. Caught write errors trigger rollback. A clean upgrade adds nine files and replaces README.md and SHA256SUMS.txt. It leaves earlier Python files and active history in place. No new dependency or database migration is required. The ZIP contains a complete clean source tree and a separate verification directory.

## Run the comparison

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
python PhoenixAI_8D_Demo.py --report "phase8d_$stamp.json" --html "phase8d_$stamp.html"
Start-Process ".\phase8d_$stamp.html"
~~~

The demo uses real tools with temporary inputs, a temporary graph and scripted operator decisions. It shows 14 cases and 18 options. Three comparisons require clarification. Eight approved changes have verified local effects. Those effects include three separate corrections in the four-domain workflow. The supporting history created in the demo is discarded at exit. The two requested reports remain on disk.

| Inspect this case | What to look for |
|---|---|
| Different lines / declined | Two phrases have different source lines. A smaller edit alone cannot decide which wording matters. |
| Same lines plus one | The shorter edit retains the competing phrase's matching line and covers an additional line. The operator still reviews the original offer. |
| Tied phrases / no approval | The original ranker stopped. The report explains both alternatives without reopening the workflow. |
| Four domains / separate reviews | Static inspection, local document search, local routing and training use three separate approvals, seven calls and three reused proofs. |
| History supports review | Earlier verified cases support a strategy. The operator can decline it. |
| Changed input after comparison | Changing policy bytes invalidates the original offer at continuation. No revised call runs. |
| Existing target / one class | Finding a column is insufficient when the classifier has only one observed label. The demo declines the original proposal. |

## How to interpret a comparison

The comparator runs inside one trusted workflow. It does not accept a graph export, report or LLM answer as a checkpoint. A versioned rule regenerates up to three distinct values from the current evidence. They must match the observed draft, ranked options and active contract. Each feasible edit changes one argument and its own objective span. The full revised plan and renumbered suffix must validate. The comparator rechecks earlier proofs, remaining read permissions, available budget and input identities. It performs local reads and computation without invoking a tool, fitting an extra model, sending a ticket, executing supplied code or writing to the graph. The original workflow can still run tools and record its normal outcomes.

| Enrolled read | Additional local check | What still needs verification |
|---|---|---|
| Data Science · train_classifier | Check the exact header and count nonempty distinct labels. Fewer than two labels rejects the draft. | Target meaning, split feasibility and classification holdout |
| Software Engineering · check_python_syntax | Confirm that only closing delimiters were appended. Parse the text and count statements. | Intended expression and the syntax-tree proof. Broken files remain manual. |
| Research Assistant · search_document | Reconstruct exact matching line sets and bounded citations for each observed phrase. | Intended wording, document relevance and the final citation proof |
| Business Automation · route_ticket | Reconstruct a local policy match, queue and response window with dispatch disabled. | Intended category and the final local policy proof |

The unchanged input is the control. A feasible edit changes the original local condition from failing to passing on the same observed evidence. This does not establish end-to-end success. Rejected options stay excluded. If the comparison itself fails, its result is withheld and the existing supervised review remains separate.

For feasible alternatives A and B, A dominates B only if A requires no more planned calls, uses no more character edits, covers every matching line of B and improves at least one dimension. For non-document tools both line sets are empty. Matching lines are counted across the bounded source, even when the returned citations are capped. A strict subset cannot win by edit distance alone. The frontier contains every option that no other option dominates. It can contain multiple options. A lower option number cannot break a tie.

Historical evidence applies to the registered strategy, never to a particular literal. The original 8B checks retain conflicts and compare earlier verified contexts for the same contract. A closed tie does not consult history after committing itself. A unique feasible option is marked supported for review only if it matches the existing offer and 8B recommends review. A later verified local effect requires the original execution audit and 8A paired check. Earlier steps in an incomplete chain remain unverified at workflow level.

## Review a saved plan

Use the original objective and plan digest that you checked. For a separate practice workspace, open a new PowerShell terminal in the project and activate the virtual environment. Keep local Ollama running for the planning step.

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_WORKSPACE = Join-Path $PWD "practice8d_$stamp"
New-Item -ItemType Directory -Path "$env:PHOENIX_WORKSPACE\documents" | Out-Null
Set-Content -Encoding ASCII -Path "$env:PHOENIX_WORKSPACE\documents\playbook.md" -Value @("Payment  terms","Payment   terms")
$goal = "Search document playbook.md for payment terms"
$plan = "plan8d_$stamp.json"
python -m phoenix.domains "$goal" --save-plan "$plan"
~~~

Verify the preview contains exactly one search_document read of playbook.md for the single-space phrase payment terms. If correct, supply the displayed plan_sha256 as the initial approval.

~~~powershell
$digest = Read-Host "Reviewed plan_sha256"
python -m phoenix.recovery_alternatives "$goal" --execute --plan-file "$plan" --expected-sha256 "$digest" --report "decision_$stamp.json" --html "decision_$stamp.html"
~~~

The terminal shows local_options with private replacement values and draft objectives. Only the existing review_sha256 can approve the original offered continuation. Press Enter to decline. A different choice requires a new plan, independent validation and fresh approval. Recheck its full scope because starting another workflow can repeat earlier steps. A tie that already stopped has no approval prompt. Close the practice terminal to discard its environment changes.

**Scope and limits.** The new comparison is advisory. It cannot veto the human's original 8B approval or silently change 8C policy. Decline an unsuitable offer. A displayed comparison describes the inputs at review time. Inspect the final outcome after approval. A changed input, expired execution budget or rejected proof can still stop the original workflow. Local inspection costs time and can consume the existing wall-clock budget. The demonstration does not confer permission or prepopulate production history.

The complete in-process result, terminal, saved plans and local_options can contain sensitive inputs. Export only the alternatives section. The CLI writes fresh JSON and offline HTML outside the active workspace. These omit source text, paths, replacement values, approval digests and exact citation lines. Counts, domains, proof types and outcome summaries remain operational information.

## Verification

~~~powershell
python -m pytest tests/test_recovery_alternatives.py -q --tb=short
python checks/verify_phase8d.py
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python checks/verify_phase8d.py --live
~~~

The live command runs the entire previous verification chain first and stops on failure. Seven new live cases use Qwen-generated plans, temporary inputs and isolated fixture approvals. They cover all four domains, a combined chain, a changed routing policy and distinct citation sets. Live software coverage checks the manual stop on a broken module. The positive inline syntax case is covered offline. The combined live suites collect 98 tests in addition to the 36 understanding cases and the regression suite. Offline rehearsal with explicit tasks cannot verify model planning.
