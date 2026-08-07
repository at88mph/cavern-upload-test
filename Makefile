.PHONY: help install smoke single-100g concurrent fixture-1g fixture-100g test

help:
	@echo "Targets:"
	@echo "  install       pip install -r requirements.txt"
	@echo "  fixture-1g    generate 1 GiB fixture under ./data"
	@echo "  fixture-100g  generate 100 GiB fixture under ./data"
	@echo "  smoke         P0: upload 1 GiB (needs ACCESS_TOKEN, DEST_PREFIX)"
	@echo "  single-100g   P1: upload 100 GiB"
	@echo "  concurrent    P2: CONCURRENCY=1|2|4|8 (default 1)"
	@echo "  test          unit tests (no live cavern)"

install:
	pip install -r requirements.txt

fixture-1g:
	./scripts/gen_fixture.sh 1

fixture-100g:
	./scripts/gen_fixture.sh 100

smoke:
	python -m cavern_upload_bench.cli p0 --size-gib 1

single-100g:
	python -m cavern_upload_bench.cli p1 --size-gib 100

concurrent:
	python -m cavern_upload_bench.cli p2 --size-gib 100 --concurrency $${CONCURRENCY:-1}

test:
	pytest -q
