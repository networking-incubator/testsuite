"""Helm uninstall lifecycle test for the coraza-kubernetes-operator.

Reimplements the teardown half of
_examples/test_getting_started_kubernetes.sh (its cleanup trap): uninstall
the Helm release, then delete its namespace.
"""


def test_helm_uninstall(run_cli, helm_release_name, helm_namespace):
    result = run_cli("helm", "uninstall", helm_release_name, "-n", helm_namespace)
    assert result.returncode == 0, f"helm uninstall failed: {result.stderr}"


def test_operator_namespace_removed(run_cli, helm_namespace):
    # --timeout bounds kubectl's own wait; a namespace can get stuck in
    # Terminating behind a dead finalizer/webhook once the operator that
    # served it is gone, which would otherwise hang this step forever.
    result = run_cli(
        "kubectl",
        "delete",
        "namespace",
        helm_namespace,
        "--ignore-not-found",
        "--timeout=60s",
        timeout=90,
    )
    assert result.returncode == 0, f"namespace deletion failed: {result.stderr}"
