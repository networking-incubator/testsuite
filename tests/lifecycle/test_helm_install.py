"""Helm install lifecycle test for the coraza-kubernetes-operator.

Reimplements the Helm install step of
_examples/test_getting_started_kubernetes.sh (test_005_install_operator):
add the Helm repo, unless --helm-chart is a local packaged chart, then
install or upgrade the release and wait for its pods to become Ready.
"""

import os

import pytest


@pytest.fixture(scope="module", autouse=True)
def helm_repo(run_cli, helm_chart, helm_repo_url):
    if helm_chart.endswith(".tgz") or os.path.exists(helm_chart):
        return
    result = run_cli("helm", "repo", "add", "coraza-kubernetes-operator", helm_repo_url)
    assert result.returncode == 0, f"helm repo add failed: {result.stderr}"
    result = run_cli("helm", "repo", "update")
    assert result.returncode == 0, f"helm repo update failed: {result.stderr}"


def test_helm_install(run_cli, helm_release_name, helm_chart, helm_namespace, helm_values_file):
    cmd = [
        "helm",
        "upgrade",
        "--install",
        helm_release_name,
        helm_chart,
        "--namespace",
        helm_namespace,
        "--create-namespace",
    ]
    if helm_values_file:
        cmd += ["-f", helm_values_file]
    result = run_cli(*cmd)
    assert result.returncode == 0, f"helm upgrade --install failed: {result.stderr}"


def test_operator_pods_ready(run_cli, helm_namespace):
    result = run_cli(
        "kubectl",
        "wait",
        "-n",
        helm_namespace,
        "pod",
        "--all",
        "--for=condition=Ready",
        "--timeout=120s",
    )
    assert result.returncode == 0, f"operator pods not ready in time: {result.stderr}"
