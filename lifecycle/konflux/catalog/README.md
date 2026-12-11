## What this does

Installs the coraza-kubernetes-operator from the same Konflux-hosted bundle
image as [../operatorsdk](../operatorsdk), but through a real File-Based
Catalog (FBC) image built on the fly and installed via a normal
CatalogSource -> OperatorGroup -> Subscription -> CSV flow, instead of
`operator-sdk run bundle`'s implicit temporary catalog. See
../../../../test-bundle-no-catalog.md ("When you'd still want a real FBC
catalog image instead") for why both variants exist.

The catalog image is rendered with `opm render`/`opm generate dockerfile` on
the host (so no registry credentials need to be injected into the image
build itself - see conftest.py) and pushed to the **OpenShift-internal image
registry**, in the same namespace the operator installs into - so the
CatalogSource pod's pull needs no extra credentials. The push itself goes
through a `kubectl port-forward` to the registry's Service rather than its
external Route: `spec.defaultRoute: false` is the OpenShift default, so
plenty of clusters don't expose one at all. Because port-forwarding to
`localhost` doesn't match the registry's TLS certificate, the push uses
`skopeo copy --dest-tls-verify=false` rather than `docker`/`podman push` -
see `_lifecycle.py`'s `build_and_push_catalog_image` for why. This all makes
the variant **OpenShift-specific**, unlike ../operatorsdk.

Unlike ../operatorsdk, this does **not** install Service Mesh - it assumes
`envoyfilters.networking.istio.io` is already on the cluster. Run
[../../misc/servicemesh](../../misc/servicemesh) first if it isn't.

Requires `opm`, `oc`, `skopeo`, `kubectl`, and a container tool (`docker` or
`podman`) on `PATH`, pointed at an OpenShift cluster, plus a Konflux pull
secret file (`.dockerconfigjson`) - see
[../operatorsdk/README.md](../operatorsdk/README.md) for how to obtain one.

## Running

```bash
# render the FBC catalog, push it internally, and install the operator
# through it - fixing up pull secrets along the way, and waiting for the
# operator Deployment to be Ready
KONFLUX_PULL_SECRET_FILE=/path/to/pull-secret.json \
KONFLUX_OPERATORSDK_BUNDLE_IMAGE=<proxied-bundle-image> \
pytest --test-run-name konflux-catalog-install lifecycle/konflux/catalog/install.py

# ... run whatever uses the operator ...

# delete the namespace, taking the Subscription, CSV, OperatorGroup,
# CatalogSource, and pushed catalog image with it
pytest lifecycle/konflux/catalog/uninstall.py
```

If you're also running `../operatorsdk` against the same cluster, override
`KONFLUX_CATALOG_NAMESPACE` on one of the two so they don't both target
`openshift-waf` at once.

## Gotcha: this doesn't manage Service Mesh

The waf operator blocks at startup (`"Waiting for required CRDs"`) until
`envoyfilters.networking.istio.io` exists on the cluster - this variant
assumes that's already handled (unlike ../operatorsdk, which subscribes to
`servicemeshoperator3` itself as a first step). If your cluster doesn't have
it yet, run [../../misc/servicemesh](../../misc/servicemesh) (or
[../../misc/gatewayapi](../../misc/gatewayapi) on OpenShift) before this.
