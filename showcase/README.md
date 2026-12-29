# AutoCurix AI showcase

[LinkedIn copy](LinkedIn-post.txt) · [Six-page PDF](AutoCurix-Walkthrough.pdf) · [Silent video](AutoCurix-Walkthrough.mp4) · [Cover image](cover.png) · [Demo guide](../docs/DEMO.md)

## GitHub release

Suggested repository name — `autocurix-ai`

Suggested description — Local AI workspace for reviewed recovery across data, code, research and invoices. Includes a reproducible offline study and optional Ollama integration.

Suggested topics — `python`, `ai-agents`, `ollama`, `workflow-automation`, `error-recovery`, `machine-learning`, `human-in-the-loop`.

1. Use a new extracted copy. The root must contain `README.md`, `.github`, `AutoCurix_AI`, `docs`, `tools` and `verification`. Keep the original directory layout. Include hidden files.
2. Run the [release checks](../docs/TESTING.md). Review the [privacy checklist](../SECURITY.md), package ownership, collaborator credits and the rights to distribute bundled assets. Choose a license separately if you wish to grant reuse rights.
3. Create an empty repository under the intended account. Start private if you want to check the rendering first. For a new, clean extraction the following PowerShell commands prepare a local commit.

```powershell
git init -b main
git add -- .
git status --short
git diff --cached --stat
```

Review staged files before committing. Once ready, the following commands send the commit to the repository URL you enter. Do not include credentials in that URL.

```powershell
git commit -m "Publish AutoCurix AI Studio 15 with recovery study and demo"
$remote = Read-Host "Paste your empty GitHub repository URL"
git remote add origin $remote
git push -u origin main
```

4. Review the README, sample links and first CI run. Use [cover.png](cover.png) for the repository preview. For a tagged release use `studio-15-portfolio` and attach the original portfolio ZIP so the legacy installer retains the expected layout. The generated source archive can have an extra wrapper folder.
5. Check access before linking to the repository. The public announcement should point to the actual URL after publishing.

## LinkedIn

Use [the prepared post](LinkedIn-post.txt). Add the public GitHub URL near the end. Attach the six-page PDF as a document or use the 48-second silent MP4. The video presents the same six screens with text captions. It is a slide walkthrough of real results, not a real-time recording.

**Suggested title** — How AutoCurix reuses a repair across two tools

**Cover alt text** — AutoCurix AI Studio 15 asks whether a CSV repair can help an agent read a research document. A blue and teal robot appears beside the title.

## Two-minute live demonstration

| Time | Action | Talking point |
| --- | --- | --- |
| 0–15 s | Show the execution graph | Four tools contribute to one reviewed summary. |
| 15–40 s | Open the research job and its source checks | The trace records the first choice before ranking and the selected decoder. |
| 40–60 s | Show the handbook query and citation | Removing UTF-32 caused the local comparison to fail on this path. |
| 60–80 s | Discover the inconsistent invoice | A request for clarification is the intended result. |
| 80–100 s | Open Learning insights | Five small rankers use audited history. Each had only two validation inputs at the demo checkpoint. |
| 100–120 s | Show the recovery table | Compare retry, retrieval and the full planner at equal probe limits. Explain the CPU cost and synthetic scope. |

Avoid claims of universal repair, model fine-tuning, general 100% accuracy or production readiness. This is a research prototype with bounded methods.
