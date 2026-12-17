"""pytest fixtures for the IDMS utility tests (lifecycle/utils/idms).

Deploys/undeploys/queries an ImageDigestMirrorSet (IDMS) to override pull
locations - e.g. pointing an image reference at an alternate build location
or mirror - before installing the operator via either lifecycle/helm or
lifecycle/operatorsdk. Lives in its own module (not under
lifecycle/operatorsdk) since it's independent of the install method used
afterwards. Config is env-var only (no CLI options), same reasoning as
lifecycle/helm and lifecycle/operatorsdk. Every source/mirror pair is
supplied by the caller, either via numbered env vars or a real
ImageDigestMirrorSet manifest file (see idms_mirrors) - nothing about any
specific registry or mirror is hardcoded here.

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
from pathlib import Path

import pytest
import yaml


logger = logging.getLogger(__name__)

MIRRORS_DIR = Path(__file__).resolve().parent / "mirrors"


@pytest.fixture(scope="session")
def idms_name():
    return os.environ.get("IDMS_NAME", "waf-operator-testing-idms")


def _resolve_mirrors_file(name):
    """Resolve IDMS_MIRRORS_FILE to an actual file path.

    Tried in order: as given (absolute, or relative to the current working
    directory); as a filename inside this module's own mirrors/ directory
    (e.g. "stage.yaml", so callers don't need the full
    lifecycle/utils/idms/mirrors/ prefix); and the same, with a .yaml
    extension appended, so a bare name like "stage" also works.
    """
    candidates = [Path(name), MIRRORS_DIR / name, MIRRORS_DIR / f"{name}.yaml"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    pytest.fail(
        f"IDMS_MIRRORS_FILE {name!r} not found as given, in {MIRRORS_DIR}, or as {name}.yaml there"
    )


def _mirrors_from_file(path):
    """Pairs of (source, mirror) read from a real ImageDigestMirrorSet
    manifest at path (e.g. ../../../images-mirror-set.yaml) - one pair per
    spec.imageDigestMirrors[].mirrors[] entry, since a single source can
    list more than one mirror.
    """
    with open(path) as f:
        manifest = yaml.safe_load(f)

    entries = (manifest or {}).get("spec", {}).get("imageDigestMirrors") or []
    if not entries:
        pytest.fail(f"{path} has no spec.imageDigestMirrors entries")

    pairs = []
    for entry in entries:
        source = entry.get("source")
        mirrors = entry.get("mirrors") or []
        if not source or not mirrors:
            pytest.fail(f"{path}: every imageDigestMirrors entry needs source and mirrors")
        pairs.extend((source, mirror) for mirror in mirrors)
    return pairs


def _mirrors_from_env():
    """Pairs of (source, mirror) read from a numbered set of env vars,
    IDMS_SOURCE_<n> and IDMS_MIRROR_<n> (n = 1, 2, ...), stopping at the
    first missing <n>. Both must be set together for a given <n>.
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
    return pairs


@pytest.fixture(scope="session")
def idms_mirrors():
    """Pairs of (source, mirror) for the ImageDigestMirrorSet.

    Read from IDMS_MIRRORS_FILE when set - the path to a real
    ImageDigestMirrorSet manifest (the same shape as
    ../../../images-mirror-set.yaml), letting an existing manifest someone
    already hand-wrote be reused directly instead of being transcribed into
    numbered env vars. Resolved via _resolve_mirrors_file, so a bare name
    (e.g. "stage" or "stage.yaml") is looked up in this module's own
    mirrors/ directory - see mirrors/stage.yaml, mirrors/konflux.yaml for
    examples - without needing the full path spelled out. Otherwise falls
    back to the numbered IDMS_SOURCE_<n>/IDMS_MIRROR_<n> env vars this
    fixture originally supported.
    """
    mirrors_file = os.environ.get("IDMS_MIRRORS_FILE")
    if mirrors_file:
        pairs = _mirrors_from_file(_resolve_mirrors_file(mirrors_file))
    else:
        pairs = _mirrors_from_env()

    if not pairs:
        pytest.fail(
            "set IDMS_MIRRORS_FILE to an ImageDigestMirrorSet manifest, or at least one "
            "IDMS_SOURCE_1/IDMS_MIRROR_1 pair"
        )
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
