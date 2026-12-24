# Develop SDD Workflow locally

Use the checkout's own environment:

```bash
uv sync --extra test
uv run sdd --help
uv run pytest tests -n auto
```

On Windows, use `.\.venv\Scripts\python.exe -m pytest tests -n auto -q` to
target the same environment (omit `-n auto` for single-test `-k` runs). Do not
install a global CLI to develop Core.
For validation from the built wheel, set `SDD_TEST_WHEEL=1` and run
`uv run pytest tests/contract/test_core_wheel.py -q`.
See [CONTRIBUTING.md](../../CONTRIBUTING.md) for evidence requirements.
