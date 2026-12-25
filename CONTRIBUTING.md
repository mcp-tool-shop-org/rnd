# Contributing to rnd

Thank you for contributing to `rnd` (`mcptoolshop-rnd`). The runtime CLI uses the
Python standard library only (`dependencies = []`), while development, testing,
linting, and packaging use locked tools managed via `uv`.

## Development Setup

Requirements:

- Python 3.10 or later
- [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ (for `atlas/` checks and the Astro `site/`)

Sync the development environment from the repository root:

```bash
uv sync --frozen --dev
```

## Running Tests & Verification

All tests run on CPU without network access, and warnings are treated as errors:

```bash
uv run pytest -W error
bash verify.sh
```

To verify branch/line coverage (`>= 90%`) and library validity:

```bash
uv run coverage run -m pytest -W error
uv run coverage report --fail-under=90
python -m mcptoolshop_rnd check
```

## Linting

Run `ruff` before opening a pull request:

```bash
uv run ruff check .
```

## Fuzzing

`rnd` includes an [Atheris](https://github.com/google/atheris) fuzzing harness at
`fuzz/fuzz_rnd.py` covering frontmatter parsing, bound-number parsing, data-pack
manifest and path validation, probe URL and payload parsers, FTS5 query builders,
feed parsers, and version utilities.

- **Cross-platform deterministic corpus (`pytest`):**

  ```bash
  uv run pytest -W error tests/test_fuzz_corpus.py
  ```

- **Continuous coverage-guided fuzzing (Linux with native `atheris`):**

  ```bash
  python fuzz/fuzz_rnd.py -max_total_time=60
  ```

## Repository Map (`atlas/`)

If your change adds, removes, or moves tracked files, update `atlas/boundaries.yaml`
if needed, stage the new files, and regenerate the repository map:

```bash
npx --yes @dogfood-lab/atlas@1.29.0 map
npx --yes @dogfood-lab/atlas@1.29.0 check
```

## Pull Request Workflow

1. Create a focused branch from `main`.
2. Record user-visible or library changes with `python -m mcptoolshop_rnd change "what changed"` when appropriate.
3. Ensure `uv run ruff check .`, `uv run pytest -W error`, `bash verify.sh`, and `npx --yes @dogfood-lab/atlas@1.29.0 check` pass (plus `npm --prefix site run check && npm --prefix site test && npm --prefix site run build && npm --prefix site run verify` when touching `site/`).
4. If dev dependencies changed, regenerate and commit `uv.lock` via `uv lock`.
5. Open a pull request against `main`.

## Security

Do **not** report security vulnerabilities in public issues or pull requests.
See [SECURITY.md](SECURITY.md) for private reporting instructions and response
timelines.
