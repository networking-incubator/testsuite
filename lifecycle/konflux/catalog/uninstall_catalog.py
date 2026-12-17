"""Uninstall for the on-the-fly FBC catalog install variant
(lifecycle/konflux/catalog).

No `operator-sdk cleanup` equivalent exists here - operator-sdk is never
invoked by this flow. Every object it creates (Subscription, CSV,
OperatorGroup, CatalogSource, the pushed ImageStream, the Konflux pull
secret, and the operator's own dedicated ServiceAccount) is namespaced, so
deleting the namespace removes all of it - same reasoning
../operatorsdk/uninstall_operatorsdk.py already gives for why no extra
Konflux-specific cleanup step is needed there. Internal-registry blob
garbage collection is eventual/out of scope, same as any other image push.
"""


def test_catalog_namespace_removed(run_cli, operatorsdk_namespace):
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
