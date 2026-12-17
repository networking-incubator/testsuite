"""pytest fixtures for deploying the coraza example manifests
(tests/coraza/manifests), shared by tests/coraza/engine and tests/coraza/rules.

These manifests were previously applied by hand outside the testsuite. They
no longer hardcode a namespace (manifests/app/gateway.yaml and
manifests/waf/engine.yaml used to pin `metadata.namespace: default`) - all
four are namespace-agnostic now, applied via `kubectl apply -n` into a
dedicated namespace created by coraza_namespace below.

coraza_namespace and the fixtures that use it are package-scoped (this
directory has its own __init__.py, unlike most of this suite), not
session-scoped: the waf-engine Engine applied by deployed_waf carries the
same network-policy-cleanup finalizer as any other Engine, which only the
operator's own reconcile loop can clear. Package scope tears this namespace
down once every test under tests/coraza finishes - well before
lifecycle/helm uninstalls the operator, given alphabetical collection order
(coraza < lifecycle) - rather than at the very end of the whole session,
which could run after the operator is already gone and leave the namespace
stuck in Terminating forever (the same failure reproducers/engine
demonstrates, and the same fix already applied to
scenarios/getting_started/kubernetes|openshift's own namespace fixtures).

gateway_url and deployment_logs below override tests/conftest.py's versions
of the same name for everything under tests/coraza (closer conftest.py wins
fixture resolution): no --url/--namespace/--deployment is needed here, since
the namespace and the gateway's address are already known from
coraza_namespace/deployed_waf. Existing tests that already request
gateway_url/browser_session (deployment_logs is autouse) pick this up with
no changes of their own.

waf_enforcement_probe (autouse, toggleable with --no-waf-enforcement-probe)
runs after gateway_url resolves: Engine Ready only means the operator
accepted the config, not that the dataplane has applied it yet, so it polls
a known attack payload until the gateway actually returns 403 before any
test runs.
"""

import logging
import os
import tempfile
import time

import pytest
import requests
from k8s_helpers import capture_deployment_logs, delete_namespace, ensure_namespace


logger = logging.getLogger(__name__)

MANIFESTS_DIR = os.path.join(os.path.dirname(__file__), "manifests")

NAMESPACE = "waf-coraza-test"

GATEWAY_NAME = "protected-gateway"

# Classic CRS-triggering SQLi payload, same one used elsewhere in this suite
# (see tests/coraza/engine/test_deployment_logs.py) to provoke a 403 without
# depending on anything but the stock CRS ruleset applied by deployed_waf.
PROBE_SQLI_PAYLOAD = "1' OR '1'='1"

# Benign name, same as tests/coraza/rules/test_normal.py's greet-world case,
# to confirm the gateway still lets normal traffic through once it's enforcing.
PROBE_VALID_NAME = "World"


def pytest_addoption(parser):
    parser.addoption(
        "--no-waf-enforcement-probe",
        dest="waf_enforcement_probe_enabled",
        action="store_false",
        default=os.environ.get("WAF_ENFORCEMENT_PROBE", "true").lower() not in ("0", "false", "no"),
        help="Skip the active enforcement probe that normally follows the Engine "
        "becoming Ready: by default, a known-attack request is polled until the "
        "gateway actually returns 403, since Ready only means the operator "
        "accepted the config - the dataplane (Envoy/WASM filter) can lag behind "
        "it. Falls back to the WAF_ENFORCEMENT_PROBE env var.",
    )


@pytest.fixture(scope="package")
def coraza_namespace(run_cli, keep_resources):
    """Dedicated namespace for the coraza example app/WAF deployment.

    Created once per tests/coraza package run (lazily, on first use) and
    deleted once at the end of it - see the module docstring for why this is
    package-scoped rather than session-scoped like tests/conftest.py's
    shared_namespace.

    Creation tolerates the namespace already existing (ensure_namespace), and
    teardown is skipped entirely under --keep-resources (delete_namespace) -
    together with manifest application already being idempotent (kubectl
    apply), a repeat run reuses whatever the previous run left behind instead
    of recreating the whole app/WAF/CRS deployment from scratch.
    """
    ensure_namespace(run_cli, NAMESPACE)
    yield NAMESPACE
    delete_namespace(run_cli, NAMESPACE, keep_resources)


def _apply(run_cli, namespace, *relative_path):
    result = run_cli(
        "kubectl", "apply", "-n", namespace, "-f", os.path.join(MANIFESTS_DIR, *relative_path)
    )
    assert result.returncode == 0, (
        f"kubectl apply -f {'/'.join(relative_path)} failed: {result.stderr}"
    )


