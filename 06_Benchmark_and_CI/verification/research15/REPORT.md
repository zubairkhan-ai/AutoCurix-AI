# AutoCurix Studio 15 | Four-domain recovery study

## Research question

Does evidence-guided recovery improve verified results under the same method-probe limit? This study isolates the local recovery planner after tool and source selection. The practical result depends on the budget. At five probes, the full system recovered 75 more inputs than deterministic retry and ten fewer than vector retrieval. At the normal limit of 24 probes, retry, vector and full recovery tied on correctness. Full recovery needed fewer method probes on average but had higher CPU cost.

## Main experiment

Each row represents the same 480 recoverable inputs and 120 negative controls. Recovery is measured on positives only. Correct disposition includes stopping a negative. All arms stopped all 120 controls and returned zero incorrect completed results at both budgets. An unsuccessful positive counts as a failure even when the system asks for review.

| Policy | Recovered at 5 | Recovered at 24 | Mean probes at 24 | Mean CPU ms at 24 |
|---|---:|---:|---:|---:|
| A · Single agent | 195 (40.63%) | 255 (53.13%) | 3.842 | 1.85 |
| B · Specialist review and retry | 270 (56.25%) | 480 (100%) | 5.092 | 3.51 |
| C · Review, retry and vector retrieval | 355 (73.96%) | 480 (100%) | 4.092 | 4.01 |
| D · Full local planner | 345 (71.88%) | 480 (100%) | 4.033 | 8.94 |

| Full planner by domain | Positive at 5 | Positive at 24 | Controls stopped at 24 |
|---|---:|---:|---:|
| Data Science | 120/120 | 120/120 | 30/30 |
| Software Engineering | 60/120 | 120/120 | 30/30 |
| Research Assistant | 55/120 | 120/120 | 30/30 |
| Business Automation | 110/120 | 120/120 | 30/30 |

**Interpretation.** The strongest evidence here favors memory over deterministic retry when probes are scarce. The tested graph projection added no measurable recovery advantage in isolation. Under a tight budget the vector arm is a serious baseline. The normal budget is preferable for the tested software and research chains. Overhead from evidence reconstruction and audit is included in latency. Elapsed times are specific to this Linux test run.

## Component removal

| Variant | Recovered at 5 | Recovered at 24 | Mean probes at 24 |
|---|---:|---:|---:|
| Without graph context | 345 | 480 | 4.033 |
| Without diagnostic refinement | 330 | 480 | 4.208 |
| Without history | 295 | 480 | 4.933 |
| Without adaptive ranking | 335 | 480 | 4.317 |
| Without separator prevention | 345 | 480 | 4.192 |

Each removal applies to the recovery planner. The graph switch removes verified prefix links and omission-supported predecessor links. Diagnosis removes subtype attribution and additional structural pruning. All arms retain mandatory type and applicability checks. Memory removes all history consumers including learned ranking. Adaptive ranking removes the frequency prior, feedback demotion and local neural recommendation but retains vector and graph retrieval. Prevention removes the early exclusion of impossible separators in chained input. Existing source validation and approval requirements remain in the app. Some switches overlap by design.

## Design and evidence

