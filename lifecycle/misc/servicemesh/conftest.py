"""pytest fixtures for the Service Mesh prerequisite test (lifecycle/misc/servicemesh).

Independent of the waf operator's own install method (Helm, operator-sdk,
Konflux-registry operator-sdk): any of them can block at startup waiting for
Service Mesh's EnvoyFilter CRD (see test_servicemesh_install.py), so this
lives on its own rather than under any one of those lifecycle suites - same
reasoning as lifecycle/utils/idms living apart from lifecycle/operatorsdk.
Config is env-var only (no CLI options), same rationale as the other
lifecycle suites: a dedicated CI step, not something iterated on ad hoc.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it at all - only an explicit
`pytest lifecycle/misc/servicemesh` runs it. That means it can't inherit
tests/conftest.py's fixtures (conftest.py inheritance follows directory
ancestry, and this isn't nested under tests/), so run_cli is duplicated here
rather than imported, same as the other lifecycle suites.
"""

import logging
import os
import subprocess

import pytest


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def service_mesh_package():
    return os.environ.get("SERVICE_MESH_PACKAGE", "servicemeshoperator3")


@pytest.fixture(scope="session")
def service_mesh_channel():
    return os.environ.get("SERVICE_MESH_CHANNEL", "stable")


@pytest.fixture(scope="session")
def service_mesh_source():
    return os.environ.get("SERVICE_MESH_SOURCE", "redhat-operators")


@pytest.fixture(scope="session")
def service_mesh_namespace():
    return os.environ.get("SERVICE_MESH_NAMESPACE", "openshift-operators")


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
