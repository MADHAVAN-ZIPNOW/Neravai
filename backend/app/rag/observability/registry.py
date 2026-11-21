"""A small metrics registry with BOUNDED labels: counters, histograms and gauges, in process, exportable as JSON and Prometheus text.

Every label of every metric has a fixed set of allowed values declared with the metric (statuses, refusal codes, stage names, the configured
model name...). A value outside that set is recorded as "other" and counted in `rag_metric_label_rejections_total`, so the number of series
can never grow with user ids, document ids, trace ids or text, and the tests require the rejection count to stay 0.
"""
import math
import threading
from typing import Dict, FrozenSet, Iterable, List, Mapping, Optional, Tuple

OTHER = "other"
MS_BUCKETS = (5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10_000, 20_000, 40_000, 80_000, 160_000)
TOKEN_BUCKETS = (64, 128, 256, 512, 1024, 2048, 3072, 4096, 8192)


class Family:
    def __init__(self, name: str, kind: str, help_text: str, labels: Mapping[str, Iterable[str]], buckets: Tuple[float, ...] = ()) -> None:
        self.name, self.kind, self.help, self.buckets = name, kind, help_text, tuple(buckets)
        self.label_names: Tuple[str, ...] = tuple(labels)
        self.allowed: Dict[str, FrozenSet[str]] = {k: frozenset(str(v) for v in values) | {OTHER} for k, values in labels.items()}
        self.series: Dict[Tuple[str, ...], list] = {}

    def max_series(self) -> int:
        return math.prod(len(v) for v in self.allowed.values()) if self.allowed else 1

    def allow(self, label: str, values: Iterable[str]) -> None:
        self.allowed[label] = self.allowed[label] | frozenset(str(v) for v in values)


class Registry:
    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self.families: Dict[str, Family] = {}
        self.rejections = 0
        self._lock = threading.Lock()

    def define(self, name: str, kind: str, help_text: str, labels: Optional[Mapping[str, Iterable[str]]] = None,
               buckets: Tuple[float, ...] = ()) -> Family:
        family = Family(name, kind, help_text, labels or {}, buckets if kind == "histogram" else ())
        self.families[name] = family
        return family

    def _key(self, family: Family, labels: Mapping[str, object]) -> Tuple[str, ...]:
        values = []
        for label in family.label_names:
            value = str(labels[label]) if label in labels else None
            if value is None or value not in family.allowed[label]:
                self.rejections += 1  # a missing label or a value outside the declared set
                value = OTHER
            values.append(value)
        unknown = set(labels) - set(family.label_names)
        self.rejections += len(unknown)
        return tuple(values)

    def inc(self, name: str, amount: float = 1, **labels: object) -> None:
        if not self.enabled or amount == 0:
            return
        with self._lock:
            family = self.families[name]
            key = self._key(family, labels)
            family.series[key] = [family.series.get(key, [0])[0] + amount]

    def set(self, name: str, value: float, **labels: object) -> None:
        if not self.enabled:
            return
        with self._lock:
            family = self.families[name]
            family.series[self._key(family, labels)] = [value]

    def observe(self, name: str, value: float, **labels: object) -> None:
        if not self.enabled:
            return
        with self._lock:
            family = self.families[name]
            key = self._key(family, labels)
            state = family.series.get(key) or [0, 0.0] + [0] * len(family.buckets)
            state[0] += 1
            state[1] += value
            for index, bound in enumerate(family.buckets):
                if value <= bound:
                    state[2 + index] += 1
            family.series[key] = state

    def value(self, name: str, **labels: object) -> float:
        """A counter or gauge value (histograms: the observation count). For tests and the JSON view."""
        family = self.families[name]
        key = tuple(str(labels.get(label, OTHER)) for label in family.label_names)
        state = family.series.get(key)
        return state[0] if state else 0

    def total(self, name: str) -> float:
        return sum(state[0] for state in self.families[name].series.values())

    def series_count(self) -> int:
        return sum(len(f.series) for f in self.families.values())

    def reset(self) -> None:
        with self._lock:
            for family in self.families.values():
                family.series.clear()
            self.rejections = 0

    def snapshot(self) -> Dict[str, dict]:
        with self._lock:
            out: Dict[str, dict] = {}
            for family in self.families.values():
                series = []
                for key, state in sorted(family.series.items()):
                    labels = dict(zip(family.label_names, key))
                    if family.kind == "histogram":
                        series.append({"labels": labels, "count": state[0], "sum": round(state[1], 3)})
                    else:
                        series.append({"labels": labels, "value": state[0]})
                out[family.name] = {"type": family.kind, "help": family.help, "series": series}
            out["rag_metric_label_rejections_total"] = {"type": "counter", "help": "label values outside the allowed set",
                                                        "series": [{"labels": {}, "value": self.rejections}]}
            return out

    def prometheus(self) -> str:
        """Prometheus text exposition (version 0.0.4)."""
        lines: List[str] = []
        with self._lock:
            for family in self.families.values():
                kind = "histogram" if family.kind == "histogram" else family.kind
                lines += [f"# HELP {family.name} {family.help}", f"# TYPE {family.name} {kind}"]
                for key, state in sorted(family.series.items()):
                    labels = dict(zip(family.label_names, key))
                    if family.kind == "histogram":
                        for index, bound in enumerate(family.buckets):
                            lines.append(f"{family.name}_bucket{_labels({**labels, 'le': str(bound)})} {state[2 + index]}")
                        lines.append(f"{family.name}_bucket{_labels({**labels, 'le': '+Inf'})} {state[0]}")
                        lines.append(f"{family.name}_sum{_labels(labels)} {round(state[1], 3)}")
                        lines.append(f"{family.name}_count{_labels(labels)} {state[0]}")
                    else:
                        lines.append(f"{family.name}{_labels(labels)} {state[0]}")
            lines += ["# HELP rag_metric_label_rejections_total label values outside the allowed set",
                      "# TYPE rag_metric_label_rejections_total counter", f"rag_metric_label_rejections_total {self.rejections}"]
        return "\n".join(lines) + "\n"


def _labels(labels: Mapping[str, str]) -> str:
    if not labels:
        return ""
    return "{" + ",".join(f'{k}="{v}"' for k, v in labels.items()) + "}"
