"""On-the-fly FBC catalog install lifecycle test for the
coraza-kubernetes-operator: targets the same Konflux-hosted bundle image as
../operatorsdk, but installs it via a real CatalogSource/Subscription built
on the fly instead of `operator-sdk run bundle`'s implicit temporary catalog
- see conftest.py and ../../../../test-bundle-no-catalog.md for why.

Assumes the target cluster already has Service Mesh's EnvoyFilter CRD (see
../../misc/servicemesh if it doesn't) - unlike ../operatorsdk, this variant
never installs it itself.

By default this installs the operator fully, end to end. Set
KONFLUX_CATALOG_ONLY to stop right after the CatalogSource is READY instead
- e.g. to leave just the catalog visible in the console's Software Catalog
and install the operator manually from there.
"""

import pytest
from _lifecycle import (
    build_and_push_catalog_image,
    create_pull_secret,
    ensure_catalogsource,
    ensure_namespace,
    ensure_operatorgroup,
    install_subscription_with_sa_fixup,
    patch_default_sa_pull_secret,
    render_catalog_config,
    wait_deployment_ready,
)


@pytest.fixture(scope="module", autouse=True)
def operatorsdk_namespace_exists(run_cli, operatorsdk_namespace):
    ensure_namespace(run_cli, operatorsdk_namespace)


@pytest.fixture(scope="module", autouse=True)
def konflux_pull_secret_exists(
    run_cli, operatorsdk_namespace, konflux_pull_secret_name, konflux_pull_secret_file
):
    create_pull_secret(
        run_cli, operatorsdk_namespace, konflux_pull_secret_name, konflux_pull_secret_file
    )


def test_default_sa_has_pull_secret(run_cli, operatorsdk_namespace, konflux_pull_secret_name):
    patch_default_sa_pull_secret(run_cli, operatorsdk_namespace, konflux_pull_secret_name)


@pytest.fixture(scope="module")
def catalog_image(
    catalog_configs_dir,
    run_cli,
    container_tool,
    operatorsdk_bundle_image,
    operatorsdk_package_name,
    catalog_channel,
    catalog_opm_image,
    operatorsdk_namespace,
    catalog_image_repo,
):
    configs_dir = catalog_configs_dir
    render_catalog_config(
        run_cli, operatorsdk_bundle_image, operatorsdk_package_name, catalog_channel, configs_dir
    )
    return build_and_push_catalog_image(
        run_cli,
        container_tool,
        configs_dir,
        catalog_opm_image,
        operatorsdk_namespace,
        catalog_image_repo,
    )


def test_catalog_image_built_and_pushed(catalog_image):
    assert catalog_image


def test_catalogsource_ready(run_cli, operatorsdk_namespace, catalog_source_name, catalog_image):
    ensure_catalogsource(run_cli, operatorsdk_namespace, catalog_source_name, catalog_image)


def test_operatorgroup_exists(run_cli, operatorsdk_namespace, catalog_only):
    if catalog_only:
        pytest.skip("KONFLUX_CATALOG_ONLY is set - leaving the CatalogSource for manual install")
    ensure_operatorgroup(run_cli, operatorsdk_namespace)


def test_subscription_installed(
    run_cli,
    operatorsdk_namespace,
    operatorsdk_package_name,
    catalog_channel,
    catalog_source_name,
    konflux_pull_secret_name,
    operatorsdk_timeout,
    catalog_only,
):
    if catalog_only:
        pytest.skip("KONFLUX_CATALOG_ONLY is set - leaving the CatalogSource for manual install")
    install_subscription_with_sa_fixup(
        run_cli,
        operatorsdk_namespace,
        operatorsdk_package_name,
        catalog_channel,
        catalog_source_name,
        konflux_pull_secret_name,
        operatorsdk_timeout,
    )


def test_operator_deployment_ready(run_cli, operatorsdk_namespace, catalog_only):
    if catalog_only:
        pytest.skip("KONFLUX_CATALOG_ONLY is set - leaving the CatalogSource for manual install")
    wait_deployment_ready(run_cli, operatorsdk_namespace)
