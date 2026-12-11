"""Uninstalls the Service Mesh operator Subscription test_servicemesh_install.py
may have created.

Removes the Subscription and its installed CSV only - never
service_mesh_namespace itself (normally openshift-operators, a shared system
namespace this suite didn't create), and leaves CRDs behind on purpose (see
_lifecycle.py). A no-op if nothing is installed, so it's safe to run even if
test_servicemesh_install.py skipped the Subscription because Service Mesh
was already present some other way.
"""

from _lifecycle import uninstall_service_mesh_operator


def test_servicemesh_uninstalled(run_cli, service_mesh_package, service_mesh_namespace):
    uninstall_service_mesh_operator(run_cli, service_mesh_package, service_mesh_namespace)
