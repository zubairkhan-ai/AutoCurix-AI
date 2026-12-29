# Install and run

## New installation

Use a fresh directory and a short path such as `C:\Projects\AutoCurix`. Locate the folder containing `README.md`, `AutoCurix_AI`, `tools` and `verification`. Run the [quick start](../README.md#quick-start) there. Python packages require access to a suitable package index or local wheel cache during installation. The core demonstration runs offline after installation.

The commands use explicit Python paths so PowerShell activation policies do not need to change. With a virtual environment already active, use `python` in place of the full interpreter path.

| Task | Windows from repository root |
| --- | --- |
| Confirm Python | `.\.venv\Scripts\python.exe --version` |
| Verify application files | `.\.venv\Scripts\python.exe tools\check_release.py` |
| Test without keeping a workspace | `.\.venv\Scripts\python.exe tools\demo.py` |
| Keep and open an isolated demo | `.\.venv\Scripts\python.exe tools\demo.py --show` |

For a standard session under Linux or macOS run `cd AutoCurix_AI` followed by `../.venv/bin/python -m autocurix`. For Windows use the normal launch commands in the README. Add `--no-browser` to open the printed address yourself. An explicit local port is optional, for example `-m autocurix --port 8765`. Use Ctrl+C to stop.

## Existing Studio 15 installation

Nothing needs to be replaced. Keep your original application and old virtual environment. Unpack this presentation release separately. When you want to run the new demo with an existing interpreter, open the new repository root and invoke that interpreter with `tools\demo.py --show`. Its application imports come from the new package. A different workspace can have different learning counts.

To reopen a specific demo, use its printed path in a new PowerShell terminal. Run these commands from the new repository root with the new environment installed.

```powershell
$env:PHOENIX_WORKSPACE = Read-Host "Paste the saved workspace directory"
if (-not (Test-Path -LiteralPath $env:PHOENIX_WORKSPACE -PathType Container)) { throw "Workspace not found" }
Set-Location .\AutoCurix_AI
..\.venv\Scripts\python.exe -m autocurix
```

Close that terminal to discard the override. Avoid running two servers against the same live workspace. The legacy installer is only relevant to earlier versions. See the [release notes](RELEASE.md).

## Optional Ollama session

Install Ollama separately, start its local service and run these commands if you want the Qwen model features. Pulling the model uses a network connection. Skip the pull if the model is already available.

```powershell
ollama list
ollama pull qwen2.5:3b
$env:PHOENIX_MODEL = "qwen2.5:3b"
Set-Location .\AutoCurix_AI
..\.venv\Scripts\python.exe -m autocurix
```

The application client contacts `127.0.0.1:11434`. Local experience mode can run the bundled workflow without model-based splitting. Live planning, model-assisted drafts and optional embeddings have separate requirements. Follow [testing](TESTING.md) to verify actual model calls.

## Configuration

| Process variable | Default | Meaning |
| --- | --- | --- |
| `PHOENIX_WORKSPACE` | `workspace` relative to the launch directory | Datasets, artifacts, logs and memory |
| `PHOENIX_MODEL` | `qwen2.5:3b` | Local generation model |
| `PHOENIX_TIMEOUT` | 300 | Model request timeout in seconds |
| `PHOENIX_MAX_RETRIES` | 3 | General retry configuration, separate from the recovery probe cap |
| `PHOENIX_DATASET_MAX_BYTES` | 20000000 | Configured dataset size bound. Individual tools can apply smaller limits |
| `AUTOCURIX_NEURAL` | `1` | Use `0` for an ordering comparison without the local neural recommendation |
| `PHOENIX_LIVE_TEST` | unset | Set to `1` for opt-in live integration testing |

See [config.py](../AutoCurix_AI/phoenix/config.py), [client](../AutoCurix_AI/phoenix/llm.py) and [ranker](../AutoCurix_AI/phoenix/local_ranker.py).

## Troubleshooting

- **No module named autocurix** — start the normal server from inside `AutoCurix_AI`. Run `tools/demo.py` from the parent directory.
- **Model offline** — check `ollama list` and the local service. Use the offline demo while diagnosing it.
- **No observations** — check the workspace printed by the server. Standalone jobs and linked workflow retries have different counters.
- **Collecting or withheld** — inspect distinct files per class and the validation baseline. Renaming a file leaves the content digest unchanged.
- **Source changed** — rediscover the original file and inspect a new plan. Never reuse an old approval.
- **Bad sample input** — restore the original bytes from the archive. Several samples are intentionally encoded in UTF-16 or UTF-32.
- **A model dependency is unavailable** — use the same environment for installation and execution. Install optional estimators with `python -m pip install -r requirements-boosting.txt` from the application directory.
