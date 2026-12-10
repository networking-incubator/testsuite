"""Collects and logs the installed Istio control-plane version and, where a
data-plane proxy actually happens to be running, its Envoy build.

Separate from test_sut_info.py (the operator itself) and
test_openshift_info.py (the platform underneath): this one is about whatever
Gateway API implementation is actually running, which may be upstream Istio
or OpenShift Service Mesh (see tests/coraza/conftest.py's gateway_class_name,
which accepts both "istio" and "openshift-default" - OSSM is Istio
downstream, just under a different GatewayClass/controllerName). Skipped -
not failed - when istiod isn't found at all, since that means this cluster's
Gateway API implementation isn't Istio-based.

The control plane (istiod, container name "discovery" on both upstream and
OSSM) is looked up by its universal `app=istiod` label rather than by
namespace or pod-name prefix, which differ between distributions (e.g.
OSSM's istiod pod is istiod-openshift-gateway-* in openshift-ingress).
Its app.kubernetes.io/version label gives the Istio version directly, no
exec needed.

The data-plane proxy (container name "istio-proxy", injected into gateway
and sidecar pods) is only present once some Gateway/workload has actually
been deployed - tests/coraza's package-scoped namespace is long torn down by
the time info/ runs standalone, so most runs won't find one. When one is
found, its Envoy build version is read straight out of the running binary
via `envoy --version`, since the proxyv2 image tag reflects the Istio
release rather than the Envoy build it carries.
"""

import logging

import pytest


logger = logging.getLogger(__name__)

ISTIOD_LABEL_SELECTOR = "app=istiod"


def test_istio_envoy_version(run_cli, k8s_core_api):
    istiod_pods = k8s_core_api.list_pod_for_all_namespaces(
        label_selector=ISTIOD_LABEL_SELECTOR
    ).items
    if not istiod_pods:
        pytest.skip(
            "no istiod pod (label app=istiod) found on the cluster: "
            "Istio does not appear to be installed"
        )
    istiod_pod = istiod_pods[0]
    istio_version = (istiod_pod.metadata.labels or {}).get("app.kubernetes.io/version")

    proxy_pods = k8s_core_api.list_pod_for_all_namespaces().items
    proxy_pod = next(
        (
            pod
            for pod in proxy_pods
            if any(c.name == "istio-proxy" for c in pod.spec.containers or [])
        ),
        None,
    )
    envoy_version = None
    if proxy_pod is not None:
        envoy_result = run_cli(
            "kubectl",
            "exec",
            "-n",
            proxy_pod.metadata.namespace,
            proxy_pod.metadata.name,
            "-c",
            "istio-proxy",
            "--",
            "envoy",
            "--version",
        )
        envoy_version = envoy_result.stdout.strip() if envoy_result.returncode == 0 else None

    logger.info("-" * 66)
    logger.info(" SUT identifiers: Istio")
    logger.info("-" * 66)
    logger.info("  istiod       : %s/%s", istiod_pod.metadata.namespace, istiod_pod.metadata.name)
    logger.info("  istio version: %s", istio_version or "<unknown>")
    if proxy_pod is None:
        logger.info("  envoy version: <no data-plane proxy currently deployed>")
    else:
        logger.info("  envoy proxy  : %s/%s", proxy_pod.metadata.namespace, proxy_pod.metadata.name)
        logger.info("  envoy version: %s", envoy_version or "<unknown>")
    logger.info("-" * 66)

    assert istio_version, (
        f"could not determine Istio version from istiod pod {istiod_pod.metadata.name}"
    )
