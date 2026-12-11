## Getting a pull secret

```bash
podman login -u unused <konflux-registry>
# paste the OAuth token when prompted
# Export the credentials podman just saved:
cat "${XDG_RUNTIME_DIR}/containers/auth.json" > pull-secret.json
```

## Running

```bash
# install the operator from its Konflux-hosted bundle image, fix up pull
# secrets along the way, and wait for its pods to be Ready
KONFLUX_PULL_SECRET_FILE=/path/to/pull-secret.json \
KONFLUX_OPERATORSDK_BUNDLE_IMAGE=<proxied-bundle-image>
pytest --test-run-name konflux-operator-install lifecycle/konflux/operatorsdk/install.py

# ... run whatever uses the operator ...

# uninstall everything run bundle created, and the namespace
pytest lifecycle/konflux/operatorsdk/uninstall.py
```