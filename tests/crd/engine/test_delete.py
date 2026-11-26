"""Engine CRD deletion test (tests/crd/engine).

Single happy-path test case: creating an Engine and then deleting it
succeeds - the delete half of the create/read contract test_create.py
covers. Like that module, this does not depend on a working
RuleSet/Gateway/operator reconcile loop.
"""

import logging

from kubernetes.client.rest import ApiException
from waf_api import API_GROUP, API_VERSION, ENGINE_API_VERSION, ENGINE_PLURAL


logger = logging.getLogger(__name__)

ENGINE_NAME = "delete-test-engine"


def _get_or_none(k8s_custom_api, namespace, name):
    try:
        return k8s_custom_api.get_namespaced_custom_object(
            API_GROUP, API_VERSION, namespace, ENGINE_PLURAL, name
        )
    except ApiException as exc:
        if exc.status == 404:
            return None
        raise


def test_engine_delete(k8s_custom_api, engine_test_namespace):
    body = {
        "apiVersion": ENGINE_API_VERSION,
        "kind": "Engine",
        "metadata": {"name": ENGINE_NAME},
        "spec": {
            "ruleSet": {"name": "example-ruleset"},
            "target": {"type": "Gateway", "name": "example-gateway", "provider": "Istio"},
            "failurePolicy": "fail",
        },
    }
    logger.info("step: create Engine %s to delete", ENGINE_NAME)
    k8s_custom_api.create_namespaced_custom_object(
        API_GROUP, API_VERSION, engine_test_namespace, ENGINE_PLURAL, body
    )

    logger.info("step: delete Engine %s", ENGINE_NAME)
    k8s_custom_api.delete_namespaced_custom_object(
        API_GROUP, API_VERSION, engine_test_namespace, ENGINE_PLURAL, ENGINE_NAME
    )

    logger.info("step: verify Engine %s is gone, or marked for deletion", ENGINE_NAME)
    fetched = _get_or_none(k8s_custom_api, engine_test_namespace, ENGINE_NAME)
    if fetched is not None:
        # A finalizer (e.g. the operator's network-policy-cleanup - see
        # tests/reproducers/engine) can keep the object around briefly with
        # deletionTimestamp set instead of removing it outright; that is
        # still a successfully accepted delete.
        assert fetched["metadata"].get("deletionTimestamp"), (
            "Engine still exists with no deletionTimestamp after delete"
        )
