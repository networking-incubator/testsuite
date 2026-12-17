"""Generic Kubernetes test helpers shared across conftest.py files.

A plain importable module, not a conftest.py: see waf_api.py's docstring for
why conftest-to-conftest imports are avoided in this suite (pytest treats
conftest.py specially, and with no __init__.py in most directories here,
cross-conftest imports of a bare "conftest" module are ambiguous). This one
only holds generic kubernetes.client logic, not coraza-operator-specific
constants, so it stays separate from waf_api.py.
"""

import logging
from datetime import UTC, datetime

from kubernetes import client as k8s_client


logger = logging.getLogger(__name__)


def capture_deployment_logs(k8s_apps_api, k8s_core_api, namespace, deployment_name):
    """Generator body for a deployment_logs-style fixture.

    Resolves the deployment's pod selector and records the time before the
    test runs; after it (the caller `yield from`s this, so the test runs at
    this function's own `yield`), fetches logs emitted since then and logs
    each line at WARNING, so pytest's own log capture attaches them to the
    "Captured log call" section on failure with no extra plumbing needed in
    the test itself.
    """
    deployment = k8s_apps_api.read_namespaced_deployment(deployment_name, namespace)
    match_labels = deployment.spec.selector.match_labels
    label_selector = ",".join(f"{k}={v}" for k, v in match_labels.items())
    since = datetime.now(UTC)

    logger.warning(
        f"Capturing deployment log: {namespace=} {deployment_name=} {match_labels=} "
        f"{label_selector=} {since=}"
    )

    yield

    pods = k8s_core_api.list_namespaced_pod(namespace, label_selector=label_selector)
    # since_time isn't supported by this client version; round up and pad
    # by a second so truncation never drops the earliest line.
    since_seconds = int((datetime.now(UTC) - since).total_seconds()) + 1
    for pod in pods.items:
        try:
            text = k8s_core_api.read_namespaced_pod_log(
                pod.metadata.name,
                namespace,
                since_seconds=since_seconds,
                timestamps=True,
            )
        except k8s_client.exceptions.ApiException:
            continue
        for line in text.splitlines():
            logger.warning("[%s] %s", pod.metadata.name, line)

    logger.warning("end of capture deployment")


def is_openshift(run_cli):
    """Whether the target cluster is OpenShift, not a generic Kubernetes
    distribution (e.g. kind).

    Checked via `clusterversions.config.openshift.io`, the CRD backing
    `oc get clusterversion` - owned by the Cluster Version Operator, which is
    present on every OpenShift cluster (including hosted-control-plane
    variants) and nowhere else. Prefer this over checking for a more
    specific CRD like MachineConfigPool: that one's absence/presence can
    vary across OpenShift's own cluster topologies, where ClusterVersion
    does not.

    Not cached: cheap (`kubectl get crd` - no cluster-wide list), and
    callers that need it repeatedly within one test session should wrap it
    in a session-scoped fixture themselves rather than rely on this holding
    state.
    """
    result = run_cli("kubectl", "get", "crd", "clusterversions.config.openshift.io")
    return result.returncode == 0


def ensure_namespace(run_cli, name):
    """Create namespace `name`, or reuse it if it already exists.

    Lets a repeat test run pick up a namespace a previous run already
    created (e.g. with --keep-resources) instead of failing on AlreadyExists.
    """
    existing = run_cli("kubectl", "get", "namespace", name, "-o", "name")
    if existing.returncode == 0:
        logger.info("reusing existing namespace %s", name)
        return
    result = run_cli("kubectl", "create", "namespace", name)
    assert result.returncode == 0, f"namespace creation failed: {result.stderr}"


def delete_namespace(run_cli, name, keep_resources):
    """Delete namespace `name`, unless keep_resources is set.

    --timeout bounds kubectl's own wait, as a backstop in case something in
    the namespace is stuck in Terminating behind a dead finalizer/webhook
    (see reproducers/engine).
    """
    if keep_resources:
        logger.info("keeping namespace %s (--keep-resources)", name)
        return
    run_cli(
        "kubectl", "delete", "namespace", name, "--ignore-not-found", "--timeout=60s", timeout=90
    )
