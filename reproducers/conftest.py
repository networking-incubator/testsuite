"""pytest fixtures for the bug reproducers (reproducers/).

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it - only an explicit `pytest
reproducers/...` runs it, since some reproducers (e.g. reproducers/engine)
deliberately break a live deployment to demonstrate a known bug. That means
it can't inherit tests/conftest.py's fixtures (conftest inheritance follows
directory ancestry, and this isn't nested under tests/), so run_cli is
duplicated here rather than imported - same pattern as lifecycle/helm and
sanity.
"""

import logging
import subprocess

import pytest


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def run_cli():
    """Run a local CLI command (helm, kubectl, ...), logging it and its output.

    Returns the subprocess.CompletedProcess uninspected - callers assert on
    .returncode themselves, so failure messages stay specific to each step.

    Duplicated from tests/conftest.py rather than shared - see this module's
    docstring for why.
    """

    def run(*args, timeout=120):
        logger.info("$ %s", " ".join(args))
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            # A hung command (e.g. `kubectl delete namespace` waiting on a
            # namespace stuck in Terminating behind a dead finalizer/webhook)
            # would otherwise block the whole test run forever.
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
