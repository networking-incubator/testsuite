## What this does

Renders a bundle image into a standalone File-Based Catalog (FBC) with
`opm render`/`opm generate dockerfile`, builds it into a catalog image, and
pushes it into the **OpenShift-internal image registry**, in the same
namespace `../../catalog` creates its CatalogSource in
(`WAF_CATALOG_SOURCE_NAMESPACE`, `openshift-marketplace` by default). Produces
nothing but an image ref - no CatalogSource, OperatorGroup, or Subscription
- meant to feed `../../catalog`'s `WAF_CATALOG_IMAGE`.

Pushing into that same namespace is deliberate: same-namespace image pulls
get the namespace's own `default` dockercfg secret automatically, so the
result is pullable with no pull secret of its own, as long as `../../catalog`
creates its CatalogSource in the same namespace (the default for both).
Reaching the bundle's own registry to render it in the first place still
needs to work from wherever this runs (whatever local credentials `opm`
already uses) - that's unrelated to, and not covered by, whatever pull
secret the *cluster* needs afterward (see `../pullsecret` for that).

Requires `opm`, `oc`, `skopeo`, `kubectl`, and a container tool (`docker` or
`podman`) on `PATH`, pointed at an OpenShift cluster.

## Running

```bash
WAF_BUNDLE_IMAGE=registry.example.com/waf-1/waf-operator-bundle@sha256:<digest> \
pytest --test-run-name catalog-build lifecycle/utils/catalog-build/build.py
```

The built image ref is logged at INFO (`--log-cli-level=info`, or a failing
test's "Captured log call") and, when `--test-run-name`/`TEST_RUN_NAME` is
set, also written to `.reports/<name>/catalog/catalog-image.txt` - copy
either straight into `../../catalog`'s `WAF_CATALOG_IMAGE`:

```bash
WAF_CATALOG_IMAGE=$(cat .reports/catalog-build/catalog/catalog-image.txt) \
pytest lifecycle/catalog/install_catalog.py
```

## Configuration

Environment variables only (no CLI options - see `conftest.py` for why).
`WAF_BUNDLE_IMAGE`, `WAF_PACKAGE_NAME`, `WAF_CATALOG_SOURCE_NAMESPACE`, and `WAF_CHANNEL`
are shared across every lifecycle variant - set once, then pick whichever
install method to run.

| Env var | Default | Meaning |
|---|---|---|
| `WAF_BUNDLE_IMAGE` | *(required)* | Bundle image to render into a catalog |
| `WAF_PACKAGE_NAME` | `web-application-firewall` | OLM package name; must match the bundle's own declared package |
| `WAF_CATALOG_SOURCE_NAMESPACE` | `openshift-marketplace` | Namespace to push the built catalog image into - see "What this does" for why this matters |
| `WAF_CHANNEL` | `stable` | Channel name to author for the bundle in the rendered catalog |
| `CATALOG_BUILD_IMAGE_REPO` | `waf-operator-catalog` | Repository (within the internal registry namespace) the catalog image is pushed to |
| `CATALOG_BUILD_OPM_IMAGE` | `quay.io/operator-framework/opm:v1.64.0` | Base image for the generated catalog Dockerfile - keep in sync with `OPM_VERSION` in `coraza-kubernetes-operator/Makefile` |
| `CONTAINER_TOOL` | auto-detected (`docker`, then `podman`) | Which tool builds the catalog image locally before it's pushed |

## Gotcha: doesn't clean up after itself

There's no `uninstall.py` here, and no namespace-creation step either -
`openshift-marketplace` already exists on every OpenShift cluster, and
unlike a namespace this module created itself, tearing it down would be
both impossible (it's a standing cluster namespace) and wrong (every other
CatalogSource on the cluster lives there too). The pushed image is just an
`ImageStreamTag` in that namespace; `../../catalog/uninstall_catalog.py`
reads the image ref straight off the CatalogSource before deleting it, and
removes that `ImageStreamTag` explicitly as part of its own teardown.
