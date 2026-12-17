"""Root conftest.py.

Only pytest_addoption lives here, for --operator-namespace: pytest_addoption
shares one global argparse namespace across every conftest.py collected in a
session (unlike fixtures, which resolve per directory ancestry), so an
option shared by info/ and reproducers/engine/ has to be registered exactly
once, here, rather than in each - otherwise collecting both together (e.g.
`pytest info reproducers/engine`) crashes with "conflicting option string".
Each subtree still defines its own operator_namespace fixture reading this
option, since they resolve it differently (info/ leaves it unset unless
given; reproducers/engine/ auto-detects when it isn't).
"""

import os


def pytest_addoption(parser):
    parser.addoption(
        "--operator-namespace",
        default=os.environ.get("OPERATOR_NAMESPACE"),
        help="Namespace the coraza-kubernetes-operator is installed into. "
        "Optional in info/ (searches every namespace, uses this only to "
        "disambiguate); auto-detected in reproducers/engine/ when omitted.",
    )
