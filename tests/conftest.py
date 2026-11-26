import functools
import http.client
import logging
import os
import socket
import subprocess
from urllib.parse import urlsplit

import pytest
import requests
from k8s_helpers import capture_deployment_logs, delete_namespace, ensure_namespace
from kubernetes import client as k8s_client
from kubernetes import config as k8s_config


logger = logging.getLogger(__name__)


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


def pytest_addoption(parser):
    parser.addoption(
        "--url",
        default=os.environ.get("GATEWAY_URL"),
        help="Base URL of the gateway (e.g. http://172.18.255.127). Falls back "
        "to the GATEWAY_URL env var, then auto-detection from kubectl.",
    )
    parser.addoption(
        "--host",
        default="waf.example.com",
        help="Host header sent with every request, so a bare-IP --url still "
        "routes to the right virtual host for day-to-day runs. A Host entry "
        "in --header overrides this.",
    )
    parser.addoption(
        "--header",
        action="append",
        default=[],
        metavar="NAME:VALUE",
        help="Extra header sent with every request (e.g. 'Host: waf.example.com'). "
        "Repeatable. Headers set explicitly by a test take precedence.",
    )
    parser.addoption(
        "--namespace",
        default=os.environ.get("NAMESPACE"),
        help="Kubernetes namespace of the WAF deployment. Required by the "
        "deployment_logs fixture. Falls back to the NAMESPACE env var.",
    )
    parser.addoption(
        "--deployment",
        default=os.environ.get("DEPLOYMENT"),
        help="Name of the Kubernetes Deployment to read logs from. Required by "
        "the deployment_logs fixture. Falls back to the DEPLOYMENT env var.",
    )
    parser.addoption(
        "--keep-resources",
        action="store_true",
        default=os.environ.get("KEEP_RESOURCES", "").lower() in ("1", "true", "yes"),
        help="Don't delete namespaces/objects created by fixtures at teardown. "
        "Combined with those same fixtures' namespace creation now tolerating "
        "AlreadyExists, a repeat run reuses what the last run left behind "
        "instead of recreating everything from scratch. Falls back to the "
        "KEEP_RESOURCES env var.",
    )


@pytest.fixture(scope="session")
def keep_resources(request):
    return request.config.getoption("--keep-resources")


@pytest.fixture(scope="session")
def gateway_url(request):
    url = request.config.getoption("--url")
    if url:
        return url.rstrip("/")
    raise ValueError("URL of the gateway was not specified.")


BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

# Status codes that mean the WAF stopped the request, as opposed to the
# backend answering it. Used by tests that can only assert "not blocked",
# because the app behind the gateway owns the final status code.
BLOCKED = (403, 413)
# A malformed request the proxy refused to parse — a framing bug in the
# test helper, not a WAF decision.
MALFORMED = 400


DIRECTORY_MARKERS = (
    "rules",
    "engine",
    "lifecycle",
    "getting_started",
    "reproducers",
    "sut_info",
    "crd",
)


def pytest_collection_modifyitems(items):
    """Mark every test with whichever of DIRECTORY_MARKERS it lives under.

    A rules/ failure means the ruleset missed or over-matched a payload.
    An engine/ failure means the connector mishandled the request itself.
    A lifecycle/ failure means installing or uninstalling the operator failed.
    A getting_started/ failure means the tutorial itself is broken.
    A reproducers/ test demonstrates a known bug; see its own docstring.
    A sut_info/ failure means the operator's own Deployment/Pod/image
    couldn't be identified at all.
    A crd/ failure means a CRD's own schema/admission is broken, independent
    of any reconciler behavior.

    `reproducers` and `crd` are listed so the nested `engine` part can't
    match first: path.parts is scanned outer-to-inner and the loop takes the
    first hit, so tests/reproducers/engine/... gets `reproducers` and
    tests/crd/engine/... gets `crd`, neither gets `engine`.
    """
    for item in items:
        for part in item.path.parts:
            if part in DIRECTORY_MARKERS:
                item.add_marker(getattr(pytest.mark, part))
                break


