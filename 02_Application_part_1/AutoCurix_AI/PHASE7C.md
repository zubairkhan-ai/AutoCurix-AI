# Phase 7C | Knowledge graph consolidation and reliability

PhoenixAI now checks whether recovery history is consistent, current and varied enough to help a reviewer. The audit works with the existing 7A SQLite graph and 7B comparisons. Every previously shipped Python file is unchanged. The new observer is optional. Decisions, approval tokens, tool calls, retry budgets, graph retention and the Qwen prompts still belong to the existing system.

## Install and verify

Use the activated virtual environment in the existing 7B project. Download the ZIP into Downloads. Running it applies only the update files. The installer checks the 7B dependencies, backs up the replaced README and checksum manifest beside the project, and refuses conflicting edits. The archive also includes a clean source tree for a separate installation. No new package is required.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase7C.zip"
~~~

Run the isolated demo. Use a fresh timestamp for each report.

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
python PhoenixAI_7C_Demo.py --report "phase7c_$stamp.json" --html "phase7c_$stamp.html"
Start-Process ".\phase7c_$stamp.html"
~~~

For a fast offline check, run the first command below. For full verification, keep Ollama running with qwen2.5:3b installed and use the second command. It includes the regression tests, all prior live gates and six new live checks.

~~~powershell
python -m pytest tests/test_graph_consolidation.py -q --tb=short
python checks/verify_phase7c.py --live
~~~

Use python checks/verify_phase7c.py without the live switch to run the entire offline regression suite. Results for the packaged source and a sample audit are in the ZIP's verification folder. The local run is the authority for your model and filesystem.

## Read the experiment

The demo uses real local tools and verifiers, fixture approvals and simulated busy reads. The temporary database disappears afterward. No ticket is sent. The experiment covers 26 workflows with 30 incidents, 17 patterns and 13 repeat observations. Only one group meets the new quality criteria in this particular history.

| Domain | Experiment | What to inspect |
|---|---|---|
| Data Science | Repeated corrections of a classifier target | The same three-column context repeats. Real holdout proofs are retained, with limited variety. |
| Software Engineering | Inline delimiter repairs and controlled busy reads on an inspected module | The static syntax proof is separate from the retry history. Budget exhaustion corroborates a failed retry. |
| Research Assistant | Literal document search alone and before other tools | A later failure leaves one attempted correction inconclusive, even though other searches verified. |
| Business Automation | A routing policy gains a second category in the isolated fixture | The next observation supplies a second verified context. Declining a pending correction still stops the workflow. |
| Cross-domain | Module inspection, document search, local routing and training | Three separately reviewed changes complete a seven-call workflow. The graph retains the original blocked tool contracts. |

The demo also narrows the window to one workflow and confirms an older failed retry still affects consistency. It rebuilds an independent checked copy, compares both audits and checks the source file stayed byte-identical. A separate positive test exercises corroboration for every domain.

## Audit the real workspace without dispatching tools

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
python -m phoenix.graph_consolidation audit --window 128 --output "audit_$stamp.json" --html "audit_$stamp.html"
~~~

An empty result is expected if you have only run isolated demos. A missing graph remains absent. The audit reads the graph from PHOENIX_WORKSPACE or the normal local workspace. Only workflows recorded through the graph-enabled execution path can contribute. Existing HTML, JSON and screenshots cannot be imported as proof. Report files must be new and outside the active workspace.

To investigate an example, take its full incident ID from a real workspace audit. The demo's temporary IDs belong to its own graph.

~~~powershell
$incident = Read-Host "Example incident ID"
python -m phoenix.failure_graph trace "$incident"
python -m phoenix.graph_reasoning explain "$incident"
~~~

A 7B explanation is retrospective and stops before the chosen workflow. The 7C audit summarizes the entire retained snapshot, including the newest outcomes. Use the former to reconstruct what was known at the time.

## Evidence rules

