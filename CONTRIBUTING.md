# Contributing

Herdwright is a personal engineering assistant, so changes should stay consistent with its core design:
- one coordinator, one profile
- guardrails over convenience
- test-backed claims in the README
- core vs. profile separation

Before sending a change:
1. Run `cd tests && python3 -B run_parallel.py`.
2. Run `ruff format . && ruff check .` and `npx prettier --write` on the TypeScript, CSS and HTML you touched: a pull request to `main` runs the same checks (`.github/workflows/checks.yml`) plus the type check and a secret scan.
3. Run `tests/test_readme_claims.py` if you touched README.md.
4. Keep commits core-only unless you are intentionally changing your profile.

For larger changes, open an issue first.