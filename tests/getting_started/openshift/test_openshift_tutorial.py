"""Python/pytest re-implementation of the OpenShift getting-started tutorial
(_examples/test_getting_started_openshift.sh), from the Gateway API
enablement step onward: enable the openshift-default GatewayClass, deploy
echo, a Gateway/HTTPRoute, WAF rules, and an Engine, then confirm normal
traffic passes and an attack is blocked and logged.

The Helm install of the operator itself is covered separately by
tests/lifecycle. Requires oc pointed at an OpenShift cluster (4.19+, for
native Gateway API support) with the operator installed.
"""

import os
import time

import requests


MANIFESTS_DIR = os.path.join(os.path.dirname(__file__), "manifests")


def _apply(run_cli, filename, namespace=None):
    cmd = ["oc", "apply"]
    if namespace:
        cmd += ["-n", namespace]
    cmd += ["-f", os.path.join(MANIFESTS_DIR, filename)]
    return run_cli(*cmd)


def test_002_enable_gateway_api(run_cli):
    # Cluster-scoped: no namespace/project involved yet.
    result = _apply(run_cli, "gatewayclass.yaml")
    assert result.returncode == 0, f"GatewayClass apply failed: {result.stderr}"


def test_010_create_project(run_cli, tutorial_namespace):
    result = run_cli("oc", "new-project", tutorial_namespace)
    assert result.returncode == 0, f"project creation failed: {result.stderr}"


def test_020_deploy_echo(run_cli, tutorial_namespace):
    result = _apply(run_cli, "echo.yaml", tutorial_namespace)
    assert result.returncode == 0, f"echo Deployment/Service apply failed: {result.stderr}"

    result = run_cli(
        "oc",
        "wait",
        "-n",
        tutorial_namespace,
        "deployment/echo",
        "--for=condition=Available",
        "--timeout=60s",
    )
    assert result.returncode == 0, (
        f"echo deployment did not become available in time: {result.stderr}"
    )


def test_030_deploy_gateway(run_cli, tutorial_namespace):
    result = _apply(run_cli, "gateway.yaml", tutorial_namespace)
    assert result.returncode == 0, f"Gateway/HTTPRoute apply failed: {result.stderr}"

    result = run_cli(
        "oc",
        "wait",
        "-n",
        tutorial_namespace,
        "gateway/waf-gateway",
        "--for=condition=Programmed",
        "--timeout=60s",
    )
    assert result.returncode == 0, f"Gateway did not become programmed in time: {result.stderr}"


def test_040_apply_rules(run_cli, tutorial_namespace):
    result = _apply(run_cli, "rules-base.yaml", tutorial_namespace)
    assert result.returncode == 0, f"base-rules RuleSource apply failed: {result.stderr}"

    result = _apply(run_cli, "rules-block-attack.yaml", tutorial_namespace)
    assert result.returncode == 0, f"block-attack RuleSource apply failed: {result.stderr}"


def test_050_apply_ruleset(run_cli, tutorial_namespace):
    result = _apply(run_cli, "ruleset.yaml", tutorial_namespace)
    assert result.returncode == 0, f"RuleSet apply failed: {result.stderr}"

    result = run_cli("oc", "get", "ruleset", "-n", tutorial_namespace, "tutorial-ruleset")
    assert result.returncode == 0, f"RuleSet tutorial-ruleset not found: {result.stderr}"


def test_060_apply_engine(run_cli, tutorial_namespace):
    result = _apply(run_cli, "engine.yaml", tutorial_namespace)
    assert result.returncode == 0, f"Engine apply failed: {result.stderr}"

    result = run_cli(
        "oc",
        "wait",
        "-n",
        tutorial_namespace,
        "engine/tutorial-engine",
        "--for=condition=Ready",
        "--timeout=120s",
    )
    assert result.returncode == 0, f"Engine did not become ready in time: {result.stderr}"


def test_070_wait_for_engine_enforcement():
    time.sleep(10)


def test_080_normal_request_allowed(port_forwarded_gateway_url):
    response = requests.get(port_forwarded_gateway_url, timeout=10)
    assert response.status_code == 200, (
        f"normal request returned {response.status_code}, expected 200"
    )


def test_090_attack_request_blocked(port_forwarded_gateway_url):
    response = requests.get(port_forwarded_gateway_url, params={"q": "attack"}, timeout=10)
    assert response.status_code == 403, (
        f"attack request returned {response.status_code}, expected 403"
    )


def test_100_gateway_logs_show_block(run_cli, tutorial_namespace, gateway_service):
    # Runs after test_090 in file order, so the blocked request has already
    # been sent and should show up in the logs below.
    result = run_cli("oc", "logs", "-n", tutorial_namespace, f"deploy/{gateway_service}")
    assert result.returncode == 0, f"could not read Gateway logs: {result.stderr}"
    assert "1001" in result.stdout or "Blocked" in result.stdout, (
        "Gateway logs do not show the blocked request"
    )
