![AutoCurix AI Studio 15 • Reviewed recovery and learning across four domains](docs/assets/banner.png)

# AutoCurix AI Studio 15

**Can an agent use what it learned while opening a CSV to read a research document?** AutoCurix is a local Python application for exploring that question. It proposes repairs for supported input problems, asks for review, checks the result and uses audited outcomes to rank future options.

[Quick start](#quick-start) · [Guided demo](docs/DEMO.md) · [Architecture](docs/ARCHITECTURE.md) · [Test report](docs/TESTING.md) · [Recovery study](verification/research15/REPORT.md) · [48-second walkthrough](showcase/AutoCurix-Walkthrough.mp4)

![The Studio execution graph connects four checked branches to an unsent summary](docs/assets/graph.png)

*One workflow connects a sales file, a Python example, a returns policy and an invoice. Select a node in Studio to inspect its evidence.*

## Studio screenshots

Expand a section to inspect a real run on the bundled examples.

<details>
<summary>Four-domain workflow · planner and nine checked steps</summary>

![Workflow settings and four independent goals followed by a summary](docs/assets/setup.png)

![The reviewed workflow after all nine steps passed](docs/assets/workflow.png)

</details>

<details>
<summary>Research and business · a cited answer and a correct stop</summary>

![The research tool quotes the passage on line 1 of rank131.md](docs/assets/citation.png)

![The invoice tool asks for clarification when the amounts disagree](docs/assets/stop.png)

</details>

<details>
<summary>Learning insights · five local rankers</summary>

![Each family has nine distinct examples, including two validation cases](docs/assets/learning.png)

The small validation sets in this screenshot illustrate the mechanism. See the recovery study for a larger, separate test.

</details>

## Quick start

Use Python 3.12. Start in the extracted repository root, alongside this README. The demonstration runs on synthetic files in a separate workspace. It needs no model download or mail account.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r AutoCurix_AI\requirements.txt -r AutoCurix_AI\requirements-dev.txt
.\.venv\Scripts\python.exe tools\demo.py --show
```

**Linux or macOS**

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r AutoCurix_AI/requirements.txt -r AutoCurix_AI/requirements-dev.txt
.venv/bin/python tools/demo.py --show
```

Open the printed loopback URL. In **Workflows → Execution history**, look for **9 of 9 steps checked**. In **Learning insights**, expand **Local neural ranking**. The demo first checks five active rankers after reopening the database, then adds a workflow. Counts may change after that workflow. Stop the server with Ctrl+C.

To start an ordinary workspace instead, run the following from the repository root in PowerShell.

```powershell
Set-Location .\AutoCurix_AI
..\.venv\Scripts\python.exe -m autocurix
```

[Setup and troubleshooting](docs/SETUP.md) covers existing installations, Linux startup, local Qwen, configuration and data handling.

## What the four tools check

| Domain | Example goal | Evidence to inspect |
| --- | --- | --- |
| Data science | `Analyze sales.csv` | Four rows, three numeric quantities, one missing value, mean 20 |
| Software engineering | `Debug cost.py` | A proposed addition passes four arithmetic examples using a restricted evaluator |
| Research | `Research reimbursement in returns.md` | The refund passage on line 2 gives a 14-day deadline |
| Business automation | `Verify invoice bill.txt` | Subtotal and tax agree with PKR 1,575.00. The draft stays unsent |

Try the [four inputs](examples/01_Recovery) and [four cases that should stop](examples/02_Stop). Some examples are malformed on purpose. Import them as data and leave their bytes unchanged.

## How Studio learns from reviews

In the supplied experiment, eight CSV files establish two possible encodings. When the research tool encounters `rank131.md`, its first decoder changes from UTF-16 to UTF-32. The trace exposes the previous choice, selected method and source domain. A second query checks what happens if that decoder is removed.

![A review shows UTF-32 ranked first, the earlier UTF-16 choice, and what happened without the decoder](docs/assets/review.png)

Local neural networks rank eligible repairs from audited examples. They cannot approve a plan. The application keeps history in SQLite and leaves Ollama weights unchanged. The [guided demo](docs/DEMO.md) explains how to distinguish a successful result from a change in ranking.

## Recovery study

The offline study measures the recovery planner after tool and source selection. It compares the same 480 recoverable files and 120 controls at two limits. A probe is one attempt to apply a candidate method.

| Strategy | Recovered within 5 probes | Recovered within 24 probes |
| --- | ---: | ---: |
| Single dispatch | 195 / 480 | 255 / 480 |
| Specialist retry | 270 / 480 | 480 / 480 |
| Retry with vector retrieval | **355 / 480** | **480 / 480** |
| Full local planner | 345 / 480 | **480 / 480** |

With five probes the full planner recovered **75 more files than specialist retry** and **10 fewer than vector retrieval**. At 24 probes the three strategies tied. The full planner used fewer probes on average but more CPU time. Removing graph context did not change the recovery count.

All strategies stopped on all 120 controls. The 600 synthetic files cover 40 recipes. These results measure a bounded experiment and leave performance on naturally occurring faults open.

[Study design and limitations](verification/research15/REPORT.md) · [Summary CSV](verification/research15/summary.csv) · [10,800 trial records](verification/research15/trials.csv) · [Reproduction steps](docs/TESTING.md)

## How it works

![The local planning, human review, replay and audit loop](docs/assets/architecture.png)

The planner checks up to 24 methods and can compose up to eight transformations. It can ask for clarification on conflicts. Python repair supports constrained expressions. The research tool cites source passages. Neither passing examples nor finding a passage proves general correctness.

## Repository guide

| Path | Purpose |
| --- | --- |
| [AutoCurix_AI](AutoCurix_AI) | Original application, tests and historical engineering notes |
| [docs](docs/README.md) | Installation, diagrams, example traces, evaluation and troubleshooting |
| [examples](examples/START_HERE.txt) | Small files for recovery, clarification and learning |
| [tools](tools) | Repeatable demonstrations and package checks |
| [verification](verification) | Original benchmark, sample inputs and verification records |
| [showcase](showcase/README.md) | Presentation materials, captions and demo script |

[Contributing](CONTRIBUTING.md) · [Privacy and reporting](SECURITY.md) · [Release notes](docs/RELEASE.md)

**Project status** — Single-user research prototype. Review the examples and safety boundaries before using private data. No project-wide reuse license has been declared in this release.
