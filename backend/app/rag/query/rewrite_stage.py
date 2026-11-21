"""Pipeline stage: the extra retrieval queries. The original question is never replaced; everything here is ADDED as further queries.

1. deterministic rewrite (on by default): rewrite.safe_rule_rewrite;
2. model rewrite and translation (off by default, RAG_QI_LLM_ENABLED / RAG_QI_TRANSLATE_ENABLED);
3. multi-query (off by default, RAG_QI_MULTI_QUERY_ENABLED): multi_query.generate.
Every suggestion passes safety.query_problem or is dropped (counted, never logged). Each query later runs with the caller's filters and
AccessScope like the original (planner.py).
"""
from typing import Optional

from app.rag.models import RagContext
from app.rag.query.llm import QueryModel
from app.rag.query.multi_query import generate_queries
from app.rag.query.rewrite import safe_rule_rewrite
from app.rag.query.safety import accept_queries as accept
from app.rag.settings import RagSettings

TRANSLATE_TO = {"tamil": "english", "english": "tamil", "mixed": "tamil"}


class RewriteStage:
    name = "rewrite"
    required = False  # if anything here fails, the original question alone is searched

    def __init__(self, settings: RagSettings, model: Optional[QueryModel] = None) -> None:
        self.settings, self.model = settings, model

    def enabled(self, settings: RagSettings) -> bool:
        qs = settings.query
        return qs.rewrite_enabled or qs.llm_enabled or qs.multi_query_enabled

    def run(self, ctx: RagContext) -> RagContext:
        if ctx.analysis is None:
            return ctx  # understanding is off: no rewriting either
        qs, question, analysis, usage = self.settings.query, ctx.request.question, ctx.analysis, ctx.usage
        rewrite = safe_rule_rewrite(question) if qs.rewrite_enabled else None
        method, rejected, extras = ("rules" if rewrite else "none"), 0, []
        prompt = (None, None)
        if self.model is not None and qs.llm_enabled:
            prompt = self.model.prompt_id
            suggested, usage, _ = self.model.suggest(ctx.but(usage=usage), "rewrite", analysis.language, 1)
            kept, bad = accept(question, suggested, True, [rewrite] if rewrite else [])
            rejected += bad
            if kept and rewrite is None:
                rewrite, method = kept.pop(0), "model"
            extras += kept
            if qs.translate_enabled and analysis.language in TRANSLATE_TO:
                suggested, usage, _ = self.model.suggest(ctx.but(usage=usage), "translate", TRANSLATE_TO[analysis.language], 1)
                kept, bad = accept(question, suggested, True, [rewrite or ""] + extras)
                rejected, extras = rejected + bad, extras + kept
        if qs.multi_query_enabled:
            more, usage, bad = generate_queries(ctx.but(usage=usage), self.settings, self.model, [rewrite or ""] + extras)
            rejected, extras = rejected + bad, extras + more
        analysis = analysis.model_copy(update={"rewrite": rewrite, "rewrite_method": method, "rewrites_rejected": rejected,
                                               "extra_queries": tuple(extras), "prompt_version": prompt[0], "prompt_hash": prompt[1]})
        return ctx.but(analysis=analysis, usage=usage)

    def describe(self, ctx: RagContext) -> str:
        a = ctx.analysis
        if a is None:
            return "-"
        prompt = f"{a.prompt_version}:{a.prompt_hash}" if a.prompt_version else "-"
        return f"rewrite={a.rewrite_method} extra={len(a.extra_queries)} rejected={a.rewrites_rejected} prompt={prompt}"
