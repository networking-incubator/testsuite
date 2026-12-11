"""Helm uninstall lifecycle test for the coraza-kubernetes-operator.

Reimplements the teardown half of
_examples/test_getting_started_kubernetes.sh (its cleanup trap): uninstall
the Helm release, then delete its namespace.

Covers both Kubernetes and OpenShift - unlike install (see
test_helm_install_kubernetes.py / test_helm_install_openshift.py), uninstall
has no OpenShift-specific behavior.
"""

from _lifecycle import uninstall, wait_namespace_removed


def test_helm_uninstall(run_cli, helm_release_name, helm_namespace):
    uninstall(run_cli, helm_release_name, helm_namespace)


def test_operator_namespace_removed(run_cli, helm_namespace):
    wait_namespace_removed(run_cli, helm_namespace)
