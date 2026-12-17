"""pytest fixtures for the pre-built-catalog install lifecycle tests
(lifecycle/catalog).

Installs the coraza-kubernetes-operator from an already-built FBC catalog
image (WAF_CATALOG_IMAGE) through a normal
CatalogSource -> OperatorGroup -> Subscription -> CSV flow. Unlike the
removed lifecycle/catalog-idms and lifecycle/catalog-push, this module
doesn't build a catalog image itself (see ../utils/catalog-build for that),
apply an ImageDigestMirrorSet (see ../utils/idms), or inject any pull
secret (see ../utils/pullsecret) - it assumes, without checking, that
whatever WAF_CATALOG_IMAGE needs to be pulled is already in place, and only
focuses on the catalog -> operator install path.

Installing the CatalogSource and installing the operator from it are two
separate steps (install_catalog.py, install_operator.py) rather than one
install.py with an "only the catalog" flag - running just
install_catalog.py *is* the catalog-only install; there's no separate mode
to opt into. Uninstalling mirrors this split (uninstall_operator.py,
uninstall_catalog.py), each deleting exactly what its install_*.py
counterpart created, in dependency order, rather than deleting the
namespace outright and trusting OLM's own asynchronous cleanup/finalizers
to race to completion first.

The CatalogSource is created in "openshift-marketplace", not
WAF_OPERATOR_NAMESPACE - the conventional namespace for a CatalogSource meant
to be visible cluster-wide (the same one OLM's own shipped CatalogSources
live in), independent of whatever namespace the operator itself ends up
installed into. See catalog_source_namespace/catalog_namespace below.

Config is env-var only (no CLI options), same rationale as the other
lifecycle suites: a dedicated CI step, not something iterated on ad hoc.
WAF_PACKAGE_NAME, WAF_OPERATOR_NAMESPACE, WAF_CHANNEL, and WAF_TIMEOUT are shared with
every other lifecycle variant - set once, then pick whichever install
method to run.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a
bare `pytest`/`make test` never discovers it - only an explicit
`pytest lifecycle/catalog` runs it. That means it can't inherit
tests/conftest.py's fixtures (conftest.py inheritance follows directory
ancestry), so run_cli is duplicated here rather than imported, same as the
other lifecycle suites.
"""

import logging
import os
import subprocess

import pytest
from waf_api import DOWNSTREAM_NAMESPACE, DOWNSTREAM_PACKAGE_NAME


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def catalog_image():
    image = os.environ.get("WAF_CATALOG_IMAGE")
    if not image:
        pytest.fail(
            "WAF_CATALOG_IMAGE is required - a pre-built FBC catalog image ref; "
            "see ../utils/catalog-build to build one from a bundle image"
        )
    return image


@pytest.fixture(scope="session")
def catalog_package_name():
    return os.environ.get("WAF_PACKAGE_NAME", DOWNSTREAM_PACKAGE_NAME)


@pytest.fixture(scope="session")
def catalog_namespace():
    # Where the OperatorGroup/Subscription/CSV/Deployment go - not where
    # the CatalogSource goes, see catalog_source_namespace below. Shared
    # with every other lifecycle variant - the waf operator's CSV only
    # supports the AllNamespaces install mode, so there's no supported way
    # to run two variants against the same cluster at once regardless.
    # Defaults to DOWNSTREAM_NAMESPACE, so anything elsewhere that looks for
    # an already-installed operator (e.g. reproducers/engine's
    # detect_operator_namespace()) finds it regardless of which variant
    # installed it.
    return os.environ.get("WAF_OPERATOR_NAMESPACE", DOWNSTREAM_NAMESPACE)


@pytest.fixture(scope="session")
def catalog_source_namespace():
    # "openshift-marketplace" is where OLM's own shipped CatalogSources
    # (redhat-operators, community-operators, ...) live, and is the
    # conventional namespace for any CatalogSource meant to be visible
    # cluster-wide in the console's Software Catalog - unlike
    # catalog_namespace (the operator's own install namespace), which is
    # only ever meaningful to Subscriptions/OperatorGroups created in it.
    # Already exists on every OpenShift cluster, so unlike catalog_namespace
    # nothing here ever needs to create it.
    return os.environ.get("WAF_CATALOG_SOURCE_NAMESPACE", "openshift-marketplace")


@pytest.fixture(scope="session")
def catalog_channel():
    return os.environ.get("WAF_CHANNEL", "stable")


@pytest.fixture(scope="session")
def catalog_source_name(catalog_package_name):
    return os.environ.get("CATALOG_SOURCE_NAME", f"{catalog_package_name}-catalog")


@pytest.fixture(scope="session")
def catalog_timeout():
    return os.environ.get("WAF_TIMEOUT", "5m")


@pytest.fixture(scope="session")
def run_cli():
    """Run a local CLI command (kubectl, ...), logging it and its output.

    Returns the subprocess.CompletedProcess uninspected - callers assert on
    .returncode themselves, so failure messages stay specific to each step.
    Logged at INFO/DEBUG so `pytest --log-cli-level=info` (or a failure's
    "Captured log call" section) shows exactly what ran, in test order.
    Session-scoped (it holds no state) so module/session-scoped fixtures
    elsewhere can depend on it too.

    Duplicated from tests/conftest.py rather than imported - see this
    module's docstring for why.
    """

    def run(*args, timeout=300, input=None):
        logger.info("$ %s", " ".join(args))
        try:
            result = subprocess.run(
                args, capture_output=True, text=True, timeout=timeout, input=input
            )
        except subprocess.TimeoutExpired as exc:
            # A hung command (e.g. `kubectl wait` on a stuck rollout) would
            # otherwise block the whole test run forever.
            logger.warning("command timed out after %ss: %s", timeout, " ".join(args))
            return subprocess.CompletedProcess(
                args,
                returncode=124,
                stdout=exc.stdout or "",
                stderr=exc.stderr or f"timed out after {timeout}s",
            )
        if result.stdout:
            logger.debug("stdout:\n%s", result.stdout)
        if result.stderr:
            logger.debug("stderr:\n%s", result.stderr)
        return result

    return run