1. A single read transaction checks the 7A schema, SQLite integrity, foreign keys, orphan nodes, sequence, incident bodies and indexes, workflow digests, typed edges and node labels. The existing limits are 1,024 workflows and 8,192 incidents for this analysis. An incomplete or oversized read yields no partial score.
2. Each group uses the full 7B comparison identity. It includes the domain, capability, contract hash and version, origin, category, failure, diagnosis, cause, mechanism, I/O condition and strategy. Repeated occurrences are grouped by normalized redacted facts, blocked contracts, attempt, outcome, proof and outcome classification. Run IDs and event offsets stay out of the pattern key. Matching patterns can arise from different private inputs. No observations are erased.
3. Each workflow has at most one vote per group. Mixed attempts within a workflow give a conflict. An unattempted option, a decline or an incomplete verification cannot count as a success. Confirmed failure still requires the same corroborating event used in 7B.
4. The default window uses the latest 128 retained workflows with incidents. Set any integer from 1 to 1,024. The graph has commit order and no wall-clock timestamps. This is a recency policy measured in workflows. The audit separately checks the installed capability version and fingerprint, downstream contract bindings and registered proof. An excluded observation can have several flags and counts once in the excluded total.
5. Both current and retained summaries must meet the existing 7B rules. These require four resolved workflows, a Wilson lower score of at least 0.50 with z of 1.96, and consistent evidence. Earlier counterexamples in the same retained group can veto a positive result. A smaller window cannot hide a known contradiction. The 7C review additionally requires two verified contexts from separate workflows. A context hashes the redacted facts and the set of blocked contract bindings with multiplicity. A workflow containing multiple distinct positive contexts does not add a diversity vote. These conservative engineering defaults do not estimate success probability or establish statistical independence.
6. A shared pattern connects confirmed tool diagnoses with the same mechanism, category and condition across different domains. Each group must have a current verified outcome and no conflicting or incomplete evidence. The link is descriptive. Scores, proofs, approvals and edits remain local. The same mechanism can link data and ticket label mismatches while the proposed edits stay different.
7. The support label describes historical evidence only. A corroborated group never originates an action or substitutes a value. A withheld group does not cancel the original human review. The graph cannot issue an approval.

## Integration

Use GraphConsolidator(config).audit(window=128) from phoenix.graph_consolidation for a local report. A custom adapter can pass a trusted registry with discover() to GraphConsolidator. Unknown tools remain visible and excluded until registered. The prior 7A and 7B commands are unchanged.

For supervised review, instantiate ConsolidatedFlow with the same Config and budget arguments used for GraphRecoveryFlow. Existing start, resume, decline and evidence signatures are preserved. Inspect the extra field only when the existing engine has produced a review.

~~~python
from phoenix.graph_consolidation import ConsolidatedFlow

flow = ConsolidatedFlow(config, window=128)
result = flow.start(plan, objective=plan["objective"], approval=existing_approval)
if result["status"] == "review_required":
    quality = result["graph"]["consolidation"]
    print(quality["quality"], quality["reasons"])
    # Keep the session alive for separate human review of the exact revision.
~~~

The pending workflow has no vote. An unavailable audit leaves the original review intact and never replays a dispatch. The optional observer consumes time inside the existing execution budget. The audit alone requires no execution or model connection.

## Optional maintenance

A checked rebuild creates a separate graph-only workspace using the expected logical snapshot digest from a successful audit. The copy preserves every retained incident, including older, failed and declined outcomes. It reconstructs the schema, nodes and edges and checks the result before publication. It never switches the active workspace.

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$audit = python -m phoenix.graph_consolidation audit | ConvertFrom-Json
if ($audit.status -eq "checked") {
    python -m phoenix.graph_consolidation rebuild --destination "$HOME\Downloads\PhoenixAI_graph_$stamp" --expected-sha256 $audit.snapshot_sha256
}
~~~

Choose an unused directory with an existing parent outside the workspace. A changed snapshot between audit and rebuild requires a fresh audit. The copy represents the transaction read at rebuild time. Concurrent later commits remain in the original. Corrupt or missing history cannot be reconstructed from redacted reports. Preserve the original for investigation if validation fails.

The snapshot digest covers the graph schema version and ordered, validated workflow identities, sequence numbers and body digests. Each body determines the exact graph links. A separate catalog digest covers the local tool registry. Digests check consistency against the reviewed contents. They cannot authenticate an untrusted database. Keep workspaces and operational reports private. Reports contain typed failure labels, approved fact fields, contract fingerprints and opaque incident identifiers. Raw prompts, dataset rows, code, ticket content and approval tokens are excluded.
