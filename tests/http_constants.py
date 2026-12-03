"""Shared HTTP test constants, used across tests/conftest.py and individual
test modules.

A plain importable module, not a conftest.py: see waf_api.py's docstring for
why conftest-to-conftest (and test-to-conftest) imports are avoided in this
suite - with most directories here still lacking __init__.py, and multiple
files literally named conftest.py, a bare or shallow-relative import of
"conftest" is ambiguous and can silently resolve to the wrong one depending
on which other paths happen to be part of the same pytest invocation.
"""

BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

# Status codes that mean the WAF stopped the request, as opposed to the
# backend answering it. Used by tests that can only assert "not blocked",
# because the app behind the gateway owns the final status code.
BLOCKED = (403, 413)
# A malformed request the proxy refused to parse - a framing bug in the
# test helper, not a WAF decision.
MALFORMED = 400
