"""pytest options and fixtures for the Engine-stuck-after-uninstall reproducer
(reproducers/engine).

Demonstrates a real coraza-kubernetes-operator bug: the Engine CRD's
`waf.k8s.coraza.io/network-policy-cleanup` finalizer is only ever cleared by
the operator's own reconcile loop. If the operator stops running (uninstall,
crash, scaled to zero) while an Engine still exists, deleting that Engine -
or its namespace - blocks forever with no external recovery. See
test_engine_stuck_without_operator.py for the reproduction steps.
"""

import os

import pytest
from waf_api import OPERATOR_LABEL_SELECTOR, detect_operator_namespace


MANIFESTS_DIR = os.path.join(os.path.dirname(__file__), "manifests")


def pytest_addoption(parser):
    parser.addoption(
        "--operator-namespace",
        default=os.environ.get("OPERATOR_NAMESPACE"),
        help="Namespace the coraza-kubernetes-operator is installed into. "
        "Auto-detected (upstream coraza-system / downstream openshift-waf, or "
        "any other namespace by Deployment name) if not given.",
    )
    parser.addoption(
        "--reproducer-namespace",
        default=os.environ.get("REPRODUCER_NAMESPACE", "waf-reproducer-engine-stuck"),
        help="Namespace created to hold the reproducer's own Engine resource.",
    )


@pytest.fixture(scope="module")
def operator_namespace(request, run_cli):
    explicit = request.config.getoption("--operator-namespace")
    if explicit:
        return explicit
    detected = detect_operator_namespace(run_cli)
    assert detected, (
        "could not auto-detect the operator namespace - pass "
        "--operator-namespace/OPERATOR_NAMESPACE"
    )
    return detected


@pytest.fixture(scope="module")
def reproducer_namespace(request):
    return request.config.getoption("--reproducer-namespace")


@pytest.fixture(scope="module")
def operator_deployment(run_cli, operator_namespace):
    """Name of the operator Deployment.

    Found by its `control-plane=coraza-controller-manager` label rather than
    a fixed name, since the Helm release name (and so the Deployment name)
    isn't fixed - same approach as lifecycle/helm's version-inspection step.
    """
    result = run_cli(
        "kubectl",
        "get",
        "deploy",
        "-n",
        operator_namespace,
        "-l",
        OPERATOR_LABEL_SELECTOR,
        "-o",
        "jsonpath={.items[0].metadata.name}",
    )
    name = result.stdout.strip()
    assert result.returncode == 0, (
        f"could not list the operator Deployment in {operator_namespace}: {result.stderr}"
    )
    assert name, f"no Deployment labeled {OPERATOR_LABEL_SELECTOR} in {operator_namespace}"
    return name
