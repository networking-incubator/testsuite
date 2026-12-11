"""On-the-fly FBC catalog build for the coraza-kubernetes-operator
(lifecycle/utils/catalog-build).

Renders WAF_BUNDLE_IMAGE into a standalone FBC catalog with `opm` and pushes it
into the OpenShift-internal registry (see conftest.py/_lifecycle.py) - the
built image ref is the only output, logged at INFO and (when
--test-run-name/TEST_RUN_NAME is set) written to
.reports/<name>/catalog/catalog-image.txt for copy-paste into
../../catalog's WAF_CATALOG_IMAGE.

No namespace-creation step: catalog_build_namespace
("openshift-marketplace" by default) already exists on every OpenShift
cluster, unlike ../../catalog's own operator-install namespace.

No uninstall.py either: this doesn't install anything, just pushes an
image. ../../catalog/uninstall_catalog.py takes care of removing it -
reading the pushed ref straight off the CatalogSource it's attached to
before deleting that CatalogSource - since catalog_build_namespace is never
deleted the way ../../catalog's own operator-install namespace is.
"""

import logging

from _lifecycle import build_and_push_catalog_image, render_catalog_config


logger = logging.getLogger(__name__)


def test_catalog_image_built_and_pushed(
    catalog_configs_dir,
    run_cli,
    container_tool,
    catalog_build_bundle_image,
    catalog_build_package_name,
    catalog_build_channel,
    catalog_build_opm_image,
    catalog_build_namespace,
    catalog_build_image_repo,
    catalog_image_file,
):
    render_catalog_config(
        run_cli,
        catalog_build_bundle_image,
        catalog_build_package_name,
        catalog_build_channel,
        catalog_configs_dir,
    )
    catalog_image = build_and_push_catalog_image(
        run_cli,
        container_tool,
        catalog_configs_dir,
        catalog_build_opm_image,
        catalog_build_namespace,
        catalog_build_image_repo,
    )
    assert catalog_image

    logger.info("WAF_CATALOG_IMAGE=%s", catalog_image)
    if catalog_image_file:
        with open(catalog_image_file, "w") as f:
            f.write(catalog_image + "\n")
        logger.info("written to %s", catalog_image_file)
