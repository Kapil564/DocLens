.PHONY: install db-local migrate ingest serve test eval eval-gen tune-refusal

install:
	uv sync
	npm install

db-local:
	node scripts/pglite_server.mjs

migrate:
	uv run python -m app.ingestion.cli migrate

ingest:
	uv run python -m app.ingestion.cli ingest --path data/docs

serve:
	uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000

test:
	uv run pytest -v

eval:
	uv run python -m eval.run_retrieval_eval

eval-gen:
	uv run python -m eval.run_generation_eval

tune-refusal:
	uv run python -m eval.tune_refusal
