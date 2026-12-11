"""Shared steps for test_konflux_operatorsdk_install.py.

Not a test module itself (no test_ prefix), so pytest never collects it
directly.

The gotcha this module exists to work around (see
../../../../test-bundle-no-catalog.md): `operator-sdk run bundle
--pull-secret-name` only wires the pull secret to the `default` ServiceAccount
used by the temporary bundle-unpack/registry pod. Once OLM installs the CSV,
it creates its own dedicated ServiceAccount for the operator Deployment (and
overwrites that SA's imagePullSecrets with just its own auto-generated
dockercfg secret), so the operator pod itself still can't pull its image from
the Konflux registry. There's no `run bundle` flag for this and pre-creating
the SA beforehand doesn't help either - the fix has to happen *after* the CSV
creates the SA. So `run_bundle_with_sa_fixup` runs `operator-sdk run bundle`
in the background while polling for the Deployment to appear, patches that
Deployment's ServiceAccount as soon as it shows up, and restarts the
Deployment so the patched pull secret actually takes effect.
"""

import json
import logging
import subprocess
import time


logger = logging.getLogger(__name__)

DEPLOY_WAIT_TIMEOUT = 120
DEPLOY_POLL_INTERVAL = 3
NAMESPACE_ACTIVE_TIMEOUT = 90
NAMESPACE_POLL_INTERVAL = 2
SERVICE_MESH_CRD = "envoyfilters.networking.istio.io"
SERVICE_MESH_WAIT_TIMEOUT = 300
SERVICE_MESH_POLL_INTERVAL = 5


def ensure_namespace(run_cli, namespace):
    """Create namespace and wait for it to be Active.

    A namespace left over from a prior run's uninstall can still be
    Terminating (see test_konflux_operatorsdk_uninstall.py) when this runs -
    `kubectl create` then reports AlreadyExists, but the namespace can finish
    deleting moments later, out from under the very next command that
    assumes it exists. So instead of treating AlreadyExists as done, wait
    for Active, and if the namespace disappears while waiting (it finished
    terminating), recreate it.
    """
    result = run_cli("kubectl", "create", "namespace", namespace)
    assert result.returncode == 0 or "AlreadyExists" in result.stderr, (
        f"namespace creation failed: {result.stderr}"
    )

    deadline = time.monotonic() + NAMESPACE_ACTIVE_TIMEOUT
    while time.monotonic() < deadline:
        phase_result = run_cli(
            "kubectl", "get", "namespace", namespace, "-o", "jsonpath={.status.phase}"
        )
        if phase_result.returncode != 0:
            # Finished terminating out from under us - recreate it.
            result = run_cli("kubectl", "create", "namespace", namespace)
            assert result.returncode == 0 or "AlreadyExists" in result.stderr, (
                f"namespace re-creation failed: {result.stderr}"
            )
        elif phase_result.stdout.strip() == "Active":
            return
        time.sleep(NAMESPACE_POLL_INTERVAL)

    raise AssertionError(
        f"namespace {namespace} did not become Active within "
        f"{NAMESPACE_ACTIVE_TIMEOUT}s (stuck Terminating?)"
    )


