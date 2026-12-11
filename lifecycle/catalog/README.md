## What this does

Installs the coraza-kubernetes-operator from an **already-built** FBC
catalog image (`WAF_CATALOG_IMAGE`) through a normal
CatalogSource -> OperatorGroup -> Subscription -> CSV flow. Unlike the
earlier catalog-idms/catalog-push variants this replaces, it doesn't build a
catalog image itself (see [../utils/catalog-build](../utils/catalog-build)
for that), apply an `ImageDigestMirrorSet` (see [../utils/idms](../utils/idms)),
or inject any pull secret (see [../utils/pullsecret](../utils/pullsecret)) -
it assumes, without checking, that whatever `WAF_CATALOG_IMAGE` needs to be
pulled is already in place.

The CatalogSource is created in `openshift-marketplace`
(`WAF_CATALOG_SOURCE_NAMESPACE`), not `WAF_OPERATOR_NAMESPACE` - the conventional
namespace for a CatalogSource meant to be visible cluster-wide, the same one
OLM's own shipped CatalogSources (`redhat-operators`, ...) live in, and
independent of whichever namespace the operator itself ends up installed
into.

Installing the catalog and installing the operator from it are two separate
steps:

```bash
# install just the CatalogSource and wait for it to be READY
WAF_CATALOG_IMAGE=image-registry.openshift-image-registry.svc:5000/openshift-waf/waf-operator-catalog:abc123 \
pytest lifecycle/catalog/install_catalog.py

# install the operator from that CatalogSource, and wait for its Deployment
# to be Ready
pytest lifecycle/catalog/install_operator.py

# ... run whatever uses the operator ...

# uninstall the operator (Subscription, CSV, OperatorGroup) explicitly,
# leaving the CatalogSource/namespace in place
pytest lifecycle/catalog/uninstall_operator.py

# then remove the CatalogSource and the namespace itself
pytest lifecycle/catalog/uninstall_catalog.py
```

Running only `install_catalog.py` *is* the catalog-only install - there's
no separate flag for it. `install_operator.py` checks the CatalogSource is
already `READY` before doing anything, and fails with a clear message if
`install_catalog.py` hasn't run yet.

Uninstalling mirrors the install split: `uninstall_operator.py` deletes
exactly what `install_operator.py` created (Subscription, then the CSV it
resolved, then the OperatorGroup), waiting for the CSV's Deployment to
actually disappear - not the namespace, which would leave OLM's
asynchronous cleanup of the CSV's owned resources racing against whatever
runs next. `uninstall_catalog.py` then deletes the CatalogSource and
finally the namespace itself, by which point nothing else is left for the
namespace's finalizers to race against. Run just `uninstall_operator.py` to
uninstall the operator while keeping the catalog around (e.g. to try a
different channel/version next), the same way running just
`install_catalog.py` installs only the catalog.

Requires `kubectl` on `PATH`, pointed at an OpenShift cluster.

## Configuration

Environment variables only (no CLI options - see `conftest.py` for why).
`WAF_PACKAGE_NAME`, `WAF_OPERATOR_NAMESPACE`, `WAF_CHANNEL`, and `WAF_TIMEOUT` are shared
across every lifecycle variant - set once, then pick whichever install
method to run.

| Env var | Default | Meaning |
|---|---|---|
| `WAF_CATALOG_IMAGE` | *(required)* | Pre-built FBC catalog image ref - see `../utils/catalog-build` to build one |
| `WAF_PACKAGE_NAME` | `web-application-firewall` | OLM package name; must match the catalog's own package |
| `WAF_OPERATOR_NAMESPACE` | `openshift-waf` | Namespace the OperatorGroup/Subscription/operator are installed into |
| `WAF_CATALOG_SOURCE_NAMESPACE` | `openshift-marketplace` | Namespace the CatalogSource is created in |
| `WAF_CHANNEL` | `stable` | Channel the Subscription subscribes to |
| `CATALOG_SOURCE_NAME` | `<WAF_PACKAGE_NAME>-catalog` | Name of the created CatalogSource |
| `WAF_TIMEOUT` | `5m` | How long to wait for the CSV to reach `Succeeded` |

## Gotcha: this doesn't manage Service Mesh

The waf operator blocks at startup (`"Waiting for required CRDs"`) until
`envoyfilters.networking.istio.io` exists on the cluster. Run
[../misc/servicemesh](../misc/servicemesh) or
[../misc/gatewayapi](../misc/gatewayapi) first if your cluster doesn't have
it yet.

## Gotcha: doesn't check IDMS or pull secrets

If `WAF_CATALOG_IMAGE`, or any image the catalog/bundle references, needs an
`ImageDigestMirrorSet` or a pull secret to actually pull, set those up
first (`../utils/idms`, `../utils/pullsecret`) - this module assumes they're
already there and will just fail with an `ImagePullBackOff` deep in
`install_catalog.py`/`install_operator.py` otherwise.
