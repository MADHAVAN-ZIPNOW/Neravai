"""python -m app.rag.quality.eval --admin-url postgresql://user:pw@host:5432/postgres [--embedder hash|e5] [--model simulated|gemma]
                                  [--configs baseline,diversity,...] [--out ../docs/reports/retrieval-quality]

Creates its own throwaway database on that server, loads the invented corpus, runs every scenario per configuration and writes
<out>.md and <out>.json. Never point --admin-url at the live server."""
import argparse
from pathlib import Path

from app.rag.quality.eval import report, runner


def main() -> None:
    parser = argparse.ArgumentParser(description="A5 retrieval-quality evaluation on the invented corpus")
    parser.add_argument("--admin-url", required=True)
    parser.add_argument("--embedder", choices=("hash", "e5"), default="hash")
    parser.add_argument("--model", choices=("simulated", "gemma"), default="simulated")
    parser.add_argument("--configs", default="")
    parser.add_argument("--out", default="../docs/reports/retrieval-quality")
    args = parser.parse_args()
    factory = None
    if args.model == "gemma":
        from app.rag.generation.ollama_llm import OllamaLlm
        factory = OllamaLlm
    configs = [c for c in args.configs.split(",") if c] or None
    result = runner.run(args.admin_url, args.embedder, args.model, configs, llm_factory=factory, service_hook=runner.default_hook)
    report.write(report.build(result), Path(args.out))
    print(f"wrote {args.out}.md and .json")


if __name__ == "__main__":
    main()
