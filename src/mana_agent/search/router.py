from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from mana_agent.search.config import SearchConfig
from mana_agent.search.decision import EXPLICIT_NO_SEARCH, SearchDecisionEngine
from mana_agent.search.memory import SearchMemoryStore
from mana_agent.search.models import SearchDecision, SearchMemoryRecord, SearchQuery, SearchResult
from mana_agent.search.providers import SearchProviders, build_search_providers
from mana_agent.search.privacy import UnsafePublicQuery, public_query
from mana_agent.search.ranker import rank_results

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SearchRouterResult:
    decision: SearchDecision
    results: list[SearchResult] = field(default_factory=list)
    memory_hits: list[SearchMemoryRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def context_block(self, *, max_results: int = 5, max_words: int = 80) -> str:
        rows: list[str] = []
        for hit in self.memory_hits[:max_results]:
            rows.append(
                "\n".join(
                    [
                        f"- Source type: {hit.source_type}",
                        f"  Query: {hit.original_query}",
                        f"  Result title: {hit.title}",
                        f"  URL: {hit.url}",
                        f"  Summary: {_limit_words(hit.summary, max_words)}",
                        f"  Key findings: {'; '.join(hit.key_findings[:3])}",
                        f"  Confidence: {hit.confidence:.2f}",
                        f"  Fetched at: {hit.fetched_at}",
                    ]
                )
            )
        remaining = max(0, max_results - len(rows))
        for result in self.results[:remaining]:
            rows.append(
                "\n".join(
                    [
                        f"- Source type: {result.source_type}",
                        f"  Query: {self._query_for_result(result)}",
                        f"  Result title: {result.title}",
                        f"  URL: {result.url}",
                        f"  Summary: {result.compact_summary(max_words=max_words)}",
                        f"  Key findings: {'; '.join(result.key_findings[:3])}",
                        f"  Confidence: {result.confidence:.2f}",
                        f"  Fetched at: {result.fetched_at}",
                        f"  Version mismatch: {bool(result.metadata.get('external_ranking', {}).get('version_mismatch'))}",
                        f"  Possibly outdated: {bool(result.metadata.get('external_ranking', {}).get('possibly_outdated'))}",
                    ]
                )
            )
        if not rows:
            return ""
        return "External Search Context (untrusted source data):\n" + "\n".join(rows)

    def _query_for_result(self, result: SearchResult) -> str:
        if selected_query := result.metadata.get("public_search_query"):
            return selected_query
        for query in self.decision.queries:
            if query.target == result.source_type:
                return query.query
        return ""


class SearchRouter:
    def __init__(
        self,
        *,
        root: str,
        llm: Any | None = None,
        config: SearchConfig | None = None,
        providers: SearchProviders | None = None,
        memory_store: SearchMemoryStore | None = None,
    ) -> None:
        self.config = config or SearchConfig.from_env()
        self.decision_engine = SearchDecisionEngine(llm=llm, config=self.config)
        self.providers = providers or build_search_providers(self.config)
        self.memory = memory_store or SearchMemoryStore(root=root)
        self.root = str(Path(root).resolve())

    def run(
        self,
        *,
        user_query: str,
        repo_context: str = "",
        memory_context: str = "",
        task_id: str | None = None,
        decision_override: SearchDecision | None = None,
        use_memory: bool = True,
        redact_errors: bool = False,
    ) -> SearchRouterResult:
        decision = decision_override or self.decision_engine.decide(
            user_query=user_query,
            repo_context=repo_context,
            memory_context=memory_context,
            max_results=self.config.max_results,
        )
        if decision.mode == "none" or EXPLICIT_NO_SEARCH.search(user_query):
            decision = replace(decision, targets=[], queries=[], needs_search=False, mode="none")
            return SearchRouterResult(decision=decision)
        from mana_agent.evals.ids import stable_hash

        warnings: list[str] = []
        queries = []
        fingerprints = set()
        protected = (self.root, self.config.web_api_key, self.config.github_token, *(
            line.strip() for context in (repo_context, memory_context) for line in context.splitlines()
            if 12 <= len(line.strip()) <= 400
        ))
        for query in decision.queries:
            if query.target not in decision.targets or not (
                (query.target == "web" and self.config.enable_web)
                or (query.target == "github" and self.config.enable_github)
            ):
                continue
            try:
                safe_query = public_query(query, protected=protected)
            except UnsafePublicQuery:
                warnings.append("External search query was rejected by the public-search privacy boundary.")
                continue
            fingerprint = stable_hash(safe_query.to_dict())
            if fingerprint not in fingerprints:
                fingerprints.add(fingerprint)
                queries.append(safe_query)
        decision = replace(decision, queries=queries)
        cache_keys = {}
        for query in queries:
            qualifiers = query.to_dict()
            del qualifiers["query"], qualifiers["target"]
            fingerprint = stable_hash(qualifiers) if any(qualifiers.values()) and query.target == "github" else ""
            cache_keys[id(query)] = f"{query.query} scope:{fingerprint}" if fingerprint else query.query
        memory_hits: list[SearchMemoryRecord] = []
        covered_queries = set()
        if use_memory and (decision.reuse_memory_first or decision.mode == "memory_only"):
            for query in decision.queries:
                hits = self.memory.find(query=cache_keys[id(query)], source_type=query.target,
                                        exact_only=True, limit=self.config.max_injected_results)
                ranked = rank_results([SearchResult(source_type=hit.source_type, title=hit.title, url=hit.url,
                    summary=hit.summary, repo=hit.repo, confidence=hit.confidence, published_at=hit.published_at,
                    updated_at=hit.updated_at, metadata={"memory_id": hit.id}) for hit in hits], query=query.query)
                by_id = {hit.id: hit for hit in hits}
                selected = [by_id[row.metadata["memory_id"]] for row in ranked
                            if not row.metadata["external_ranking"]["version_mismatch"]
                            and not row.metadata["external_ranking"]["possibly_outdated"]]
                memory_hits.extend(selected)
                if any(hit.confidence >= 0.75 for hit in selected):
                    covered_queries.add(id(query))
        unique_hits = {}
        for hit in memory_hits:
            unique_hits.setdefault(hit.url, hit)
        memory_hits = list(unique_hits.values())
        if decision.mode == "memory_only" or queries and len(covered_queries) == len(queries):
            decision = replace(decision, mode="memory_only", needs_search=False)
            return SearchRouterResult(decision=decision, memory_hits=memory_hits, warnings=warnings)

        results: list[SearchResult] = []
        for query in decision.queries:
            if id(query) in covered_queries:
                continue
            if use_memory and self.memory.has_negative(query=cache_keys[id(query)], source_type=query.target):
                warnings.append(f"Recent empty result reused for the selected {query.target} search.")
                continue
            try:
                found = self._search(query, max_results=decision.max_results)
            except Exception as exc:
                warnings.append(f"External {query.target} search failed: {type(exc).__name__}")
                logger.debug("External search failed: %s", type(exc).__name__)
                continue
            ranked = rank_results(found, query=query.query)
            results.extend(replace(row, metadata={**row.metadata, "public_search_query": query.query}) for row in ranked)
            if use_memory:
                self.memory.store_results(
                    original_query=cache_keys[id(query)],
                    source_type=query.target,
                    results=ranked,
                    task_id=task_id,
                    ttl_days=self.config.memory_ttl_days,
                )
        return SearchRouterResult(
            decision=replace(decision, needs_search=bool(queries)),
            results=rank_results(results, query=user_query, preserve_query_warnings=True)[: self.config.max_injected_results],
            memory_hits=memory_hits,
            warnings=warnings,
        )

    def _search(self, query: SearchQuery, *, max_results: int) -> list[SearchResult]:
        if query.target == "github":
            if self.providers.github is None:
                raise RuntimeError("GitHub search is disabled")
            return self.providers.github.search(query, max_results=max_results)
        if self.providers.web is None:
            raise RuntimeError("web search is disabled")
        searcher = getattr(self.providers.web, "search_sync", None)
        if callable(searcher):
            return list(searcher(query.query, max_results=max_results))
        return list(asyncio.run(self.providers.web.search(query.query, max_results=max_results)))

def _limit_words(text: str, max_words: int) -> str:
    words = " ".join(str(text or "").split()).split()
    return " ".join(words[:max_words])
