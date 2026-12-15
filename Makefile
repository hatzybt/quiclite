.PHONY: setup lint types imports test check bench bench-sim soak gui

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

# Real measurements: two netem namespaces, so run it with sudo. Writes the logs under
# bench/results/ and then rebuilds every plot from those logs (gate G6).
BENCH_OUT ?= bench/results

bench:
	python bench/run.py --all --out $(BENCH_OUT)
	python bench/plot.py --results $(BENCH_OUT)

# Quick check of the same pipeline without root and without netem: the simulator instead of
# the kernel. Results go to /tmp so a dry run can never be mistaken for a real measurement.
# h5 is left out on purpose - 50 MB through the Python simulator takes many minutes per cell,
# which is the opposite of a quick check; H5 needs the real run anyway.
BENCH_SIM_OUT ?= /tmp/quiclite-bench-sim
BENCH_SIM_SCENARIOS ?= h1 h2 h3 h4

bench-sim:
	$(foreach scenario,$(BENCH_SIM_SCENARIOS),python bench/run.py --scenario $(scenario) --sim --out $(BENCH_SIM_OUT);)
	python bench/plot.py --results $(BENCH_SIM_OUT) --out $(BENCH_SIM_OUT)/plots

soak:
	python tools/soak.py --seeds 1000

gui:
	python -m tools.gui
