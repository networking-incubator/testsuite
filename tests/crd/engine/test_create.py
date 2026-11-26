"""Engine CRD creation test (tests/crd/engine).

Single happy-path test case: creating an Engine resource succeeds and the
object is retrievable afterward with the fields that were set - the basic
create/read contract the rest of the Engine test surface (reconciliation,
status, WASM publication, ...) builds on.

Does not require a working RuleSet/Gateway/operator reconcile loop:
`spec.ruleSet.name`/`spec.target.name` are just string references the API
server does not validate for existence at create time (that validation
happens later, in the operator's reconciler, not the API server's admission
chain). This test only exercises the CRD's own schema/admission.
"""

import logging

from waf_api import API_GROUP, API_VERSION, ENGINE_PLURAL


logger = logging.getLogger(__name__)

ENGINE_NAME = "create-test-engine"


def test_engine_create(make_engine, k8s_custom_api, engine_test_namespace):
    logger.info("step: create Engine %s with a full valid spec", ENGINE_NAME)
    created = make_engine(
        ENGINE_NAME,
        {
            "ruleSet": {"name": "example-ruleset"},
            "target": {"type": "Gateway", "name": "example-gateway", "provider": "Istio"},
            "failurePolicy": "fail",
        },
    )
    assert created["metadata"]["name"] == ENGINE_NAME

    logger.info("step: re-fetch Engine %s and verify the spec persisted", ENGINE_NAME)
    fetched = k8s_custom_api.get_namespaced_custom_object(
        API_GROUP, API_VERSION, engine_test_namespace, ENGINE_PLURAL, ENGINE_NAME
    )
    assert fetched["spec"]["ruleSet"]["name"] == "example-ruleset"
    assert fetched["spec"]["target"]["name"] == "example-gateway"
    assert fetched["spec"]["target"]["provider"] == "Istio"
    assert fetched["spec"]["failurePolicy"] == "fail"
