"""Collects and logs version info for the installed service mesh: the OLM
operator that provides it (OSSM/Sail - see
lifecycle/konflux/operatorsdk/_lifecycle.py's ensure_service_mesh_operator),
the Istio control plane (istiod) it stands up, and, best-effort, the Envoy
sidecar it injects.

Cluster-wide and install-method agnostic, same approach as test_sut_info.py:

  - Looks for the real (non-`Copied`) ClusterServiceVersions (OLM) for the
    service mesh operator and, since it's the thing that depends on the mesh,
    the waf operator itself (CKO - UPSTREAM_PACKAGE_NAME or
    DOWNSTREAM_PACKAGE_NAME, see tests/waf_api.py), and logs spec.version/
    status.phase for each - this is the only place that reports the
    *operator's own* version, independent of whether a control plane has
    been created yet: subscribing to OSSM/Sail (as
    ensure_service_mesh_operator does) installs the CRDs and the operator
    itself, but doesn't create an `Istio` CR, so a cluster can have the CSV
    installed with nothing below to report yet. Only matching these two is
    deliberate - a cluster can have many unrelated operators installed, and
    only these are relevant here. `Copied` CSVs are excluded too: OLM mirrors
    a CSV installed via an AllNamespaces OperatorGroup into every other
    namespace with `status.reason: Copied`, so without that filter a single
    real install would show up once per namespace on the cluster.
  - Looks for a sailoperator.io `Istio` custom resource in any namespace -
    this repo's clusters (kind and OCP) both install the mesh via the Sail
    operator (see coraza-kubernetes-operator/hack/kind_cluster.py and
    ocp_cluster.py) - and logs its `spec.version`/status. Missing CRD (a
    plain `istioctl install`, or Maistra) is not an error: it's silently
    skipped, same as the Helm-release lookup in test_sut_info.py.
  - Looks for istiod Deployments by the upstream `app=istiod` label (already
    relied on in .github/workflows/ci.yml for log collection) across every
    namespace rather than assuming `istio-system`: canary upgrades
    legitimately run more than one revision at once, each in its own
    Deployment, so every match is reported rather than asserting on a single
    one.
  - For each istiod Pod found, best-effort looks for a sibling Pod carrying
    an `istio-proxy` container in the same namespace (sidecar-injected
    workload) and reports its image as a proxy of the Envoy version - there
    is no Kubernetes object that states the Envoy binary version directly
    (DEVELOPMENT.md just documents the Istio-to-Envoy version mapping), so
    the sidecar image tag is the closest thing available without exec'ing
    into a pod.
  - `istioctl version` is logged as a best-effort extra, the same way
    test_sut_info.py logs `helm list` - skipped if `istioctl` isn't on PATH.

Nothing here is a hard assertion: unlike the coraza operator, the mesh is a
prerequisite the suite doesn't install itself, so the worst case is "none
found", which is just informational.
"""

import logging

from kubernetes.client.rest import ApiException
from waf_api import DOWNSTREAM_PACKAGE_NAME, UPSTREAM_PACKAGE_NAME


logger = logging.getLogger(__name__)

ISTIOD_LABEL_SELECTOR = "app=istiod"
SAIL_API_GROUP = "sailoperator.io"
SAIL_API_VERSION = "v1"
ISTIO_PLURAL = "istios"

CSV_GROUP = "operators.coreos.com"
CSV_VERSION = "v1alpha1"
CSV_PLURAL = "clusterserviceversions"
CSV_COPIED_REASON = "Copied"

# Matches servicemeshoperator (OSSM 2.x), servicemeshoperator3/sailoperator
# (OSSM 3 / Sail), and the upstream community istio-operator - whichever one
# a cluster actually has a CSV for.
SERVICE_MESH_CSV_HINTS = ("servicemesh", "sailoperator", "istio-operator")

# The waf operator's own CSV - UPSTREAM_PACKAGE_NAME or DOWNSTREAM_PACKAGE_NAME
# (see tests/waf_api.py), whichever one the installed bundle actually used.
WAF_OPERATOR_CSV_HINTS = (UPSTREAM_PACKAGE_NAME, DOWNSTREAM_PACKAGE_NAME)


def _find_csvs(csvs, hints):
    """Real (non-Copied) ClusterServiceVersions whose name matches any of
    `hints` - see this module's docstring for why both filters matter.
    """
    return [
        csv
        for csv in csvs
        if any(hint in csv["metadata"]["name"].lower() for hint in hints)
        and csv.get("status", {}).get("reason") != CSV_COPIED_REASON
    ]


