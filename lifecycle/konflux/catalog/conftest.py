"""pytest fixtures for the on-the-fly FBC catalog install test
(lifecycle/konflux/catalog).

Alternative to ../operatorsdk's `operator-sdk run bundle`: this renders the
same Konflux-hosted bundle image into a real File-Based Catalog image with
`opm`, pushes it to the OpenShift-internal image registry (so the
CatalogSource pod's pull needs no extra credentials - same-namespace pulls
get the namespace's own `default` dockercfg secret automatically), and
installs through a normal CatalogSource -> OperatorGroup -> Subscription ->
CSV flow instead of operator-sdk's implicit temporary catalog. See
_lifecycle.py and ../../../../test-bundle-no-catalog.md ("When you'd still
want a real FBC catalog image instead") for why this variant exists
alongside ../operatorsdk.

Unlike ../operatorsdk, this is OpenShift-specific (it needs the internal
image registry, reached via a port-forward to its Service rather than its
not-always-present external Route - see _lifecycle.py's
build_and_push_catalog_image) and does NOT install Service Mesh itself - it
assumes envoyfilters.networking.istio.io is already on the cluster; see
../../misc/servicemesh if it isn't.

Config is env-var only (no CLI options), same rationale as the other
lifecycle suites: a dedicated CI step, not something iterated on ad hoc.
WAF_BUNDLE_IMAGE, WAF_PACKAGE_NAME, WAF_OPERATOR_NAMESPACE, WAF_TIMEOUT, and
WAF_PULL_SECRET_FILE are shared with every other lifecycle variant (including
../operatorsdk - same underlying bundle image/credential, only how it gets
installed differs); KONFLUX_PULL_SECRET_NAME and KONFLUX_CATALOG_* stay
prefixed for whatever's specific to this catalog flow and has no equivalent
elsewhere (WAF_CHANNEL is the one exception - also shared, see ../../catalog and
../../utils/catalog-build).

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a
bare `pytest`/`make test` never discovers it - only an explicit
`pytest lifecycle/konflux/catalog` runs it. That means it can't inherit
tests/conftest.py's or ../operatorsdk's fixtures (conftest.py inheritance
follows directory ancestry), so run_cli and the bundle/pull-secret fixtures
are duplicated here rather than imported, same as the other lifecycle
suites.
"""

import logging
import os
import shutil
import subprocess

import pytest
from waf_api import DOWNSTREAM_NAMESPACE, DOWNSTREAM_PACKAGE_NAME


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def konflux_pull_secret_file():
    secret_file = os.environ.get("WAF_PULL_SECRET_FILE")
    if not secret_file:
        pytest.fail("WAF_PULL_SECRET_FILE is required")
    if not os.path.isfile(secret_file):
        pytest.fail(f"WAF_PULL_SECRET_FILE does not exist: {secret_file}")
    return secret_file


@pytest.fixture(scope="session")
def konflux_pull_secret_name():
    return os.environ.get("KONFLUX_PULL_SECRET_NAME", "konflux-registry")


@pytest.fixture(scope="session")
def operatorsdk_bundle_image():
    bundle_image = os.environ.get("WAF_BUNDLE_IMAGE")
    if not bundle_image:
        pytest.fail("WAF_BUNDLE_IMAGE is required")
    return bundle_image


@pytest.fixture(scope="session")
def operatorsdk_package_name():
    # Defaults to DOWNSTREAM_PACKAGE_NAME (tests/waf_api.py), same as
    # ../operatorsdk - both install the Konflux-built downstream bundle, only
    # the install mechanism differs.
    return os.environ.get("WAF_PACKAGE_NAME", DOWNSTREAM_PACKAGE_NAME)


@pytest.fixture(scope="session")
def operatorsdk_namespace():
    # Shared with every other lifecycle variant - the waf operator's CSV
    # only supports the AllNamespaces install mode, so there's no supported
    # way to run two variants against the same cluster at once regardless.
    # Defaults to the same DOWNSTREAM_NAMESPACE, so anything elsewhere that
    # looks for an already-installed operator (e.g.
    # reproducers/engine's detect_operator_namespace()) finds it regardless
    # of which variant installed it.
    return os.environ.get("WAF_OPERATOR_NAMESPACE", DOWNSTREAM_NAMESPACE)


@pytest.fixture(scope="session")
def operatorsdk_timeout():
    return os.environ.get("WAF_TIMEOUT", "5m")


