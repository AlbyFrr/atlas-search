"""Search orchestration: parse, rank, fetch documents, build snippets, log analytics."""

from __future__ import annotations

import logging
import math
from dataclasses import asdict
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings
from app.indexing.text import best_snippet
from app.models import Document, IndexedTerm, SearchQueryLog
from app.schemas.search import (
    PaginationMeta,
    RankingExplanation,
    SearchResponse,
    SearchResult,
    SuggestItem,
    SuggestResponse,
    TermExplanation,
)
from app.search.bm25 import RankingParams
from app.search.engine import SearchHit, search_hybrid, search_index
from app.search.query import parse_query
from app.search.semantic import SemanticRetriever
from app.services.index_manager import IndexManager

logger = logging.getLogger(__name__)


class SearchService:
    def __init__(
        self,
        settings: Settings,
        index_manager: IndexManager,
        retriever: SemanticRetriever,
    ) -> None:
        self.settings = settings
        self.index_manager = index_manager
        self.retriever = retriever

    def ranking_params(self) -> RankingParams:
        return RankingParams(
            k1=self.settings.bm25_k1,
            b=self.settings.bm25_b,
            title_boost=self.settings.title_boost,
            description_boost=self.settings.description_boost,
        )

    # ------------------------------------------------------------------ search
    def search(
        self,
        session: Session,
        *,
        query: str,
        mode: str = "and",
        ranking: str = "bm25",
        page: int = 1,
        page_size: int | None = None,
        client_hash: str | None = None,
    ) -> SearchResponse:
        started = perf_counter()
        page_size = min(
            max(page_size or self.settings.default_page_size, 1), self.settings.max_page_size
        )
        page = max(page, 1)
        parsed = parse_query(
            query,
            mode=mode,
            max_terms=self.settings.max_query_terms,
            max_length=self.settings.max_query_length,
        )
        index = self.index_manager.get(session)
        params = self.ranking_params()
        semantic_backend: str | None = None
        warning: str | None = None
        hits: list[SearchHit] = []
        total = 0

        if ranking in ("bm25", "tfidf"):
            result = search_index(
                index, parsed, ranking=ranking, params=params, page=page, page_size=page_size
            )
            hits, total, warning = result.hits, result.total, result.warning
        elif ranking == "semantic":
            semantic = self.retriever.score_all(session, index, parsed.raw)
            semantic_backend = semantic.backend
            if parsed.is_blank:
                warning = "empty_query"
            else:
                ranked = sorted(
                    ((doc_id, score) for doc_id, score in semantic.scores.items() if score > 0),
                    key=lambda item: (-item[1], item[0]),
                )
                total = len(ranked)
                start = (page - 1) * page_size
                hits = [
                    SearchHit(
                        doc_id=doc_id,
                        score=round(score, 6),
                        semantic_score=round(score, 6),
                    )
                    for doc_id, score in ranked[start : start + page_size]
                ]
        elif ranking == "hybrid":
            semantic = self.retriever.score_all(session, index, parsed.raw)
            semantic_backend = semantic.backend
            result = search_hybrid(
                index,
                parsed,
                semantic.scores,
                alpha=self.settings.semantic_hybrid_alpha,
                ranking="bm25",
                params=params,
                page=page,
                page_size=page_size,
            )
            hits, total, warning = result.hits, result.total, result.warning
        else:  # pragma: no cover - guarded by API validation
            raise ValueError(f"Unknown ranking: {ranking}")

        documents = self._load_documents(session, [hit.doc_id for hit in hits])
        results: list[SearchResult] = []
        for hit in hits:
            document = documents.get(hit.doc_id)
            if document is None:
                continue
            source_text = document.content_text or document.description or document.title
            snippet = best_snippet(
                source_text, parsed.highlight_terms, max_chars=self.settings.snippet_length
            )
            explanation = RankingExplanation(
                algorithm=ranking,
                k1=params.k1 if ranking in ("bm25", "hybrid") else None,
                b=params.b if ranking in ("bm25", "hybrid") else None,
                title_boost=params.title_boost,
                description_boost=params.description_boost,
                phrase_bonus=hit.phrase_bonus,
                matched_phrases=hit.matched_phrases,
                semantic_score=hit.semantic_score,
                semantic_backend=semantic_backend,
                terms=[
                    TermExplanation(**asdict(contribution)) for contribution in hit.contributions
                ],
            )
            results.append(
                SearchResult(
                    id=document.id,
                    title=document.title or document.url,
                    url=document.url,
                    domain=document.domain,
                    description=document.description,
                    snippet=snippet,
                    score=round(hit.score, 6),
                    highlight_terms=parsed.highlight_terms,
                    explanation=explanation,
                    content_length=document.len_body,
                    indexed_at=document.indexed_at,
                    last_crawled_at=document.last_crawled_at,
                )
            )

        elapsed_ms = round((perf_counter() - started) * 1000, 3)
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        top_score = round(hits[0].score, 6) if hits else None

        self._log_query(
            session,
            query=parsed.raw,
            parsed_mode=parsed.mode,
            ranking=ranking,
            page=page,
            result_count=len(results),
            total_results=total,
            top_score=top_score,
            latency_ms=elapsed_ms,
            client_hash=client_hash,
        )

        pagination = PaginationMeta(
            page=page,
            page_size=page_size,
            total_results=total,
            total_pages=total_pages,
            has_previous=page > 1,
            has_next=page < total_pages,
        )
        return SearchResponse(
            query=parsed.raw,
            mode=parsed.mode,  # type: ignore[arg-type]
            ranking=ranking,  # type: ignore[arg-type]
            results=results,
            total_results=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            execution_time_ms=elapsed_ms,
            pagination=pagination,
            terms=parsed.highlight_terms,
            warning=warning,
            semantic_backend=semantic_backend,
            indexed_documents=index.doc_count,
        )

    def _load_documents(self, session: Session, doc_ids: list[int]) -> dict[int, Document]:
        if not doc_ids:
            return {}
        unique_ids = list(dict.fromkeys(doc_ids))
        rows = session.scalars(select(Document).where(Document.id.in_(unique_ids)))
        return {document.id: document for document in rows}

    def _log_query(
        self,
        session: Session,
        *,
        query: str,
        parsed_mode: str,
        ranking: str,
        page: int,
        result_count: int,
        total_results: int,
        top_score: float | None,
        latency_ms: float,
        client_hash: str | None,
    ) -> None:
        if not self.settings.analytics_enabled or not query:
            return
        try:
            session.add(
                SearchQueryLog(
                    query=query[:512],
                    mode=parsed_mode,
                    ranking=ranking,
                    page=page,
                    result_count=result_count,
                    total_results=total_results,
                    top_score=top_score,
                    latency_ms=latency_ms,
                    client_hash=client_hash,
                )
            )
            session.commit()
        except SQLAlchemyError:
            session.rollback()
            logger.exception("could not write search analytics row")

    # ----------------------------------------------------------------- suggest
    def suggest(self, session: Session, prefix: str, limit: int = 8) -> SuggestResponse:
        from app.indexing.tokenizer import STOPWORDS, analyze

        raw = (prefix or "").strip().lower()
        if not raw:
            return SuggestResponse(query=prefix or "", suggestions=[])
        parts = analyze(raw)
        if not parts and raw in STOPWORDS:
            return SuggestResponse(query=prefix, suggestions=[])
        token = parts[-1][0] if parts else raw[-60:]
        if not token or not token.replace("-", "").isalnum():
            return SuggestResponse(query=prefix, suggestions=[])
        rows = session.execute(
            select(IndexedTerm.term, IndexedTerm.df)
            .where(IndexedTerm.term >= token, IndexedTerm.term < token + "\U0010ffff")
            .order_by(IndexedTerm.df.desc(), IndexedTerm.term.asc())
            .limit(limit + 1)
        ).all()
        suggestions = [SuggestItem(term=term, df=df) for term, df in rows if term != token][:limit]
        return SuggestResponse(query=prefix, suggestions=suggestions)
