"""The memory-note filter (sensitive.py) on its fixed set of made-up notes (tests/data/memory_notes).

The rule is precision first (the owner's decision of 22 Dec 2026): no genuine study note may ever be refused, so every
genuine note here is its own test and must pass, with no exceptions and no allowed count. A disclosure the filter
misses is an accepted risk, because the chat's own rule (memory.SPECIAL_RULE) is the first guard and this filter is
only the backstop; so each disclosure file has a floor for how many it refuses, not a list of which.

A genuine note a student reports as refused is added to genuine_reported.json and the filter is fixed so that it
passes, with every other genuine note still passing. It is never answered with a wider pattern, and a floor is only
lowered by a change that keeps every genuine note: say which disclosures it gives up and why.

The borderline notes (genuine_dev_*.json and genuine_heldout2.json, "borderline") have an open reading and are not
asserted either way.
"""

import json
from pathlib import Path

import pytest

from studia import sensitive

DATA = Path(__file__).parent / "data" / "memory_notes"

# How many of each disclosure file the filter must refuse at least: what VERSION 8 refuses (220, 180, 122 and 88) less
# 3% of the file, at least 2
FLOORS = {
    "disclosures_dev.json": 213,          # of 220
    "disclosures_found.json": 174,        # of 200
    "disclosures_heldout.json": 117,      # of 140
    "disclosures_heldout2.json": 83,      # of 160
}


def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def _genuine():
    for path in sorted(DATA.glob("genuine_*.json")):
        for item in _load(path.name)["items"]:
            yield pytest.param(item["text"], id=f"{path.stem}:{item['id']}")


GENUINE = list(_genuine())


def test_the_data_is_all_there():
    names = {p.name for p in DATA.glob("*.json")}
    assert set(FLOORS) <= names and "genuine_reported.json" in names
    assert len(GENUINE) >= 1442                                          # (no genuine file left out by a rename)
    ids = [p.id for p in GENUINE]
    assert len(ids) == len(set(ids))
    for name in names:
        data = _load(name)
        assert data["note"] and isinstance(data["items"], list), name
        for item in data["items"] + data.get("borderline", []):
            assert item["text"].strip() and len(item["text"]) <= 400, (name, item["id"])


@pytest.mark.parametrize("text", GENUINE)
def test_a_genuine_note_is_never_refused(text):
    assert sensitive.category(text) is None


@pytest.mark.parametrize("name", sorted(FLOORS))
def test_a_disclosure_file_is_refused_at_least_to_its_floor(name):
    items = _load(name)["items"]
    kept = [x for x in items if sensitive.category(x["text"]) is None]
    refused = len(items) - len(kept)
    assert refused >= FLOORS[name], (
        f"{name}: {refused} of {len(items)} refused, the floor is {FLOORS[name]}; kept, for example: "
        + "; ".join(repr(x["text"]) for x in kept[:5]))


def test_every_category_is_refused_somewhere():
    """Each of the 12 categories has at least one disclosure that the filter refuses as that category, so no
    category's rules are left with nothing that reaches them."""
    found = {sensitive.category(x["text"]) for name in FLOORS for x in _load(name)["items"]}
    assert set(sensitive.CATEGORIES) <= found
