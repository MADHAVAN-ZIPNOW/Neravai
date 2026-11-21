"""Evaluation settings, read from the environment on every use."""
import os
from dataclasses import dataclass

DIRECTIONAL_BANNER = "Directional: insufficient sample size for release decisions"


@dataclass(frozen=True)
class EvalSettings:
    top_k: int = 20  # depth of every ranked list that is scored
    bootstrap_samples: int = 1000
    bootstrap_seed: int = 7  # fixed, so the same data always gives the same intervals
    regression_drop: float = 0.03  # a metric falling by more than this is a regression
    latency_rise: float = 0.25  # p95 latency rising by more than this share is a regression ...
    latency_min_rise_ms: float = 25.0  # ... but only if it also rises by at least this many milliseconds (tiny timings are noise)
    min_questions_for_gate: int = 100  # below this every report is directional and nothing fails a build
    near_duplicate_overlap: float = 0.95
    report_dir: str = ""

    @classmethod
    def from_env(cls) -> "EvalSettings":
        data_root = os.environ.get("DATA_ROOT", "/data")
        return cls(
            top_k=int(os.environ.get("EVAL_TOP_K", 20)),
            bootstrap_samples=int(os.environ.get("EVAL_BOOTSTRAP_SAMPLES", 1000)),
            regression_drop=float(os.environ.get("EVAL_REGRESSION_DROP", 0.03)),
            latency_rise=float(os.environ.get("EVAL_LATENCY_RISE", 0.25)),
            latency_min_rise_ms=float(os.environ.get("EVAL_LATENCY_MIN_RISE_MS", 25.0)),
            min_questions_for_gate=int(os.environ.get("EVAL_MIN_QUESTIONS_FOR_GATE", 100)),
            report_dir=os.environ.get("EVAL_REPORT_DIR", os.path.join(data_root, "eval", "reports")),
        )
