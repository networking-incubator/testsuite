# Web Application Firewall Engine Test Suite

Set of verification requests for Web Application Firewall.

## Running locally

Needs [uv](https://docs.astral.sh/uv/) and a current `kubectl` context
pointed at the target cluster. `make test` only runs `sanity` - everything
else below is a cluster-affecting step run as its own explicit invocation,
not one flat suite.

A full walkthrough: preflight, install the operator, identify what got
installed, run the Kubernetes getting-started tutorial, then tear the
operator back down:

```sh
uv sync

uv run pytest sanity
uv run pytest lifecycle/helm/test_helm_install_kubernetes.py tests/sut_info
uv run pytest -x scenarios/getting_started/kubernetes
uv run pytest lifecycle/helm/test_helm_uninstall.py
```

Swap `_kubernetes.py`/`kubernetes` for `_openshift.py`/`openshift` on the
install step and the tutorial path to target OpenShift instead; uninstall
(step 5) is the same either way.

Add `--log-cli-level info` to any of the above to see what the suite is
actually doing: each step's `kubectl`/`helm` calls and their output, printed
live instead of only on failure. This is enabled by default when running
from the image (see below).

To scope a run further, pass markers or paths directly, e.g.
`uv run pytest -m rules`, `uv run pytest -m engine`, `uv run pytest tests/coraza/rules`.
Pass `--keep-resources` to leave namespaces/objects created by fixtures in
place after the run, so a repeat run reuses them instead of recreating
everything from scratch.

## Linting

[ruff](https://docs.astral.sh/ruff/) handles both linting and formatting, and
needs no cluster:

```sh
make lint        # report problems
make lint-fix    # fix what is auto-fixable
make format      # rewrite files
make check       # lint + format --check, what CI runs
```

## Running from an image

```sh
make image-build
```

builds the image. Run it with `run-image.sh`, which mints a throwaway
kubeconfig scoped to just your current `kubectl` context (rather than
mounting your real `~/.kube/config`, which is commonly `0600` and holds
every cluster you've ever touched) and passes its arguments straight to
pytest:

```sh
./run-image.sh sanity
./run-image.sh lifecycle/helm/test_helm_install_kubernetes.py
REPORT_DIR=./reports ./run-image.sh scenarios/getting_started/kubernetes
./run-image.sh lifecycle/helm/test_helm_uninstall.py
```

Reports stay inside the container and are discarded with it unless
`REPORT_DIR` is set, in which case `junit.xml`/`report.html` land there.
`CONTAINER_ENGINE=docker ./run-image.sh ...` uses docker instead of podman.

Running in-cluster (e.g. as a Job) needs no kubeconfig at all - the mounted
ServiceAccount token is used instead; see `Dockerfile`/`docker-entrypoint.sh`.

## Layout

See [LAYOUT.md](LAYOUT.md) for what each directory covers and which ones
live outside `tests/`.

## Published images

Images live in `quay.io/waf/testsuite`:

- `latest`, `1.2.3`, `1.2`, `1` - cut from a `v#.#.#` tag.
- `devel`, `main-<sha>` - the tip of main, rebuilt on every merge.

Both are published only after lint and the image build/smoke check pass. To
release:

```sh
git tag v1.2.3 && git push origin v1.2.3
```
