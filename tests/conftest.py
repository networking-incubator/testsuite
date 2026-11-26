import http.client
import logging
import os
import socket
from datetime import UTC, datetime
from urllib.parse import urlsplit

import pytest
import requests
from kubernetes import client as k8s_client
from kubernetes import config as k8s_config
from pytest_html_reporter import attach_api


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


def pytest_collection_modifyitems(items):
    """Mark every test with the directory it lives in: rules/ or engine/.

    A rules/ failure means the ruleset missed or over-matched a payload.
    An engine/ failure means the connector mishandled the request itself.
    """
    for item in items:
        parent = item.path.parent.name
        if parent in ("rules", "engine"):
            item.add_marker(getattr(pytest.mark, parent))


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


class HttpClient:
    """Wraps a requests.Session so every call funnels through request().

    A single chokepoint for hooking HTTP calls made by tests - currently
    used to attach each call to the HTML report, but it's also where any
    future cross-cutting behavior (logging, retries, metrics) belongs.
    """

    def __init__(self, session):
        self._session = session
        self.last_response = None

    def request(self, method, url, **kwargs):
        self.last_response = self._session.request(method, url, **kwargs)
        attach_api(self.last_response)
        return self.last_response

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def head(self, url, **kwargs):
        return self.request("HEAD", url, **kwargs)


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
    return k8s_client.AppsV1Api()


@pytest.fixture(scope="session")
def k8s_core_api():
    try:
        k8s_config.load_kube_config()
    except k8s_config.ConfigException:
        k8s_config.load_incluster_config()
    return k8s_client.CoreV1Api()


logger = logging.getLogger(__name__)


@pytest.fixture(autouse=True)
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

    deployment = k8s_apps_api.read_namespaced_deployment(deployment_name, namespace)
    match_labels = deployment.spec.selector.match_labels
    label_selector = ",".join(f"{k}={v}" for k, v in match_labels.items())
    since = datetime.now(UTC)

    logger.warning(f"Capturing deployment log: {namespace=} {deployment_name=} {match_labels=} {label_selector=} {since=}")

    yield

    pods = k8s_core_api.list_namespaced_pod(namespace, label_selector=label_selector)
    # since_time isn't supported by this client version; round up and pad
    # by a second so truncation never drops the earliest line.
    since_seconds = int((datetime.now(UTC) - since).total_seconds()) + 1
    for pod in pods.items:
        try:
            text = k8s_core_api.read_namespaced_pod_log(
                pod.metadata.name,
                namespace,
                since_seconds=since_seconds,
                timestamps=True,
            )
        except k8s_client.exceptions.ApiException:
            continue
        for line in text.splitlines():
            logger.warning("[%s] %s", pod.metadata.name, line)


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