@pytest.fixture(scope="session")
def run_cli():
    """Run a local CLI command (helm, kubectl, ...), logging it and its output.

    Returns the subprocess.CompletedProcess uninspected - callers assert on
    .returncode themselves, so failure messages stay specific to each step.
    Logged at INFO/DEBUG so `pytest --log-cli-level=info` (or a failure's
    "Captured log call" section) shows exactly what ran, in test order.
    Session-scoped (it holds no state) so module/session-scoped fixtures
    elsewhere, like helm_repo, can depend on it too.
    """

    def run(*args, timeout=120):
        logger.info("$ %s", " ".join(args))
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            # A hung command (e.g. `kubectl delete namespace` waiting on a
            # namespace stuck in Terminating behind a dead finalizer/webhook)
            # would otherwise block the whole test run forever.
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


@pytest.fixture(scope="session")
def extra_headers(request):
    """Headers from --host and --header, as a dict. An explicit Host in --header wins."""
    headers = {"Host": request.config.getoption("--host")}
    for item in request.config.getoption("--header"):
        name, sep, value = item.partition(":")
        if not sep or not name.strip():
            raise pytest.UsageError(f"--header expects 'NAME: VALUE', got {item!r}")
        name = name.strip()
        headers = {k: v for k, v in headers.items() if k.lower() != name.lower()}
        headers[name] = value.strip()
    return headers


def _truncated_body(body, limit=200):
    """Render a request body for logging/repr: decode bytes, cap the length.

    A multipart upload's body can be large and partly binary, so this is
    about "what was roughly sent", not a faithful reproduction.
    """
    if body is None:
        return "<none>"
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    if len(body) > limit:
        return f"{body[:limit]!r}...<{len(body) - limit} more bytes>"
    return repr(body)


class HttpClient:
    """Wraps a requests.Session so every call funnels through request().

    A single chokepoint for hooking HTTP calls made by tests - where any
    future cross-cutting behavior (logging, retries, metrics) belongs.
    """

    def __init__(self, session):
        self._session = session
        self.last_response = None

    def request(self, method, url, **kwargs):
        logger.info("http: %s %s %s", method, url, _format_call((), kwargs))
        self.last_response = self._session.request(method, url, **kwargs)
        logger.debug("http: %s %s -> %s", method, url, self.last_response.status_code)
        return self.last_response

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def head(self, url, **kwargs):
        return self.request("HEAD", url, **kwargs)

    def __repr__(self):
        host = self._session.headers.get("Host", "<no Host header>")
        if self.last_response is None:
            last = "no request sent yet"
        else:
            request = self.last_response.request
            last = (
                f"{request.method} {self.last_response.url} "
                f"body={_truncated_body(request.body)} -> {self.last_response.status_code}"
            )
        return f"<HttpClient host={host!r} last={last}>"


@pytest.fixture(scope="session")
def browser_session(extra_headers):
    """HTTP client with a realistic browser User-Agent."""
    session = requests.Session()
    session.headers["User-Agent"] = BROWSER_UA
    session.headers.update(extra_headers)
    return HttpClient(session)


class RawResponse:
    """Minimal response wrapper for the hand-built HTTP helpers."""

    def __init__(self, status_code, headers, body):
        self.status_code = status_code
        self.headers = headers  # lowercase header name -> value
        self.body = body

    @property
    def text(self):
        return self.body.decode("utf-8", "replace")


def _connect(url, timeout):
    parts = urlsplit(url)
    if parts.scheme == "https":
        return http.client.HTTPSConnection(parts.hostname, parts.port, timeout=timeout)
    return http.client.HTTPConnection(parts.hostname, parts.port, timeout=timeout)


