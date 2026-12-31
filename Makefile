PYTHON ?= python3

.PHONY: test docker-test demo doctor install web web-build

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
