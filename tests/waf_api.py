"""Shared constants for the coraza-kubernetes-operator's CRDs and well-known
labels, used across tests/crd, reproducers, and info.

A plain importable module, not a conftest.py: pytest treats conftest.py
specially (per-directory fixture/option registration), and with no
__init__.py anywhere under tests/, two conftest.py files registering the same
option name collide at the session level (see scenarios/getting_started's
--tutorial-namespace history). A plain module has none of that -
`pythonpath = ["tests"]` in pyproject.toml makes this importable from
anywhere as `from waf_api import ...`, regardless of directory depth.
"""

import json


API_GROUP = "waf.k8s.coraza.io"
API_VERSION = "v1alpha1"

ENGINE_PLURAL = "engines"
ENGINE_API_VERSION = f"{API_GROUP}/{API_VERSION}"

# Added to every Engine by EngineReconciler on its first reconcile; only its
# own reconcile loop ever clears it (see reproducers/engine).
ENGINE_NETWORK_POLICY_FINALIZER = f"{API_GROUP}/network-policy-cleanup"

# Label on the operator's own Deployment/Pod. Independent of the Helm
# release name, which varies (see info, reproducers/engine).
OPERATOR_LABEL_SELECTOR = "control-plane=coraza-controller-manager"

# Substring of the operator Deployment's name, used where the label above
# isn't present (e.g. older chart releases). The Helm fullname is either the
# chart name itself or "<release>-" + the chart name, so this matches either.
OPERATOR_NAME_HINT = "coraza-kubernetes-operator"

# Default install namespaces by install method - upstream (lifecycle/helm,
# default HELM_NAMESPACE) vs. downstream (lifecycle/operatorsdk, default
# OPERATORSDK_NAMESPACE). Installation tests target one or the other
# explicitly; anything that needs to find an *already-installed* operator
# without knowing which method was used should go through
# detect_operator_namespace() below instead of assuming one of these.
UPSTREAM_NAMESPACE = "coraza-system"
DOWNSTREAM_NAMESPACE = "openshift-waf"

# Default OLM package names - upstream (hack/generate_bundle.py's
# --package-name default in coraza-kubernetes-operator, same name as
# OPERATOR_NAME_HINT) vs. downstream (the Konflux-built bundle actually
# installed in practice - confirmed via `oc get csv` showing
# web-application-firewall.v0.7.0, matching the CSV template's own
# `displayName: Web Application Firewall`, not OPERATOR_NAME_HINT).
# lifecycle/operatorsdk and lifecycle/konflux/operatorsdk default
# OPERATORSDK_PACKAGE_NAME/KONFLUX_OPERATORSDK_PACKAGE_NAME to
# DOWNSTREAM_PACKAGE_NAME (both install downstream bundles); anything that
# doesn't know which one is installed (e.g. info/test_istio_info.py) should
# check for both rather than hardcoding either.
UPSTREAM_PACKAGE_NAME = OPERATOR_NAME_HINT
DOWNSTREAM_PACKAGE_NAME = "web-application-firewall"

# CRD groups the operator cares about: its own (API_GROUP) plus the two it
# hard-requires at startup (see cmd/manager/crds.go in
# coraza-kubernetes-operator: wafv1alpha1, gatewayv1, and
# networking.istio.io/v1alpha3 for EnvoyFilter). A CRD's name is always
# "<plural>.<group>", so matching the group is just a suffix check - see
# info/test_resources_info.py.
RELEVANT_CRD_GROUPS = (API_GROUP, "gateway.networking.k8s.io", "networking.istio.io")


def detect_operator_namespace(run_cli):
    """Return the namespace an already-installed operator Deployment is
    running in, or None if it can't be determined.

    Checks UPSTREAM_NAMESPACE and DOWNSTREAM_NAMESPACE directly first (cheap,
    no list-all-namespaces permission needed), then falls back to scanning
    every namespace for a Deployment name containing OPERATOR_NAME_HINT -
    same matching rule info/test_sut_info.py uses, since the
    control-plane=coraza-controller-manager label isn't on every release.
    Returns None (rather than raising) on an ambiguous match across multiple
    namespaces or if nothing matches at all - callers should surface that to
    the user (e.g. via their own --operator-namespace/OPERATOR_NAMESPACE) to
    disambiguate, rather than silently guessing.
    """
    for candidate in (UPSTREAM_NAMESPACE, DOWNSTREAM_NAMESPACE):
        result = run_cli("kubectl", "get", "deploy", "-n", candidate, "-o", "json")
        if result.returncode != 0:
            continue
        try:
            items = json.loads(result.stdout or "{}").get("items", [])
        except json.JSONDecodeError:
            continue
        if any(OPERATOR_NAME_HINT in item["metadata"]["name"] for item in items):
            return candidate

    result = run_cli("kubectl", "get", "deploy", "--all-namespaces", "-o", "json")
    if result.returncode != 0:
        return None
    try:
        items = json.loads(result.stdout or "{}").get("items", [])
    except json.JSONDecodeError:
        return None
    namespaces = {
        item["metadata"]["namespace"]
        for item in items
        if OPERATOR_NAME_HINT in item["metadata"]["name"]
    }
    return namespaces.pop() if len(namespaces) == 1 else None