@pytest.fixture
def chunked_request(gateway_url, extra_headers):
    """Send a chunked (Transfer-Encoding) request, optionally with a trailer.

    The requests library always sets Content-Length for a bytes body, so
    chunked framing and trailers need a hand-built request.
    """

    def send(path, body=b"", headers=None, trailer=None, method="POST", timeout=10):
        request_headers = {
            "Host": urlsplit(gateway_url).netloc,
            "User-Agent": BROWSER_UA,
            "Content-Type": "application/x-www-form-urlencoded",
            **extra_headers,
            **(headers or {}),
        }
        connection = _connect(gateway_url, timeout)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for name, value in request_headers.items():
                connection.putheader(name, value)
            connection.putheader("Transfer-Encoding", "chunked")
            if trailer is not None:
                connection.putheader("Trailer", "x-client-trailer")
            connection.putheader("Connection", "close")
            connection.endheaders()
            if body:
                connection.send(f"{len(body):X}\r\n".encode("ascii") + body + b"\r\n")
            if trailer is None:
                connection.send(b"0\r\n\r\n")
            else:
                connection.send(b"0\r\nx-client-trailer: " + trailer.encode("ascii") + b"\r\n\r\n")
            response = connection.getresponse()
            return RawResponse(
                response.status,
                {name.lower(): value for name, value in response.getheaders()},
                response.read(),
            )
        finally:
            connection.close()

    return send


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


SHARED_NAMESPACE = "waf-shared-tests"


@pytest.fixture(scope="session")
def shared_namespace(run_cli, keep_resources):
    """A single namespace reused by most test cases, created once per
    session (lazily, on first use) instead of once per module or test.

    Namespace deletion is slow - and can hang entirely if anything inside
    picks up a finalizer (see tests/reproducers/engine) - so recreating one
    per test module buys nothing once tests clean up their own objects and
    use unique names, and costs real wall-clock time across the suite.

    Tests that need real isolation should keep their own dedicated namespace
    instead of this one - e.g. tests/getting_started, which exercises actual
    Gateway/Engine reconciliation and must tear its resources down before
    tests/lifecycle uninstalls the operator (see that module's own
    cleanup_namespace fixture and its module-vs-session-scope history).

    Because this is session-scoped, its teardown runs at the very end of the
    whole run - including after tests/lifecycle has uninstalled the operator
    - so callers MUST delete whatever they create in here themselves rather
    than relying on this namespace delete for cleanup; otherwise a leftover
    Engine's finalizer can get stranded with nothing left to clear it,
    exactly the failure mode tests/reproducers/engine demonstrates.

    Creation tolerates the namespace already existing (ensure_namespace), and
    teardown is skipped entirely under --keep-resources (delete_namespace) -
    together, a repeat run reuses whatever the previous run left behind.
    """
    ensure_namespace(run_cli, SHARED_NAMESPACE)
    yield SHARED_NAMESPACE
    delete_namespace(run_cli, SHARED_NAMESPACE, keep_resources)


@pytest.fixture
def deployment_logs(request, k8s_apps_api, k8s_core_api):
    """Log the --deployment pods' output produced during the test.

    Resolves the deployment's pod selector and records the time at setup,
    then runs the test. At teardown, fetches logs emitted since setup and
    logs each line at WARNING level, so pytest's own log capture attaches
    them to the "Captured log call" section on failure with no extra
    plumbing needed in the test itself.
    """
    namespace = request.config.getoption("--namespace")
    deployment_name = request.config.getoption("--deployment")
    if not namespace or not deployment_name:
        logger.warning(
            "--namespace and --deployment were not both given; deployment_logs "
            "will not be captured for this test"
        )
        yield
        return

    yield from capture_deployment_logs(k8s_apps_api, k8s_core_api, namespace, deployment_name)


@pytest.fixture
def loggs():
    logger.debug("debug LOG")
    logger.info("INFO LOG")
    logger.warning("warning LOG")
    logger.error("error LOG")
    logger.fatal("fatal LOG")
    yield
    logger.debug("debug LOG")
    logger.info("INFO LOG")
    logger.warning("warning LOG")
    logger.error("error LOG")
    logger.fatal("fatal LOG")


@pytest.fixture
def socket_request(gateway_url):
    """Send raw request bytes on a bare socket and return the status line code.

    Needed for requests that no HTTP client library will emit, such as a
    request with no Host header at all.
    """

    def send(raw, timeout=10):
        parts = urlsplit(gateway_url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        connection = socket.create_connection((parts.hostname, port), timeout=timeout)
        try:
            connection.sendall(raw)
            chunks = []
            while True:
                chunk = connection.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        except TimeoutError:
            pass
        finally:
            connection.close()
        data = b"".join(chunks)
        if not data:
            return None
        status_line = data.split(b"\r\n", 1)[0].split(b" ")
        return int(status_line[1]) if len(status_line) > 1 else None

    return send
