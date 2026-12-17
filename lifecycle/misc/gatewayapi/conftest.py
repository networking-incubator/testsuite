"""pytest fixtures for the OpenShift Gateway API prerequisite test
(lifecycle/misc/gatewayapi).

Like lifecycle/misc/servicemesh, this is independent of the waf operator's
own install method (Helm, operator-sdk, Konflux-registry operator-sdk), so it
lives on its own rather than under any one of those lifecycle suites.
Config is env-var only (no CLI options), same rationale as the other
lifecycle suites: a dedicated CI step, not something iterated on ad hoc.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it at all - only an explicit
`pytest lifecycle/misc/gatewayapi` runs it. That means it can't inherit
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
def gatewayclass_name():
    return os.environ.get("GATEWAYCLASS_NAME", "openshift-default")


@pytest.fixture(scope="session")
def gatewayclass_controller_name():
    return os.environ.get("GATEWAYCLASS_CONTROLLER_NAME", "openshift.io/gateway-controller/v1")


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
