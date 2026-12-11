"""pytest fixtures for the on-the-fly FBC catalog build utility test
(lifecycle/utils/catalog-build).

Renders a bundle image into a standalone File-Based Catalog (FBC) with
`opm`, builds it into a catalog image, and pushes that image into the
OpenShift-internal registry - see _lifecycle.py. Produces a CatalogSource-
ready image ref for ../../catalog to consume via WAF_CATALOG_IMAGE; it does not
install anything itself (no CatalogSource/OperatorGroup/Subscription), so
it has no uninstall.py - see build.py.

Lives in its own module (not under ../../catalog) since building a catalog
image and installing an operator from one are independent concerns: a
catalog image might equally come from a CI pipeline's own build step, in
which case this module isn't needed at all.

Pushes into the same namespace ../../catalog creates its CatalogSource in
(WAF_CATALOG_SOURCE_NAMESPACE, "openshift-marketplace" by default) deliberately
- same-namespace image pulls get that namespace's own `default` dockercfg
secret automatically, so the result is pullable by the CatalogSource there
with no pull secret of its own. Unlike WAF_OPERATOR_NAMESPACE (where the
operator itself installs), this namespace already exists on every
OpenShift cluster, so there's no namespace-creation step here. This assumes
the namespace's own pull secret (or the cluster's, see ../pullsecret)
already covers whatever registry WAF_BUNDLE_IMAGE lives on - this module
doesn't check or configure that itself.

Config is env-var only (no CLI options), same rationale as the other
lifecycle suites: a dedicated CI step, not something iterated on ad hoc.
WAF_BUNDLE_IMAGE, WAF_PACKAGE_NAME, WAF_CATALOG_SOURCE_NAMESPACE, and WAF_CHANNEL are
shared with every other lifecycle variant - set once, then pick whichever
install method to run.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a
bare `pytest`/`make test` never discovers it - only an explicit
`pytest lifecycle/utils/catalog-build` runs it. That means it can't inherit
tests/conftest.py's fixtures (conftest.py inheritance follows directory
ancestry), so run_cli and the catalog-build fixtures are duplicated here
rather than imported, same as the other lifecycle suites.
"""

import logging
import os
import shutil
import subprocess

import pytest
from waf_api import DOWNSTREAM_PACKAGE_NAME


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def catalog_build_bundle_image():
    bundle_image = os.environ.get("WAF_BUNDLE_IMAGE")
    if not bundle_image:
        pytest.fail("WAF_BUNDLE_IMAGE is required")
    return bundle_image


@pytest.fixture(scope="session")
def catalog_build_package_name():
    return os.environ.get("WAF_PACKAGE_NAME", DOWNSTREAM_PACKAGE_NAME)


@pytest.fixture(scope="session")
def catalog_build_namespace():
    # WAF_CATALOG_SOURCE_NAMESPACE, not a CATALOG_BUILD_* one - deliberately
    # shared with ../../catalog's own CatalogSource namespace var, since the
    # pushed image is only pull-secret-free from the namespace it was pushed
    # into. See this module's docstring.
    return os.environ.get("WAF_CATALOG_SOURCE_NAMESPACE", "openshift-marketplace")


@pytest.fixture(scope="session")
def catalog_build_channel():
    return os.environ.get("WAF_CHANNEL", "stable")


@pytest.fixture(scope="session")
def catalog_build_image_repo():
    return os.environ.get("CATALOG_BUILD_IMAGE_REPO", "waf-operator-catalog")


@pytest.fixture(scope="session")
def catalog_build_opm_image():
    # Keep in sync with OPM_VERSION in coraza-kubernetes-operator/Makefile.
    return os.environ.get("CATALOG_BUILD_OPM_IMAGE", "quay.io/operator-framework/opm:v1.64.0")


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


@pytest.fixture(scope="module")
def catalog_image_file(request):
    """Path build.py writes the final pushed image ref to, for easy
    copy-paste into ../../catalog's WAF_CATALOG_IMAGE.

    Only meaningful (non-None) when --test-run-name/TEST_RUN_NAME is set -
    same .reports/<name>/ convention as catalog_configs_dir.
    """
    test_run_name = request.config.getoption("--test-run-name") or os.environ.get("TEST_RUN_NAME")
    if not test_run_name:
        return None
    base = os.path.join(".reports", test_run_name, "catalog")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "catalog-image.txt")


@pytest.fixture(scope="session", autouse=True)
def catalog_tooling_available():
    # Fails fast with a clear message rather than an uncaught
    # FileNotFoundError mid-test - run_cli only catches a timeout, not a
    # missing binary. skopeo is needed for the registry push (see
    # _lifecycle.py's build_and_push_catalog_image for why).
    for binary in ("opm", "oc", "skopeo"):
        if not shutil.which(binary):
            pytest.fail(f"{binary} not found on PATH - required for lifecycle/utils/catalog-build")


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
    """Run a local CLI command (opm, oc, kubectl, skopeo, a container tool,
    ...), logging it and its output.

    Returns the subprocess.CompletedProcess uninspected - callers assert on
    .returncode themselves, so failure messages stay specific to each step.
    Session-scoped (it holds no state) so module/session-scoped fixtures
    elsewhere can depend on it too.

    Duplicated from ../idms/conftest.py rather than imported - see this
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