@pytest.fixture(scope="session")
def gateway_class_name(run_cli):
    """Which GatewayClass to deploy manifests/app/gateway.yaml against.

    Detected from what's actually installed on the cluster, rather than
    hardcoded or env-var configured: Istio's "istio" and OpenShift's own
    Gateway API implementation's "openshift-default" (see
    scenarios/getting_started/openshift/manifests/gatewayclass.yaml) are both
    commonly pre-installed GatewayClasses on their respective platforms, so
    checking which one actually exists is a direct, reliable signal - unlike
    inferring it from some other proxy like "is this OpenShift" (OpenShift
    could still be running Istio instead of its own controller).

    "openshift-default" is checked first: on OpenShift, both can end up
    installed at once (e.g. Service Mesh pulled in as a dependency - see
    deployed_waf - alongside OpenShift's own Gateway API support), and
    preferring the platform's own controller over Istio in that case is the
    more useful default, since it's the one routing through the existing
    router rather than needing its own LoadBalancer Service.
    """
    result = run_cli("kubectl", "get", "gatewayclass", "-o", "name")
    assert result.returncode == 0, f"kubectl get gatewayclass failed: {result.stderr}"
    classes = {line.rsplit("/", 1)[-1] for line in result.stdout.splitlines() if line}
    for candidate in ("openshift-default", "istio"):
        if candidate in classes:
            return candidate
    pytest.fail(
        f"no supported GatewayClass found (looked for istio, openshift-default; "
        f"cluster has: {sorted(classes) or 'none'})"
    )


@pytest.fixture(scope="package")
def gateway_deployment_name(gateway_class_name):
    """Name of the Deployment/Service the Gateway API implementation
    provisions for GATEWAY_NAME.

    "<gateway-name>-<gatewayclass-name>" for both Istio and OpenShift's own
    controller - same convention observed by
    scenarios/getting_started/kubernetes|openshift's GATEWAY_SERVICE.
    """
    return f"{GATEWAY_NAME}-{gateway_class_name}"


def _apply_gateway_manifest(run_cli, namespace, gateway_class_name):
    """Apply app/gateway.yaml with its gatewayClassName swapped to whatever
    GatewayClass gateway_class_name detected.

    The manifest file itself hardcodes "istio" as a placeholder - a plain
    text substitution before applying is enough for this single field, so no
    templating engine is pulled in for it.
    """
    path = os.path.join(MANIFESTS_DIR, "app", "gateway.yaml")
    with open(path) as f:
        manifest = f.read()
    manifest = manifest.replace(
        "gatewayClassName: istio", f"gatewayClassName: {gateway_class_name}"
    )

    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as tmp:
        tmp.write(manifest)
        tmp.flush()
        result = run_cli("kubectl", "apply", "-n", namespace, "-f", tmp.name)
    assert result.returncode == 0, f"kubectl apply of app/gateway.yaml failed: {result.stderr}"


@pytest.fixture(scope="package")
def deployed_app(run_cli, coraza_namespace, gateway_class_name):
    """Apply the echo app plus its Gateways/HTTPRoute (manifests/app) into
    coraza_namespace and wait for them to come up.
    """
    _apply(run_cli, coraza_namespace, "app", "app.yaml")
    _apply_gateway_manifest(run_cli, coraza_namespace, gateway_class_name)

    result = run_cli(
        "kubectl",
        "wait",
        "-n",
        coraza_namespace,
        "deployment/echo",
        "--for=condition=Available",
        "--timeout=60s",
    )
    assert result.returncode == 0, (
        f"echo deployment did not become available in time: {result.stderr}"
    )

    for gateway in (GATEWAY_NAME, "unprotected-gateway"):
        result = run_cli(
            "kubectl",
            "wait",
            "-n",
            coraza_namespace,
            f"gateway/{gateway}",
            "--for=condition=Programmed",
            "--timeout=180s",
        )
        assert result.returncode == 0, (
            f"Gateway {gateway} did not become programmed in time: {result.stderr}"
        )

    return coraza_namespace


@pytest.fixture(scope="package")
def deployed_waf(run_cli, coraza_namespace, deployed_app):  # noqa: ARG001 - deployed_app is an ordering dependency
    """Apply the CRS RuleSources/RuleData/RuleSet and the Engine that attaches
    them to protected-gateway (manifests/waf) into coraza_namespace, and wait
    for the Engine to become Ready.

    Depends on deployed_app: the Engine's target Gateway (protected-gateway)
    must already exist for it to ever reach Ready.
    """
    _apply(run_cli, coraza_namespace, "waf", "rules.yaml")
    _apply(run_cli, coraza_namespace, "waf", "engine.yaml")

    result = run_cli(
        "kubectl",
        "wait",
        "-n",
        coraza_namespace,
        "engine/waf-engine",
        "--for=condition=Ready",
        "--timeout=120s",
    )
    assert result.returncode == 0, (
        f"Engine waf-engine did not become ready in time: {result.stderr}"
    )

    return coraza_namespace


