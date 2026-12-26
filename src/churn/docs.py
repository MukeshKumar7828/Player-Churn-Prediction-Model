"""Result tables for README.md and MODEL_CARD.md, generated from reports/ (research R2).

Documents hold blocks between `<!-- results:NAME -->` and `<!-- /results -->`. Every number in a
document comes from one of these blocks, so none is typed by hand.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from .errors import InputError

DOCUMENTS = ("README.md", "MODEL_CARD.md")
BLOCK = re.compile(r"(<!-- results:(\w+) -->\n).*?(<!-- /results -->)", re.S)
NAMES = {
    "constant": "Constant (base rate)",
    "rule": "Recency rule",
    "logistic": "Logistic regression",
    "boosting": "Gradient boosting",
    "mlp": "Neural network",
}


def _json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise InputError(f"cannot read {path}: run 'churn all' first") from None


def _csv(path: Path) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        raise InputError(f"cannot read {path}: run 'churn all' first") from None


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def _results(results: list[dict[str, str]], group: str) -> str:
    cells = {(r["model"], r["metric"]): r for r in results if r["group"] == group}
    present = [m for m in NAMES if (m, "pr_auc") in cells]
    rows = []
    for model in present:
        ap = cells[model, "pr_auc"]
        interval = (
            f"{float(ap['ci_low']):.3f} to {float(ap['ci_high']):.3f}" if ap["ci_low"] else "n/a"
        )
        rows.append(
            [
                NAMES[model],
                f"{float(ap['value']):.3f}",
                interval,
                f"{float(cells[model, 'roc_auc']['value']):.3f}",
                f"{float(cells[model, 'brier']['value']):.3f}",
                f"{float(cells[model, 'lift_at_10']['value']):.2f}",
            ]
        )
    first = cells[present[0], "pr_auc"]
    caption = (
        f"Simulated data: {int(first['rows']):,} rows from {int(first['players']):,} players, "
        f"base rate {float(first['base_rate']):.3f}."
    )
    header = ["Model", "PR-AUC", "95% interval", "ROC-AUC", "Brier", "Lift at top 10%"]
    return f"{caption}\n\n{_table(header, rows)}"


def _comparisons(comparisons: list[dict[str, str]]) -> str:
    wanted = [r for r in comparisons if r["metric"] == "pr_auc"]
    held = {(r["model_a"], r["model_b"]): r for r in wanted if r["group"] == "heldout_test"}

    def say(r: dict[str, str]) -> str:
        if r["verdict"] == "no clear difference":
            return "no clear difference"
        winner = r["model_a"] if r["verdict"] == "a better" else r["model_b"]
        return f"{NAMES[winner].lower()} better by {abs(float(r['difference'])):.4f}"

    rows = [
        [
            f"{NAMES[r['model_a']]} vs {NAMES[r['model_b']].lower()}",
            say(r),
            say(held[r["model_a"], r["model_b"]]),
        ]
        for r in wanted
        if r["group"] == "test"
    ]
    return _table(["PR-AUC comparison", "Test", "Held-out players"], rows)


def _base_rate(reports: Path) -> str:
    features = _json(reports / "feature_report.json")
    splits = _json(reports / "split_report.json")
    models = _json(reports / "train_report.json")["models"]
    scores = {
        name: sum(r["validation_pr_auc"] for r in seeds.values()) / len(seeds)
        for name, seeds in models.items()
        if name != "constant"
    }
    best = max(scores, key=scores.get)
    return (
        f"- Base rate (share of active players who churn, simulated): "
        f"**{features['base_rate']:.3f}** over {features['rows_total']:,} rows; "
        f"{splits['splits']['test']['churn_rate']:.3f} in the test period.\n"
        f"- Best model, chosen on validation: **{NAMES[best].lower()}** "
        f"(validation PR-AUC {scores[best]:.3f})."
    )


def _leakage(reports: Path) -> str:
    checks = _json(reports / "leakage_report.json")["checks"]
    shuffled, single = checks["shuffled_labels"], checks["suspicious_feature"]
    return (
        f"- Shuffled labels: **{shuffled['status']}**. {shuffled['detail']}.\n"
        f"- Single feature: **{single['status']}**. The strongest one, `{single['feature']}`, has "
        f"validation ROC-AUC {single['highest_auc']:.3f}."
    )


def render_blocks(reports: Path) -> dict[str, str]:
    """Every block by name, built from the reports directory."""
    reports = Path(reports)
    results = _csv(reports / "results.csv")
    return {
        "base_rate": _base_rate(reports),
        "test_results": _results(results, "test"),
        "heldout_results": _results(results, "heldout_test"),
        "comparisons": _comparisons(_csv(reports / "comparisons.csv")),
        "leakage": _leakage(reports),
    }


def apply_blocks(text: str, blocks: dict[str, str]) -> str:
    """`text` with each marked block replaced by the generated one."""

    def fill(match: re.Match) -> str:
        name = match.group(2)
        if name not in blocks:
            raise InputError(f"no block named '{name}'")
        return f"{match.group(1)}{blocks[name]}\n{match.group(3)}"

    return BLOCK.sub(fill, text)


def write_documents(reports: Path, root: Path = Path(".")) -> list[str]:
    """Refresh the blocks in every document; return the names written."""
    blocks = render_blocks(reports)
    for name in DOCUMENTS:
        path = root / name
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            raise InputError(f"cannot read {path}") from None
        if not BLOCK.search(text):
            raise InputError(f"{name} has no result block markers")
        path.write_text(apply_blocks(text, blocks), encoding="utf-8", newline="\n")
    return list(DOCUMENTS)
