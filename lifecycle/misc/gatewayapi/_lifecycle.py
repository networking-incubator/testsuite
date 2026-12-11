"""Shared steps for test_gatewayapi_install.py and test_gatewayapi_uninstall.py.

Not a test module itself (no test_ prefix), so pytest never collects it
directly.
"""

import logging
import time


logger = logging.getLogger(__name__)

# Confirmed from
# https://docs.redhat.com/en/documentation/openshift_container_platform/5.0/html/ingress_and_load_balancing/configuring-gateway-api
# - this is the entire manifest; creating it is the official way to enable
# Gateway API on OpenShift. openshift-ingress-operator detects it and
# provisions the Istio-based implementation behind it automatically - there
# is nothing else to apply or subscribe to.
GATEWAYCLASS_ACCEPTED_TIMEOUT = 120
GATEWAYCLASS_POLL_INTERVAL = 3

# Same CRD lifecycle/misc/servicemesh waits for: the waf operator blocks at
# startup until this exists (see cmd/manager/crds.go in
# coraza-kubernetes-operator), and openshift-ingress-operator only creates it
# once it finishes provisioning Gateway API support behind the GatewayClass,
# some time after the GatewayClass itself is Accepted.
SERVICE_MESH_CRD = "envoyfilters.networking.istio.io"
SERVICE_MESH_WAIT_TIMEOUT = 300
SERVICE_MESH_POLL_INTERVAL = 5


def ensure_gatewayclass(run_cli, name, controller_name):
    """Create the GatewayClass if it isn't already Accepted, then wait for
    it to become Accepted.

    No CRD/operator-presence check up front (unlike
    lifecycle/misc/servicemesh): the GatewayClass CRD itself ships with
    OpenShift, so there's nothing to skip - applying is always safe
    (idempotent `kubectl apply`), and a GatewayClass that's already Accepted
    just means this runs again without doing anything further.
    """
    gatewayclass_yaml = f"""apiVersion: gateway.networking.k8s.io/v1
kind: GatewayClass
metadata:
  name: {name}
spec:
  controllerName: {controller_name}
"""
    apply_result = run_cli("kubectl", "apply", "-f", "-", input=gatewayclass_yaml)
    assert apply_result.returncode == 0, (
        f"failed to create GatewayClass {name}: {apply_result.stderr}"
    )

    deadline = time.monotonic() + GATEWAYCLASS_ACCEPTED_TIMEOUT
    while time.monotonic() < deadline:
        status_result = run_cli(
            "kubectl",
            "get",
            "gatewayclass",
            name,
            "-o",
            'jsonpath={.status.conditions[?(@.type=="Accepted")].status}',
        )
        if status_result.returncode == 0 and status_result.stdout.strip() == "True":
            return
        time.sleep(GATEWAYCLASS_POLL_INTERVAL)

    raise AssertionError(
        f"GatewayClass {name} did not become Accepted within "
        f"{GATEWAYCLASS_ACCEPTED_TIMEOUT}s - check openshift-ingress-operator logs"
    )


def wait_for_service_mesh_crd(run_cli):
    """Wait for the EnvoyFilter CRD openshift-ingress-operator provisions
    behind an Accepted GatewayClass - the thing the waf operator actually
    needs, same end state lifecycle/misc/servicemesh's install waits for.
    """
    deadline = time.monotonic() + SERVICE_MESH_WAIT_TIMEOUT
    while time.monotonic() < deadline:
        crd_result = run_cli("kubectl", "get", "crd", SERVICE_MESH_CRD)
        if crd_result.returncode == 0:
            return
        time.sleep(SERVICE_MESH_POLL_INTERVAL)

    raise AssertionError(
        f"{SERVICE_MESH_CRD} CRD did not appear within {SERVICE_MESH_WAIT_TIMEOUT}s "
        "after the GatewayClass became Accepted - check openshift-ingress-operator logs"
    )


def uninstall_gatewayclass(run_cli, name):
    """Delete the GatewayClass. --ignore-not-found makes this a no-op if it
    was never created (or already deleted) - safe to run unconditionally.

    Deliberately doesn't remove whatever openshift-ingress-operator
    provisioned behind it (the EnvoyFilter CRD, any Istio control plane
    resources): that's operator-managed cluster-wide state, same reasoning
    lifecycle/misc/servicemesh's uninstall leaves CRDs behind.
    """
    result = run_cli("kubectl", "delete", "gatewayclass", name, "--ignore-not-found")
    assert result.returncode == 0, f"failed to delete GatewayClass {name}: {result.stderr}"
