"""Shared steps for test_servicemesh_install.py and test_servicemesh_uninstall.py.

Not a test module itself (no test_ prefix), so pytest never collects it
directly.
"""

import logging
import time


logger = logging.getLogger(__name__)

SERVICE_MESH_CRD = "envoyfilters.networking.istio.io"
SERVICE_MESH_WAIT_TIMEOUT = 300
SERVICE_MESH_POLL_INTERVAL = 5


def ensure_service_mesh_operator(run_cli, package, channel, source, namespace):
    """Subscribe to the Service Mesh operator if its EnvoyFilter CRD isn't
    already on the cluster.

    The waf operator blocks at startup waiting for
    `envoyfilters.networking.istio.io` (see cmd/manager/crds.go in
    coraza-kubernetes-operator) but nothing in its OLM bundle declares that
    as a dependency yet (see ../../../csv-required-istio-api.md), so a bare
    install of the waf operator (via any of helm, operator-sdk, or
    konflux/operatorsdk) leaves it stuck logging "Waiting for required CRDs"
    unless Service Mesh is already present. Installs cluster-wide (into
    `namespace`, typically `openshift-operators`), so this is skipped if the
    CRD already exists - either from a prior run of this fixup or because the
    cluster admin already manages it.
    """
    crd_result = run_cli("kubectl", "get", "crd", SERVICE_MESH_CRD)
    if crd_result.returncode == 0:
        logger.info("%s CRD already present; skipping %s install", SERVICE_MESH_CRD, package)
        return

    subscription_yaml = f"""apiVersion: operators.coreos.com/v1alpha1
kind: Subscription
metadata:
  name: {package}
  namespace: {namespace}
spec:
  channel: {channel}
  name: {package}
  source: {source}
  sourceNamespace: openshift-marketplace
  installPlanApproval: Automatic
"""
    apply_result = run_cli("kubectl", "apply", "-f", "-", input=subscription_yaml)
    assert apply_result.returncode == 0, (
        f"failed to create {package} Subscription: {apply_result.stderr}"
    )

    deadline = time.monotonic() + SERVICE_MESH_WAIT_TIMEOUT
    while time.monotonic() < deadline:
        crd_result = run_cli("kubectl", "get", "crd", SERVICE_MESH_CRD)
        if crd_result.returncode == 0:
            return
        time.sleep(SERVICE_MESH_POLL_INTERVAL)

    raise AssertionError(
        f"{SERVICE_MESH_CRD} CRD did not appear within {SERVICE_MESH_WAIT_TIMEOUT}s "
        f"after subscribing to {package} - check CSV status in {namespace}"
    )


def uninstall_service_mesh_operator(run_cli, package, namespace):
    """Remove the Subscription this module's install created and its
    installed CSV.

    Never deletes `namespace` itself: unlike the waf operator's own install
    suites, this doesn't create a namespace - `namespace` is normally
    `openshift-operators`, a shared system namespace. Also leaves CRDs
    behind on purpose (same as `operator-sdk cleanup` without
    --delete-crds): other Istio/EnvoyFilter resources on the cluster may
    still depend on them, and OLM doesn't remove them on uninstall either.
    No-op (not a failure) if nothing is installed - e.g. the install step
    skipped because Service Mesh was already present some other way, or this
    runs twice.
    """
    installed_csv_result = run_cli(
        "kubectl",
        "get",
        "subscription",
        package,
        "-n",
        namespace,
        "-o",
        "jsonpath={.status.installedCSV}",
    )
    installed_csv = installed_csv_result.stdout.strip()

    sub_result = run_cli(
        "kubectl", "delete", "subscription", package, "-n", namespace, "--ignore-not-found"
    )
    assert sub_result.returncode == 0, (
        f"failed to delete {package} Subscription: {sub_result.stderr}"
    )

    if not installed_csv:
        logger.info("no installed CSV recorded on Subscription %s; nothing more to delete", package)
        return

    csv_result = run_cli(
        "kubectl", "delete", "csv", installed_csv, "-n", namespace, "--ignore-not-found"
    )
    assert csv_result.returncode == 0, f"failed to delete CSV {installed_csv}: {csv_result.stderr}"
