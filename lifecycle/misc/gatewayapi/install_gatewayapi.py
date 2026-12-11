"""Enables Gateway API on OpenShift the official way: creating a
GatewayClass named openshift-default. openshift-ingress-operator detects it
and provisions the Istio-based implementation behind it automatically,
eventually including the EnvoyFilter CRD the waf operator needs at startup.

See https://docs.redhat.com/en/documentation/openshift_container_platform/5.0/html/ingress_and_load_balancing/configuring-gateway-api

An alternative to lifecycle/misc/servicemesh (subscribing to
servicemeshoperator3 directly) - both are kept since either satisfies the
same EnvoyFilter CRD prerequisite, and this one is the path OpenShift
documents as the supported way to get there.
"""

from _lifecycle import ensure_gatewayclass, wait_for_service_mesh_crd


def test_gatewayclass_accepted(run_cli, gatewayclass_name, gatewayclass_controller_name):
    ensure_gatewayclass(run_cli, gatewayclass_name, gatewayclass_controller_name)


def test_service_mesh_crd_present(run_cli):
    wait_for_service_mesh_crd(run_cli)
