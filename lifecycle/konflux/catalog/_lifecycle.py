"""Shared steps for install_catalog.py and uninstall_catalog.py
(lifecycle/konflux/catalog).

Not a test module itself (no test_ prefix), so pytest never collects it
directly.

This builds a real File-Based Catalog (FBC) image on the fly from the same
Konflux-hosted bundle image ../operatorsdk installs via `operator-sdk run
bundle`, then installs through CatalogSource -> OperatorGroup -> Subscription
-> CSV instead - see ../../../../test-bundle-no-catalog.md for why.

`render_catalog_config` deliberately does NOT reuse
coraza-kubernetes-operator/catalog/Dockerfile: that Dockerfile's builder
stage runs `opm render "$img"` *during the image build*, with no registry
credentials configured (its policy.json only covers signature/TLS policy,
not auth) - pulling the private Konflux bundle image there would fail.
Running `opm render` on the host first (where the Konflux pull secret
already works, same as ../operatorsdk/README.md's `podman login`
instructions) and only then generating a static, pull-free serving image
sidesteps that entirely.

The Konflux pull-secret-after-CSV-install race (`_patch_operator_sa`) is
unrelated to *how* the CSV got installed - OLM always creates a fresh
dedicated ServiceAccount for the operator Deployment and resets its
imagePullSecrets, regardless of whether the Subscription came from a manual
CatalogSource or `operator-sdk run bundle`'s temporary one - so this is
duplicated verbatim from ../operatorsdk/_lifecycle.py; a fix there should be
mirrored here too.

A real CatalogSource/Subscription install hits a second, separate instance
of the same problem before that one: OLM's bundle-unpack Job (pulls the
bundle image referenced by the FBC's olm.bundle.image field) runs under its
own freshly auto-created ServiceAccount, not the namespace's `default` one -
verified against a live cluster, where `patch_default_sa_pull_secret` (kept
for parity with ../operatorsdk, where it does matter) turned out to have no
effect on it. `_fixup_bundle_unpack_job` handles that one separately - see
its docstring.
"""

import json
import logging
import os
import re
import subprocess
import time
import uuid


logger = logging.getLogger(__name__)

DEPLOY_WAIT_TIMEOUT = 120
DEPLOY_POLL_INTERVAL = 3
REGISTRY_NAMESPACE = "openshift-image-registry"
REGISTRY_SERVICE = "svc/image-registry"
REGISTRY_REMOTE_PORT = 5000
PORT_FORWARD_READY_TIMEOUT = 15
BUNDLE_UNPACK_JOB_LABEL = "operatorframework.io/bundle-unpack-ref"
BUNDLE_UNPACK_WAIT_TIMEOUT = 60
BUNDLE_UNPACK_POLL_INTERVAL = 3
NAMESPACE_ACTIVE_TIMEOUT = 90
NAMESPACE_POLL_INTERVAL = 2
SUBSCRIPTION_WAIT_TIMEOUT = 120
SUBSCRIPTION_POLL_INTERVAL = 3


