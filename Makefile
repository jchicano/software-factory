# make check = the same gate as CI. Nothing gets pushed unless this is green.
PY ?= .venv/bin/python
DUMMY := examples/dummy-service

.PHONY: check lint typecheck arch test smoke venv

check: lint typecheck arch test smoke

venv:
	python3 -m venv .venv && .venv/bin/pip install -q -r requirements-dev.txt

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

typecheck:
	$(PY) -m mypy

arch:
	$(PY) -m factory.architecture --policy $(DUMMY)/factory.policy.json --root $(DUMMY)
	$(PY) -m factory.bootstrap $(DUMMY) --check
	$(PY) -m factory.kanvas_sync --board $(DUMMY)/kanvas.json validate

test:
	$(PY) -m pytest --cov --cov-report=term-missing

smoke:
	PY=$(PY) sh scripts/smoke.sh