@pytest.fixture(scope="package")
def gateway_url(run_cli, deployed_waf):
    """Base URL of the protected Gateway.

    Overrides tests/conftest.py's --url-driven gateway_url: once a Gateway
    is Programmed, the Gateway API itself publishes the address a client
    should use in status.addresses, so there's nothing left to pass in from
    the outside. Polled briefly since addresses can lag Programmed by a
    reconcile or two.
    """
    namespace = deployed_waf
    deadline = time.monotonic() + 30
    address = ""
    while time.monotonic() < deadline:
        result = run_cli(
            "kubectl",
            "get",
            "gateway",
            GATEWAY_NAME,
            "-n",
            namespace,
            "-o",
            "jsonpath={.status.addresses[0].value}",
        )
        address = result.stdout.strip()
        if address:
            break
        time.sleep(1)
    assert address, f"Gateway {GATEWAY_NAME} in {namespace} has no status.addresses"
    return f"http://{address}"


@pytest.fixture(scope="package")
def waf_enforcement_probe_enabled(request):
    return request.config.getoption("waf_enforcement_probe_enabled")


@pytest.fixture(scope="package", autouse=True)
def waf_enforcement_probe(gateway_url, waf_enforcement_probe_enabled):
    """Block until the gateway is actually filtering traffic, not just
    configured to.

    Engine Ready (see deployed_waf) and gateway_url only prove the operator
    accepted the RuleSet and the Gateway has an address - neither says the
    gateway's own Envoy/WASM filter has pulled and applied that config yet.
    Polls a known CRS-triggering SQLi payload until it comes back 403 AND a
    benign request still comes back 200, rather than trusting Ready alone or
    a blind sleep (compare scenarios/getting_started's
    test_070_wait_for_engine_enforcement). Checking only the malicious
    payload isn't enough - a gateway can also be blocking everything (e.g.
    while the WASM filter is still starting up), which would pass the 403
    check without actually enforcing correctly.

    Toggleable, default on: --no-waf-enforcement-probe or
    WAF_ENFORCEMENT_PROBE=false skips it, for environments where this check
    is redundant or too slow.
    """
    if not waf_enforcement_probe_enabled:
        logger.info("waf_enforcement_probe skipped (--no-waf-enforcement-probe)")
        time.sleep(10)
        return

    deadline = time.monotonic() + 300
    malicious_status = None
    valid_status = None
    sleep_interval = 2
    while time.monotonic() < deadline:
        try:
            valid_response = requests.get(
                f"{gateway_url}/greet",
                params={"name": PROBE_VALID_NAME},
                headers={"Host": "example.com"},
                timeout=10,
            )
            valid_status = valid_response.status_code
        except requests.RequestException as exc:
            logger.info("waf_enforcement_probe: valid request failed (%s), retrying", exc)
            valid_status = None
        if valid_status == 200:
            try:
                malicious_response = requests.get(
                    f"{gateway_url}/greet", params={"name": PROBE_SQLI_PAYLOAD}, timeout=10
                )
                malicious_status = malicious_response.status_code
            except requests.RequestException as exc:
                logger.info("waf_enforcement_probe: malicious request failed (%s), retrying", exc)
                malicious_status = None
            if malicious_status == 403:
                logger.info(
                    "waf_enforcement_probe: gateway %s is filtering malicious traffic "
                    "and still allowing valid traffic",
                    gateway_url,
                )
                return
        time.sleep(sleep_interval)
        # slowing the probe
        if sleep_interval < 30:
            sleep_interval *= 2

    raise AssertionError(
        f"gateway {gateway_url} never reached a state where it both blocks the probe "
        f"payload and allows valid traffic within 300s (last malicious status: "
        f"{malicious_status}, last valid status: {valid_status}) - Engine is Ready but "
        f"not actually filtering traffic correctly"
    )


@pytest.fixture(autouse=True)
def deployment_logs(k8s_apps_api, k8s_core_api, deployed_waf, gateway_deployment_name):
    """Log protected-gateway's Envoy pod output produced during the test.

    Overrides tests/conftest.py's --namespace/--deployment-driven
    deployment_logs: both are already known here (deployed_waf's namespace,
    gateway_deployment_name), so every test under tests/coraza gets this
    automatically with nothing to configure.
    """
    yield from capture_deployment_logs(
        k8s_apps_api, k8s_core_api, deployed_waf, gateway_deployment_name
    )
