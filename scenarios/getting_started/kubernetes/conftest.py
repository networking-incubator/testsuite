"""pytest fixtures for the Kubernetes getting-started tutorial
(scenarios/getting_started/kubernetes).

Re-creates _examples/test_getting_started_kubernetes.sh from its namespace
step onward, applying the same manifests (now plain YAML files in
manifests/) via kubectl. The Helm install of the operator itself is covered
separately by lifecycle/helm.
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
# the tutorial's own narrative (shown in its kubectl commands and manifests),
# not deployment-specific values, so none of them are configurable.
TUTORIAL_NAMESPACE = "waf-tutorial"
GATEWAY_SERVICE = "waf-gateway-istio"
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
    # Module-scoped, not session-scoped: a session-scoped fixture only
    # tears down at the very end of the whole pytest session, which could
    # run after lifecycle/helm has already uninstalled the operator. The
    # Engine/RuleSet/RuleSource CRs in this namespace have finalizers only
    # that operator's controller can clear, so deleting the namespace after
    # it's gone leaves those CRs - and the namespace - stuck in Terminating
    # forever. Module scope tears this down right after this file's tests
    # finish, while the operator is still around to honor the finalizers.
    yield
    # --timeout bounds kubectl's own wait, as a backstop in case the above
    # ordering assumption doesn't hold and something is stuck anyway.
    run_cli(
        "kubectl",
        "delete",
        "namespace",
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
        "kubectl",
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
