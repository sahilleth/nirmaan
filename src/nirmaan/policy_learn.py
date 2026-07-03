"""Train and apply a lightweight policy model from event traces."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nirmaan.policy import PolicyHints, load_events

MODEL_PATH = Path(".nirmaan/policy_model.json")


@dataclass
class TrainingExample:
    features: list[float]
    label_compact: float
    label_delegate: float
    label_caution: float


@dataclass
class PolicyModel:
    weights_compact: list[float] = field(default_factory=list)
    weights_delegate: list[float] = field(default_factory=list)
    weights_caution: list[float] = field(default_factory=list)
    bias_compact: float = 0.0
    bias_delegate: float = 0.0
    bias_caution: float = 0.0
    feature_names: list[str] = field(default_factory=list)
    samples: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "weights_compact": self.weights_compact,
            "weights_delegate": self.weights_delegate,
            "weights_caution": self.weights_caution,
            "bias_compact": self.bias_compact,
            "bias_delegate": self.bias_delegate,
            "bias_caution": self.bias_caution,
            "feature_names": self.feature_names,
            "samples": self.samples,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PolicyModel:
        return cls(
            weights_compact=[float(x) for x in data.get("weights_compact", [])],
            weights_delegate=[float(x) for x in data.get("weights_delegate", [])],
            weights_caution=[float(x) for x in data.get("weights_caution", [])],
            bias_compact=float(data.get("bias_compact", 0)),
            bias_delegate=float(data.get("bias_delegate", 0)),
            bias_caution=float(data.get("bias_caution", 0)),
            feature_names=[str(x) for x in data.get("feature_names", [])],
            samples=int(data.get("samples", 0)),
        )

    def save(self, workspace: Path) -> Path:
        path = workspace / MODEL_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, workspace: Path) -> PolicyModel | None:
        path = workspace / MODEL_PATH
        if not path.is_file():
            return None
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError, ValueError):
            return None


FEATURE_NAMES = [
    "tool_calls",
    "tool_errors",
    "turn_count",
    "compact_events",
    "tokens_approx",
    "subagent_events",
]


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1 / (1 + z)
    z = math.exp(x)
    return z / (1 + z)


def _dot(weights: list[float], features: list[float], bias: float) -> float:
    total = bias
    for w, f in zip(weights, features, strict=False):
        total += w * f
    return total


def extract_features(events: list[dict[str, Any]]) -> list[float]:
    tool_calls = sum(1 for e in events if e.get("kind") == "tool_call")
    tool_errors = sum(
        1
        for e in events
        if e.get("kind") == "tool_result"
        and str(e.get("data", {}).get("preview", "")).startswith("Error")
    )
    turn_count = sum(1 for e in events if e.get("kind") == "turn_start")
    compact_events = sum(1 for e in events if e.get("kind") == "compact")
    subagent_events = sum(1 for e in events if str(e.get("kind", "")).startswith("subagent"))
    tokens = sum(
        int(e.get("data", {}).get("tokens", 0) or 0)
        for e in events
        if e.get("kind") == "turn_end"
    )
    return [
        float(tool_calls),
        float(tool_errors),
        float(turn_count),
        float(compact_events),
        float(tokens) / 1000.0,
        float(subagent_events),
    ]


def _labels_from_events(events: list[dict[str, Any]]) -> tuple[float, float, float]:
    feats = extract_features(events)
    tool_calls, tool_errors, turn_count, compact_events, tokens_k, _ = feats
    error_rate = tool_errors / tool_calls if tool_calls else 0.0
    label_compact = 1.0 if (turn_count >= 5 or tokens_k >= 8 or compact_events >= 1) else 0.0
    label_delegate = 1.0 if (tool_calls >= 10 and compact_events == 0) else 0.0
    label_caution = 1.0 if error_rate >= 0.2 else 0.0
    return label_compact, label_delegate, label_caution


def _train_logistic(
    examples: list[TrainingExample],
    label_attr: str,
    *,
    epochs: int = 200,
    lr: float = 0.05,
) -> tuple[list[float], float]:
    if not examples:
        return [], 0.0
    dim = len(examples[0].features)
    weights = [0.0] * dim
    bias = 0.0
    for _ in range(epochs):
        for ex in examples:
            y = getattr(ex, label_attr)
            pred = _sigmoid(_dot(weights, ex.features, bias))
            err = pred - y
            for i in range(dim):
                weights[i] -= lr * err * ex.features[i]
            bias -= lr * err
    return weights, bias


def collect_training_data(workspace: Path) -> list[TrainingExample]:
    examples: list[TrainingExample] = []
    sessions_dir = workspace / ".nirmaan" / "sessions"
    for events_path in sessions_dir.glob("**/events.jsonl"):
        events = load_events(events_path)
        if len(events) < 3:
            continue
        features = extract_features(events)
        lc, ld, lca = _labels_from_events(events)
        examples.append(
            TrainingExample(
                features=features,
                label_compact=lc,
                label_delegate=ld,
                label_caution=lca,
            )
        )
    return examples


def train_policy(workspace: Path) -> PolicyModel:
    examples = collect_training_data(workspace)
    if not examples:
        raise ValueError("No training data — run some sessions to produce events.jsonl")

    wc, bc = _train_logistic(examples, "label_compact")
    wd, bd = _train_logistic(examples, "label_delegate")
    wca, bca = _train_logistic(examples, "label_caution")

    model = PolicyModel(
        weights_compact=wc,
        weights_delegate=wd,
        weights_caution=wca,
        bias_compact=bc,
        bias_delegate=bd,
        bias_caution=bca,
        feature_names=list(FEATURE_NAMES),
        samples=len(examples),
    )
    model.save(workspace)
    return model


def predict_hints(model: PolicyModel, events: list[dict[str, Any]]) -> PolicyHints:
    features = extract_features(events)
    p_compact = _sigmoid(_dot(model.weights_compact, features, model.bias_compact))
    p_delegate = _sigmoid(_dot(model.weights_delegate, features, model.bias_delegate))
    p_caution = _sigmoid(_dot(model.weights_caution, features, model.bias_caution))
    return PolicyHints(
        suggest_compact=p_compact >= 0.5,
        suggest_delegate=p_delegate >= 0.5,
        suggest_approve_caution=p_caution >= 0.5,
        tool_error_rate=features[1] / features[0] if features[0] else 0.0,
        compaction_count=int(features[3]),
        notes=[
            f"learned p_compact={p_compact:.2f}",
            f"p_delegate={p_delegate:.2f}",
            f"p_caution={p_caution:.2f}",
            f"samples_trained={model.samples}",
        ],
    )
