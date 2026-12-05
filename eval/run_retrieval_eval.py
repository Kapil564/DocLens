from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.core.config import get_settings
from app.core.models import SearchRequest
from app.retrieval.embeddings import build_embedding_provider
from app.retrieval.pipeline import HybridSearchPipeline
from app.retrieval.postgres_store import PostgresDocumentStore
from app.retrieval.reranker import build_reranker_provider
from eval.metrics import mrr, ndcg_at_k, percentile, recall_at_k

MODES = ("keyword", "dense", "hybrid", "hybrid_rerank")


def evaluate_mode(
    pipeline: HybridSearchPipeline,
    queries: list[dict],
    mode: str,
    top_k: int = 20,
) -> dict:
    answerable_recall5: list[float] = []
    answerable_recall20: list[float] = []
    answerable_mrr: list[float] = []
    answerable_ndcg10: list[float] = []
    latencies_ms: list[float] = []
    unanswerable_top_scores: list[float] = []
    failures: list[dict] = []

    for idx, item in enumerate(queries, start=1):
        req = SearchRequest(
            query=item["query"],
            top_k=top_k,
            mode=mode,  # type: ignore[arg-type]
            roles=item.get("roles", ["public"]),
        )
        resp = pipeline.search(req)
        if mode == "hybrid_rerank" and idx % 15 == 0:
            print(f"  hybrid_rerank progress: {idx}/{len(queries)} (last={resp.timings_ms.total}ms)", flush=True)
        latencies_ms.append(resp.timings_ms.total)
        retrieved_docs = [r.doc_id for r in resp.results]
        expected_docs = item.get("expected_doc_ids", [])

        if not expected_docs:
            top_score = resp.results[0].score if resp.results else 0.0
            unanswerable_top_scores.append(top_score)
            continue

        r5 = recall_at_k(retrieved_docs, expected_docs, k=5)
        r20 = recall_at_k(retrieved_docs, expected_docs, k=20)
        q_mrr = mrr(retrieved_docs, expected_docs)
        q_ndcg = ndcg_at_k(retrieved_docs, expected_docs, k=10)

        answerable_recall5.append(r5)
        answerable_recall20.append(r20)
        answerable_mrr.append(q_mrr)
        answerable_ndcg10.append(q_ndcg)

        if r5 < 1.0:
            failures.append(
                {
                    "id": item["id"],
                    "category": item["category"],
                    "query": item["query"],
                    "expected": expected_docs,
                    "top5_docs": list(dict.fromkeys(retrieved_docs))[:5],
                    "recall_at_5": round(r5, 4),
                }
            )

    n = len(answerable_recall5)
    return {
        "mode": mode,
        "answerable_count": n,
        "recall_at_5": round(sum(answerable_recall5) / n, 4) if n else 0.0,
        "recall_at_20": round(sum(answerable_recall20) / n, 4) if n else 0.0,
        "mrr": round(sum(answerable_mrr) / n, 4) if n else 0.0,
        "ndcg_at_10": round(sum(answerable_ndcg10) / n, 4) if n else 0.0,
        "latency_p50_ms": round(percentile(latencies_ms, 50), 2),
        "latency_p95_ms": round(percentile(latencies_ms, 95), 2),
        "unanswerable_max_top_score": round(max(unanswerable_top_scores, default=0.0), 4),
        "failures_at_5": failures,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run retrieval evaluation over golden set")
    parser.add_argument("--golden", default="eval/golden_set.json")
    parser.add_argument("--out", default="eval/reports/phase1_retrieval_report.json")
    parser.add_argument("--split", default="all", choices=["all", "dev", "held_out"])
    args = parser.parse_args()

    payload = json.loads(Path(args.golden).read_text(encoding="utf-8"))
    queries = payload["queries"]
    if args.split != "all":
        queries = [q for q in queries if q.get("split") == args.split]

    settings = get_settings()
    store = PostgresDocumentStore(
        database_url=settings.database_url,
        enable_paradedb_bm25=settings.enable_paradedb_bm25,
    )
    embedder = build_embedding_provider(settings)
    reranker = build_reranker_provider(settings)
    pipeline = HybridSearchPipeline(
        store=store,
        embedder=embedder,
        reranker=reranker,
        settings=settings,
    )

    try:
        # Warm up embedding & reranker models before latency benchmarking
        _ = pipeline.search(SearchRequest(query="warmup query", top_k=5, mode="hybrid_rerank"))

        summaries: list[dict] = []
        for mode in MODES:
            print(f"Evaluating mode={mode}...", flush=True)
            summaries.append(evaluate_mode(pipeline, queries, mode=mode, top_k=20))

        best_single = max(
            summaries[0]["recall_at_5"],
            summaries[1]["recall_at_5"],
        )
        hybrid_r5 = summaries[2]["recall_at_5"]
        hybrid_rr_r5 = summaries[3]["recall_at_5"]
        gate_passed = (hybrid_r5 >= 0.85 and hybrid_r5 >= best_single) and (
            hybrid_rr_r5 >= 0.85 and hybrid_rr_r5 >= best_single
        )

        report = {
            "split": args.split,
            "total_queries": len(queries),
            "embedding_model": embedder.model_name,
            "reranker_model": reranker.model_name,
            "gate": {
                "target_hybrid_recall_at_5": 0.85,
                "best_single_recall_at_5": best_single,
                "hybrid_recall_at_5": hybrid_r5,
                "hybrid_rerank_recall_at_5": hybrid_rr_r5,
                "passed": gate_passed,
            },
            "results": summaries,
        }

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

        print(f"Split: {args.split} | Queries: {len(queries)} | Embedder: {embedder.model_name} | Reranker: {reranker.model_name}")
        print(f"{'Mode':<15} {'R@5':>7} {'R@20':>7} {'MRR':>7} {'nDCG@10':>9} {'p50(ms)':>9} {'p95(ms)':>9}")
        print("-" * 68)
        for row in summaries:
            print(
                f"{row['mode']:<15} {row['recall_at_5']:>7.4f} {row['recall_at_20']:>7.4f} "
                f"{row['mrr']:>7.4f} {row['ndcg_at_10']:>9.4f} {row['latency_p50_ms']:>9.2f} {row['latency_p95_ms']:>9.2f}"
            )
        print("-" * 68)
        print(f"Gate (hybrid R@5 >= 0.85 and >= best single {best_single:.4f}): {'PASSED' if gate_passed else 'FAILED'}")

        for row in summaries:
            if row["mode"] in ("hybrid", "hybrid_rerank") and row["failures_at_5"]:
                print(f"\nFailing queries at R@5 for {row['mode']}:")
                for f in row["failures_at_5"]:
                    print(f"  - [{f['id']}] ({f['category']}) {f['query']!r} expected={f['expected']} got_top5={f['top5_docs']}")
    finally:
        store.close()


if __name__ == "__main__":
    main()
