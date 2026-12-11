"""Helm install lifecycle test for the coraza-kubernetes-operator on vanilla Kubernetes.

Reimplements the Helm install step of
_examples/test_getting_started_kubernetes.sh (test_005_install_operator):
add the Helm repo, unless --helm-chart is a local packaged chart, then
install or upgrade the release and wait for its pods to become Ready.

See test_helm_install_openshift.py for the OpenShift variant.
"""

import pytest
from _lifecycle import ensure_helm_repo, install, wait_pods_ready


@pytest.fixture(scope="module", autouse=True)
def helm_repo(run_cli, helm_chart, helm_repo_url):
    ensure_helm_repo(run_cli, helm_chart, helm_repo_url)


def test_helm_install(run_cli, helm_release_name, helm_chart, helm_namespace, helm_values_file):
    install(run_cli, helm_release_name, helm_chart, helm_namespace, values_file=helm_values_file)


def test_operator_pods_ready(run_cli, helm_namespace):
    wait_pods_ready(run_cli, helm_namespace)
