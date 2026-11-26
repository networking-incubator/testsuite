"""Engine CRD schema/admission validation tests (tests/crd/engine).

Exercises the CRD's required-field, enum, and CEL (x-kubernetes-validations)
constraints - all rejected by the API server before the operator's
reconciler is ever invoked, so none of these need a real RuleSet/Gateway/
running operator either.

Several CEL rules on the CRD are not exercisable in isolation today, because
target.type, target.provider, and driver.type each currently have exactly
one valid enum value (Gateway, Istio, wasm): you cannot supply a legal
"different" value without independently violating that enum constraint
first. See the module docstring note on each test below, and the skipped
placeholder at the bottom.
"""

import logging

import pytest
from kubernetes.client.rest import ApiException
from waf_api import API_GROUP, API_VERSION, ENGINE_API_VERSION, ENGINE_PLURAL


logger = logging.getLogger(__name__)


def _create(k8s_custom_api, namespace, name, spec):
    body = {
        "apiVersion": ENGINE_API_VERSION,
        "kind": "Engine",
        "metadata": {"name": name},
        "spec": spec,
    }
    return k8s_custom_api.create_namespaced_custom_object(
        API_GROUP, API_VERSION, namespace, ENGINE_PLURAL, body
    )


def test_engine_requires_ruleset(k8s_custom_api, engine_test_namespace):
    logger.info("step: attempt to create an Engine with spec.ruleSet omitted, expect 422")
    with pytest.raises(ApiException) as exc_info:
        _create(
            k8s_custom_api,
            engine_test_namespace,
            "missing-ruleset",
            {"target": {"type": "Gateway", "name": "example-gateway"}},
        )
    assert exc_info.value.status == 422, exc_info.value.body


def test_engine_requires_target(k8s_custom_api, engine_test_namespace):
    logger.info("step: attempt to create an Engine with spec.target omitted, expect 422")
    with pytest.raises(ApiException) as exc_info:
        _create(
            k8s_custom_api,
            engine_test_namespace,
            "missing-target",
            {"ruleSet": {"name": "example-ruleset"}},
        )
    assert exc_info.value.status == 422, exc_info.value.body


def test_engine_target_requires_name(k8s_custom_api, engine_test_namespace):
    """Also exercises the CRD's "name is required when type is Gateway" CEL
    rule - redundant with target.name already being schema-required while
    target.type's only valid value is "Gateway", but still the externally
    observable behavior.
    """
    logger.info("step: attempt to create an Engine with spec.target.name omitted, expect 422")
    with pytest.raises(ApiException) as exc_info:
        _create(
            k8s_custom_api,
            engine_test_namespace,
            "missing-target-name",
            {"ruleSet": {"name": "example-ruleset"}, "target": {"type": "Gateway"}},
        )
    assert exc_info.value.status == 422, exc_info.value.body


def test_engine_target_type_must_be_gateway(k8s_custom_api, engine_test_namespace):
    """Also exercises the CRD's "provider Istio is only supported when target
    type is Gateway" CEL rule: target.type has no other valid enum value
    today, so any rejection here is necessarily an enum violation too.
    """
    logger.info("step: attempt to create an Engine with an invalid spec.target.type, expect 422")
    with pytest.raises(ApiException) as exc_info:
        _create(
            k8s_custom_api,
            engine_test_namespace,
            "invalid-target-type",
            {
                "ruleSet": {"name": "example-ruleset"},
                "target": {"type": "Service", "name": "example-service", "provider": "Istio"},
            },
        )
    assert exc_info.value.status == 422, exc_info.value.body


def test_engine_provider_immutable_after_create(make_engine, k8s_custom_api, engine_test_namespace):
    """Real regression coverage that spec.target.provider can't be changed
    post-creation - though since "Istio" is the only valid enum value today,
    any attempted change is necessarily also an enum violation, so this
    can't isolate the immutability rule from the enum one.
    """
    name = "provider-immutable-engine"
    logger.info("step: create Engine %s with target.provider=Istio", name)
    make_engine(
        name,
        {
            "ruleSet": {"name": "example-ruleset"},
            "target": {"type": "Gateway", "name": "example-gateway", "provider": "Istio"},
        },
    )
    logger.info("step: attempt to patch target.provider on Engine %s, expect rejection", name)
    with pytest.raises(ApiException) as exc_info:
        k8s_custom_api.patch_namespaced_custom_object(
            API_GROUP,
            API_VERSION,
            engine_test_namespace,
            ENGINE_PLURAL,
            name,
            {"spec": {"target": {"provider": "SomeOtherProvider"}}},
        )
    assert exc_info.value.status == 422, exc_info.value.body


@pytest.mark.skip(
    reason="target.provider and driver.type each have exactly one valid enum value today "
    "(Istio, wasm), so the CRD's 'provider Istio only supported when target type is "
    "Gateway' and 'driver type must be compatible with target provider' CEL rules cannot "
    "be exercised without independently violating an enum constraint first. Revisit once a "
    "second provider or driver type exists (see api/v1alpha1 EngineSpec)."
)
def test_provider_and_driver_compatibility_rules_not_yet_exercisable():
    pass