@pytest.fixture(scope="session")
def catalog_only():
    # Stops install_catalog.py after the CatalogSource is READY instead of also
    # creating the OperatorGroup/Subscription and waiting for the operator
    # Deployment - e.g. to inspect/install the operator manually from the
    # console's Software Catalog afterward. Off by default: the normal case
    # is a complete, unattended install.
    return os.environ.get("KONFLUX_CATALOG_ONLY", "").strip().lower() in ("1", "true", "yes")


@pytest.fixture(scope="session")
def catalog_source_name(operatorsdk_package_name):
    return os.environ.get("KONFLUX_CATALOG_SOURCE_NAME", f"{operatorsdk_package_name}-catalog")


@pytest.fixture(scope="session")
def catalog_channel():
    # Authored from scratch, not read off the bundle: opm render of a bare
    # bundle image only emits an olm.bundle doc, not channel membership, so
    # this flow picks the channel name itself. dev-preview (not alpha)
    # signals this catalog is an ephemeral test artifact, not a supported one.
    return os.environ.get("WAF_CHANNEL", "dev-preview")


@pytest.fixture(scope="session")
def catalog_image_repo():
    return os.environ.get("KONFLUX_CATALOG_IMAGE_REPO", "waf-operator-catalog")


@pytest.fixture(scope="session")
def catalog_opm_image():
    # Keep in sync with OPM_VERSION in coraza-kubernetes-operator/Makefile.
    return os.environ.get("KONFLUX_CATALOG_OPM_IMAGE", "quay.io/operator-framework/opm:v1.64.0")


@pytest.fixture(scope="module")
def catalog_configs_dir(request, tmp_path_factory):
    """Directory to render the FBC catalog config into (see
    _lifecycle.py's render_catalog_config/build_and_push_catalog_image).

    When --test-run-name/TEST_RUN_NAME is set, this is
    .reports/<name>/catalog/configs instead of pytest's usual tmp dir, so the
    rendered catalog.yaml, generated Dockerfile, and build context survive
    the run for later debugging - pytest's tmp dirs get pruned/reused across
    runs, which makes them useless for that. Same .reports/ convention
    tests/pytest_test_run_name.py already uses for the HTML/JUnit/log report
    files, registered globally (see pyproject.toml's addopts), so
    request.config.getoption works here despite this module living outside
    tests/.

    Without a run name, falls back to a plain pytest tmp dir, same as
    before - this is purely a debugging convenience, not required to run.
    """
    test_run_name = request.config.getoption("--test-run-name") or os.environ.get("TEST_RUN_NAME")
    if not test_run_name:
        return str(tmp_path_factory.mktemp("catalog") / "configs")

    base = os.path.join(".reports", test_run_name, "catalog")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "configs")


@pytest.fixture(scope="session", autouse=True)
def catalog_tooling_available():
    # Fails fast with a clear message rather than an uncaught
    # FileNotFoundError mid-test - run_cli only catches a timeout, not a
    # missing binary (see testsuite/info/test_istio_info.py for the same gap
    # found and worked around there). skopeo is needed for the registry push
    # (see _lifecycle.py's build_and_push_catalog_image for why).
    for binary in ("opm", "oc", "skopeo"):
        if not shutil.which(binary):
            pytest.fail(f"{binary} not found on PATH - required for lifecycle/konflux/catalog")


def _cli_available(run_cli, *args):
    try:
        return run_cli(*args).returncode == 0
    except FileNotFoundError:
        return False


@pytest.fixture(scope="session")
def container_tool(run_cli):
    # Duplicates (doesn't import - different project) the detection order in
    # coraza-kubernetes-operator/hack/lib/container_runtime.py.
    override = os.environ.get("CONTAINER_TOOL", "").strip()
    if override:
        if override not in ("docker", "podman"):
            pytest.fail(f"CONTAINER_TOOL must be 'docker' or 'podman', got {override!r}")
        return override
    if _cli_available(run_cli, "docker", "info"):
        return "docker"
    if _cli_available(run_cli, "podman", "version"):
        return "podman"
    pytest.fail("neither docker nor podman is available on PATH")


@pytest.fixture(scope="session")
def run_cli():
    """Run a local CLI command (opm, oc, kubectl, a container tool, ...),
    logging it and its output.

    Returns the subprocess.CompletedProcess uninspected - callers assert on
    .returncode themselves, so failure messages stay specific to each step.
    Session-scoped (it holds no state) so module/session-scoped fixtures
    elsewhere can depend on it too.

    Duplicated from ../operatorsdk/conftest.py rather than imported - see
    this module's docstring for why.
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
