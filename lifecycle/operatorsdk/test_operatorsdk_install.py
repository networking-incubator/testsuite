"""OLM bundle install lifecycle test for the coraza-kubernetes-operator.

Installs the operator via `operator-sdk run bundle` (OLM's own bundle
install path: generates a CatalogSource, OperatorGroup and Subscription,
and waits for the CSV to reach Succeeded) rather than `helm upgrade
--install`, and waits for the resulting operator pods to become Ready.
"""

import pytest


@pytest.fixture(scope="module", autouse=True)
def operatorsdk_namespace_exists(run_cli, operatorsdk_namespace):
    result = run_cli("kubectl", "create", "namespace", operatorsdk_namespace)
    assert result.returncode == 0 or "AlreadyExists" in result.stderr, (
        f"namespace creation failed: {result.stderr}"
    )


def test_operatorsdk_run_bundle(
    run_cli,
    operatorsdk_bundle_image,
    operatorsdk_namespace,
    operatorsdk_install_mode,
    operatorsdk_timeout,
):
    cmd = [
        "operator-sdk",
        "run",
        "bundle",
        operatorsdk_bundle_image,
        "--namespace",
        operatorsdk_namespace,
        "--timeout",
        operatorsdk_timeout,
    ]
    if operatorsdk_install_mode:
        cmd += ["--install-mode", operatorsdk_install_mode]
    result = run_cli(*cmd, timeout=600)
    assert result.returncode == 0, f"operator-sdk run bundle failed: {result.stderr}"


def test_operator_pods_ready(run_cli, operatorsdk_namespace):
    result = run_cli(
        "kubectl",
        "wait",
        "-n",
        operatorsdk_namespace,
        "pod",
        "--all",
        "--for=condition=Ready",
        "--timeout=120s",
    )
    assert result.returncode == 0, f"operator pods not ready in time: {result.stderr}"
