# Tests

Canonical collection command:

```sh
/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python -m pytest -q -p no:cacheprovider --co
```

Clean clones provide non-secret import-only defaults in `tests/conftest.py`.
Tests whose exact module, writable path, or PostgreSQL dependency is absent use
module-level conditional skips, so they remain collected when the dependency exists.
