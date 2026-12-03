"""Helm install lifecycle test for the coraza-kubernetes-operator on OpenShift.

Same as test_helm_install_kubernetes.py, except it additionally applies
helm_openshift_set_values (openshift.enabled=true by default) so the chart
skips the hardcoded runAsUser/fsGroup it uses on vanilla Kubernetes - those
values fall outside the UID/GID range OpenShift's restricted SCC allocates
per namespace and get the pod rejected otherwise.
"""

import pytest
from _lifecycle import ensure_helm_repo, install, wait_pods_ready


@pytest.fixture(scope="module", autouse=True)
def helm_repo(run_cli, helm_chart, helm_repo_url):
    ensure_helm_repo(run_cli, helm_chart, helm_repo_url)


def test_helm_install(
    run_cli,
    helm_release_name,
    helm_chart,
    helm_namespace,
    helm_values_file,
    helm_openshift_set_values,
):
    install(
        run_cli,
        helm_release_name,
        helm_chart,
        helm_namespace,
        values_file=helm_values_file,
        set_values=helm_openshift_set_values,
    )


def test_operator_pods_ready(run_cli, helm_namespace):
    wait_pods_ready(run_cli, helm_namespace)
