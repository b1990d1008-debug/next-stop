"""人群种子的完整性与数据边界，不调用模型或地图。"""

import json
from pathlib import Path
import re

import pytest


ROOT = Path(__file__).resolve().parents[2]
PERSONAS = json.loads((ROOT / "seed/personas.json").read_text(encoding="utf-8"))


def test_personas_count_and_unique_ids():
    assert len(PERSONAS) == 8
    assert len({p["id"] for p in PERSONAS}) == 8
    assert all(isinstance(p["id"], str) and p["id"].strip() for p in PERSONAS)


@pytest.mark.parametrize("persona", PERSONAS, ids=lambda p: p["id"])
def test_persona_fields_ranges_and_honest_descriptions(persona):
    for field in ("emoji", "title", "subtitle", "who", "plan"):
        assert isinstance(persona[field], str) and persona[field].strip()
    assert type(persona["people"]) is int and 1 <= persona["people"] <= 12
    assert type(persona["budget"]) is int and 50 <= persona["budget"] <= 2000
    assert re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", persona["start_time"])
    for field in ("plan", "subtitle"):
        assert not any(word in persona[field] for word in ("包间", "适合多人", "不用排队"))


def test_personas_seed_matches_spec_verbatim():
    spec = (ROOT / "docs/SPEC-v2.md").read_text(encoding="utf-8")
    section = spec.split("#### 15.1.1 ", 1)[1]
    raw = section.split("```json\n", 1)[1].split("\n```", 1)[0]
    assert (ROOT / "seed/personas.json").read_text(encoding="utf-8") == raw + "\n"
