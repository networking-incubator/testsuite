"""pytest fixtures for the SUT-info tests (info/).

Independent of how the operator was installed (Helm, OLM, raw manifests): it
only needs the namespace the operator Deployment lives in, found the same
way lifecycle/helm and reproducers do - by the
`control-plane=coraza-controller-manager` label, not a fixed Deployment name.

Lives outside tests/ (with testpaths = ["tests"] in pyproject.toml) so a bare
`pytest`/`make test` never discovers it - only an explicit `pytest info`
runs it. That means it can't inherit tests/conftest.py's fixtures (conftest
inheritance follows directory ancestry, and this isn't nested under tests/),
so run_cli and the kubernetes-client fixtures are duplicated here rather than
imported - same pattern as lifecycle/helm, sanity, reproducers, and
scenarios.
"""

import functools
import logging
import os
import subprocess

import pytest
from kubernetes import client as k8s_client
from kubernetes import config as k8s_config
from waf_api import detect_operator_namespace


logger = logging.getLogger(__name__)


def pytest_addoption(parser):
    # Flag is prefixed sut-info- (not the generic --operator-namespace):
    # reproducers/engine registers its own equivalent, and
    # pytest_addoption shares one global argparse namespace across every
    # conftest.py collected in a session - unlike fixtures, which resolve
    # per-directory - so an unprefixed name here would collide with theirs
    # the moment both subtrees are collected together (e.g. a plain `pytest`).
    parser.addoption(
        "--operator-namespace",
        default=os.environ.get("OPERATOR_NAMESPACE"),
        help=(
            "Namespace the coraza-kubernetes-operator is installed into. "
            "Optional: test_sut_info searches every namespace by default and "
            "only needs this to disambiguate if more than one match is found."
        ),
    )


@pytest.fixture(scope="session")
def operator_namespace(request):
    return request.config.getoption("--operator-namespace")


@pytest.fixture(scope="session")
def resolved_operator_namespace(operator_namespace, run_cli):
    """A concrete namespace to query, unlike operator_namespace above (which
    is only an optional disambiguator - None unless given explicitly).

    test_sut_info.py does its own full-cluster search and only needs
    operator_namespace to filter an ambiguous result; test_resources_info.py
    needs an actual namespace up front to query Deployments/Pods/etc. in, so
    it falls back to waf_api.detect_operator_namespace() - the same
    upstream/downstream-aware detection reproducers/engine uses - when
    operator_namespace isn't given.
    """
    if operator_namespace:
        return operator_namespace
    detected = detect_operator_namespace(run_cli)
    assert detected, (
        "could not auto-detect the operator namespace - pass "
        "--operator-namespace/OPERATOR_NAMESPACE"
    )
    return detected


@pytest.fixture(scope="session")
def run_cli():
    """Run a local CLI command (kubectl, helm, ...), logging it and its output.

    Returns the subprocess.CompletedProcess uninspected - callers assert on
    .returncode themselves, so failure messages stay specific to each step.

    Duplicated from tests/conftest.py rather than imported - see this
    module's docstring for why.
    """

    def run(*args, timeout=120):
        logger.info("$ %s", " ".join(args))
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            logger.warning("command timed out after %ss: %s", timeout, " ".join(args))
            return subprocess.CompletedProcess(
                args,
                returncode=124,
                stdout=exc.stdout or "",
                stderr=exc.stderr or f"timed out after {timeout}s",
            )
        if result.stdout:
            logger.debug("stdout:\n%s", result.stdout)
        if result.stderr:
            logger.debug("stderr:\n%s", result.stderr)
        return result

    return run


def _format_call(args, kwargs):
    parts = [repr(a) for a in args]
    parts += [f"{k}={v!r}" for k, v in kwargs.items()]
    return ", ".join(parts)


class _LoggingApiProxy:
    """Wraps a kubernetes client API object so every call is logged - the
    client-call equivalent of run_cli, with no changes needed at any call
    site, current or future.

    Logs the method and its arguments at INFO before calling it, and the
    return value at DEBUG after - mirroring run_cli's "$ command" / stdout
    split. __getattr__ forwards everything else (non-callable attributes,
    e.g. .api_client) straight through to the wrapped object.

    Duplicated from tests/conftest.py rather than imported - see this
    module's docstring for why.
    """

    def __init__(self, api):
        self._api = api

    def __getattr__(self, name):
        attr = getattr(self._api, name)
        if not callable(attr):
            return attr

        qualname = f"{type(self._api).__name__}.{name}"

        @functools.wraps(attr)
        def wrapped(*args, **kwargs):
            logger.info("k8s: %s(%s)", qualname, _format_call(args, kwargs))
            result = attr(*args, **kwargs)
            logger.debug("k8s: %s -> %r", qualname, result)
            return result

        return wrapped


@pytest.fixture(scope="session")
def k8s_apps_api():
    """AppsV1Api client, using whatever kubeconfig/context kubectl would use."""
    try:
        k8s_config.load_kube_config()
    except k8s_config.ConfigException:
        k8s_config.load_incluster_config()
    return _LoggingApiProxy(k8s_client.AppsV1Api())


@pytest.fixture(scope="session")
def k8s_core_api():
    try:
        k8s_config.load_kube_config()
    except k8s_config.ConfigException:
        k8s_config.load_incluster_config()
    return _LoggingApiProxy(k8s_client.CoreV1Api())


@pytest.fixture(scope="session")
def k8s_custom_api():
    """CustomObjectsApi client, for CRDs (Engine, RuleSet, RuleSource, ...)
    with no typed model in the kubernetes client - reads/writes go through
    plain dicts instead, same shape as `kubectl get ... -o json`.
    """
    try:
        k8s_config.load_kube_config()
    except k8s_config.ConfigException:
        k8s_config.load_incluster_config()
    return _LoggingApiProxy(k8s_client.CustomObjectsApi())


@pytest.fixture(scope="session")
def k8s_version_api():
    """VersionApi client, for the API server's own /version endpoint."""
    try:
        k8s_config.load_kube_config()
    except k8s_config.ConfigException:
        k8s_config.load_incluster_config()
    return _LoggingApiProxy(k8s_client.VersionApi())
