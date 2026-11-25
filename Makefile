.PHONY: setup lint types imports test check bench soak

setup:
	python -m pip install -e ".[dev,bench,demo]"

lint:
	ruff check .

types:
	mypy

imports:
	python tools/check_imports.py

test:
	pytest

check: lint types imports test

bench:
	python bench/run.py

soak:
	python tools/soak.py --seeds 1000
