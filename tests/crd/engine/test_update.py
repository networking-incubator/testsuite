"""Engine CRD update test (tests/crd/engine).

Confirms a patch to spec.ruleSet.name is accepted and persisted - the one
CRUD verb test_create.py/test_delete.py don't exercise.
"""

import logging

from waf_api import API_GROUP, API_VERSION, ENGINE_PLURAL


logger = logging.getLogger(__name__)

ENGINE_NAME = "update-test-engine"


def test_engine_update_ruleset_name(make_engine, k8s_custom_api, engine_test_namespace):
    logger.info("step: create Engine %s", ENGINE_NAME)
    make_engine(
        ENGINE_NAME,
        {
            "ruleSet": {"name": "example-ruleset"},
            "target": {"type": "Gateway", "name": "example-gateway", "provider": "Istio"},
            "failurePolicy": "fail",
        },
    )

    logger.info("step: patch spec.ruleSet.name on Engine %s", ENGINE_NAME)
    patched = k8s_custom_api.patch_namespaced_custom_object(
        API_GROUP,
        API_VERSION,
        engine_test_namespace,
        ENGINE_PLURAL,
        ENGINE_NAME,
        {"spec": {"ruleSet": {"name": "updated-ruleset"}}},
    )
    assert patched["spec"]["ruleSet"]["name"] == "updated-ruleset"

    logger.info("step: re-fetch Engine %s and verify the patch persisted", ENGINE_NAME)
    fetched = k8s_custom_api.get_namespaced_custom_object(
        API_GROUP, API_VERSION, engine_test_namespace, ENGINE_PLURAL, ENGINE_NAME
    )
    assert fetched["spec"]["ruleSet"]["name"] == "updated-ruleset"
