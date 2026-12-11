"""pytest fixtures for the Konflux-registry operator-sdk lifecycle tests
(lifecycle/konflux/operatorsdk).

Like lifecycle/operatorsdk, these install/uninstall the
coraza-kubernetes-operator itself via `operator-sdk run bundle` /
`operator-sdk cleanup`. The difference is the bundle/operator images come
from a Konflux build registry (e.g. `image-rbac-proxy...`) that isn't
publicly pullable, so a pull secret has to be created in the target
namespace and attached to the service accounts that actually pull those
images - see test_konflux_operatorsdk_install.py and
../../../../test-bundle-no-catalog.md for why that needs a fixup *after* the
CSV installs, not just a `--pull-secret-name` flag up front.

The install test also installs servicemeshoperator3 (OSSM/Sail) first if its
EnvoyFilter CRD isn't already present - the waf operator blocks at startup
waiting for it, and nothing in its OLM bundle declares that dependency yet;
see ../../../../csv-required-istio-api.md.

Config is env-var only (no CLI options), same rationale as lifecycle/helm
and lifecycle/operatorsdk: a dedicated CI step, not something iterated on
ad hoc. Env vars are prefixed KONFLUX_ rather than reusing lifecycle/
operatorsdk's OPERATORSDK_* names, so both suites can run against the same
cluster/CI pipeline without one's env vars silently feeding the other -
except the namespace default, which intentionally does match (both are
downstream/OLM installs): operatorsdk_namespace defaults to
tests/waf_api.py's DOWNSTREAM_NAMESPACE, the same namespace
reproducers/engine's detect_operator_namespace() fallback checks first, so
an operator installed by this suite is still found by anything elsewhere
that doesn't know (or care) how it got installed.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it at all - only an explicit
`pytest lifecycle/konflux/operatorsdk` runs it. That means it can't inherit
tests/conftest.py's or lifecycle/operatorsdk/conftest.py's fixtures
(conftest.py inheritance follows directory ancestry), so run_cli is
duplicated here rather than imported, same as the other lifecycle suites.
"""

import logging
import os
import subprocess

import pytest
from waf_api import DOWNSTREAM_NAMESPACE, DOWNSTREAM_PACKAGE_NAME


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def konflux_pull_secret_file():
    secret_file = os.environ.get("KONFLUX_PULL_SECRET_FILE")
    if not secret_file:
        pytest.fail("KONFLUX_PULL_SECRET_FILE is required")
    if not os.path.isfile(secret_file):
        pytest.fail(f"KONFLUX_PULL_SECRET_FILE does not exist: {secret_file}")
    return secret_file


@pytest.fixture(scope="session")
def konflux_pull_secret_name():
    return os.environ.get("KONFLUX_PULL_SECRET_NAME", "konflux-registry")


@pytest.fixture(scope="session")
def operatorsdk_bundle_image():
    bundle_image = os.environ.get("KONFLUX_OPERATORSDK_BUNDLE_IMAGE")
    if not bundle_image:
        pytest.fail("KONFLUX_OPERATORSDK_BUNDLE_IMAGE is required")
    return bundle_image


@pytest.fixture(scope="session")
def operatorsdk_package_name():
    # Defaults to DOWNSTREAM_PACKAGE_NAME (tests/waf_api.py) rather than its
    # own literal - see lifecycle/operatorsdk's equivalent fixture and
    # info/test_istio_info.py's CSV lookup, which rely on the same constant
    # so all three can't silently drift out of sync again.
    return os.environ.get("KONFLUX_OPERATORSDK_PACKAGE_NAME", DOWNSTREAM_PACKAGE_NAME)


@pytest.fixture(scope="session")
def operatorsdk_namespace():
    # This is a downstream (OLM) install, same as lifecycle/operatorsdk, so
    # it defaults to DOWNSTREAM_NAMESPACE - see tests/waf_api.py - rather
    # than its own one-off default, so anything elsewhere in the suite that
    # looks for an already-installed operator (e.g.
    # reproducers/engine's detect_operator_namespace() fallback) finds it
    # without being told where it went.
    return os.environ.get("KONFLUX_OPERATORSDK_NAMESPACE", DOWNSTREAM_NAMESPACE)


@pytest.fixture(scope="session")
def operatorsdk_install_mode():
    return os.environ.get("KONFLUX_OPERATORSDK_INSTALL_MODE")


@pytest.fixture(scope="session")
def operatorsdk_timeout():
    return os.environ.get("KONFLUX_OPERATORSDK_TIMEOUT", "5m")


@pytest.fixture(scope="session")
def service_mesh_package():
    return os.environ.get("KONFLUX_SERVICE_MESH_PACKAGE", "servicemeshoperator3")


@pytest.fixture(scope="session")
def service_mesh_channel():
    return os.environ.get("KONFLUX_SERVICE_MESH_CHANNEL", "stable")


@pytest.fixture(scope="session")
def service_mesh_source():
    return os.environ.get("KONFLUX_SERVICE_MESH_SOURCE", "redhat-operators")


@pytest.fixture(scope="session")
def service_mesh_namespace():
    return os.environ.get("KONFLUX_SERVICE_MESH_NAMESPACE", "openshift-operators")


@pytest.fixture(scope="session")
def run_cli():
    """Run a local CLI command (operator-sdk, kubectl, ...), logging it and
    its output.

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
            # A hung command (e.g. `operator-sdk cleanup` waiting on a
            # namespace stuck behind a dead finalizer/webhook) would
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