- Five test seeds, 19141, 34147, 52709, 73607 and 94111. Each supplies three parameter variations of ten recipes in each domain. Eight recipes are recoverable and two are controls. The 600 files represent 40 recipes. They share underlying fault families. A separate pilot used 17011.
- Development seed 489070 supplies 96 audited jobs. The runner obtains them through the Studio API, freezes their records and checks for zero source digest overlap. Both training and test inputs use synthetic generators. Test examples include previously unseen nested combinations. Input-level separation cannot establish generalization to arbitrary fault families.
- Each task runs through all nine policies at both limits in randomized order. The runner uses the production planner, replay, tool processing and postconditions in memory. Arm A uses a single dispatch with the first eligible specialist strategy in the ranked Python, research and money families. All arms retain shared decoding, mandatory delimiter ambiguity checks and existing local fallback checks. B through D also run specialist review and downstream verification. C uses cosine similarity of structural vectors. D uses the Studio risk checks, in-process evidence projection, audited sequence ordering and eligible neural rankers.
- A probe is one planner method attempt. All arms have identical per-method internal limits, a maximum depth of eight and the same tool set. Replay, guard checks, inner arithmetic operations and omission tests are outside that counter. CPU and latency are measured separately. Equal probe caps do not equalize CPU seconds. All arms use zero language-model tokens. Results measure the offline recovery subsystem only. They do not compare end-to-end LLM planners, external search or model quality.
- The test oracle independently checks cell counts, missing values, numeric means, exact citations and line indices, amounts, currency and unsent status. Python uses eight further input pairs withheld from repair, evaluated by the existing bounded arithmetic interpreter. Shared interpreter bugs could affect both checks. Submitted source is never executed.
- Diagnosis is exact agreement of the ordered structural labels with the injected chain on positives. D matched 480/480 at 24 probes. These labels identify format or example failures, not the intentions of an author. A missing label is unscored when diagnosis is disabled. The retry metric counts unsuccessful method attempts followed by another probe. Repeat rate is the fraction with adjacent misses for the same diagnostic cause. It does not measure user recurrence over months.
- At 24 probes D recorded 1,385 leave-one-step-out checks. Each failed a precondition or a local acceptance check when the step was removed. This supports necessity within the selected path under fixed checks. It cannot rule out an alternative valid path or demonstrate general causal attribution. A replay comparison can be withheld for large inputs or unstable controls.

## Uncertainty

The paired seed bootstrap in paired.csv uses 3,000 resamples. Several intervals collapse because values and names vary while the structural mix is fixed. sensitivity.csv resamples 32 whole positive domain/recipe blocks, retaining matching inputs across arms. At five probes D minus B is +15.63 percentage points with a descriptive 95% block interval of +7.29 to +23.96. D minus C is −2.08 points with an interval of −6.25 to 0. D minus the history-free arm is +10.42 points with an interval of +4.17 to +17.71. These exploratory intervals reflect recipe composition. They cannot quantify performance on a population of real projects. No significance or universal superiority claim is warranted.

## Separate checks

- An additional 200 inputs with randomized wrappers and byte orders ran through both Studio entry points. Each route correctly handled 160 recoveries and 40 controls. These are separate integration checks.
- classifier.json contains ten runs on scikit-learn Iris and Wine. A seeded missing-feature mask caused the raw logistic regression fit to reject NaNs. Studio preprocessing fitted median imputation on training samples. Perturbing only holdout values left the training transformation unchanged. Mean held-out accuracies were 93.16% on Iris and 96.00% on Wine. This is a scripted preprocessing and classifier experiment, outside the four-arm comparison. It does not establish autonomous selection of an imputer.
- No live Ollama, Windows, public web or email delivery measurements are included. External replication with natural failures and independent fault annotations remains necessary for a broader academic claim.

## Related work and contribution

[Reflexion](https://arxiv.org/abs/2303.11366) uses stored verbal reflections from feedback. [ExpeL](https://arxiv.org/abs/2308.10144) extracts lessons from experience. [Who & When](https://arxiv.org/abs/2505.00212) examines which agent and step account for failures. [Abduct, Act, Predict](https://arxiv.org/abs/2509.10401) studies causal reasoning for failure attribution. This project contributes a reproducible engineering comparison of typed local repairs, audited evidence, fixed-path omission checks and approval boundaries across four domains. Experience memory and counterfactual attribution have prior art. This targeted comparison does not establish an unprecedented algorithm or replace an exhaustive literature review.

## Reproduction

Use the commands in START_HERE.txt. Inspect manifest.json for seeds, policy flags, development hashes and the trial checksum. Each trials.csv record identifies its source by digest, seed, domain and variant. Regenerate it using checks/cases15.py. summary.csv includes domain breakdowns, control outcomes, diagnosis, probe counts, retries, latency, CPU time and wrong completions. Timings and model-dependent ordering may vary by machine and numerical library.
