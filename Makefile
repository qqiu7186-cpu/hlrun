PYTHON ?= python3
UV ?= $(HOME)/.local/bin/uv

.PHONY: test docker-test demo doctor install web web-build setup-3d

setup-3d:
	@if command -v $(UV) >/dev/null 2>&1 || command -v uv >/dev/null 2>&1; then \
		UV_BIN=$$(command -v uv || echo $(UV)); \
		UV_CACHE_DIR=$${UV_CACHE_DIR:-/tmp/uv-cache} $$UV_BIN venv --python 3.12 .venv-3d && \
		UV_CACHE_DIR=$${UV_CACHE_DIR:-/tmp/uv-cache} $$UV_BIN pip install --python .venv-3d/bin/python mujoco numpy; \
	else \
		python3.12 -m venv .venv-3d && .venv-3d/bin/python -m pip install mujoco numpy; \
	fi
	@echo "3D MuJoCo ready at .venv-3d/bin/python (automatically detected for 'ant' experiments)."

install:
	$(PYTHON) -m pip install -e .

doctor:
	PYTHONPATH=src $(PYTHON) -m hlrun doctor

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

docker-test:
	HLRUN_DOCKER_TESTS=1 PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

web-build:
	cd web && npm install && npm run build

web:
	PYTHONPATH=src $(PYTHON) -m hlrun web --no-browser

demo:
	PYTHONPATH=src $(PYTHON) -m hlrun experiment create --seeds 1..10 --name demo
	PYTHONPATH=src $(PYTHON) -m hlrun agent improve latest --max-iterations 5
	PYTHONPATH=src $(PYTHON) -m hlrun compare v1 v2
