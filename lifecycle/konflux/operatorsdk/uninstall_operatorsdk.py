"""OLM bundle uninstall lifecycle test for the Konflux-registry variant of
the coraza-kubernetes-operator install (lifecycle/konflux/operatorsdk).

Identical teardown to lifecycle/operatorsdk's uninstall: `operator-sdk
cleanup` removes the Subscription, CSV, OperatorGroup and CatalogSource it
created, then the namespace is deleted - which also takes the Konflux pull
secret and the operator's ServiceAccount with it, so no extra Konflux-specific
cleanup is needed here.
"""


def test_operatorsdk_cleanup(
    run_cli, operatorsdk_package_name, operatorsdk_namespace, operatorsdk_timeout
):
    result = run_cli(
        "operator-sdk",
        "cleanup",
        operatorsdk_package_name,
        "--namespace",
        operatorsdk_namespace,
        "--timeout",
        operatorsdk_timeout,
        timeout=600,
    )
    assert result.returncode == 0, f"operator-sdk cleanup failed: {result.stderr}"


def test_operator_namespace_removed(run_cli, operatorsdk_namespace):
    # --timeout bounds kubectl's own wait; a namespace can get stuck in
    # Terminating behind a dead finalizer/webhook once the operator that
    # served it is gone, which would otherwise hang this step forever.
    result = run_cli(
        "kubectl",
        "delete",
        "namespace",
        operatorsdk_namespace,
        "--ignore-not-found",
        "--timeout=60s",
        timeout=90,
    )
    assert result.returncode == 0, f"namespace deletion failed: {result.stderr}"
