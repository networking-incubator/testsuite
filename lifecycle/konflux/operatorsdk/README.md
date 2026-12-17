## Getting a pull secret

```bash
REGISTRY=<konflux-registry>
podman login -u unused ${REGISTRY}
# paste the OAuth token when prompted
# Export the credentials podman just saved:
jq --arg registry "$REGISTRY" '{auths: {($registry): .auths[$registry]}}' \
  "${XDG_RUNTIME_DIR}/containers/auth.json" > pull-secret.json

```

## Running

```bash
# install the operator from its Konflux-hosted bundle image, fix up pull
# secrets along the way, and wait for its pods to be Ready
WAF_PULL_SECRET_FILE=/path/to/pull-secret.json \
WAF_BUNDLE_IMAGE=<proxied-bundle-image>
pytest --test-run-name konflux-operator-install lifecycle/konflux/operatorsdk/install_operatorsdk.py

# ... run whatever uses the operator ...

# uninstall everything run bundle created, and the namespace
pytest lifecycle/konflux/operatorsdk/uninstall_operatorsdk.py
```

## Configuration

`WAF_BUNDLE_IMAGE`, `WAF_PACKAGE_NAME`, `WAF_OPERATOR_NAMESPACE`, `WAF_TIMEOUT`, and
`WAF_PULL_SECRET_FILE` are shared across every lifecycle variant - set once,
then pick whichever install method to run. `KONFLUX_PULL_SECRET_NAME`
(default `konflux-registry`) and `KONFLUX_OPERATORSDK_INSTALL_MODE` stay
specific to this variant.