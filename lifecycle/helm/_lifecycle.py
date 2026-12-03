"""Shared helm install/uninstall steps for lifecycle/helm's platform-specific
test modules (test_helm_install_kubernetes.py, test_helm_install_openshift.py,
test_helm_uninstall_kubernetes.py, test_helm_uninstall_openshift.py).

Not a test module itself (no test_ prefix), so pytest never collects it
directly.
"""

import os


def ensure_helm_repo(run_cli, chart, repo_url):
    if chart.endswith(".tgz") or os.path.exists(chart):
        return
    result = run_cli("helm", "repo", "add", "coraza-kubernetes-operator", repo_url)
    assert result.returncode == 0, f"helm repo add failed: {result.stderr}"
    result = run_cli("helm", "repo", "update")
    assert result.returncode == 0, f"helm repo update failed: {result.stderr}"


def install(run_cli, release_name, chart, namespace, values_file=None, set_values=None):
    cmd = [
        "helm",
        "upgrade",
        "--install",
        release_name,
        chart,
        "--namespace",
        namespace,
        "--create-namespace",
    ]
    if values_file:
        cmd += ["-f", values_file]
    for kv in set_values or []:
        cmd += ["--set", kv]
    result = run_cli(*cmd)
    assert result.returncode == 0, f"helm upgrade --install failed: {result.stderr}"


def wait_pods_ready(run_cli, namespace):
    result = run_cli(
        "kubectl",
        "wait",
        "-n",
        namespace,
        "pod",
        "--all",
        "--for=condition=Ready",
        "--timeout=120s",
    )
    assert result.returncode == 0, f"operator pods not ready in time: {result.stderr}"


def uninstall(run_cli, release_name, namespace):
    result = run_cli("helm", "uninstall", release_name, "-n", namespace)
    assert result.returncode == 0, f"helm uninstall failed: {result.stderr}"


def wait_namespace_removed(run_cli, namespace):
    # --timeout bounds kubectl's own wait; a namespace can get stuck in
    # Terminating behind a dead finalizer/webhook once the operator that
    # served it is gone, which would otherwise hang this step forever.
    result = run_cli(
        "kubectl",
        "delete",
        "namespace",
        namespace,
        "--ignore-not-found",
        "--timeout=60s",
        timeout=90,
    )
    assert result.returncode == 0, f"namespace deletion failed: {result.stderr}"
