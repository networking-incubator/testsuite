"""pytest fixtures for Engine CRD tests (tests/crd/engine).

Uses the suite-wide shared_namespace (see tests/conftest.py) rather than
creating/deleting its own: these tests don't need isolation from each other
(unique object names per test are enough), and recreating a namespace per
module was adding real wall-clock cost for no benefit. Because that
namespace is shared and only torn down once per session, every test here
must delete whatever Engine it creates - see shared_namespace's docstring
for why. make_engine (below) handles that automatically.
"""

import logging

import pytest
from kubernetes.client.rest import ApiException
from waf_api import API_GROUP, API_VERSION, ENGINE_API_VERSION, ENGINE_PLURAL


logger = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def engine_test_namespace(shared_namespace):
    logger.info("step: using shared namespace %s for Engine CRD tests", shared_namespace)
    return shared_namespace


@pytest.fixture
def make_engine(k8s_custom_api, engine_test_namespace):
    """Factory fixture: make_engine(name, spec) creates an Engine with that
    name/spec in engine_test_namespace and returns the created object.

    A factory, not a single fixed fixture, because tests disagree on what
    the spec should contain (e.g. test_defaults.py deliberately omits
    provider/failurePolicy to test defaulting) - a single hardcoded body
    can't serve all of them. Deletes every Engine it created, at teardown,
    regardless of how many a test makes or whether the test itself already
    deleted one (a repeat delete here just 404s, which is tolerated).
    """
    created_names = []

    def make(name, spec):
        logger.info("step: creating Engine %s/%s", engine_test_namespace, name)
        body = {
            "apiVersion": ENGINE_API_VERSION,
            "kind": "Engine",
            "metadata": {"name": name},
            "spec": spec,
        }
        created = k8s_custom_api.create_namespaced_custom_object(
            API_GROUP, API_VERSION, engine_test_namespace, ENGINE_PLURAL, body
        )
        created_names.append(name)
        return created

    yield make

    for name in created_names:
        logger.info("step: cleaning up Engine %s/%s", engine_test_namespace, name)
        try:
            k8s_custom_api.delete_namespaced_custom_object(
                API_GROUP, API_VERSION, engine_test_namespace, ENGINE_PLURAL, name
            )
        except ApiException as exc:
            if exc.status != 404:
                raise
