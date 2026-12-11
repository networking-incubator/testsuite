"""Shared steps for install_catalog.py, install_operator.py,
uninstall_operator.py, and uninstall_catalog.py (lifecycle/catalog).

Not a test module itself (no test_ prefix), so pytest never collects it
directly.

ensure_namespace/ensure_catalogsource/ensure_operatorgroup/ensure_subscription/
wait_deployment_ready are unchanged from ../catalog-idms/_lifecycle.py (now
removed) / ../konflux/catalog/_lifecycle.py, which had their own copies of
the same OLM-install mechanics.

delete_subscription/delete_csv/delete_operatorgroup/delete_catalogsource
delete each OLM object explicitly, in dependency order, rather than
deleting the namespace and trusting OLM's own (asynchronous) garbage
collection and finalizers to resolve cleanly before the namespace is reused
by a fresh install_catalog.py/install_operator.py run. delete_catalogsource
also removes the ImageStreamTag the CatalogSource's image pointed at, if it
was pushed into this cluster's own internal registry (see
../utils/catalog-build) - catalog_source_namespace ("openshift-marketplace"
by default) is never deleted the way catalog_namespace is, so nothing else
would ever clean that image up.
"""

import logging
import time


logger = logging.getLogger(__name__)

NAMESPACE_ACTIVE_TIMEOUT = 90
NAMESPACE_POLL_INTERVAL = 2
SUBSCRIPTION_WAIT_TIMEOUT = 120
SUBSCRIPTION_POLL_INTERVAL = 3


