"""pytest fixtures for the global pull secret utility tests
(lifecycle/utils/pullsecret).

Merges/removes registry credentials in the cluster's global pull secret
(`openshift-config/pull-secret`) - e.g. so kubelet can pull images from a
pre-GA registry (by default registry.stage.redhat.io) that isn't covered by
whatever credentials the cluster installer originally provisioned - before
installing the operator via any lifecycle suite, or applying an IDMS (see
../idms) that redirects pulls there. Lives in its own module (not under any
one install method) since it's independent of how the operator gets
installed afterwards. Config is env-var only (no CLI options), same
reasoning as ../idms and lifecycle/operatorsdk.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it at all - only an explicit
`pytest lifecycle/utils/pullsecret` runs it. That means it can't inherit
tests/conftest.py's fixtures (conftest.py inheritance follows directory
ancestry, and this isn't nested under tests/), so run_cli is duplicated here
rather than imported, same as ../idms/conftest.py. is_openshift is imported
(not duplicated), the same way lifecycle modules already import
tests/waf_api.py: it's a plain function, not a fixture, in
tests/k8s_helpers.py (generic, not waf-specific), made importable from
anywhere via pythonpath = ["tests"] in pyproject.toml.
"""

import logging
import os
import subprocess

import pytest
from k8s_helpers import is_openshift


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session", autouse=True)
def require_openshift(run_cli):
    """Skip every test in this module on a non-OpenShift cluster (e.g. kind).

    openshift-config/pull-secret - and the Machine Config Operator that
    propagates it to every node - only exist on OpenShift; there's no
    cluster-wide pull secret concept to merge into otherwise. Session-scoped
    autouse so it runs (and, on kind, skips) before any other fixture here,
    including pullsecret_file, which would otherwise fail on a missing
    WAF_PULL_SECRET_FILE before this ever gets a chance to explain why that
    doesn't matter on this cluster.
    """
    if not is_openshift(run_cli):
        pytest.skip(
            "not an OpenShift cluster - openshift-config/pull-secret doesn't apply here; "
            "see README.md for kind alternatives (kind load docker-image, or a "
            "per-namespace Secret + default SA patch)"
        )


@pytest.fixture(scope="session")
def pullsecret_name():
    return os.environ.get("PULLSECRET_NAME", "pull-secret")


@pytest.fixture(scope="session")
def pullsecret_namespace():
    return os.environ.get("PULLSECRET_NAMESPACE", "openshift-config")


@pytest.fixture(scope="session")
def pullsecret_registry():
    # Documentation/logging default only - the actual merge/removal acts on
    # every registry key present in pullsecret_file's "auths", not just this
    # one. See install_pullsecret.py.
    return os.environ.get("PULLSECRET_REGISTRY", "registry.stage.redhat.io")


@pytest.fixture(scope="session")
def pullsecret_file():
    # WAF_PULL_SECRET_FILE, not a PULLSECRET_* name - shared with
    # ../../konflux/operatorsdk and ../../konflux/catalog: same kind of
    # credentials file (a .dockerconfigjson), just applied differently here
    # (merged into the cluster-wide openshift-config/pull-secret) than there
    # (a per-namespace Secret + SA patch).
    secret_file = os.environ.get("WAF_PULL_SECRET_FILE")
    if not secret_file:
        pytest.fail("WAF_PULL_SECRET_FILE is required")
    if not os.path.isfile(secret_file):
        pytest.fail(f"WAF_PULL_SECRET_FILE does not exist: {secret_file}")
    return secret_file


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