def ensure_namespace(run_cli, namespace):
    """Create namespace and wait for it to be Active.

    A namespace left over from a prior run's uninstall can still be
    Terminating (see uninstall_catalog.py) when this runs - `kubectl create` then
    reports AlreadyExists, but the namespace can finish deleting moments
    later, out from under the very next command that assumes it exists. So
    instead of treating AlreadyExists as done, wait for Active, and if the
    namespace disappears while waiting (it finished terminating), recreate
    it.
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
    """Attach secret_name to the namespace's `default` ServiceAccount.

    OLM's bundle-unpack Job (pulls the bundle image referenced by the FBC's
    olm.bundle.image field - opm render embeds the original bundle image ref
    there, since the catalog only ships the rendered manifests, not a
    rehosted copy of the image) runs in the Subscription's namespace as the
    `default` SA, same as ../operatorsdk's temporary bundle-unpack/registry
    pod does for the same underlying reason - without this, bundle unpacking
    fails with "Bundle image pull failed" even though the catalog image
    itself pulled fine.
    """
    patch = json.dumps({"imagePullSecrets": [{"name": secret_name}]})
    result = run_cli("kubectl", "patch", "sa", "default", "-n", namespace, "-p", patch)
    assert result.returncode == 0, f"failed to patch default SA: {result.stderr}"


def render_catalog_config(run_cli, bundle_image, package_name, channel, configs_dir):
    """Render bundle_image into a standalone FBC package directory at
    configs_dir/package_name/catalog.yaml: the bundle's own rendered content
    plus a hand-built olm.package/olm.channel pair naming it, validated with
    `opm validate`.

    `opm render` of a bare bundle image (not an index) emits only a single
    olm.bundle doc - no package/channel membership, since those normally
    come from the index it's part of - so this builds that part itself
    rather than reading it from anywhere.
    """
    json_result = run_cli("opm", "render", bundle_image, "-o", "json")
    assert json_result.returncode == 0, (
        f"opm render (json) failed for {bundle_image}: {json_result.stderr}"
    )
    bundle_doc = json.loads(json_result.stdout)
    assert bundle_doc.get("schema") == "olm.bundle", (
        f"opm render of {bundle_image} produced schema {bundle_doc.get('schema')!r}, "
        "expected olm.bundle"
    )
    assert bundle_doc.get("package") == package_name, (
        f"bundle {bundle_image} declares package {bundle_doc.get('package')!r}, "
        f"expected {package_name!r}"
    )
    bundle_name = bundle_doc["name"]

    yaml_result = run_cli("opm", "render", bundle_image, "-o", "yaml")
    assert yaml_result.returncode == 0, (
        f"opm render (yaml) failed for {bundle_image}: {yaml_result.stderr}"
    )

    package_dir = os.path.join(configs_dir, package_name)
    os.makedirs(package_dir, exist_ok=True)

    package_and_channel_yaml = f"""---
schema: olm.package
name: {package_name}
defaultChannel: {channel}
---
schema: olm.channel
package: {package_name}
name: {channel}
entries:
  - name: {bundle_name}
