.PHONY: install test lint fmt run snapshot clean

install:
	uv sync

test:
	uv run pytest -q

lint:
	uv run ruff check src tests

fmt:
	uv run ruff check --fix src tests && uv run ruff format src tests

run:
	KR_CUSTOMS_DATA_MODE=snapshot uv run python -m kr_customs_check_mcp.server

snapshot:
	uv run python scripts/snapshot_fx.py

clean:
	rm -rf .pytest_cache .ruff_cache dist build
