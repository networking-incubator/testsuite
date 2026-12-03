"""Engine CRD duplicate-create test (tests/crd/engine).

Confirms creating an Engine with a name that already exists in the namespace
is rejected with 409 Conflict, like any other Kubernetes object.
"""

import logging

import pytest
from kubernetes.client.rest import ApiException
from waf_api import API_GROUP, API_VERSION, ENGINE_API_VERSION, ENGINE_PLURAL


logger = logging.getLogger(__name__)

ENGINE_NAME = "duplicate-test-engine"

SPEC = {
    "ruleSet": {"name": "example-ruleset"},
    "target": {"type": "Gateway", "name": "example-gateway", "provider": "Istio"},
}


def test_engine_duplicate_create_rejected(make_engine, k8s_custom_api, engine_test_namespace):
    logger.info("step: create Engine %s", ENGINE_NAME)
    make_engine(ENGINE_NAME, SPEC)

    body = {
        "apiVersion": ENGINE_API_VERSION,
        "kind": "Engine",
        "metadata": {"name": ENGINE_NAME},
        "spec": SPEC,
    }
    logger.info("step: attempt to create a second Engine named %s, expect 409", ENGINE_NAME)
    with pytest.raises(ApiException) as exc_info:
        k8s_custom_api.create_namespaced_custom_object(
            API_GROUP, API_VERSION, engine_test_namespace, ENGINE_PLURAL, body
        )
    assert exc_info.value.status == 409, exc_info.value.body
