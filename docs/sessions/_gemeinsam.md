# Rules for every session after S1

Read `CLAUDE.md`, `docs/anforderungen.md` and `docs/schnittstellen.md` first. S1 is merged: its interfaces are the contract.

- You work in your own git worktree on your own branch. Run `uv sync` once. Before pushing, merge the current `origin/main` into your branch and make sure tests and ruff still pass.
- Files you may edit: your own module, your own tests, your own section of `docs/schnittstellen.md`, and only your own group(s) in `klex/config.py` (named in your brief). Everything else is read-only for you. If you need a change elsewhere, message the conductor (`klex`).
- `pyproject.toml` and `uv.lock`: do not touch unless your brief says so.
- Replace the placeholder behind your seam by changing the factory body. Keep the placeholder tests passing or replace them with stricter ones.
- Everything must run with `KLEX_HW=sim`. Use the virtual clock so tests stay fast.
- Done means: `uv run pytest`, `uv run ruff check` and `uv run ruff format --check` pass, CI is green on your pushed branch, your section of `docs/schnittstellen.md` describes what you built, and you have messaged `klex` with what exists, how you verified it, decisions you made, and what you were unsure about.
