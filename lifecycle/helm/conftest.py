"""pytest fixtures for the operator lifecycle tests (lifecycle/helm).

Unlike tests/rules and tests/engine, which send HTTP traffic through an
already-deployed gateway, these tests manage the coraza-kubernetes-operator
Helm release itself. Config is env-var only (no CLI options): these tests
are run as a dedicated, narrowly-scoped CI step rather than iterated on
ad hoc, so a fixed set of env vars (reused from
_examples/test_getting_started_kubernetes.sh) is simpler than CLI flags
nobody needs to override inline.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it at all - only an explicit
`pytest lifecycle/helm` runs it. That means it can't inherit tests/conftest.py's
fixtures (conftest.py inheritance follows directory ancestry, and this isn't
nested under tests/), so run_cli is duplicated here rather than imported -
it's the only one of tests/conftest.py's fixtures these tests actually use.
"""

import logging
import os
import subprocess

import pytest


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def helm_release_name():
    return os.environ.get("HELM_RELEASE_NAME", "coraza-kubernetes-operator")


@pytest.fixture(scope="session")
def helm_chart():
    return os.environ.get("HELM_CHART", "coraza-kubernetes-operator/coraza-kubernetes-operator")


@pytest.fixture(scope="session")
def helm_repo_url():
    return os.environ.get(
        "HELM_REPO_URL", "https://networking-incubator.github.io/coraza-kubernetes-operator/"
    )


@pytest.fixture(scope="session")
def helm_namespace():
    return os.environ.get("HELM_NAMESPACE", "coraza-system")


@pytest.fixture(scope="session")
def helm_values_file():
    return os.environ.get("HELM_VALUES_FILE")


@pytest.fixture(scope="session")
def helm_openshift_set_values():
    """--set values applied on top of helm_values_file for the OpenShift install variant.

    Defaults to openshift.enabled=true, which the chart uses to skip the
    hardcoded runAsUser/fsGroup it sets for vanilla Kubernetes - OpenShift's
    restricted SCC assigns those from the namespace's allocated range instead
    and rejects a hardcoded value outside it.
    """
    raw = os.environ.get("HELM_OPENSHIFT_SET_VALUES", "openshift.enabled=true")
    return [v for v in raw.split(",") if v]


@pytest.fixture(scope="session")
def run_cli():
    """Run a local CLI command (helm, kubectl, ...), logging it and its output.

    Returns the subprocess.CompletedProcess uninspected - callers assert on
    .returncode themselves, so failure messages stay specific to each step.
    Logged at INFO/DEBUG so `pytest --log-cli-level=info` (or a failure's
    "Captured log call" section) shows exactly what ran, in test order.
    Session-scoped (it holds no state) so module/session-scoped fixtures
    elsewhere, like helm_repo, can depend on it too.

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
