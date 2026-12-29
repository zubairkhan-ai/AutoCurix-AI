# Phase 5A.2 | Python snippets in prose

## Apply and verify

Use the changes archive on Phase 5A.1. Back up local edits and merge the
contents of the inner PhoenixAI directory into the project folder that holds
phoenix, checks and tests. Alternatively, unpack the full archive separately.
Keep your existing environment and workspace. No dependency changes are needed.

From that project folder with your virtual environment active and Ollama running,
run the existing PowerShell command.

```powershell
python checks/verify_phase5a.py --live
```

The runner selects qwen2.5:3b. It runs the regression suite, 16 live scenarios
and then the 36 interpretation checks. It stops on a failed stage. The live
checks, expectations, model prompts and model settings are unchanged.

For an offline check of this fix, run the following command.

```powershell
python -m pytest tests/test_sentence_period.py tests/test_ordered_reads.py -q
```

## What changed

The staged interpreter offers the model both full and punctuation-trimmed
spans of the request. Both spans can be verbatim. In Python, a bare integer
with a final period denotes a float. Both versions parse, so parsing alone
cannot decide which span was meant. Two passes that chose different spans
could also disagree during plan validation.

The software adapter now opts its source argument into a boundary rule.
After validating the original response, each interpretation pass can select
a shorter verbatim span if a single terminal period directly follows a
numeric token in an inline prose request. The original objective and task
text keep their punctuation. The tool contract, direct invocation, approval
checks, validation of saved plans and other domains retain their old behavior.

For the ambiguous unquoted form, the final dot is treated as sentence
punctuation. To request a float, use an explicit decimal such as 12.0.
To keep a trailing dot as literal source, delimit the snippet with backticks,
for example "Check Python syntax of `amount = 12.`". Comments, multiple
trailing dots and digits in identifiers are outside this rule. This is a
boundary convention for inline requests, not a general syntax repair.

## Verification scope

The original five affected acceptance functions were exercised offline with
controlled responses for the whole and task-local passes. All four pairings
of dotted and clean responses now pass. With two dotted responses all five
had failed on Phase 5A.1. These replays use test data, not a running Ollama
server. The regression tests also verify that a real source disagreement
still blocks execution and that the reviewed plan matches the clean plan.