def ensure_service_mesh_operator(run_cli, package, channel, source, namespace):
    """Subscribe to the Service Mesh operator if its EnvoyFilter CRD isn't
    already on the cluster.

    The waf operator blocks at startup waiting for
    `envoyfilters.networking.istio.io` (see cmd/manager/crds.go in
    coraza-kubernetes-operator) but nothing in its OLM bundle declares that
    as a dependency yet (see ../../../../csv-required-istio-api.md), so a
    bare `operator-sdk run bundle` install leaves the operator stuck logging
    "Waiting for required CRDs" unless Service Mesh is already present.
    Installs cluster-wide (into `namespace`, typically
    `openshift-operators`), so this is skipped if the CRD already exists -
    either from a prior run of this fixup or because the cluster admin
    already manages it.
    """
    crd_result = run_cli("kubectl", "get", "crd", SERVICE_MESH_CRD)
    if crd_result.returncode == 0:
        logger.info("%s CRD already present; skipping %s install", SERVICE_MESH_CRD, package)
        return

    subscription_yaml = f"""apiVersion: operators.coreos.com/v1alpha1
kind: Subscription
metadata:
  name: {package}
  namespace: {namespace}
spec:
  channel: {channel}
  name: {package}
  source: {source}
  sourceNamespace: openshift-marketplace
  installPlanApproval: Automatic
"""
    apply_result = run_cli("kubectl", "apply", "-f", "-", input=subscription_yaml)
    assert apply_result.returncode == 0, (
        f"failed to create {package} Subscription: {apply_result.stderr}"
    )

    deadline = time.monotonic() + SERVICE_MESH_WAIT_TIMEOUT
    while time.monotonic() < deadline:
        crd_result = run_cli("kubectl", "get", "crd", SERVICE_MESH_CRD)
        if crd_result.returncode == 0:
            return
        time.sleep(SERVICE_MESH_POLL_INTERVAL)

    raise AssertionError(
        f"{SERVICE_MESH_CRD} CRD did not appear within {SERVICE_MESH_WAIT_TIMEOUT}s "
        f"after subscribing to {package} - check CSV status in {namespace}"
    )


def create_pull_secret(run_cli, namespace, secret_name, secret_file):
    result = run_cli(
        "kubectl",
        "create",
        "secret",
        "generic",
        secret_name,
        f"--from-file=.dockerconfigjson={secret_file}",
        "--type=kubernetes.io/dockerconfigjson",
        "-n",
        namespace,
        "--dry-run=client",
        "-o",
        "yaml",
    )
    assert result.returncode == 0, f"failed to render pull secret {secret_name}: {result.stderr}"

    apply_result = run_cli("kubectl", "apply", "-f", "-", input=result.stdout)
    if apply_result.returncode != 0 and "NotFound" in apply_result.stderr:
        # The namespace existed when ensure_namespace() checked it but is
        # gone again by the time this runs (e.g. an external controller
        # reaping namespaces it doesn't recognize) - recreate it and retry
        # once rather than failing outright.
        logger.warning(
            "namespace %s vanished before the pull secret could be applied; "
            "recreating and retrying once",
            namespace,
        )
        ensure_namespace(run_cli, namespace)
        apply_result = run_cli("kubectl", "apply", "-f", "-", input=result.stdout)
    assert apply_result.returncode == 0, (
        f"failed to apply pull secret {secret_name}: {apply_result.stderr}"
    )


def patch_default_sa_pull_secret(run_cli, namespace, secret_name):
    patch = json.dumps({"imagePullSecrets": [{"name": secret_name}]})
    result = run_cli("kubectl", "patch", "sa", "default", "-n", namespace, "-p", patch)
    assert result.returncode == 0, f"failed to patch default SA: {result.stderr}"


def run_bundle_with_sa_fixup(
    run_cli,
    bundle_image,
    namespace,
    pull_secret_name,
    install_mode,
    timeout,
    proc_timeout=600,
):
    """Run `operator-sdk run bundle` and, once the operator Deployment it
    creates shows up, attach pull_secret_name to that Deployment's
    ServiceAccount and restart it - see this module's docstring for why.
    """
    cmd = [
        "operator-sdk",
        "run",
        "bundle",
        bundle_image,
        "--pull-secret-name",
        pull_secret_name,
        "--namespace",
        namespace,
        "--timeout",
        timeout,
    ]
    if install_mode:
        cmd += ["--install-mode", install_mode]

    logger.info("$ %s", " ".join(cmd))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    deploy_name = None
    deadline = time.monotonic() + DEPLOY_WAIT_TIMEOUT
    while time.monotonic() < deadline and proc.poll() is None:
        result = run_cli(
            "kubectl",
            "get",
            "deploy",
            "-n",
            namespace,
            "-o",
            "jsonpath={.items[0].metadata.name}",
        )
        if result.returncode == 0 and result.stdout.strip():
            deploy_name = result.stdout.strip()
            break
        time.sleep(DEPLOY_POLL_INTERVAL)

    if deploy_name:
        _patch_operator_sa(run_cli, namespace, deploy_name, pull_secret_name)
    else:
        logger.warning(
            "operator Deployment did not appear within %ss; skipping SA pull-secret fixup",
            DEPLOY_WAIT_TIMEOUT,
        )

    stdout, stderr = proc.communicate(timeout=proc_timeout)
    if stdout:
        logger.debug("stdout:\n%s", stdout)
    if stderr:
        logger.debug("stderr:\n%s", stderr)
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


