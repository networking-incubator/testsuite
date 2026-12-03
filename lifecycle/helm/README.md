# Helm lifecycle tests

Install/uninstall tests for the coraza-kubernetes-operator Helm release itself
(not for sending traffic through an already-deployed gateway, like
`tests/rules` and `tests/engine` do). Reimplements the Helm install/uninstall
steps of `_examples/test_getting_started_kubernetes.sh`.

These live outside `tests/`, so a bare `pytest` or `make test` never runs
them - only an explicit path does.

There are separate install modules for Kubernetes and OpenShift, since the
chart needs `openshift.enabled=true` on OpenShift (its hardcoded `runAsUser`/
`fsGroup` fall outside the UID/GID range OpenShift's restricted SCC allocates
per namespace, and get the pod rejected otherwise). Uninstall has no
OpenShift-specific behavior, so there's just one `test_helm_uninstall.py` for
both. Shared steps live in `_lifecycle.py` (not a test module itself).

## Running

```bash
# install the operator and wait for its pods to be Ready
pytest lifecycle/helm/test_helm_install_kubernetes.py   # vanilla Kubernetes
pytest lifecycle/helm/test_helm_install_openshift.py    # OpenShift/ROSA

# optional: log the installed operator's image/version/Helm release
# (tests/sut_info/test_sut_info.py - install-method agnostic, so it also
# works after these lifecycle tests; point it at the same namespace)
SUT_INFO_OPERATOR_NAMESPACE=$HELM_NAMESPACE pytest tests/sut_info/test_sut_info.py

# ... run whatever uses the operator ...

# uninstall the release and wait for the namespace to be gone
pytest lifecycle/helm/test_helm_uninstall.py
```

Requires `helm` and `kubectl` on `PATH`, pointed at the target cluster
(`KUBECONFIG`/current context).

## Configuration

All configuration is via environment variables (no CLI options - see
`conftest.py` for why). All have defaults except none are required.

| Env var | Default | Meaning |
|---|---|---|
| `HELM_RELEASE_NAME` | `coraza-kubernetes-operator` | Helm release name |
| `HELM_CHART` | `coraza-kubernetes-operator/coraza-kubernetes-operator` | Chart ref passed to `helm upgrade --install`: a repo/chart reference, or a path to a local packaged chart (e.g. `./dist/coraza-kubernetes-operator-0.7.0-rc.1.tgz`) - in which case the Helm repo is not added and `HELM_REPO_URL` is ignored |
| `HELM_REPO_URL` | `https://networking-incubator.github.io/coraza-kubernetes-operator/` | Helm repo URL to add when `HELM_CHART` is a repo/chart reference |
| `HELM_NAMESPACE` | `coraza-system` | Namespace the operator is installed into |
| `HELM_VALUES_FILE` | *(unset)* | Optional path to a Helm values file, passed as `-f` |
| `HELM_OPENSHIFT_SET_VALUES` | `openshift.enabled=true` | Comma-separated `--set` values applied only by `test_helm_install_openshift.py`, on top of `HELM_VALUES_FILE` |

### Example: install a locally packaged chart

```bash
HELM_CHART=./dist/coraza-kubernetes-operator-0.7.0-rc.1.tgz \
HELM_NAMESPACE=coraza-system \
pytest lifecycle/helm/test_helm_install_kubernetes.py
```
