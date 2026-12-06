"""EVAL-LARGE: the frozen set of 60 simulated situations (``scripts/large_scenarios.py``), offline.

The fingerprint below was written down in the commit that added the set, before any model ran on it. A change
to a line, a type label or an item fails ``test_the_set_is_the_frozen_one``: raise ``VERSION`` and explain the
change in the PR instead of editing the constant to match.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import large_scenarios as ls  # noqa: E402
from cavat.config import REPO_ROOT  # noqa: E402
from cavat.modules.assessment.math_checker import check_answer  # noqa: E402
from cavat.modules.content.chapter_package import load_chapter  # noqa: E402
from cavat.modules.teaching.conductor import clean  # noqa: E402
from eval_hard_students import SCENARIOS as OLD_ROLES  # noqa: E402

FROZEN_VERSION = "large-scenarios/1.0"
FROZEN_SHA256 = "661a9994abf6d105e9c229890c9ec9f248abd15112703eff48e4d5f94c24fb19"

DECIMALS = load_chapter(REPO_ROOT / "docs/pedagogy/math-g5/chuong-so-thap-phan/chapter.yaml")


def test_the_set_is_the_frozen_one():
    assert ls.VERSION == FROZEN_VERSION
    assert ls.fingerprint() == FROZEN_SHA256


def test_sixty_scenarios_of_one_or_two_turns_in_order():
    assert [s.sid for s in ls.SCENARIOS] == [f"S{n:02d}" for n in range(1, 61)]
    assert all(1 <= len(s.turns) <= 2 for s in ls.SCENARIOS)
    assert sum(len(s.turns) for s in ls.SCENARIOS) == 117
    assert all(t.said.strip() and len(t.said) <= 80 for s in ls.SCENARIOS for t in s.turns)


def test_the_eight_kinds_are_spread_evenly():
    counts = ls.turn_counts()
    assert set(counts) == set(ls.TYPES)
    for code in ("T1", "T2", "T3", "T4", "T5", "T6", "T8"):
        assert 12 <= counts[code] <= 15, (code, counts[code])
    assert sum(counts[c] for c in ("T7", "T7b", "T7c")) >= 25  # the three halves of T7
    assert min(counts.values()) >= 7


def test_at_least_four_items_of_both_chapters():
    used = {s.item_id for s in ls.SCENARIOS}
    assert used == set(ls.ITEMS)  # no item listed and unused, none used and unlisted
    assert len(used) >= 4
    assert {ls.ITEMS[i] for i in used} == {"DEC", "AREA"}
    assert Counter(ls.ITEMS[s.item_id] for s in ls.SCENARIOS).most_common()[-1][1] >= 20


def test_no_line_is_one_of_the_sixteen_old_roles():
    old = {said.strip().casefold() for _, _, messages in OLD_ROLES for said in messages}
    new = [t.said.strip().casefold() for s in ls.SCENARIOS for t in s.turns]
    assert not [line for line in new if line in old]
    assert len(set(new)) == len(new)  # and no line twice in this set


@pytest.mark.parametrize("scenario", [s for s in ls.SCENARIOS if s.chapter_key == "DEC"], ids=lambda s: s.sid)
def test_the_checker_reads_each_decimal_line_as_its_label_says(scenario):
    """Types of answers are what the deterministic checker says, before any model is asked (AREA items are the
    teacher's published plan, not in the repo: the same check runs in ``eval_large_manual.py --check``)."""
    item = DECIMALS.item(scenario.item_id)
    package = DECIMALS.lesson_of(scenario.item_id)
    for k, turn in enumerate(scenario.turns):
        outcome = check_answer(item, clean(turn.said).text, package).outcome.value
        if turn.type in ("T5", "T6"):
            assert outcome == "WRONG", (scenario.sid, turn, outcome)
        elif turn.type == "T7" or (k == 0 and turn.type in ("T7b", "T7c")):
            assert outcome == "CORRECT", (scenario.sid, turn, outcome)
        elif turn.type in ("T1", "T2", "T3", "T4", "T8"):
            assert outcome != "CORRECT", (scenario.sid, turn, outcome)
