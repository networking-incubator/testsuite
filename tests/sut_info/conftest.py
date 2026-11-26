"""pytest options for the SUT-info test (tests/sut_info).

Independent of how the operator was installed (Helm, OLM, raw manifests): it
only needs the namespace the operator Deployment lives in, found the same
way tests/lifecycle and tests/reproducers do - by the
`control-plane=coraza-controller-manager` label, not a fixed Deployment name.
"""

import os

import pytest


def pytest_addoption(parser):
    # Flag is prefixed sut-info- (not the generic --operator-namespace):
    # tests/reproducers/engine registers its own equivalent, and
    # pytest_addoption shares one global argparse namespace across every
    # conftest.py collected in a session - unlike fixtures, which resolve
    # per-directory - so an unprefixed name here would collide with theirs
    # the moment both subtrees are collected together (e.g. a plain `pytest`).
    parser.addoption(
        "--sut-info-operator-namespace",
        default=os.environ.get("SUT_INFO_OPERATOR_NAMESPACE", "coraza-system"),
        help="Namespace the coraza-kubernetes-operator is installed into.",
    )


@pytest.fixture(scope="session")
def operator_namespace(request):
    return request.config.getoption("--sut-info-operator-namespace")
