"""The documents say what the reports say (feature 005, FR-002 to FR-007), and the clone check."""

import re
import shutil
import sys
from pathlib import Path

import pytest

from churn.docs import DOCUMENTS, apply_blocks, render_blocks
from churn.errors import InputError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from compare_reports import differences  # noqa: E402

BLOCK = re.compile(r"<!-- results:(\w+) -->.*?<!-- /results -->", re.S)
CODE = re.compile(r"```.*?```|`[^`]*`", re.S)
SECTIONS = {
    "README.md": (
        "Problem", "Definition of churn", "Results", "Leakage checks", "Limits", "Reproduce",
    ),
    "MODEL_CARD.md": ("Intended use", "Not for", "Data", "Metrics", "Limits"),
}  # fmt: skip


@pytest.mark.parametrize("name", DOCUMENTS)
def test_result_blocks_match_the_reports(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert apply_blocks(text, render_blocks(ROOT / "reports")) == text, "run 'churn docs'"
    assert BLOCK.search(text), "no result blocks"


@pytest.mark.parametrize("name", DOCUMENTS)
def test_no_hand_typed_decimal_numbers(name):
    text = CODE.sub("", BLOCK.sub("", (ROOT / name).read_text(encoding="utf-8")))
    assert re.findall(r"\d+\.\d+", text) == []


@pytest.mark.parametrize("name", DOCUMENTS)
def test_required_sections_and_simulated_label(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    for section in SECTIONS[name]:
        assert re.search(rf"^## {section}", text, re.M), section
    assert "simulated" in text[:600].lower()


def test_data_record_is_complete():
    from churn.gate import check_licence

    assert check_licence(ROOT / "DATA.md").ok
    assert "Data origin: simulated" in (ROOT / "DATA.md").read_text(encoding="utf-8")


def test_missing_report_or_marker_fails(tmp_path):
    with pytest.raises(InputError, match="cannot read"):
        render_blocks(tmp_path)
    with pytest.raises(InputError, match="no block named"):
        apply_blocks("<!-- results:nope -->\n<!-- /results -->", {})


def test_compare_reports(tmp_path):
    for name in ("results.csv", "comparisons.csv"):
        shutil.copy(ROOT / "reports" / name, tmp_path / name)
    assert differences(ROOT / "reports", tmp_path) == []
    path = tmp_path / "results.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    cells = lines[1].split(",")
    cells[3] = f"{float(cells[3]) + 0.01:.6f}"
    path.write_text("\n".join([lines[0], ",".join(cells), *lines[2:]]) + "\n", encoding="utf-8")
    assert len(differences(ROOT / "reports", tmp_path)) == 1
