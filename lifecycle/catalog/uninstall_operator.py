"""Uninstall the operator installed by install_operator.py
(lifecycle/catalog), leaving the CatalogSource and namespace in place - see
uninstall_catalog.py for that.

Deletes the Subscription, the CSV it resolved, and the OperatorGroup
explicitly, in that order, and waits for the CSV's own Deployment to
actually disappear - rather than deleting the namespace and trusting OLM's
asynchronous garbage collection of the CSV's owned resources to finish
before anything else (a fresh install_operator.py, or uninstall_catalog.py)
runs against the same namespace next.

Safe to run even if install_operator.py was never run (e.g. a catalog-only
install) - every delete here is --ignore-not-found.
"""

from _lifecycle import delete_csv, delete_operatorgroup, delete_subscription


def test_operator_uninstalled(run_cli, catalog_namespace, catalog_package_name, catalog_timeout):
    installed_csv = delete_subscription(run_cli, catalog_namespace, catalog_package_name)
    delete_csv(run_cli, catalog_namespace, installed_csv, catalog_timeout)
    delete_operatorgroup(run_cli, catalog_namespace)
