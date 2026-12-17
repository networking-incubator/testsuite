"""Install the operator from an already-installed CatalogSource
(lifecycle/catalog) - run install_catalog.py first.

Separate from install_catalog.py so "install just the catalog" and "install
the operator from it" are two independent, composable steps rather than one
install.py with a flag that skips the second half. Creates catalog_namespace
(the operator's own install namespace) itself, since install_catalog.py
never touches it - the CatalogSource it creates goes into
catalog_source_namespace ("openshift-marketplace") instead, which always
already exists.
"""

from _lifecycle import (
    catalogsource_ready,
    ensure_namespace,
    ensure_operatorgroup,
    ensure_subscription,
    wait_deployment_ready,
)


def test_catalog_namespace_exists(run_cli, catalog_namespace):
    ensure_namespace(run_cli, catalog_namespace)


def test_catalogsource_already_installed(run_cli, catalog_source_namespace, catalog_source_name):
    assert catalogsource_ready(run_cli, catalog_source_namespace, catalog_source_name), (
        f"CatalogSource {catalog_source_name} is not READY in {catalog_source_namespace} - "
        "run install_catalog.py first"
    )


def test_operatorgroup_exists(run_cli, catalog_namespace):
    ensure_operatorgroup(run_cli, catalog_namespace)


def test_subscription_installed(
    run_cli,
    catalog_namespace,
    catalog_package_name,
    catalog_channel,
    catalog_source_name,
    catalog_source_namespace,
    catalog_timeout,
):
    ensure_subscription(
        run_cli,
        catalog_namespace,
        catalog_package_name,
        catalog_channel,
        catalog_source_name,
        catalog_source_namespace,
        catalog_timeout,
    )


def test_operator_deployment_ready(run_cli, catalog_namespace):
    wait_deployment_ready(run_cli, catalog_namespace)
