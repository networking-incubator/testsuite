"""Installs the Service Mesh operator (OSSM/Sail), a prerequisite for the
waf operator rather than something it installs itself.

The waf operator's manager blocks at startup waiting for
`envoyfilters.networking.istio.io` (see cmd/manager/crds.go in
coraza-kubernetes-operator), but nothing in its OLM bundle declares that as a
dependency yet - see ../../../csv-required-istio-api.md for the write-up and
the recommendation to fix this properly on the operator side. Until then,
run this module once per cluster before installing the waf operator via any
of lifecycle/helm, lifecycle/operatorsdk, or lifecycle/konflux/operatorsdk.

Skips the Subscription entirely if the CRD is already present - either from
a prior run of this module or because the cluster admin manages Service Mesh
separately - so it's safe to run unconditionally ahead of any waf operator
install.
"""

from _lifecycle import ensure_service_mesh_operator


def test_servicemesh_installed(
    run_cli, service_mesh_package, service_mesh_channel, service_mesh_source, service_mesh_namespace
):
    ensure_service_mesh_operator(
        run_cli,
        service_mesh_package,
        service_mesh_channel,
        service_mesh_source,
        service_mesh_namespace,
    )
