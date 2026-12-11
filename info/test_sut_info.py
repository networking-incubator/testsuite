"""Collects and logs SUT (system-under-test) identifiers for the installed
coraza-kubernetes-operator: image, digest, chart/app version, pod placement,
and - for any Engine found in the cluster - its accepted WASM plugin
SHA256/URL/version.

Reimplements _examples/test_getting_started_kubernetes.sh's
test_007_check_installed_version step, generalized two ways:

  - Independent of install method and namespace: finds the operator
    Deployment across every namespace by matching `OPERATOR_NAME_HINT`
    against its name rather than assuming Helm, a fixed namespace like
    `coraza-system`, or a `control-plane` label (not every install carries
    one), then finds its Pod via the Deployment's own selector. Reports the
    Helm release owning it only as a best-effort extra (silently skipped if
    the operator wasn't installed via Helm, or the `helm` binary isn't on
    PATH). `--operator-namespace` / `OPERATOR_NAMESPACE` is optional and only
    needed to disambiguate if the name matches Deployments in more than one
    namespace.
  - Looks for an Engine in any namespace rather than assuming one
    particular tutorial's Engine exists; if none are found yet, it logs the
    same note the script prints before its own Engine-apply step.

Deployment/Pod/Engine are read through the kubernetes client (k8s_apps_api,
k8s_core_api, k8s_custom_api - see conftest.py) rather than `kubectl get
-o jsonpath=...`: labels and fields come back as plain Python attributes/dict
keys instead of escaped-dot jsonpath strings, and a missing object raises
ApiException instead of an empty string to check for. Helm and the current
kubeconfig context have no such client, so those still go through run_cli.

The only hard assertion is that the operator Deployment/Pod can be
identified and its image resolved - everything else is informational.
"""

import json
import logging

from kubernetes.client.rest import ApiException
from waf_api import API_GROUP, API_VERSION, ENGINE_PLURAL, OPERATOR_NAME_HINT


logger = logging.getLogger(__name__)


def test_sut_info(run_cli, k8s_apps_api, k8s_core_api, k8s_custom_api, operator_namespace):
    deployments = k8s_apps_api.list_deployment_for_all_namespaces().items
    deployments = [d for d in deployments if OPERATOR_NAME_HINT in d.metadata.name]
    if operator_namespace:
        deployments = [d for d in deployments if d.metadata.namespace == operator_namespace]
    assert deployments, (
        f"could not locate the operator Deployment in {operator_namespace or 'any namespace'}"
    )
    namespaces = ", ".join(d.metadata.namespace for d in deployments)
    assert len(deployments) == 1, (
        f"found operator Deployments in multiple namespaces: {namespaces} "
        "- pass --operator-namespace to pick one"
    )
    deployment = deployments[0]
    namespace = deployment.metadata.namespace

    # Match pods via the Deployment's own selector rather than assuming a
    # specific label, since that varies by install method/version.
    match_labels = (deployment.spec.selector.match_labels or {}).items()
    pod_selector = ",".join(f"{k}={v}" for k, v in match_labels)
    pods = k8s_core_api.list_namespaced_pod(namespace, label_selector=pod_selector).items
    assert pods, f"could not locate the operator Pod in {namespace}"
    pod = pods[0]

    manager_container = next(
        (c for c in deployment.spec.template.spec.containers if c.name == "manager"), None
    )
    image = manager_container.image if manager_container else None

    manager_status = next(
        (s for s in pod.status.container_statuses or [] if s.name == "manager"), None
    )
    image_id = manager_status.image_id if manager_status else None

    labels = deployment.metadata.labels or {}
    app_version = labels.get("app.kubernetes.io/version")
    chart_label = labels.get("helm.sh/chart")

    node = pod.spec.node_name
    start_time = pod.status.start_time.isoformat() if pod.status.start_time else None

    context = run_cli("kubectl", "config", "current-context").stdout.strip()

    try:
        engines = k8s_custom_api.list_cluster_custom_object(
            API_GROUP, API_VERSION, ENGINE_PLURAL
        ).get("items", [])
    except ApiException as exc:
        logger.warning("could not list Engine resources: %s", exc.reason)
        engines = []

    logger.info("-" * 66)
    logger.info(" SUT identifiers: coraza-kubernetes-operator")
    logger.info("-" * 66)
    logger.info("  kubeconfig context        : %s", context or "<unknown>")
    logger.info("  namespace                 : %s", namespace)
    logger.info("  deployment                : %s", deployment.metadata.name)
    logger.info(
        "  pod                       : %s (node: %s)", pod.metadata.name, node or "<unknown>"
    )
    logger.info("  started                   : %s", start_time or "<unknown>")
    logger.info("  image                     : %s", image or "<unknown>")
    logger.info("  image digest              : %s", image_id or "<unknown>")
    logger.info("  app.kubernetes.io/version : %s", app_version or "<unknown>")
    logger.info("  helm.sh/chart             : %s", chart_label or "<unknown>")

    # Best-effort: the operator may not have been installed via Helm at all
    # (OLM, raw manifests), so a missing/failing `helm` here is not an error.
    # No good Python client exists for Helm, so this stays on run_cli.
    releases = run_cli("helm", "list", "-n", namespace, "-o", "json")
    if releases.returncode == 0:
        try:
            for release in json.loads(releases.stdout or "[]"):
                logger.info(
                    "  helm release              : %s (chart %s, status %s)",
                    release.get("name"),
                    release.get("chart"),
                    release.get("status"),
                )
        except json.JSONDecodeError:
            pass
    logger.info("-" * 66)

    if not engines:
        logger.info(
            " WASM plugin: no Engine resources found yet "
            "(apply one to see its accepted configuration)"
        )
    for engine in engines:
        metadata = engine.get("metadata", {})
        accepted = engine.get("status", {}).get("acceptedConfiguration") or {}
        logger.info(
            " SUT identifiers: WASM plugin (from Engine %s/%s)",
            metadata.get("namespace"),
            metadata.get("name"),
        )
        logger.info("  wasm module SHA256   : %s", accepted.get("wasmSHA256", "<unknown>"))
        logger.info("  wasm binary URL      : %s", accepted.get("binaryURL", "<unknown>"))
        logger.info("  accepted config hash : %s", accepted.get("version", "<unknown>"))
    logger.info("-" * 66)

    assert image, "could not determine the operator image"
    assert image_id, "could not determine the operator image digest"