"""
    catalog_path = os.path.join(package_dir, "catalog.yaml")
    with open(catalog_path, "w") as f:
        f.write(package_and_channel_yaml)
        f.write("---\n")
        f.write(yaml_result.stdout)

    validate_result = run_cli("opm", "validate", configs_dir)
    assert validate_result.returncode == 0, f"opm validate failed: {validate_result.stderr}"

    return catalog_path


def _port_forward_registry(timeout=PORT_FORWARD_READY_TIMEOUT):
    """Start `kubectl port-forward` to the internal registry Service and
    return (process, local_port) once it reports it's listening.

    Used instead of the registry's external Route: `spec.defaultRoute: false`
    is the OpenShift default, so plenty of clusters don't expose one at all
    (not just an RBAC gap) - port-forwarding straight to the Service works
    everywhere a Route would, and everywhere it wouldn't. Caller is
    responsible for terminating the returned process.
    """
    proc = subprocess.Popen(
        [
            "kubectl",
            "port-forward",
            "-n",
            REGISTRY_NAMESPACE,
            REGISTRY_SERVICE,
            f":{REGISTRY_REMOTE_PORT}",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        line = proc.stdout.readline()
        if not line:
            continue
        logger.debug("port-forward: %s", line.strip())
        match = re.search(r"Forwarding from 127\.0\.0\.1:(\d+)", line)
        if match:
            return proc, int(match.group(1))

    proc.terminate()
    raise AssertionError(
        f"kubectl port-forward to {REGISTRY_SERVICE} in {REGISTRY_NAMESPACE} did not "
        f"start within {timeout}s"
    )


def build_and_push_catalog_image(run_cli, container_tool, configs_dir, opm_image, namespace, repo):
    """Build a credential-free, serve-only catalog image from configs_dir
    and push it into the OpenShift-internal registry's <namespace>/<repo>
    repository, tagged uniquely for this run, via a port-forward to the
    registry's Service.

    Pushed with `skopeo copy --dest-tls-verify=false` rather than
    `<container_tool> push`: port-forwarding to `localhost:<port>` means the
    registry's TLS cert (issued for its real in-cluster hostname) fails
    hostname verification, and only podman has a per-push flag for that -
    docker needs daemon-level `insecure-registries` config, which isn't
    something to script per test run. skopeo's flag works the same way
    regardless of which tool built the image.

    Returns the in-cluster pull ref (the internal registry's Service DNS
    name) - CatalogSource.spec.image must resolve from inside the cluster,
    and that's reachable independently of the port-forward used to push.
    """
    dockerfile = f"{configs_dir}.Dockerfile"
    # configs_dir can be a persistent .reports/ debug dir (see
    # conftest.py's catalog_configs_dir) rather than a fresh pytest tmp dir,
    # so a Dockerfile from a prior run may already be sitting there - opm
    # refuses to overwrite it.
    if os.path.exists(dockerfile):
        os.remove(dockerfile)
    generate_result = run_cli(
        "opm", "generate", "dockerfile", configs_dir, "--base-image", opm_image
    )
    assert generate_result.returncode == 0, (
        f"opm generate dockerfile failed: {generate_result.stderr}"
    )

    # The generated Dockerfile's `ADD` copies configs_dir's basename
    # (e.g. "configs") as a path relative to the build context, so the
    # context has to be its parent directory, not configs_dir itself -
    # passing configs_dir directly fails with "not found" on that ADD.
    build_context = os.path.dirname(configs_dir)

    # Unique per run - avoids collisions across concurrent CI runs and stale
    # CatalogSource pod image caches.
    tag = uuid.uuid4().hex[:12]
    local_ref = f"{repo}:{tag}"
    build_result = run_cli(
        container_tool, "build", "-f", dockerfile, "-t", local_ref, build_context, timeout=600
    )
    assert build_result.returncode == 0, f"{container_tool} build failed: {build_result.stderr}"

    proc, local_port = _port_forward_registry()
    try:
        login_result = run_cli(
            "oc", "registry", "login", f"--registry=localhost:{local_port}", "--insecure=true"
        )
        assert login_result.returncode == 0, f"oc registry login failed: {login_result.stderr}"

        push_ref = f"localhost:{local_port}/{namespace}/{repo}:{tag}"
        source_ref = (
            f"containers-storage:{local_ref}"
            if container_tool == "podman"
            else f"docker-daemon:{local_ref}"
        )
        copy_result = run_cli(
            "skopeo",
            "copy",
            "--dest-tls-verify=false",
            source_ref,
            f"docker://{push_ref}",
            timeout=600,
        )
        assert copy_result.returncode == 0, f"skopeo copy failed: {copy_result.stderr}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

    return f"image-registry.openshift-image-registry.svc:5000/{namespace}/{repo}:{tag}"


def ensure_catalogsource(run_cli, namespace, name, image, timeout="60s"):
    catalogsource_yaml = f"""apiVersion: operators.coreos.com/v1alpha1
kind: CatalogSource
metadata:
  name: {name}
  namespace: {namespace}
spec:
  sourceType: grpc
  image: {image}
  displayName: {name}
  updateStrategy:
    registryPoll:
      interval: 10m
"""
    apply_result = run_cli("kubectl", "apply", "-f", "-", input=catalogsource_yaml)
    assert apply_result.returncode == 0, (
        f"failed to create CatalogSource {name}: {apply_result.stderr}"
    )

    wait_result = run_cli(
        "kubectl",
        "-n",
        namespace,
        "wait",
        "--for=jsonpath={.status.connectionState.lastObservedState}=READY",
        f"catalogsource/{name}",
        f"--timeout={timeout}",
        timeout=90,
    )
    assert wait_result.returncode == 0, (
        f"CatalogSource {name} did not become READY in time: {wait_result.stderr}"
    )


def ensure_operatorgroup(run_cli, namespace):
    """Create an AllNamespaces-mode OperatorGroup (no targetNamespaces) in
    namespace, if none exists yet.

    The waf operator's CSV declares only `AllNamespaces` as a supported
    installMode (every other mode - OwnNamespace, SingleNamespace,
    MultiNamespace - is `supported: false`; see
    coraza-kubernetes-operator/bundle/base/csv-template.yaml). An
    OperatorGroup with `targetNamespaces: [namespace]` is a
    SingleNamespace/OwnNamespace-scoped group, which OLM then rejects the
    Subscription against with "The OperatorGroup in the <namespace>
    Namespace does not support the global installation mode" - confirmed in
    the console's Software Catalog. Omitting targetNamespaces makes this an
    AllNamespaces-mode group instead, matching what the CSV actually
    supports.

    A Subscription needs exactly one OperatorGroup in its namespace to
    resolve - creating a second one (e.g. if a prior ../operatorsdk run
    already made one) breaks resolution instead of fixing it, so this is
    skipped if one is already there.
    """
    existing = run_cli(
        "kubectl",
        "get",
        "operatorgroup",
        "-n",
        namespace,
        "-o",
        "jsonpath={.items[0].metadata.name}",
    )
    if existing.returncode == 0 and existing.stdout.strip():
        logger.info("OperatorGroup already exists in %s; skipping", namespace)
        return

    operatorgroup_yaml = f"""apiVersion: operators.coreos.com/v1
