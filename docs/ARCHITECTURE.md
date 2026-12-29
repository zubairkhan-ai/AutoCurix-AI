# Architecture and recovery decisions

[Repository](../README.md) · [Editable SVG](assets/architecture.svg) · [Rendered diagram](assets/architecture.png) · [Example run](DEMO.md)

![Six stages from file selection to learning from local history](assets/architecture.png)

## Boundaries

Studio runs as a local, single-user application. A browser renders the interface. A Python process owns the session, proposals and execution. Domain roles share a registry and a recovery planner. Optional local model calls can assist planning or drafting. The local planner in the study uses no language-model tokens.

| Responsibility | Implementation | What to inspect |
| --- | --- | --- |
| Browser and server | [studio.js](../AutoCurix_AI/phoenix/studio.js), [studio.py](../AutoCurix_AI/phoenix/studio.py) | Approval controls, loopback server, request validation and job history |
| Select resources | [discovery.py](../AutoCurix_AI/phoenix/discovery.py), [agent_review.py](../AutoCurix_AI/phoenix/agent_review.py) | Source options, local preview, clarification and standalone audit |
| Coordinate a workflow | [workflows.py](../AutoCurix_AI/phoenix/workflows.py), [team7.py](../AutoCurix_AI/phoenix/team7.py) | Dependencies, specialist review and result verification |
| Diagnose and replay | [skills13.py](../AutoCurix_AI/phoenix/skills13.py), [adapters13.py](../AutoCurix_AI/phoenix/adapters13.py) | Eligible methods, shared transforms, ordered paths, digests and domain checks |
| Rank methods | [local_ranker.py](../AutoCurix_AI/phoenix/local_ranker.py), [strategy14.py](../AutoCurix_AI/phoenix/strategy14.py), [evidence15.py](../AutoCurix_AI/phoenix/evidence15.py) | Layout features, negative evidence, similarity, sequence links and step omission |
| Store results | [studio_store.py](../AutoCurix_AI/phoenix/studio_store.py), [learning11.py](../AutoCurix_AI/phoenix/learning11.py) | SQLite records and learning dashboard |
| Request optional generation | [llm.py](../AutoCurix_AI/phoenix/llm.py) | Local Ollama endpoint, response checks and timeouts |

The numbers in filenames identify when modules were introduced. Studio 15 still uses earlier modules. The graph shown for a workflow visualizes run evidence. The planner's sequence evidence is a separate use of history.

## How an approved job runs

1. The user chooses a goal and a source. Studio inspects the source to identify a suitable action. It can ask the user to resolve a conflict at this point.
2. The planner diagnoses the current representation and gets applicable transforms. Shared actions include decoding and removing recognized wrappers. Specialist adapters inspect structures such as table widths or arithmetic examples.
3. The planner considers history, similarity, sequence evidence, earlier misses and a neural recommendation when eligible. It can compose at most eight distinct transformations and spend at most 24 method probes on this path. Internal expression checks have separate limits.
4. The review shows the proposal, input and warnings. A positive score never grants permission. If the operator declines, execution stops. An approved plan is checked against the selected source and replayed. The recovered representation must match the planned digest.
5. The domain verifies the result. The standalone path records a second audit step. A linked workflow checks dependencies before preparing the summary. Failure can block a dependent step.
6. The local store keeps the outcome. Only suitable audited observations become neural training examples. Rejected attempts can affect priority separately.

## How ranking works

The five families are encoding, separator, Python, research and invoice. The first is shared across domains. Some transformations are portable, while specialist arithmetic edits and invoice semantics stay in their own roles.

- A source digest identifies a distinct example within a family. Conflicting observations for a digest are excluded from the ranker's sample set.
- A model requires at least two eligible methods with three distinct inputs each. The deterministic split holds out at least one input per class. The network has a 12-unit tanh hidden layer and uses class weighting.
- A model must reach at least 80% validation accuracy and beat the most frequent training class. The recommendation must also score at least 0.75. Its method must be eligible and cannot have been demoted by the negative evidence check.
- The model reorders candidates. Domain verification still decides acceptance. A neural score is a ranking signal, not an estimate of real-world correctness.
- SQLite history is the durable record. The local weights can be rebuilt after cache clearing. The procedure leaves Qwen parameters unchanged.

## Reading an example trace

| Trace field | Interpretation |
| --- | --- |
| `transfer` and `shared` | Other domains with favorable evidence for a portable method |
| `trace[].neural.previous_first` | First eligible choice before the neural recommendation |
| `trace[].neural.method` | Recommended candidate for that decision |
| `path` and `digest` | Reviewed steps and the expected recovered representation |
| `intervention15.control` | Whether replaying the full local path reproduced the same view |
| `intervention15.trials[].required_here` | Whether omitting a step from this path prevented an acceptable local result |
| `audit13` | Outcome of the standalone verification step |

The comparison can be withheld, for example if a replay cannot establish a stable control or the input exceeds 64 KiB. A failed omission check supports necessity on the tested path only. The same goal might be solvable another way.

## Extending a domain

Keep new domain semantics in an adapter. Define its eligibility checks, bounded transformation and preview, then connect verification to the appropriate role and workflow. Mark a method portable only if its meaning is preserved across domains. Add a valid input, a conflicting input, a replay test and a mixed workflow test. Start with [Studio 15 tests](../AutoCurix_AI/tests/test_studio15.py). Add a ranker only when there are genuine alternative methods and independently checked labels.
