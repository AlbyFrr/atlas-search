"""Atlas Search benchmark runner.

Loads a small hand-written corpus, indexes it into a throw-away SQLite database,
runs every query with each ranking mode and reports real measured metrics:
Precision@5, Precision@10, Recall@10, MRR, engine latency and indexing throughput.

Run from the repository root (uses the backend virtualenv):

    cd backend && uv run python ../benchmarks/run_benchmark.py
    cd backend && uv run python ../benchmarks/run_benchmark.py --skip-semantic

The script never changes the real database in backend/data/atlas.db.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import numpy as np  # noqa: E402

from app.config import Settings  # noqa: E402
from app.database import create_db_engine, create_session_factory, init_db  # noqa: E402
from app.indexing.indexer import (  # noqa: E402
    DocumentInput,
    get_index_version,
    index_document,
)
from app.search.bm25 import RankingParams  # noqa: E402
from app.search.engine import search_hybrid, search_index  # noqa: E402
from app.search.inverted_index import InMemoryIndex, load_index  # noqa: E402
from app.search.query import parse_query  # noqa: E402
from app.search.semantic import SemanticRetriever  # noqa: E402

BENCH_DIR = Path(__file__).resolve().parent
ALL_MODES = ("bm25", "tfidf", "hybrid", "semantic")


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def build_benchmark_index(corpus_docs: list[dict], settings: Settings, params: RankingParams):
    """Index the corpus into a temporary SQLite database and return (index, stats)."""
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    postings = 0
    terms = 0
    started = time.perf_counter()
    with session_factory() as session:
        for doc in corpus_docs:
            url = doc["url"]
            domain = url.split("/")[2]
            outcome = index_document(
                session,
                DocumentInput(
                    url=url,
                    domain=domain,
                    title=doc["title"],
                    description=doc["description"],
                    content_text=doc["content"],
                    http_status=200,
                ),
            )
            session.commit()
            postings += outcome.terms_indexed
        index: InMemoryIndex = load_index(
            session,
            version=get_index_version(session),
            title_boost=params.title_boost,
            description_boost=params.description_boost,
        )
        term_count = session.query(__import__("app.models", fromlist=["IndexedTerm"]).IndexedTerm).count()
        terms = int(term_count)
    elapsed = time.perf_counter() - started
    engine.dispose()
    stats = {
        "documents": len(corpus_docs),
        "seconds": round(elapsed, 4),
        "docs_per_second": round(len(corpus_docs) / elapsed, 1) if elapsed > 0 else 0.0,
        "postings": postings,
        "terms": terms,
        "postings_per_second": round(postings / elapsed, 1) if elapsed > 0 else 0.0,
    }
    return index, stats


def rank_documents(
    mode: str,
    query: str,
    index: InMemoryIndex,
    params: RankingParams,
    retriever: SemanticRetriever | None,
    session,
    query_mode: str,
    alpha: float,
    top_k: int = 10,
) -> list[int]:
    parsed = parse_query(query, mode=query_mode)
    if mode == "bm25":
        result = search_index(index, parsed, ranking="bm25", params=params, page=1, page_size=top_k)
        return [hit.doc_id for hit in result.hits]
    if mode == "tfidf":
        result = search_index(index, parsed, ranking="tfidf", params=params, page=1, page_size=top_k)
        return [hit.doc_id for hit in result.hits]
    if retriever is None:
        raise RuntimeError("semantic retriever is required for hybrid/semantic modes")
    if mode == "hybrid":
        scores = retriever.score_all(session, index, query).scores
        result = search_hybrid(
            index,
            parsed,
            scores,
            alpha=alpha,
            ranking="bm25",
            params=params,
            page=1,
            page_size=top_k,
        )
        return [hit.doc_id for hit in result.hits]
    scores = retriever.score_all(session, index, query).scores
    ranked = sorted(
        ((doc_id, score) for doc_id, score in scores.items() if score > 0),
        key=lambda item: (-item[1], item[0]),
    )
    return [doc_id for doc_id, _ in ranked[:top_k]]


def evaluate_query(ranked: list[int], relevant: set[int]) -> dict:
    top5 = ranked[:5]
    top10 = ranked[:10]
    hits5 = len([doc_id for doc_id in top5 if doc_id in relevant])
    hits10 = len([doc_id for doc_id in top10 if doc_id in relevant])
    first_rank = next((rank for rank, doc_id in enumerate(ranked, start=1) if doc_id in relevant), None)
    return {
        "precision_at_5": hits5 / 5.0,
        "precision_at_10": hits10 / 10.0,
        "recall_at_10": hits10 / len(relevant) if relevant else 0.0,
        "reciprocal_rank": (1.0 / first_rank) if first_rank else 0.0,
        "first_relevant_rank": first_rank,
        "top_10": top10,
    }


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    return float(np.percentile(np.asarray(values, dtype=np.float64), q))


def hardware_info() -> dict:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Atlas Search ranking benchmark.")
    parser.add_argument("--corpus", type=Path, default=BENCH_DIR / "corpus.json")
    parser.add_argument("--queries", type=Path, default=BENCH_DIR / "queries.json")
    parser.add_argument("--modes", default=",".join(ALL_MODES), help="Comma-separated modes: bm25,tfidf,hybrid,semantic")
    parser.add_argument("--query-mode", choices=["and", "or"], default="or", help="Query matching mode (default or)")
    parser.add_argument("--k1", type=float, default=1.5)
    parser.add_argument("--b", type=float, default=0.75)
    parser.add_argument("--title-boost", type=float, default=2.5)
    parser.add_argument("--description-boost", type=float, default=1.5)
    parser.add_argument("--hybrid-alpha", type=float, default=0.5)
    parser.add_argument("--rounds", type=int, default=3, help="Latency rounds per query (after one warm-up round)")
    parser.add_argument("--skip-semantic", action="store_true", help="Do not load embeddings; skip semantic and hybrid modes")
    parser.add_argument("--semantic-model", default="sentence-transformers/all-MiniLM-L6-v2")
    parser.add_argument("--label", default="benchmark")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    modes = [mode.strip() for mode in args.modes.split(",") if mode.strip()]
    unknown = [mode for mode in modes if mode not in ALL_MODES]
    if unknown:
        parser.error(f"unknown mode(s): {', '.join(unknown)}")
    use_semantic = (not args.skip_semantic) and any(mode in ("hybrid", "semantic") for mode in modes)
    if args.skip_semantic:
        modes = [mode for mode in modes if mode not in ("hybrid", "semantic")]

    corpus = load_json(args.corpus)
    queries_doc = load_json(args.queries)
    docs = corpus["documents"]
    queries = queries_doc["queries"]
    url_to_id = {doc["url"]: index + 1 for index, doc in enumerate(docs)}
    id_of = {doc["id"]: url_to_id[doc["url"]] for doc in docs}

    params = RankingParams(
        k1=args.k1, b=args.b, title_boost=args.title_boost, description_boost=args.description_boost
    )

    with tempfile.TemporaryDirectory(prefix="atlas-benchmark-") as tmp:
        db_path = Path(tmp).as_posix()
        settings = Settings(
            _env_file=None,
            env="benchmark",
            database_url=f"sqlite:///{db_path}/bench.db",
            log_level="ERROR",
            allowed_domains="benchmark.atlas.invalid",
            semantic_enabled=use_semantic,
            semantic_model=args.semantic_model,
            semantic_hybrid_alpha=args.hybrid_alpha,
            bm25_k1=params.k1,
            bm25_b=params.b,
            title_boost=params.title_boost,
            description_boost=params.description_boost,
            crawler_allow_private_addresses=False,
        )
        index, indexing_stats = build_benchmark_index(docs, settings, params)

        semantic_info: dict = {"used": use_semantic}
        retriever: SemanticRetriever | None = None
        if use_semantic:
            retriever = SemanticRetriever(settings)
            status = retriever.status()
            semantic_info.update(status)

        evaluator_engine = create_db_engine(settings.database_url)
        session_factory = create_session_factory(evaluator_engine)

        results: dict[str, dict] = {}
        with session_factory() as session:
            if retriever is not None:
                # Warm the document embedding cache so latency measures query work.
                retriever.score_all(session, index, "warmup query")

            for mode in modes:
                # Warm-up round (also loads any lazy model state).
                for item in queries:
                    rank_documents(
                        mode, item["query"], index, params, retriever, session,
                        args.query_mode, args.hybrid_alpha,
                    )

                latencies: list[float] = []
                per_query: list[dict] = []
                for item in queries:
                    relevant_ids = {id_of[doc_id] for doc_id in item["relevant"]}
                    ranked: list[int] = []
                    for round_index in range(max(1, args.rounds)):
                        started = time.perf_counter()
                        ranked = rank_documents(
                            mode, item["query"], index, params, retriever, session,
                            args.query_mode, args.hybrid_alpha,
                        )
                        latencies.append((time.perf_counter() - started) * 1000.0)
                    metrics = evaluate_query(ranked, relevant_ids)
                    metrics.update(
                        {
                            "id": item["id"],
                            "query": item["query"],
                            "relevant_doc_ids": item["relevant"],
                            "ranked_doc_ids": [
                                next((doc["id"] for doc in docs if id_of[doc["id"]] == doc_id), str(doc_id))
                                for doc_id in ranked
                            ],
                        }
                    )
                    per_query.append(metrics)

                results[mode] = {
                    "precision_at_5": round(statistics.fmean(m["precision_at_5"] for m in per_query), 4),
                    "precision_at_10": round(statistics.fmean(m["precision_at_10"] for m in per_query), 4),
                    "recall_at_10": round(statistics.fmean(m["recall_at_10"] for m in per_query), 4),
                    "mrr": round(statistics.fmean(m["reciprocal_rank"] for m in per_query), 4),
                    "queries_with_hit_in_top_10": sum(
                        1 for m in per_query if m["first_relevant_rank"] is not None and m["first_relevant_rank"] <= 10
                    ),
                    "latency_ms": {
                        "avg": round(statistics.fmean(latencies), 4),
                        "p50": round(percentile(latencies, 50), 4),
                        "p95": round(percentile(latencies, 95), 4),
                        "max": round(max(latencies), 4),
                        "samples": len(latencies),
                    },
                    "per_query": per_query,
                }
        evaluator_engine.dispose()

    report = {
        "label": args.label,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "hardware": hardware_info(),
        "dataset": {
            "corpus_file": args.corpus.name,
            "queries_file": args.queries.name,
            "documents": len(docs),
            "queries": len(queries),
            "query_mode": args.query_mode,
            "judgments": "partial hand-written relevance judgments",
        },
        "parameters": {
            "k1": params.k1,
            "b": params.b,
            "title_boost": params.title_boost,
            "description_boost": params.description_boost,
            "hybrid_alpha": args.hybrid_alpha,
            "latency_rounds": args.rounds,
        },
        "indexing": indexing_stats,
        "semantic": semantic_info,
        "modes": results,
    }

    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    output = args.output or (BENCH_DIR / "results" / f"{args.label}-{timestamp}.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # ---- console summary
    print()
    print(f"Atlas Search benchmark - {len(docs)} documents, {len(queries)} queries, mode={args.query_mode}")
    print(f"Hardware: {report['hardware']['platform']} | CPUs: {report['hardware']['cpu_count']} | Python {report['hardware']['python']}")
    print(
        f"Indexing: {indexing_stats['documents']} docs in {indexing_stats['seconds']:.3f} s "
        f"= {indexing_stats['docs_per_second']:.1f} docs/s, {indexing_stats['postings']} postings, "
        f"{indexing_stats['terms']} terms"
    )
    if use_semantic:
        print(f"Semantic backend: {semantic_info.get('backend')} (neural={semantic_info.get('neural')})")
    print()
    header = f"{'mode':<10}{'P@5':>8}{'P@10':>8}{'R@10':>8}{'MRR':>8}{'hits@10':>9}{'avg ms':>9}{'p50 ms':>9}{'p95 ms':>9}"
    print(header)
    print("-" * len(header))
    for mode in modes:
        m = results[mode]
        print(
            f"{mode:<10}{m['precision_at_5']:>8.3f}{m['precision_at_10']:>8.3f}{m['recall_at_10']:>8.3f}"
            f"{m['mrr']:>8.3f}{m['queries_with_hit_in_top_10']:>6}/{len(queries):<2}"
            f"{m['latency_ms']['avg']:>9.3f}{m['latency_ms']['p50']:>9.3f}{m['latency_ms']['p95']:>9.3f}"
        )
    print()
    print(f"Results written to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