def _patch_operator_sa(run_cli, namespace, deploy_name, pull_secret_name):
    sa_result = run_cli(
        "kubectl",
        "get",
        "deploy",
        deploy_name,
        "-n",
        namespace,
        "-o",
        "jsonpath={.spec.template.spec.serviceAccountName}",
    )
    sa_name = sa_result.stdout.strip() or "default"

    # OLM can make the Deployment visible before it finishes creating the
    # dedicated ServiceAccount that Deployment references - patching
    # immediately would fail with NotFound, so wait for it to exist first.
    deadline = time.monotonic() + DEPLOY_WAIT_TIMEOUT
    while time.monotonic() < deadline:
        sa_exists = run_cli("kubectl", "get", "sa", sa_name, "-n", namespace)
        if sa_exists.returncode == 0:
            break
        time.sleep(DEPLOY_POLL_INTERVAL)
    else:
        raise AssertionError(
            f"ServiceAccount {sa_name} did not appear in {namespace} within "
            f"{DEPLOY_WAIT_TIMEOUT}s - cannot attach pull secret {pull_secret_name}"
        )

    existing_result = run_cli(
        "kubectl",
        "get",
        "sa",
        sa_name,
        "-n",
        namespace,
        "-o",
        "jsonpath={.imagePullSecrets[0].name}",
    )
    existing_secret = existing_result.stdout.strip()

    # Keep the SA's own auto-generated dockercfg secret alongside the Konflux
    # one rather than replacing it - some pull flows rely on it, and nothing
    # requires removing it.
    pull_secrets = [{"name": pull_secret_name}]
    if existing_secret and existing_secret != pull_secret_name:
        pull_secrets.append({"name": existing_secret})

    patch = json.dumps({"imagePullSecrets": pull_secrets})
    patch_result = run_cli("kubectl", "patch", "sa", sa_name, "-n", namespace, "-p", patch)
    assert patch_result.returncode == 0, (
        f"failed to patch SA {sa_name} imagePullSecrets: {patch_result.stderr}"
    )

    restart_result = run_cli(
        "kubectl", "rollout", "restart", f"deploy/{deploy_name}", "-n", namespace
    )
    assert restart_result.returncode == 0, (
        f"failed to restart deployment {deploy_name}: {restart_result.stderr}"
    )


def wait_deployment_ready(run_cli, namespace, timeout="300s"):
    """Wait for the operator Deployment's rollout to finish, rather than
    `kubectl wait pod --all --for=condition=Ready` on the whole namespace:
    `operator-sdk run bundle` also leaves behind one-off bundle-unpack/
    registry Pods that complete (or fail) and never reach Ready, which made
    `--all` hang/fail even once the operator itself was healthy.
    """
    deploy_result = run_cli(
        "kubectl", "get", "deploy", "-n", namespace, "-o", "jsonpath={.items[0].metadata.name}"
    )
    deploy_name = deploy_result.stdout.strip()
    assert deploy_result.returncode == 0, (
        f"could not list Deployments in {namespace}: {deploy_result.stderr}"
    )
    assert deploy_name, f"no Deployment found in {namespace}"

    result = run_cli(
        "kubectl",
        "rollout",
        "status",
        f"deployment/{deploy_name}",
        "-n",
        namespace,
        f"--timeout={timeout}",
        timeout=360,
    )
    assert result.returncode == 0, (
        f"operator Deployment {deploy_name} not ready in time: {result.stderr}"
    )
