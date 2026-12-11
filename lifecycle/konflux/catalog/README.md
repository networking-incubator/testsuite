## What this does

Installs the coraza-kubernetes-operator from the same Konflux-hosted bundle
image as [../operatorsdk](../operatorsdk), but through a real File-Based
Catalog (FBC) image built on the fly and installed via a normal
CatalogSource -> OperatorGroup -> Subscription -> CSV flow, instead of
`operator-sdk run bundle`'s implicit temporary catalog. See
../../../../test-bundle-no-catalog.md ("When you'd still want a real FBC
catalog image instead") for why both variants exist.

The catalog image is rendered with `opm render`/`opm generate dockerfile` on
the host (no registry credentials needed for the build - see conftest.py)
and pushed to the **OpenShift-internal image registry**, in the same
namespace the operator installs into, so the CatalogSource pod's pull needs
no extra credentials. The push goes through a `kubectl port-forward` to the
registry's Service rather than its external Route (`spec.defaultRoute:
false` is the OpenShift default, so plenty of clusters don't expose one),
using `skopeo copy --dest-tls-verify=false` instead of `docker`/`podman
push` since port-forwarding to `localhost` doesn't match the registry's TLS
cert - see `_lifecycle.py`'s `build_and_push_catalog_image`. This all makes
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
WAF_PULL_SECRET_FILE=/path/to/pull-secret.json \
WAF_BUNDLE_IMAGE=<proxied-bundle-image> \
pytest --test-run-name konflux-catalog-install lifecycle/konflux/catalog/install_catalog.py

# ... run whatever uses the operator ...

# delete the namespace, taking the Subscription, CSV, OperatorGroup,
# CatalogSource, and pushed catalog image with it
pytest lifecycle/konflux/catalog/uninstall_catalog.py
```

`WAF_BUNDLE_IMAGE`, `WAF_PACKAGE_NAME`, `WAF_OPERATOR_NAMESPACE`, `WAF_CHANNEL`, `WAF_TIMEOUT`,
and `WAF_PULL_SECRET_FILE` are shared across every lifecycle variant - set once,
then pick whichever install method to run. `KONFLUX_PULL_SECRET_NAME` and
the `KONFLUX_CATALOG_*` vars below stay specific to this variant. Since the
waf operator's CSV only supports the `AllNamespaces` install mode, only one
variant can be installed against a given cluster at a time regardless of
namespace.

## Only creating the catalog

By default this installs the operator fully, end to end. Set
`KONFLUX_CATALOG_ONLY` to stop right after the CatalogSource is `READY`,
leaving the operator visible in the console's Software Catalog for a manual
install instead:

```bash
KONFLUX_CATALOG_ONLY=true \
WAF_PULL_SECRET_FILE=/path/to/pull-secret.json \
WAF_BUNDLE_IMAGE=<proxied-bundle-image> \
pytest --test-run-name konflux-catalog-only lifecycle/konflux/catalog/install_catalog.py
```

`test_operatorgroup_exists`, `test_subscription_installed`, and
`test_operator_deployment_ready` report as skipped rather than failed - the
CatalogSource itself is still fully built, pushed, and waited on as normal.

## Gotcha: this doesn't manage Service Mesh

The waf operator blocks at startup (`"Waiting for required CRDs"`) until
`envoyfilters.networking.istio.io` exists on the cluster - this variant
assumes that's already handled (unlike ../operatorsdk, which subscribes to
`servicemeshoperator3` itself as a first step). If your cluster doesn't have
it yet, run [../../misc/servicemesh](../../misc/servicemesh) (or
[../../misc/gatewayapi](../../misc/gatewayapi) on OpenShift) before this.
