"""pytest fixtures for the operator lifecycle tests (lifecycle/operatorsdk).

Like lifecycle/helm, these tests manage the coraza-kubernetes-operator
installation itself rather than sending traffic through an already-deployed
gateway - here via `operator-sdk run bundle` / `operator-sdk cleanup` against
an OLM bundle image, instead of `helm upgrade --install` / `helm uninstall`.
Config is env-var only (no CLI options) for the same reason as lifecycle/helm:
a dedicated CI step, not something iterated on ad hoc.

The ImageDigestMirrorSet (IDMS) deploy/undeploy/query utility tests
previously lived here but moved to lifecycle/utils/idms - they're
independent of the install method (helm vs. operator-sdk) used afterwards.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it at all - only an explicit
`pytest lifecycle/operatorsdk` runs it. That means it can't inherit
tests/conftest.py's fixtures (conftest.py inheritance follows directory
ancestry, and this isn't nested under tests/), so run_cli is duplicated here
rather than imported, same as lifecycle/helm/conftest.py.
"""

import logging
import os
import subprocess

import pytest
from waf_api import DOWNSTREAM_PACKAGE_NAME


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def operatorsdk_bundle_image():
    bundle_image = os.environ.get("OPERATORSDK_BUNDLE_IMAGE")
    if not bundle_image:
        pytest.fail("OPERATORSDK_BUNDLE_IMAGE is required")
    return bundle_image


@pytest.fixture(scope="session")
def operatorsdk_package_name():
    # This is a downstream bundle (see lifecycle/konflux/operatorsdk's
    # equivalent default), so it defaults to DOWNSTREAM_PACKAGE_NAME - see
    # tests/waf_api.py - rather than its own literal, so this and
    # info/test_istio_info.py's CSV lookup can't drift out of sync again.
    return os.environ.get("OPERATORSDK_PACKAGE_NAME", DOWNSTREAM_PACKAGE_NAME)


@pytest.fixture(scope="session")
def operatorsdk_namespace():
    return os.environ.get("OPERATORSDK_NAMESPACE", "openshift-waf")


@pytest.fixture(scope="session")
def operatorsdk_install_mode():
    return os.environ.get("OPERATORSDK_INSTALL_MODE")


@pytest.fixture(scope="session")
def operatorsdk_timeout():
    return os.environ.get("OPERATORSDK_TIMEOUT", "5m")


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
