# operator-sdk (OLM bundle) lifecycle tests

Install/uninstall tests for the coraza-kubernetes-operator via its OLM
bundle (`operator-sdk run bundle` / `operator-sdk cleanup`), as an
alternative to the Helm-based install in `../helm`.

To override pull locations beforehand (e.g. an alternate build location or
mirror), see `../utils/idms`.

These live outside `tests/`, so a bare `pytest` or `make test` never runs
them - only an explicit path does.

Requires `operator-sdk` and `kubectl` on `PATH`, pointed at the target
cluster (`KUBECONFIG`/current context).

## Running

```bash
# (optional) see ../utils/idms to point an image ref at an alternate
# build location or mirror first

# install the operator from its bundle image and wait for its Deployment to be Ready
WAF_BUNDLE_IMAGE=quay.io/example/coraza-kubernetes-operator-bundle:v0.7.0-rc.1 \
pytest lifecycle/operatorsdk/install_operatorsdk.py

# ... run whatever uses the operator ...

# uninstall everything run bundle created, and the namespace
pytest lifecycle/operatorsdk/uninstall_operatorsdk.py
```

## Configuration

Environment variables only (no CLI options - see `conftest.py` for why).
`WAF_BUNDLE_IMAGE`, `WAF_PACKAGE_NAME`, `WAF_OPERATOR_NAMESPACE`, and
`WAF_TIMEOUT` are shared across every lifecycle variant (see `../konflux/*`,
`../catalog`) - set once, then pick whichever install method to run.

| Env var | Default | Meaning |
|---|---|---|
| `WAF_BUNDLE_IMAGE` | *(required)* | Bundle image ref passed to `operator-sdk run bundle` |
| `WAF_PACKAGE_NAME` | `web-application-firewall` (`DOWNSTREAM_PACKAGE_NAME` in `tests/waf_api.py`) | OLM package name passed to `operator-sdk cleanup`; must match the `operators.operatorframework.io.bundle.package.v1` label baked into the bundle image |
| `WAF_OPERATOR_NAMESPACE` | `openshift-waf` | Namespace the operator is installed into |
| `OPERATORSDK_INSTALL_MODE` | *(unset)* | Optional `--install-mode` for `operator-sdk run bundle` (e.g. `OwnNamespace`, `SingleNamespace=<ns>`, `AllNamespaces`) |
| `WAF_TIMEOUT` | `5m` | `--timeout` passed to both `run bundle` and `cleanup` |
