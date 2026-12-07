PYTEST:=uv run pytest

.PHONY: uv-env
uv-env:
	uv sync

.PHONY: test
test: uv-env
	$(PYTEST) sanity


# --- linting -----------------------------------------------------------
# Needs no gateway. `check` is what CI runs; it never rewrites a file.
.PHONY: lint
lint: uv-env
	uv run ruff check .

.PHONY: lint-fix
lint-fix: uv-env
	uv run ruff check --fix .

.PHONY: format
format: uv-env
	uv run ruff format .

.PHONY: check
check: uv-env
	uv run ruff check .
	uv run ruff format --check .

.PHONY: clean
clean:
	find . -type d -name '__pycache__' -not -path './.venv/*' -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache

.PHONY: clean-reports
clean-reports:
	rm -fr .reports

# --- container image ----------------------------------------------------
CONTAINER_ENGINE ?= podman
IMAGE ?= testsuite-waf
IMAGE_TAG ?= latest

.PHONY: image-build
image-build:
	$(CONTAINER_ENGINE) build -t $(IMAGE):$(IMAGE_TAG) .
