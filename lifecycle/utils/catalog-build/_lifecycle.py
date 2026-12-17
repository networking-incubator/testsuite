"""Shared steps for build.py (lifecycle/utils/catalog-build).

Not a test module itself (no test_ prefix), so pytest never collects it
directly.

render_catalog_config/build_and_push_catalog_image are unchanged from
../../catalog-idms/_lifecycle.py (now removed) /
../../konflux/catalog/_lifecycle.py, which had their own copies of the same
FBC-build mechanics - this module exists so that logic has exactly one home,
independent of any install method. No ensure_namespace here: this always
pushes into catalog_build_namespace ("openshift-marketplace" by default),
which already exists on every OpenShift cluster.
"""

import json
import logging
import os
import re
import subprocess
import time
import uuid


logger = logging.getLogger(__name__)

REGISTRY_NAMESPACE = "openshift-image-registry"
REGISTRY_SERVICE = "svc/image-registry"
REGISTRY_REMOTE_PORT = 5000
PORT_FORWARD_READY_TIMEOUT = 15


def render_catalog_config(run_cli, bundle_image, package_name, channel, configs_dir):
    """Render bundle_image into a standalone FBC package directory at
    configs_dir/package_name/catalog.yaml: the bundle's own rendered content
    plus a hand-built olm.package/olm.channel pair naming it, validated with
    `opm validate`.

    `opm render` of a bare bundle image (not an index) emits only a single
    olm.bundle doc - no package/channel membership, since those normally
    come from the index it's part of - so this builds that part itself
    rather than reading it from anywhere.
    """
    json_result = run_cli("opm", "render", bundle_image, "-o", "json")
    assert json_result.returncode == 0, (
        f"opm render (json) failed for {bundle_image}: {json_result.stderr}"
    )
    bundle_doc = json.loads(json_result.stdout)
    assert bundle_doc.get("schema") == "olm.bundle", (
        f"opm render of {bundle_image} produced schema {bundle_doc.get('schema')!r}, "
        "expected olm.bundle"
    )
    assert bundle_doc.get("package") == package_name, (
        f"bundle {bundle_image} declares package {bundle_doc.get('package')!r}, "
        f"expected {package_name!r}"
    )
    bundle_name = bundle_doc["name"]

    yaml_result = run_cli("opm", "render", bundle_image, "-o", "yaml")
    assert yaml_result.returncode == 0, (
        f"opm render (yaml) failed for {bundle_image}: {yaml_result.stderr}"
    )

    package_dir = os.path.join(configs_dir, package_name)
    os.makedirs(package_dir, exist_ok=True)

    package_and_channel_yaml = f"""---
schema: olm.package
name: {package_name}
defaultChannel: {channel}
---
schema: olm.channel
package: {package_name}
name: {channel}
entries:
  - name: {bundle_name}
"""
    catalog_path = os.path.join(package_dir, "catalog.yaml")
    with open(catalog_path, "w") as f:
        f.write(package_and_channel_yaml)
        f.write("---\n")
        f.write(yaml_result.stdout)

    validate_result = run_cli("opm", "validate", configs_dir)
    assert validate_result.returncode == 0, f"opm validate failed: {validate_result.stderr}"

    return catalog_path


def _port_forward_registry(timeout=PORT_FORWARD_READY_TIMEOUT):
    """Start `kubectl port-forward` to the internal registry Service and
    return (process, local_port) once it reports it's listening.

    Used instead of the registry's external Route: `spec.defaultRoute: false`
    is the OpenShift default, so plenty of clusters don't expose one at all -
    port-forwarding straight to the Service works everywhere a Route would,
    and everywhere it wouldn't. Caller is responsible for terminating the
    returned process.
    """
    proc = subprocess.Popen(
        [
            "kubectl",
            "port-forward",
            "-n",
            REGISTRY_NAMESPACE,
            REGISTRY_SERVICE,
            f":{REGISTRY_REMOTE_PORT}",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        line = proc.stdout.readline()
        if not line:
            continue
        logger.debug("port-forward: %s", line.strip())
        match = re.search(r"Forwarding from 127\.0\.0\.1:(\d+)", line)
        if match:
            return proc, int(match.group(1))

    proc.terminate()
    raise AssertionError(
        f"kubectl port-forward to {REGISTRY_SERVICE} in {REGISTRY_NAMESPACE} did not "
        f"start within {timeout}s"
    )


def build_and_push_catalog_image(run_cli, container_tool, configs_dir, opm_image, namespace, repo):
    """Build a credential-free, serve-only catalog image from configs_dir
    and push it into the OpenShift-internal registry's <namespace>/<repo>
    repository, tagged uniquely for this run, via a port-forward to the
    registry's Service.

    Pushed with `skopeo copy --dest-tls-verify=false` rather than
    `<container_tool> push`: port-forwarding to `localhost:<port>` means the
    registry's TLS cert (issued for its real in-cluster hostname) fails
    hostname verification, and only podman has a per-push flag for that -
    docker needs daemon-level `insecure-registries` config. skopeo's flag
    works the same way regardless of which tool built the image.

    Returns the in-cluster pull ref (the internal registry's Service DNS
    name) - CatalogSource.spec.image must resolve from inside the cluster,
    and that's reachable independently of the port-forward used to push.
    Pushed into `namespace` deliberately - same-namespace image pulls get
    the namespace's own `default` dockercfg secret automatically, so
    whatever install consumes this ref (see ../../catalog) doesn't need any
    pull secret of its own as long as it installs into the same namespace.
    """
    dockerfile = f"{configs_dir}.Dockerfile"
    if os.path.exists(dockerfile):
        os.remove(dockerfile)
    generate_result = run_cli(
        "opm", "generate", "dockerfile", configs_dir, "--base-image", opm_image
    )
    assert generate_result.returncode == 0, (
        f"opm generate dockerfile failed: {generate_result.stderr}"
    )

    # The generated Dockerfile's `ADD` copies configs_dir's basename
    # (e.g. "configs") as a path relative to the build context, so the
    # context has to be its parent directory, not configs_dir itself.
    build_context = os.path.dirname(configs_dir)

    tag = uuid.uuid4().hex[:12]
    local_ref = f"{repo}:{tag}"
    build_result = run_cli(
        container_tool, "build", "-f", dockerfile, "-t", local_ref, build_context, timeout=600
    )
    assert build_result.returncode == 0, f"{container_tool} build failed: {build_result.stderr}"

    proc, local_port = _port_forward_registry()
    try:
        login_result = run_cli(
            "oc", "registry", "login", f"--registry=localhost:{local_port}", "--insecure=true"
        )
        assert login_result.returncode == 0, f"oc registry login failed: {login_result.stderr}"

        push_ref = f"localhost:{local_port}/{namespace}/{repo}:{tag}"
        source_ref = (
            f"containers-storage:{local_ref}"
            if container_tool == "podman"
            else f"docker-daemon:{local_ref}"
        )
        copy_result = run_cli(
            "skopeo",
            "copy",
            "--dest-tls-verify=false",
            source_ref,
            f"docker://{push_ref}",
            timeout=600,
        )
        assert copy_result.returncode == 0, f"skopeo copy failed: {copy_result.stderr}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

    return f"image-registry.openshift-image-registry.svc:5000/{namespace}/{repo}:{tag}"
