"""Engine CRD defaulting test (tests/crd/engine).

Confirms the API server applies spec.target.provider and spec.failurePolicy
defaults ("Istio", "fail") when they're omitted on create.
"""

import logging


logger = logging.getLogger(__name__)

ENGINE_NAME = "defaults-test-engine"


def test_engine_defaults_provider_and_failure_policy(make_engine):
    logger.info("step: create Engine %s omitting target.provider and failurePolicy", ENGINE_NAME)
    created = make_engine(
        ENGINE_NAME,
        {
            "ruleSet": {"name": "example-ruleset"},
            "target": {"type": "Gateway", "name": "example-gateway"},
        },
    )

    logger.info("step: verify the server filled in the defaults")
    assert created["spec"]["target"]["provider"] == "Istio"
    assert created["spec"]["failurePolicy"] == "fail"
