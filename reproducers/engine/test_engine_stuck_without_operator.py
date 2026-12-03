"""Reproducer: an Engine CR stuck in Terminating once the operator Deployment
that owns its finalizer is gone.

Root cause (coraza-kubernetes-operator): EngineReconciler adds the
`waf.k8s.coraza.io/network-policy-cleanup` finalizer to every Engine on its
first reconcile, and only its own reconcile loop ever removes it (to clean up
a cross-namespace NetworkPolicy first). There is no Helm pre-delete hook and
no graceful-shutdown routine that strips finalizers, so an Engine that still
exists when the operator stops running - uninstall, crash, or scaled to zero
- is left with a finalizer nothing will ever clear.

This test:
  1. Creates a namespace and an Engine CR, and waits for the operator to add
     that finalizer (confirming the operator is actually managing it).
  2. Scales the operator Deployment to zero replicas - a reversible stand-in
     for `helm uninstall`, so this can run repeatedly without reinstalling
     the chart - and waits for its pods to actually terminate.
  3. Deletes the Engine with a bounded timeout and asserts it does NOT
     complete in time: that is the bug. Marked xfail(strict=True) so a fix
     (e.g. a Helm pre-delete hook, or a graceful-shutdown finalizer sweep)
     flips this to an unexpected pass - the signal to delete this file.
  4. Cleanup (always, regardless of outcome) restores the operator and then
     clears the finalizer by hand - the same recovery steps documented for
     anyone who hits this for real - before removing the Engine and its
     namespace.

Requires: the operator already installed and watching --operator-namespace
(see lifecycle/helm).
"""

import os
import time

import pytest
from waf_api import ENGINE_NETWORK_POLICY_FINALIZER, OPERATOR_LABEL_SELECTOR


MANIFESTS_DIR = os.path.join(os.path.dirname(__file__), "manifests")

ENGINE_NAME = "stuck-engine"


def _pods_gone(run_cli, namespace):
    pods = run_cli(
        "kubectl", "get", "pod", "-n", namespace, "-l", OPERATOR_LABEL_SELECTOR, "-o", "name"
    ).stdout.strip()
    return not pods


@pytest.fixture(scope="module", autouse=True)
def reproducer_namespace_lifecycle(
    run_cli, reproducer_namespace, operator_namespace, operator_deployment
):
    result = run_cli("kubectl", "create", "namespace", reproducer_namespace)
    assert result.returncode == 0, f"namespace creation failed: {result.stderr}"

    original_replicas = (
        run_cli(
            "kubectl",
            "get",
            "deploy",
            operator_deployment,
            "-n",
            operator_namespace,
            "-o",
            "jsonpath={.spec.replicas}",
        ).stdout.strip()
        or "1"
    )

    yield

    # Recovery: the manual fix for anyone who hits this for real - restore
    # the controller, then strip the finalizer ourselves regardless, since
    # the whole point of this reproducer is that the controller cannot be
    # relied on to have done it (and may not reconcile the stale delete
    # fast enough for teardown to wait on).
    run_cli(
        "kubectl",
        "scale",
        "deployment",
        operator_deployment,
        "-n",
        operator_namespace,
        f"--replicas={original_replicas}",
    )
    run_cli(
        "kubectl",
        "wait",
        "-n",
        operator_namespace,
        f"deployment/{operator_deployment}",
        "--for=condition=Available",
        "--timeout=60s",
    )
    run_cli(
        "kubectl",
        "patch",
        "engine",
        ENGINE_NAME,
        "-n",
        reproducer_namespace,
        "--type=merge",
        "-p",
        '{"metadata":{"finalizers":[]}}',
    )
    run_cli(
        "kubectl", "delete", "engine", ENGINE_NAME, "-n", reproducer_namespace, "--ignore-not-found"
    )
    run_cli(
        "kubectl",
        "delete",
        "namespace",
        reproducer_namespace,
        "--ignore-not-found",
        "--timeout=60s",
        timeout=90,
    )


@pytest.mark.xfail(
    reason="coraza-kubernetes-operator has no Helm pre-delete hook or graceful-shutdown "
    "finalizer sweep: an Engine's network-policy-cleanup finalizer is only ever cleared "
    "by the controller's own reconcile loop, so deleting it after the operator is gone "
    "hangs forever.",
    strict=True,
)
def test_engine_delete_hangs_once_operator_is_gone(
    run_cli, reproducer_namespace, operator_namespace, operator_deployment
):
    result = run_cli(
        "kubectl",
        "apply",
        "-n",
        reproducer_namespace,
        "-f",
        os.path.join(MANIFESTS_DIR, "engine.yaml"),
    )
    assert result.returncode == 0, f"Engine apply failed: {result.stderr}"

    deadline = time.monotonic() + 30
    finalizers = ""
    while time.monotonic() < deadline:
        finalizers = run_cli(
            "kubectl",
            "get",
            "engine",
            ENGINE_NAME,
            "-n",
            reproducer_namespace,
            "-o",
            "jsonpath={.metadata.finalizers}",
        ).stdout
        if ENGINE_NETWORK_POLICY_FINALIZER in finalizers:
            break
        time.sleep(1)
    assert ENGINE_NETWORK_POLICY_FINALIZER in finalizers, (
        f"operator never added its finalizer to {ENGINE_NAME} - is it actually running "
        f"and watching {reproducer_namespace}?"
    )

    result = run_cli(
        "kubectl",
        "scale",
        "deployment",
        operator_deployment,
        "-n",
        operator_namespace,
        "--replicas=0",
    )
    assert result.returncode == 0, f"scaling the operator down failed: {result.stderr}"

    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and not _pods_gone(run_cli, operator_namespace):
        time.sleep(1)
    assert _pods_gone(run_cli, operator_namespace), (
        "operator pods did not terminate after scaling to zero"
    )

    result = run_cli(
        "kubectl",
        "delete",
        "engine",
        ENGINE_NAME,
        "-n",
        reproducer_namespace,
        "--timeout=15s",
        timeout=25,
    )
    assert result.returncode == 0, (
        "Engine deletion did not hang: either the operator still cleared the finalizer "
        "with no pods running, or this reproducer no longer reflects the bug"
    )
