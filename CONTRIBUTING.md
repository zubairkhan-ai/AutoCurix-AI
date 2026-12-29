# Contributing

Begin with [setup](docs/SETUP.md) and [the architecture](docs/ARCHITECTURE.md). Reproduce the problem in a disposable workspace with a small synthetic file.

1. Describe the input, observed result and expected result. Distinguish an incorrect completion from an intentional stop.
2. Put domain-specific behavior in the adapter and keep shared policies independent of filenames or benchmark questions.
3. Include a successful case, a case that must stop and a check that source bytes remain intact. Test standalone and workflow paths for a shared change.
4. Run the [offline checks](docs/TESTING.md). When a model is involved, report the model, operating system and live results separately.
5. Describe changes in probe cost, audit behavior, review requirements and compatibility. Document known limitations.

The original manifest identifies the unmodified release. Use `python tools/check_release.py --docs-only` during development. A new application release needs its own reviewed manifest and migration plan. Keep the existing benchmark receipts as the original comparison point.
