"""Logs raw debugging detail for the operator's installed resources:
Deployments, Pods (with full `describe` output - things like
ImagePullBackOff reasons/events that a plain `get` doesn't show), and the
CRDs in RELEVANT_CRD_GROUPS.

Separate from test_sut_info.py: that module extracts specific identifying
fields (image, digest, version) via the kubernetes client, while this one is
a raw dump via `kubectl` - no good typed equivalent for `describe`'s
human-readable event summary - meant for debugging a broken or unexpected
install rather than identifying a healthy one. Originally lived in
lifecycle/konflux/operatorsdk/install.py; moved here since it's
install-method agnostic (CRD groups like networking.istio.io matter the same
way whether the operator went in via Helm or OLM) and info/ already runs
post-install regardless of how that install happened.

Each piece of information is its own test case rather than one combined
diagnostics step, so a missing/odd value for just one of them (e.g. no
relevant CRDs found) is its own line in the test report instead of being
buried inside a single step's captured log. None of them assert anything
beyond the commands themselves running: by design this is informational, not
a correctness check (test_sut_info.py and the CRD/engine tests already cover
that).
"""

import logging

from waf_api import RELEVANT_CRD_GROUPS


logger = logging.getLogger(__name__)


def test_log_deployments(run_cli, resolved_operator_namespace):
    result = run_cli("kubectl", "get", "deploy", "-n", resolved_operator_namespace, "-o", "wide")
    logger.info(
        "Deployments in %s:\n%s",
        resolved_operator_namespace,
        (result.stdout or result.stderr).rstrip(),
    )


def test_log_pods(run_cli, resolved_operator_namespace):
    result = run_cli("kubectl", "get", "pods", "-n", resolved_operator_namespace, "-o", "wide")
    logger.info(
        "Pods in %s:\n%s", resolved_operator_namespace, (result.stdout or result.stderr).rstrip()
    )


def test_log_pod_details(run_cli, resolved_operator_namespace):
    result = run_cli("kubectl", "describe", "pods", "-n", resolved_operator_namespace)
    logger.info(
        "Pod details in %s:\n%s",
        resolved_operator_namespace,
        (result.stdout or result.stderr).rstrip(),
    )


def test_log_relevant_crds(run_cli):
    result = run_cli("kubectl", "get", "crd", "-o", "name")
    if result.returncode != 0:
        logger.info("Relevant CRDs on cluster:\n%s", result.stderr.rstrip())
        return
    relevant_crds = [
        name
        for name in result.stdout.splitlines()
        if any(name.endswith(group) for group in RELEVANT_CRD_GROUPS)
    ]
    logger.info("Relevant CRDs on cluster:\n%s", "\n".join(relevant_crds) or "<none>")
