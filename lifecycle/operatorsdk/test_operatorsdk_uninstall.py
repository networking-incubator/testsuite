"""OLM bundle uninstall lifecycle test for the coraza-kubernetes-operator.

Removes everything `operator-sdk run bundle` created (CSV, Subscription,
OperatorGroup, CatalogSource) via `operator-sdk cleanup`, then deletes the
namespace - `cleanup` does not remove the namespace itself since it may have
pre-existed the install.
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
