# Sanity checks

Preflight checks for everything the real suite needs before it's worth
running: required CLI tools (`kubectl`, `helm`), the Python environment
(`pytest`, `pytest-html`, `requests`, `kubernetes`), a reachable Kubernetes
cluster, and that `tests/` actually collects without error.

This lives outside `tests/`, so a bare `pytest` or `make test` never runs it
- only an explicit path does. Run it first in a new environment, or as an
early CI step before the real test job, so a missing tool or broken
collection fails fast instead of 15 minutes into the real suite.

## Running

```bash
pytest sanity
```

Requires `kubectl` and `helm` on `PATH`, pointed at the target cluster
(`KUBECONFIG`/current context or an in-cluster ServiceAccount token).
