"""pytest fixtures for the OpenShift getting-started tutorial
(scenarios/getting_started/openshift).

Re-creates _examples/test_getting_started_openshift.sh from its Gateway API
enablement step onward, applying the same manifests (now plain YAML files in
manifests/) via oc. The Helm install of the operator itself is covered
separately by lifecycle/helm. Mirrors scenarios/getting_started/kubernetes,
swapping kubectl for oc and the OpenShift-specific GatewayClass/project setup.
"""

import logging
import os
import socket
import subprocess
import time

import pytest


logger = logging.getLogger(__name__)

MANIFESTS_DIR = os.path.join(os.path.dirname(__file__), "manifests")

# Fixed, like the tutorial/script these re-create: these names are part of
# the tutorial's own narrative (shown in its oc commands and manifests), not
# deployment-specific values, so none of them are configurable.
TUTORIAL_NAMESPACE = "waf-tutorial"
GATEWAY_SERVICE = "waf-gateway-openshift-default"
LOCAL_PORT = 8080


@pytest.fixture(scope="session")
def tutorial_namespace():
    return TUTORIAL_NAMESPACE


@pytest.fixture(scope="session")
def gateway_service():
    return GATEWAY_SERVICE


@pytest.fixture(scope="session")
def local_port():
    return LOCAL_PORT


def manifest(name):
    return os.path.join(MANIFESTS_DIR, name)


@pytest.fixture(scope="module", autouse=True)
def cleanup_namespace(run_cli, tutorial_namespace):
    # Module-scoped, not session-scoped: see the equivalent fixture in
    # scenarios/getting_started/kubernetes/conftest.py - deleting this
    # project must happen while the operator (installed/uninstalled
    # separately by lifecycle/helm) is still around to clear the Engine CR's
    # finalizer.
    yield
    # --timeout bounds oc's own wait, as a backstop in case a CR in this
    # project is stuck in Terminating behind a dead finalizer.
    run_cli(
        "oc",
        "delete",
        "project",
        tutorial_namespace,
        "--ignore-not-found",
        "--timeout=60s",
        timeout=90,
    )


@pytest.fixture(scope="module")
def port_forwarded_gateway_url(tutorial_namespace, gateway_service, local_port):
    """Port-forward the Gateway Service and yield its local base URL.

    Started lazily by whichever test first needs it, and torn down once the
    module finishes - mirroring the script's background port-forward plus
    its cleanup trap, without every test managing the subprocess itself.
    Module-scoped, not session-scoped, so another test module forwarding a
    different Service/port doesn't collide with a still-open tunnel here.
    Uses Popen directly rather than run_cli: the port-forward is long-lived,
    not a one-shot command to log and wait on.
    """
    cmd = [
        "oc",
        "port-forward",
        "-n",
        tutorial_namespace,
        f"svc/{gateway_service}",
        f"{local_port}:80",
    ]
    logger.info("$ %s &", " ".join(cmd))
    process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("localhost", local_port), timeout=1):
                    break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError(f"port-forward did not open localhost:{local_port} in time")
        time.sleep(2)  # let the tunnel settle before the first real request
        yield f"http://localhost:{local_port}"
    finally:
        process.terminate()
        process.wait(timeout=10)
