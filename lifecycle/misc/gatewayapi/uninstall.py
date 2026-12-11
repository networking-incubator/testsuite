"""Removes the GatewayClass test_gatewayapi_install.py created.

Doesn't undo whatever openshift-ingress-operator provisioned behind it (the
EnvoyFilter CRD, any Istio control plane resources it manages) - that's
operator-managed cluster-wide state, same reasoning
lifecycle/misc/servicemesh's uninstall leaves CRDs behind. A no-op if the
GatewayClass is already gone.
"""

from _lifecycle import uninstall_gatewayclass


def test_gatewayclass_removed(run_cli, gatewayclass_name):
    uninstall_gatewayclass(run_cli, gatewayclass_name)
