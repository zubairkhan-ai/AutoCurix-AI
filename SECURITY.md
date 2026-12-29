# Privacy and responsible reporting

Studio is a single-user local research application. Keep the server on the local machine. Review a proposal, its selected file, and its intended effects before granting approval. The supplied demos use synthetic inputs and leave email drafts unsent.

## Before sharing a repository or screen recording

- Use a separate demonstration workspace. SQLite history, prompts, file contents, results and generated reports can contain private data.
- Exclude personal datasets, environment files, mail configuration, workspace directories, tokens, model caches and virtual environments. Check staged changes and any earlier Git history.
- Treat the malformed examples as data. Review generated code independently before running it. Arithmetic checks cover constrained examples.
- The optional local model can receive selected text. Public search and mail delivery have separate external effects. Avoid private content in public queries. The walkthrough needs neither service.
- If you discover a defect that could expose private data, contact the repository owner privately with the version, impact and a minimal synthetic reproduction. Use private vulnerability reporting if the repository has enabled it. Leave real credentials and private files out of public issues.
