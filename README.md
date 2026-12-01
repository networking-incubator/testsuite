# Web Application Firewall Engine Test Suite

A pytest-based test suite that verifies [OWASP CRS](https://coreruleset.org/)
detection coverage and WAF engine connector behavior. It sends crafted HTTP
requests to a deployed gateway and asserts that legitimate traffic passes
through while attack payloads are blocked.

Tests are split by what a failure means:

- `tests/rules` - CRS detection coverage; a failure is a ruleset or tuning problem.
- `tests/engine` - WAF connector behavior; a failure is an engine problem.

## Prerequisites

- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)** - dependency management and virtual environment
- **podman** or **docker** - only needed for containerized runs

## Running locally

`GATEWAY_URL` points at a deployed gateway, `HEADERS` adds a header to every
request:

```sh
make test GATEWAY_URL=http://172.18.255.127
make test-attack GATEWAY_URL=http://gateway:10000 HEADERS="--header 'Host: waf.example.com'"
```

Other targets: `test-true` (legitimate traffic), `test-rules`, `test-engine`,
`test-multipart`.

## Linting

[ruff](https://docs.astral.sh/ruff/) handles both linting and formatting, and
needs no gateway:

```sh
make lint        # report problems
make lint-fix    # fix what is auto-fixable
make format      # rewrite files
make check       # lint + format --check, what CI runs
```

## Running from an image

```sh
make image
make image-test GATEWAY_URL=http://gateway:10000
```

Each `image-*` target mirrors its local counterpart and writes `junit.xml`
and `report.html` to `./reports` (override with `REPORT_DIR`). `GATEWAY_URL`
must be reachable from inside the container - for a gateway on the host, pass
a routable address or `RUN_FLAGS=--network=host`. Set `CONTAINER_ENGINE=docker`
to build with docker instead of podman; `make image-clean` removes the image
and the reports.

The image can also be run directly, with extra arguments passed to pytest.
Reports stay in `/app/reports` inside the container, so the make targets are
the easier way to get them out:

```sh
podman run --rm -e GATEWAY_URL=http://gateway:10000 \
    waf-engine-testsuite -m attack -v
```

## Published images

Images live in `quay.io/waf/testsuite-waf-engine`:

- `latest`, `1.2.3`, `1.2`, `1` - cut from a `v#.#.#` tag.
- `devel`, `main-<sha>` - the tip of main, rebuilt on every merge.

Both are published only after lint and the image smoke test pass. To release:

```sh
git tag v1.2.3 && git push origin v1.2.3
```

## Test categories

Tests are tagged with [pytest markers](https://docs.pytest.org/en/stable/how-to/mark.html)
so you can run any subset with `-m <marker>`.

| Marker | CRS Rule | Description |
|---|---|---|
| `rules` | | CRS detection coverage |
| `engine` | | WAF connector behavior |
| `normal` | | Legitimate traffic (should pass) |
| `attack` | | Attack payloads (should be blocked 403) |
| `sqli` | 942 | SQL injection |
| `xss` | 941 | Cross-site scripting |
| `lfi` | 930 | Local file inclusion / path traversal |
| `rce` | 932 | Remote code execution / command injection |
| `scanner` | 913 | Scanner / bot detection |
| `log4shell` | 934 | Log4Shell / JNDI injection |
| `session_fixation` | 943 | Session fixation |
| `protocol` | 920 | Protocol enforcement + anomaly scoring |
| `request_smuggling` | 921 | HTTP request smuggling / response splitting |
| `rfi` | 931 | Remote file inclusion |
| `php_injection` | 933 | PHP injection |
| `method_enforcement` | 911 | HTTP method enforcement |
| `java_attack` | 944 | Java / Spring attack |
| `generic` | 934 | SSTI, SSRF, Node.js, Ruby, prototype pollution, ORM injection |
| `multipart` | 922 | Multipart/form-data structural attacks |
| `chain` | | Multi-step chained attack scenarios |
| `body_inspection` | | Request body inspection across body framing variants |

## Project structure

```
testsuite-waf-engine/
  tests/
    conftest.py               # fixtures, --url option, auto-markers
    rules/                    # CRS detection coverage tests
      test_sqli.py
      test_xss.py
      test_lfi.py
      ...
    engine/                   # WAF connector behavior tests
      test_body_inspection.py
      test_evasion.py
      test_http_protocol.py
      ...
  Makefile                    # local and containerized test targets
  Dockerfile                  # multi-stage build (python:3.15-alpine)
  docker-entrypoint.sh        # container entrypoint, runs pytest
  pyproject.toml              # project metadata, pytest markers, ruff config
```

## Authors

| Name | GitHub | Role |
|------|--------|------|
| zkraus | [@zkraus](https://github.com/zkraus) | Maintainer |

## License

This project is licensed under the [Apache License 2.0](LICENSE).
