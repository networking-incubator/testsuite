"""pytest fixtures for the sanity checks (sanity/).

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it - only an explicit `pytest sanity`
runs it. That means it can't inherit tests/conftest.py's fixtures (conftest
inheritance follows directory ancestry, and this isn't nested under tests/),
so run_cli is duplicated here rather than imported - same pattern as
lifecycle/helm/conftest.py.
"""

import logging
import subprocess

import pytest


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def run_cli():
    """Run a local CLI command, logging it and its output.

    Returns the subprocess.CompletedProcess uninspected - callers assert on
    .returncode themselves, so failure messages stay specific to each check.

    Duplicated from tests/conftest.py rather than shared - see this module's
    docstring for why.
    """

    def run(*args, timeout=30):
        logger.info("$ %s", " ".join(args))
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
            logger.warning("command failed to run: %s: %s", " ".join(args), exc)
            return subprocess.CompletedProcess(args, returncode=127, stdout="", stderr=str(exc))
        if result.stdout:
            logger.debug("stdout:\n%s", result.stdout)
        if result.stderr:
            logger.debug("stderr:\n%s", result.stderr)
        return result

    return run
