# Layout

- `sanity/` - preflight checks (required CLI tools, Python environment, a
  reachable cluster, and that `tests/` collects without error). Lives
  outside `tests/`; run it explicitly with `pytest sanity`.
- `lifecycle/helm` - installs/uninstalls the coraza-kubernetes-operator's
  Helm release itself, rather than sending HTTP traffic through an
  already-deployed gateway. Install is split into
  `test_helm_install_kubernetes.py` / `test_helm_install_openshift.py`;
  uninstall is platform-agnostic (`test_helm_uninstall.py`) - see
  `lifecycle/helm/README.md`. Also lives outside `tests/`; run explicitly.
- `reproducers/` - known-bug reproductions, e.g. `reproducers/engine`
  deliberately breaks a live deployment to demonstrate a known bug. Also
  lives outside `tests/`; run explicitly with `pytest reproducers/engine`.
- `scenarios/getting_started` - the Kubernetes/OpenShift getting-started
  tutorials; a failure means the tutorial itself is broken. Also lives
  outside `tests/`; run explicitly with `pytest scenarios/getting_started`.
- `tests/` - the real suite, split by what a failure means (see each
  marker's description in `pyproject.toml` for the full list):
  - `tests/coraza/rules` - CRS detection coverage; a failure is a ruleset or
    tuning problem.
  - `tests/coraza/engine` - WAF connector behavior; a failure is an engine
    problem.
  - `tests/sut_info` - identifies the system under test (operator image,
    version, WASM plugin); a failure means it couldn't be identified at all.
  - `tests/crd` - CRD schema/admission behavior, independent of any
    reconciler behavior.

`sanity/`, `lifecycle/helm`, `reproducers/`, and `scenarios/` all live
outside `tests/`, so a bare `pytest`/`make test` never discovers them.
