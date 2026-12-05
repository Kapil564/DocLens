from __future__ import annotations

import json
from pathlib import Path

from app.core.config import get_settings
from app.core.models import SearchRequest
from app.generation.refusal import assess_evidence
from app.retrieval.embeddings import build_embedding_provider
from app.retrieval.pipeline import HybridSearchPipeline
from app.retrieval.postgres_store import PostgresDocumentStore
from app.retrieval.reranker import build_reranker_provider


def _evaluate_split(samples: list[tuple[dict, list, float, float, bool]], min_dense: float, min_cov: float) -> tuple[float, float, int, int, int, int]:
    ans_total = ans_refused = unans_total = unans_refused = 0
    for q, res, sim, cov, has_missing_code in samples:
        sufficient = bool(res) and not has_missing_code
        if sufficient:
            if sim < min_dense and cov < 0.75:
                sufficient = False
            elif cov < min_cov and sim < 0.72:
                sufficient = False
        is_unans = len(q["expected_doc_ids"]) == 0
        if is_unans:
            unans_total += 1
            if not sufficient:
                unans_refused += 1
        else:
            ans_total += 1
            if not sufficient:
                ans_refused += 1
    correct_ref = unans_refused / max(1, unans_total)
    false_ref = ans_refused / max(1, ans_total)
    return correct_ref, false_ref, unans_refused, unans_total, ans_refused, ans_total


def main() -> None:
    payload = json.loads(Path("eval/golden_set.json").read_text(encoding="utf-8"))
    queries = payload["queries"]
    dev_queries = [q for q in queries if q.get("split") == "dev"]
    held_queries = [q for q in queries if q.get("split") == "held_out"]

    settings = get_settings()
    store = PostgresDocumentStore(
        database_url=settings.database_url,
        enable_paradedb_bm25=settings.enable_paradedb_bm25,
    )
    embedder = build_embedding_provider(settings)
    reranker = build_reranker_provider(settings)
    pipeline = HybridSearchPipeline(store=store, embedder=embedder, reranker=reranker, settings=settings)

    def collect(qs: list[dict]) -> list[tuple[dict, list, float, float, bool]]:
        out = []
        for q in qs:
            resp = pipeline.search(
                SearchRequest(
                    query=q["query"],
                    top_k=settings.ask_top_k,
                    mode=settings.ask_mode,
                    roles=q.get("roles", ["public"]),
                )
            )
            ev = assess_evidence(q["query"], resp.results, embedder, settings)
            blocked_by_hard_rule = bool(
                ev.reason and (
                    ev.reason.startswith("missing_exact_code")
                    or ev.reason.startswith("missing_subject_entities")
                )
            )
            out.append((q, resp.results, ev.top_dense_sim, ev.term_coverage, blocked_by_hard_rule))
        return out

    try:
        dev_samples = collect(dev_queries)
        held_samples = collect(held_queries)

        print("DEV signal diagnostics (unanswerable vs lowest-scoring answerable):")
        for q, _, sim, cov, mc in dev_samples:
            if len(q["expected_doc_ids"]) == 0 or sim < 0.68 or cov < 0.65:
                tag = "UNANS" if len(q["expected_doc_ids"]) == 0 else "ANS  "
                print(f"  [{tag}] {q['id']} ({q['category']}): sim={sim:.3f} cov={cov:.2f} missing_code={mc} | {q['query']}")

        best = None
        for min_dense in (0.54, 0.58, 0.62, 0.66, 0.70, 0.74):
            for min_cov in (0.35, 0.45, 0.55, 0.65, 0.75):
                c_ref, f_ref, ur, ut, ar, at = _evaluate_split(dev_samples, min_dense, min_cov)
                score = c_ref - 1.5 * f_ref
                cand = (score, c_ref, -f_ref, min_dense, min_cov, ur, ut, ar, at)
                if best is None or cand > best:
                    best = cand

        assert best is not None
        _, c_ref, neg_f_ref, best_dense, best_cov, ur, ut, ar, at = best
        print(f"\nDEV TUNING BEST: refusal_min_dense_score={best_dense}, refusal_min_term_coverage={best_cov}")
        print(f"  DEV correct_refusal={c_ref:.4f} ({ur}/{ut}), false_refusal={-neg_f_ref:.4f} ({ar}/{at})")

        hc, hf, hur, hut, har, hat = _evaluate_split(held_samples, best_dense, best_cov)
        print(f"  HELD_OUT correct_refusal={hc:.4f} ({hur}/{hut}), false_refusal={hf:.4f} ({har}/{hat})")
    finally:
        store.close()


if __name__ == "__main__":
    main()
