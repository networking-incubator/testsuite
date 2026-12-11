"""OLM bundle install lifecycle test for the coraza-kubernetes-operator.

Installs the operator via `operator-sdk run bundle` (OLM's own bundle
install path: generates a CatalogSource, OperatorGroup and Subscription,
and waits for the CSV to reach Succeeded) rather than `helm upgrade
--install`, and waits for the resulting operator Deployment to become Ready.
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


def test_operator_deployment_ready(run_cli, operatorsdk_namespace):
    # Targets the operator's own Deployment rollout rather than
    # `kubectl wait pod --all --for=condition=Ready`: `--all` also catches
    # one-off bundle-unpack/registry pods from `operator-sdk run bundle`
    # that complete or fail and never satisfy "Ready" - see
    # ../konflux/operatorsdk/_lifecycle.py's wait_deployment_ready for the
    # same fix applied there.
    deploy_result = run_cli(
        "kubectl",
        "get",
        "deploy",
        "-n",
        operatorsdk_namespace,
        "-o",
        "jsonpath={.items[0].metadata.name}",
    )
    deploy_name = deploy_result.stdout.strip()
    assert deploy_result.returncode == 0, (
        f"could not list Deployments in {operatorsdk_namespace}: {deploy_result.stderr}"
    )
    assert deploy_name, f"no Deployment found in {operatorsdk_namespace}"

    result = run_cli(
        "kubectl",
        "rollout",
        "status",
        f"deployment/{deploy_name}",
        "-n",
        operatorsdk_namespace,
        "--timeout=300s",
        timeout=360,
    )
    assert result.returncode == 0, (
        f"operator Deployment {deploy_name} not ready in time: {result.stderr}"
    )