def ensure_namespace(run_cli, namespace):
    """Create namespace and wait for it to be Active.

    A namespace left over from a prior run's uninstall can still be
    Terminating when this runs - `kubectl create` then reports
    AlreadyExists, but the namespace can finish deleting moments later, out
    from under the very next command that assumes it exists. So instead of
    treating AlreadyExists as done, wait for Active, and if the namespace
    disappears while waiting (it finished terminating), recreate it.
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


def ensure_catalogsource(run_cli, namespace, name, image, timeout="180s"):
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
        timeout=210,
    )
    assert wait_result.returncode == 0, (
        f"CatalogSource {name} did not become READY in time: {wait_result.stderr}"
    )


def catalogsource_ready(run_cli, namespace, name):
    result = run_cli(
        "kubectl",
        "-n",
        namespace,
        "get",
        f"catalogsource/{name}",
        "-o",
        "jsonpath={.status.connectionState.lastObservedState}",
    )
    return result.returncode == 0 and result.stdout.strip() == "READY"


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
    resolve - creating a second one breaks resolution instead of fixing it,
    so this is skipped if one is already there.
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


def ensure_subscription(
    run_cli, namespace, package_name, channel, source_name, source_namespace, timeout
):
    """Create the Subscription and wait for its CSV to reach Succeeded.

    source_namespace (the CatalogSource's own namespace, e.g.
    "openshift-marketplace") is deliberately not assumed to be namespace
    (the Subscription's own namespace, e.g. WAF_OPERATOR_NAMESPACE) - see
    conftest.py's catalog_source_namespace/catalog_namespace.

    No ServiceAccount pull-secret patching here - this flow assumes
    whatever credentials WAF_CATALOG_IMAGE and its referenced images need are
    already in place (see conftest.py's module docstring), so there's no
    extra credential any auto-created ServiceAccount needs attached.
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
  sourceNamespace: {source_namespace}
  installPlanApproval: Automatic
"""
    apply_result = run_cli("kubectl", "apply", "-f", "-", input=subscription_yaml)
    assert apply_result.returncode == 0, (
        f"failed to create Subscription {package_name}: {apply_result.stderr}"
    )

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


def delete_subscription(run_cli, namespace, package_name):
    """Delete the Subscription (if any) and return the CSV name it had
    resolved, for the caller to delete explicitly next.

    Reads status.installedCSV *before* deleting the Subscription, not
    after: once the Subscription is gone, nothing on the cluster records
    which CSV it had installed - OLM doesn't delete the CSV itself when its
    Subscription goes away, so that has to happen as its own step (see
    delete_csv).
    """
    get_result = run_cli(
        "kubectl",
        "get",
        "subscription",
        package_name,
        "-n",
        namespace,
        "-o",
        "jsonpath={.status.installedCSV}",
    )
    installed_csv = get_result.stdout.strip() if get_result.returncode == 0 else ""

    delete_result = run_cli(
        "kubectl",
        "delete",
        "subscription",
        package_name,
        "-n",
        namespace,
        "--ignore-not-found",
        "--timeout=30s",
        timeout=60,
    )
    assert delete_result.returncode == 0, (
        f"failed to delete Subscription {package_name}: {delete_result.stderr}"
    )
    return installed_csv


def delete_csv(run_cli, namespace, csv_name, timeout="120s"):
    """Delete csv_name (if set) and wait for the Deployment it owned to
    actually disappear, not just the CSV object itself.

    OLM garbage-collects the CSV's owned resources (Deployment, RBAC,
    ServiceAccounts) asynchronously once the CSV is gone, so the CSV's own
    deletion completing doesn't guarantee the operator pod has actually
    terminated yet - and a stale operator Deployment left running (however
    briefly) is exactly the kind of leftover worth waiting out here, not
    racing against a subsequent CatalogSource/namespace teardown.
    """
    if not csv_name:
        logger.info("no installed CSV recorded for %s - nothing to delete", namespace)
        return

    deploy_result = run_cli(
        "kubectl", "get", "deploy", "-n", namespace, "-o", "jsonpath={.items[0].metadata.name}"
    )
    deploy_name = deploy_result.stdout.strip() if deploy_result.returncode == 0 else ""

    delete_result = run_cli(
        "kubectl",
        "delete",
        "csv",
        csv_name,
        "-n",
        namespace,
        "--ignore-not-found",
        f"--timeout={timeout}",
        timeout=180,
    )
    assert delete_result.returncode == 0, f"failed to delete CSV {csv_name}: {delete_result.stderr}"

    if not deploy_name:
        return
    wait_result = run_cli(
        "kubectl",
        "wait",
        "-n",
        namespace,
        f"deployment/{deploy_name}",
        "--for=delete",
        f"--timeout={timeout}",
        timeout=180,
    )
    assert wait_result.returncode == 0, (
        f"Deployment {deploy_name} (owned by CSV {csv_name}) did not disappear in time: "
        f"{wait_result.stderr}"
    )


def delete_operatorgroup(run_cli, namespace):
    # ensure_operatorgroup always names it "<namespace>-og" - see there.
    result = run_cli(
        "kubectl",
        "delete",
        "operatorgroup",
        f"{namespace}-og",
        "-n",
        namespace,
        "--ignore-not-found",
        "--timeout=30s",
        timeout=60,
    )
    assert result.returncode == 0, f"failed to delete OperatorGroup in {namespace}: {result.stderr}"


INTERNAL_REGISTRY_PREFIX = "image-registry.openshift-image-registry.svc:5000/"


def delete_catalogsource(run_cli, namespace, name, timeout="60s"):
    """Delete the CatalogSource, and the ImageStreamTag it pointed at if
    that image was pushed into this cluster's own internal registry (see
    ../utils/catalog-build) - reading .spec.image before deleting, since
    nothing records it afterward.

    Deleting the CatalogSource alone never touches the image it pointed at,
    and namespace deletion can't clean it up here the way it does for
    catalog_namespace: catalog_source_namespace ("openshift-marketplace" by
    default) is never deleted, since it's a standing cluster namespace
    shared by every CatalogSource, not something this module created.
    Images pushed anywhere else (e.g. quay.io) are left alone - there's
    nothing of ours to delete there.
    """
    image_result = run_cli(
        "kubectl", "-n", namespace, "get", f"catalogsource/{name}", "-o", "jsonpath={.spec.image}"
    )
    image = image_result.stdout.strip() if image_result.returncode == 0 else ""

    result = run_cli(
        "kubectl",
        "delete",
        "catalogsource",
        name,
        "-n",
        namespace,
        "--ignore-not-found",
        f"--timeout={timeout}",
        timeout=90,
    )
    assert result.returncode == 0, f"failed to delete CatalogSource {name}: {result.stderr}"

    if not image.startswith(INTERNAL_REGISTRY_PREFIX):
        return
    image_namespace, _, repo_tag = image[len(INTERNAL_REGISTRY_PREFIX) :].partition("/")
    delete_result = run_cli(
        "kubectl",
        "-n",
        image_namespace,
        "delete",
        "imagestreamtag",
        repo_tag,
        "--ignore-not-found",
        "--timeout=30s",
        timeout=60,
    )
    assert delete_result.returncode == 0, (
        f"failed to delete pushed catalog image {image}: {delete_result.stderr}"
    )
