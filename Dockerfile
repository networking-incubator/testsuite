# Build the test suite into a runnable image:
#   make image-build
#
# Run it with ./run-image.sh, which mints a throwaway kubeconfig scoped to
# just your current kubectl context rather than mounting your whole
# ~/.kube/config (see run-image.sh and README.md):
#   ./run-image.sh
#
# Any extra arguments are passed straight to pytest:
#   ./run-image.sh -m attack -v
#
# Running in-cluster (e.g. as a Job) needs no KUBECONFIG: the mounted
# ServiceAccount token is used instead.
#
# junit.xml and report.html are written to /app/reports; set REPORT_DIR
# before calling run-image.sh to persist them.

# Must match the runtime base: the venv carries musl-linked wheels, which a
# glibc image cannot load, and a Python of a different minor version cannot
# find at all.
FROM python:3.15-alpine AS builder
COPY --from=docker.io/astral/uv:latest /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies only, so the layer is reused when the tests change.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev


FROM python:3.15-alpine

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    REPORT_DIR=/app/reports \
    KUBECONFIG=/app/kubeconfig

# kubectl and helm, for lifecycle/helm, sanity, and any other test that
# shells out to them instead of going through the kubernetes Python client.
RUN apk add --no-cache curl \
    && arch="$(apk --print-arch)" \
    && case "$arch" in \
        x86_64) kube_arch=amd64 ;; \
        aarch64) kube_arch=arm64 ;; \
        *) echo "unsupported architecture for kubectl/helm: $arch" >&2; exit 1 ;; \
    esac \
    && kube_version="$(curl -fsSL https://dl.k8s.io/release/stable.txt)" \
    && curl -fsSLo /usr/local/bin/kubectl \
        "https://dl.k8s.io/release/${kube_version}/bin/linux/${kube_arch}/kubectl" \
    && chmod +x /usr/local/bin/kubectl \
    && helm_version=v3.19.0 \
    && curl -fsSL "https://get.helm.sh/helm-${helm_version}-linux-${kube_arch}.tar.gz" \
        | tar -xz -C /tmp "linux-${kube_arch}/helm" \
    && mv "/tmp/linux-${kube_arch}/helm" /usr/local/bin/helm \
    && chmod +x /usr/local/bin/helm \
    && rm -rf "/tmp/linux-${kube_arch}" \
    && apk del curl

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY pyproject.toml ./
COPY tests ./tests
COPY lifecycle ./lifecycle
COPY sanity ./sanity
COPY reproducers ./reproducers
COPY scenarios ./scenarios
COPY info ./info
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# Reports land here; mount a volume over it to keep them. Group-writable so
# the suite still works when the platform picks an arbitrary UID.
RUN mkdir -p /app/reports && chown -R 1001:0 /app && chmod -R g=u /app \
    && chmod g+ws /app/reports

USER 1001

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD []
