# Layout

- `sanity/` - preflight checks (required CLI tools, Python environment, a
  reachable cluster, and that `tests/` collects without error). Lives
  outside `tests/`; run it explicitly with `pytest sanity`.
- `lifecycle/helm` - installs/uninstalls the coraza-kubernetes-operator's
  Helm release itself, rather than sending HTTP traffic through an
  already-deployed gateway. Install is split into `install_kubernetes.py` /
  `install_openshift.py`; uninstall is platform-agnostic (`uninstall.py`) -
  see `lifecycle/helm/README.md`. Also lives outside `tests/`; run explicitly.
- `lifecycle/operatorsdk` - installs/uninstalls the operator from an OLM
  bundle via `operator-sdk run bundle`, as an alternative to Helm - see
  `lifecycle/operatorsdk/README.md`.
- `lifecycle/catalog` - installs/uninstalls the operator from an
  already-built FBC catalog image via CatalogSource/Subscription - see
  `lifecycle/catalog/README.md`.
- `lifecycle/konflux` - **highly experimental**: installs the operator from
  pre-GA Konflux-built images (catalog or bare `operator-sdk run bundle`) -
  see `lifecycle/konflux/README.md`.
- `lifecycle/misc` - cluster prerequisites the operator needs but this suite
  doesn't own (Gateway API, Service Mesh) - see each subdirectory's README.
- `lifecycle/utils` - shared helpers used by the variants above (IDMS
  mirrors, pull secrets, on-the-fly catalog builds) - see each
  subdirectory's README.
- `reproducers/` - known-bug reproductions, e.g. `reproducers/engine`
  deliberately breaks a live deployment to demonstrate a known bug. Also
  lives outside `tests/`; run explicitly with `pytest reproducers/engine`.
- `scenarios/getting_started` - the Kubernetes/OpenShift getting-started
  tutorials; a failure means the tutorial itself is broken. Also lives
  outside `tests/`; run explicitly with `pytest scenarios/getting_started`.
- `info/` - identifies the system under test (operator image/version/WASM
  plugin, Kubernetes/OpenShift version); a failure means it couldn't be
  identified at all. Also lives outside `tests/`; run explicitly with
  `pytest info`.
- `tests/` - the real suite, split by what a failure means (see each
  marker's description in `pyproject.toml` for the full list):
  - `tests/coraza/rules` - CRS detection coverage; a failure is a ruleset or
    tuning problem.
  - `tests/coraza/engine` - WAF connector behavior; a failure is an engine
    problem.
  - `tests/crd` - CRD schema/admission behavior, independent of any
    reconciler behavior.

`sanity/`, `lifecycle/*`, `reproducers/`, `scenarios/`, and `info/` all live
outside `tests/`, so a bare `pytest`/`make test` never discovers them.
