"""Install just the CatalogSource for the coraza-kubernetes-operator, from
an already-built catalog image (lifecycle/catalog).

Created in catalog_source_namespace ("openshift-marketplace" by default),
not catalog_namespace (the operator's own install namespace) - see
conftest.py. Unlike catalog_namespace, that namespace already exists on
every OpenShift cluster, so there's no namespace-creation step here at all
- install_operator.py creates catalog_namespace instead, since that's the
first point it's actually needed.

This is the whole of the "catalog-only" install: run this on its own to
leave the operator visible in the console's Software Catalog for a manual
install, or follow it with install_operator.py to install it all the way
through. See ../utils/catalog-build if WAF_CATALOG_IMAGE doesn't exist yet.
"""

from _lifecycle import ensure_catalogsource


def test_catalogsource_ready(run_cli, catalog_source_namespace, catalog_source_name, catalog_image):
    ensure_catalogsource(run_cli, catalog_source_namespace, catalog_source_name, catalog_image)
