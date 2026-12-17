"""Uninstall the CatalogSource installed by install_catalog.py
(lifecycle/catalog), and the namespace install_operator.py used.

Run uninstall_operator.py first: this assumes the operator itself is
already uninstalled (or was never installed - e.g. a catalog-only run) and
only cleans up the catalog and the namespace. Deleting catalog_namespace
last, rather than relying on it alone, is what catches anything this suite
doesn't explicitly track (ServiceAccounts, RBAC) - by that point the
CatalogSource and operator are already gone cleanly, so there's nothing
left for the namespace's own finalizers to race against.

Deliberately never deletes catalog_source_namespace itself
("openshift-marketplace" by default): unlike catalog_namespace, this module
didn't create it - it's a standing cluster namespace shared by every
CatalogSource on the cluster (OLM's own included), only the CatalogSource
object inside it is this module's to remove. delete_catalogsource also
removes the pushed ImageStreamTag the CatalogSource's image pointed at (see
../utils/catalog-build), reading it off the CatalogSource before deleting
it - since catalog_source_namespace is never deleted, nothing else here
would otherwise clean that image up.
"""

from _lifecycle import delete_catalogsource


def test_catalogsource_removed(run_cli, catalog_source_namespace, catalog_source_name):
    delete_catalogsource(run_cli, catalog_source_namespace, catalog_source_name)


def test_catalog_namespace_removed(run_cli, catalog_namespace):
    # --timeout bounds kubectl's own wait; a namespace can get stuck in
    # Terminating behind a dead finalizer/webhook, which would otherwise
    # hang this step forever.
    result = run_cli(
        "kubectl",
        "delete",
        "namespace",
        catalog_namespace,
        "--ignore-not-found",
        "--timeout=60s",
        timeout=90,
    )
    assert result.returncode == 0, f"namespace deletion failed: {result.stderr}"