kind: OperatorGroup
metadata:
  name: {namespace}-og
  namespace: {namespace}
"""
    apply_result = run_cli("kubectl", "apply", "-f", "-", input=operatorgroup_yaml)
    assert apply_result.returncode == 0, (
        f"failed to create OperatorGroup in {namespace}: {apply_result.stderr}"
    )


def install_subscription_with_sa_fixup(
    run_cli, namespace, package_name, channel, source_name, pull_secret_name, timeout
):
    """Create the Subscription, wait for its CSV to succeed, then run the
    same Deployment-appears -> SA pull-secret fixup -> rollout restart tail
    ../operatorsdk/_lifecycle.py's run_bundle_with_sa_fixup runs after
    `operator-sdk run bundle` - there's no subprocess to poll alongside here,
    just the Deployment itself.
    """
    subscription_yaml = f"""apiVersion: operators.coreos.com/v1alpha1
kind: Subscription
metadata:
  name: {package_name}
  namespace: {namespace}
spec:
  channel: {channel}
  name: {package_name}
  source: {source_name}
  sourceNamespace: {namespace}
  installPlanApproval: Automatic
"""
    apply_result = run_cli("kubectl", "apply", "-f", "-", input=subscription_yaml)
    assert apply_result.returncode == 0, (
        f"failed to create Subscription {package_name}: {apply_result.stderr}"
    )

    _fixup_bundle_unpack_job(run_cli, namespace, pull_secret_name)

    installed_csv = None
    deadline = time.monotonic() + SUBSCRIPTION_WAIT_TIMEOUT
    while time.monotonic() < deadline:
        result = run_cli(
            "kubectl",
            "get",
            "subscription",
            package_name,
            "-n",
            namespace,
            "-o",
            "jsonpath={.status.installedCSV}",
        )
        if result.returncode == 0 and result.stdout.strip():
            installed_csv = result.stdout.strip()
            break
        time.sleep(SUBSCRIPTION_POLL_INTERVAL)
    assert installed_csv, (
        f"Subscription {package_name} did not resolve an installed CSV within "
        f"{SUBSCRIPTION_WAIT_TIMEOUT}s in {namespace}"
    )

    csv_wait_result = run_cli(
        "kubectl",
        "-n",
        namespace,
        "wait",
        "--for=jsonpath={.status.phase}=Succeeded",
        f"csv/{installed_csv}",
        f"--timeout={timeout}",
        timeout=360,
    )
    assert csv_wait_result.returncode == 0, (
        f"CSV {installed_csv} did not reach Succeeded in time: {csv_wait_result.stderr}"
    )

    deploy_name = None
    deadline = time.monotonic() + DEPLOY_WAIT_TIMEOUT
    while time.monotonic() < deadline:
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
    assert deploy_name, (
        f"operator Deployment did not appear within {DEPLOY_WAIT_TIMEOUT}s in {namespace}"
    )

    _patch_operator_sa(run_cli, namespace, deploy_name, pull_secret_name)


def _attach_pull_secret_to_sa(run_cli, namespace, sa_name, pull_secret_name):
    """Wait for sa_name to exist, then add pull_secret_name to its
    imagePullSecrets, keeping whatever auto-generated dockercfg secret it
    already has alongside it rather than replacing it - some pull flows rely
    on that one, and nothing requires removing it.

    Shared by _patch_operator_sa (the operator Deployment's SA) and
    _fixup_bundle_unpack_job (the bundle-unpack Job's SA) - both are
    OLM-managed SAs that can appear slightly after the resource referencing
    them does, so patching immediately can race a NotFound.
    """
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

    pull_secrets = [{"name": pull_secret_name}]
    if existing_secret and existing_secret != pull_secret_name:
        pull_secrets.append({"name": existing_secret})

    patch = json.dumps({"imagePullSecrets": pull_secrets})
    patch_result = run_cli("kubectl", "patch", "sa", sa_name, "-n", namespace, "-p", patch)
    assert patch_result.returncode == 0, (
        f"failed to patch SA {sa_name} imagePullSecrets: {patch_result.stderr}"
    )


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

    _attach_pull_secret_to_sa(run_cli, namespace, sa_name, pull_secret_name)

    restart_result = run_cli(
        "kubectl", "rollout", "restart", f"deploy/{deploy_name}", "-n", namespace
    )
    assert restart_result.returncode == 0, (
        f"failed to restart deployment {deploy_name}: {restart_result.stderr}"
    )


def _fixup_bundle_unpack_job(run_cli, namespace, pull_secret_name):
    """Best-effort: if OLM's bundle-unpack Job (pulls the bundle image
    referenced by the FBC's olm.bundle.image field into a Pod) shows up,
    attach pull_secret_name to its ServiceAccount and delete the Job so OLM
    retries it with that SA.

    This Job runs under its own freshly auto-created ServiceAccount (labeled
    olm.managed=true, owned by a same-named ConfigMap) - NOT the namespace's
    `default` SA, which patch_default_sa_pull_secret targets based on
    ../operatorsdk's `operator-sdk run bundle` behavior. That assumption
    turned out wrong for a real CatalogSource/Subscription install (verified
    against a live cluster: the unpack Job's serviceAccountName was a
    per-job hash, not "default"), hence this separate fixup. Deleting the Job
    (not the SA/ConfigMap, which are content-addressed and get reused) is
    exactly the manual recovery procedure OLM's own "Bundle image pull
    failed" Subscription condition documents.

    No-op if no such Job appears within BUNDLE_UNPACK_WAIT_TIMEOUT - on a
    cluster where the bundle image is already pullable, unpacking can
    finish (and the Job get cleaned up) before this ever sees it.
    """
    job_name = None
    deadline = time.monotonic() + BUNDLE_UNPACK_WAIT_TIMEOUT
    while time.monotonic() < deadline:
        result = run_cli(
            "kubectl",
            "get",
            "jobs",
            "-n",
            namespace,
            "-l",
            BUNDLE_UNPACK_JOB_LABEL,
            "-o",
            "jsonpath={.items[0].metadata.name}",
        )
        if result.returncode == 0 and result.stdout.strip():
            job_name = result.stdout.strip()
            break
        time.sleep(BUNDLE_UNPACK_POLL_INTERVAL)

    if not job_name:
        logger.info(
            "no bundle-unpack Job appeared within %ss; assuming it already "
            "pulled successfully or hasn't started yet",
            BUNDLE_UNPACK_WAIT_TIMEOUT,
        )
        return

    sa_result = run_cli(
        "kubectl",
        "get",
        "job",
        job_name,
        "-n",
        namespace,
        "-o",
        "jsonpath={.spec.template.spec.serviceAccountName}",
    )
    sa_name = sa_result.stdout.strip()
    if not sa_name:
        logger.warning("bundle-unpack Job %s has no serviceAccountName; skipping fixup", job_name)
        return

    _attach_pull_secret_to_sa(run_cli, namespace, sa_name, pull_secret_name)

    delete_result = run_cli(
        "kubectl", "delete", "job", job_name, "-n", namespace, "--ignore-not-found"
    )
    assert delete_result.returncode == 0, (
        f"failed to delete stuck bundle-unpack Job {job_name}: {delete_result.stderr}"
    )


def wait_deployment_ready(run_cli, namespace, timeout="300s"):
    """Wait for the operator Deployment's rollout to finish, rather than
    `kubectl wait pod --all --for=condition=Ready` on the whole namespace -
    same reasoning as ../operatorsdk/_lifecycle.py's equivalent.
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
