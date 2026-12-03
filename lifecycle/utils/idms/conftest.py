"""pytest fixtures for the IDMS utility tests (lifecycle/utils/idms).

Deploys/undeploys/queries an ImageDigestMirrorSet (IDMS) to override pull
locations - e.g. pointing an image reference at an alternate build location
or mirror - before installing the operator via either lifecycle/helm or
lifecycle/operatorsdk. Lives in its own module (not under
lifecycle/operatorsdk) since it's independent of the install method used
afterwards. Config is env-var only (no CLI options), same reasoning as
lifecycle/helm and lifecycle/operatorsdk. Every source/mirror pair is
supplied by the caller via env vars - nothing about any specific registry or
mirror is hardcoded here.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it at all - only an explicit
`pytest lifecycle/utils/idms` runs it. That means it can't inherit
tests/conftest.py's fixtures (conftest.py inheritance follows directory
ancestry, and this isn't nested under tests/), so run_cli is duplicated here
rather than imported, same as lifecycle/helm/conftest.py and
lifecycle/operatorsdk/conftest.py.
"""

import logging
import os
import subprocess

import pytest


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def idms_name():
    return os.environ.get("IDMS_NAME", "waf-operator-testing-idms")


@pytest.fixture(scope="session")
def idms_mirrors():
    """Pairs of (source, mirror) for the ImageDigestMirrorSet.

    Read from a numbered set of env vars, IDMS_SOURCE_<n> and IDMS_MIRROR_<n>
    (n = 1, 2, ...), stopping at the first missing <n>. Both must be set
    together for a given <n>.
    """
    pairs = []
    n = 1
    while True:
        source = os.environ.get(f"IDMS_SOURCE_{n}")
        mirror = os.environ.get(f"IDMS_MIRROR_{n}")
        if not source and not mirror:
            break
        if not source or not mirror:
            pytest.fail(f"IDMS_SOURCE_{n} and IDMS_MIRROR_{n} must both be set")
        pairs.append((source, mirror))
        n += 1
    if not pairs:
        pytest.fail("set at least one IDMS_SOURCE_1/IDMS_MIRROR_1 pair")
    return pairs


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
            # A hung command (e.g. `kubectl wait mcp` waiting on a stuck
            # rollout) would otherwise block the whole test run forever.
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