def _log_csvs(title, hints, csvs):
    if not csvs:
        logger.info(" %s CSV (%s): none found", title, ", ".join(hints))
        return
    for csv in csvs:
        metadata = csv.get("metadata", {})
        spec = csv.get("spec", {})
        status = csv.get("status", {})
        logger.info("  %s CSV : %s/%s", title, metadata.get("namespace"), metadata.get("name"))
        logger.info("  operator version     : %s", spec.get("version", "<unknown>"))
        logger.info("  phase                : %s", status.get("phase", "<unknown>"))


def _find_proxy_image(k8s_core_api, namespace):
    """Best-effort: image of the first Pod in `namespace` carrying an
    `istio-proxy` container, or None if there isn't one or it can't be read.
    """
    try:
        pods = k8s_core_api.list_namespaced_pod(namespace).items
    except ApiException as exc:
        logger.warning("could not list Pods in %s: %s", namespace, exc.reason)
        return None
    for pod in pods:
        proxy = next((c for c in pod.spec.containers if c.name == "istio-proxy"), None)
        if proxy:
            return proxy.image
    return None


def test_istio_info(k8s_apps_api, k8s_core_api, k8s_custom_api, run_cli):
    try:
        csvs = k8s_custom_api.list_cluster_custom_object(CSV_GROUP, CSV_VERSION, CSV_PLURAL).get(
            "items", []
        )
    except ApiException as exc:
        logger.warning("could not list ClusterServiceVersions: %s", exc.reason)
        csvs = []
    mesh_csvs = _find_csvs(csvs, SERVICE_MESH_CSV_HINTS)
    waf_csvs = _find_csvs(csvs, WAF_OPERATOR_CSV_HINTS)

    try:
        istios = k8s_custom_api.list_cluster_custom_object(
            SAIL_API_GROUP, SAIL_API_VERSION, ISTIO_PLURAL
        ).get("items", [])
    except ApiException as exc:
        logger.warning("could not list Istio resources: %s", exc.reason)
        istios = []

    deployments = k8s_apps_api.list_deployment_for_all_namespaces(
        label_selector=ISTIOD_LABEL_SELECTOR
    ).items

    logger.info("-" * 66)
    logger.info(" SUT identifiers: service mesh")
    logger.info("-" * 66)

    _log_csvs("Service Mesh operator", SERVICE_MESH_CSV_HINTS, mesh_csvs)
    _log_csvs("WAF/CKO operator", WAF_OPERATOR_CSV_HINTS, waf_csvs)

    if not istios:
        logger.info(" Istio resource (sailoperator.io): none found")
    for istio in istios:
        metadata = istio.get("metadata", {})
        spec = istio.get("spec", {})
        status = istio.get("status", {})
        logger.info(
            "  Istio resource       : %s/%s", metadata.get("namespace"), metadata.get("name")
        )
        logger.info("  requested version    : %s", spec.get("version", "<unknown>"))
        logger.info("  state                : %s", status.get("state", "<unknown>"))
        logger.info("  active revision      : %s", status.get("activeRevisionName", "<unknown>"))

    if not deployments:
        logger.info(" istiod Deployment (label %s): none found", ISTIOD_LABEL_SELECTOR)
    for deployment in deployments:
        namespace = deployment.metadata.namespace
        revision = (deployment.metadata.labels or {}).get("istio.io/rev", "<unknown>")

        container = next(
            (c for c in deployment.spec.template.spec.containers if c.name == "discovery"),
            None,
        )
        image = container.image if container else None

        proxy_image = _find_proxy_image(k8s_core_api, namespace)

        logger.info("-" * 66)
        logger.info("  namespace            : %s", namespace)
        logger.info("  deployment           : %s", deployment.metadata.name)
        logger.info("  revision             : %s", revision)
        logger.info("  istiod image         : %s", image or "<unknown>")
        logger.info("  istio-proxy image    : %s", proxy_image or "<unknown>")

    logger.info("-" * 66)

    # Best-effort: istioctl may not be installed alongside the test suite.
    # run_cli doesn't catch a missing binary (only timeouts), so guard here.
    try:
        version = run_cli("istioctl", "version")
    except FileNotFoundError:
        version = None
    if version and version.returncode == 0:
        logger.info("  istioctl version:\n%s", version.stdout.strip())
    logger.info("-" * 66)
