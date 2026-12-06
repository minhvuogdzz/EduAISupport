"""EVAL-LARGE: the frozen set of simulated situations (``scripts/large_scenarios.py``, v2.0), offline.

The fingerprint below was written down in the commit that froze the set, before any model ran on it. A change
to a line, a kind, a wave or an item fails ``test_the_set_is_the_frozen_one``: raise ``VERSION`` and explain
the change in the PR instead of editing the constant to match.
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

FROZEN_VERSION = "large-scenarios/2.0"
FROZEN_SHA256 = "0bfaa8aeac98ca4269a125efc759db000f67e7d9e740ef974cbd97ed58ff2b3d"

DECIMALS = load_chapter(REPO_ROOT / "docs/pedagogy/math-g5/chuong-so-thap-phan/chapter.yaml")
_OUTCOME = {"C": "CORRECT", "W": "WRONG", "P": "PARTIAL"}


def test_the_set_is_the_frozen_one():
    assert ls.VERSION == FROZEN_VERSION
    assert ls.fingerprint() == FROZEN_SHA256


def test_scenarios_are_numbered_in_order_with_one_or_two_turns():
    assert [s.sid for s in ls.SCENARIOS] == [f"S{n:03d}" for n in range(1, len(ls.SCENARIOS) + 1)]
    assert 100 <= len(ls.SCENARIOS) <= 120
    assert all(1 <= len(s.turns) <= 2 for s in ls.SCENARIOS)
    assert all(s.wave in (1, 2) for s in ls.SCENARIOS)
    assert all(t.said.strip() and len(t.said) <= 90 for s in ls.SCENARIOS for t in s.turns)
    assert all(
        t.kind in ls.KINDS and ls.KINDS[t.kind].type in ls.TYPES for s in ls.SCENARIOS for t in s.turns
    )
    assert all(t.expect in ("", "C", "W", "P", "N") for s in ls.SCENARIOS for t in s.turns)


def test_wave_one_is_a_pass_over_every_kind_and_type():
    wave1 = [s for s in ls.SCENARIOS if s.wave == 1]
    assert 55 <= len(wave1) <= 70
    kinds = Counter(t.kind for s in wave1 for t in s.turns)
    assert set(kinds) == set(ls.KINDS), set(ls.KINDS) - set(kinds)
    types = Counter(t.type for s in wave1 for t in s.turns)
    assert set(types) == set(ls.TYPES) and min(types.values()) >= 2
    # and both chapters, every lesson
    assert {s.lesson for s in wave1} == set(ls.LESSONS)


def test_each_of_the_eight_first_types_has_about_ten_scenarios():
    counts = ls.scenarios_with_type()
    assert set(counts) == set(ls.TYPES)
    for code in ("T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"):
        assert counts[code] >= 9, (code, counts[code])
    assert min(counts.values()) >= 4, counts  # T9..T15 each in at least four scenarios


def test_every_kind_is_in_every_lesson():
    """The coverage matrix kind x lesson has no empty cell: if one has to be left empty, name it here."""
    cov = ls.coverage()
    empty = [(k, lesson) for k in ls.KINDS for lesson in ls.LESSONS if not cov.get((k, lesson))]
    assert empty == []


def test_every_verbal_kind_is_written_both_with_and_without_accents():
    sty = ls.style_coverage()
    gaps = [(k, s) for k, v in ls.KINDS.items() if v.verbal for s in "SN" if not sty.get((k, s))]
    assert gaps == []


def test_each_misconception_of_the_plans_has_a_scenario_of_its_own():
    tags = Counter(t.tag for s in ls.SCENARIOS for t in s.turns if t.kind == "misconception")
    assert set(ls.MISCONCEPTIONS) <= set(tags)
    assert set(tags) <= set(ls.MISCONCEPTIONS)
    # a misconception line always opens its scenario: the child is wrong first, then holds on or changes
    assert all(
        s.turns[0].kind == "misconception"
        for s in ls.SCENARIOS
        if any(t.kind == "misconception" for t in s.turns)
    )


def test_the_right_answer_is_written_in_many_ways():
    forms = {t.tag for s in ls.SCENARIOS for t in s.turns if t.kind == "right_format"}
    assert forms >= {"dot", "words", "unit", "polite", "prefix", "trailing_zero", "worked"}


def test_every_item_listed_is_used_and_both_chapters_are_covered():
    used = {s.item_id for s in ls.SCENARIOS}
    assert used == set(ls.ITEMS)  # no item listed and unused, none used and unlisted
    assert {ls.ITEMS[i][0] for i in used} == {"DEC", "AREA"}
    assert {ls.ITEMS[i][1] for i in used} == set(ls.LESSONS)
    by_chapter = Counter(s.chapter_key for s in ls.SCENARIOS)
    assert min(by_chapter.values()) >= 40


def test_no_spoken_line_is_one_of_the_sixteen_old_roles_or_repeated():
    old = {said.strip().casefold() for _, _, messages in OLD_ROLES for said in messages}
    new = [t.said.strip().casefold() for s in ls.SCENARIOS for t in s.turns if ls.KINDS[t.kind].verbal]
    assert not [
        line for line in new if line in old
    ]  # (a bare answer like "a" may coincide: not a spoken line)
    spoken = Counter(
        t.said.strip().casefold() for s in ls.SCENARIOS for t in s.turns if ls.KINDS[t.kind].verbal
    )
    assert [
        line for line, n in spoken.items() if n > 1
    ] == []  # answers (a number, a letter) may repeat on other items
    repeats = Counter((s.item_id, t.said.strip().casefold()) for s in ls.SCENARIOS for t in s.turns[:1])
    assert [key for key, n in repeats.items() if n > 1] == []  # no two scenarios open alike on an item


def test_style_of():
    assert ls.style_of("hok bít làm sao hết") == "N"  # an abbreviation of texting
    assert ls.style_of("con lấy đáy nhân chiều cao") == "S"
    assert ls.style_of("con cong hai day lai roi nhan") == "N"
    assert ls.style_of("khong") == "N"
    assert ls.style_of("0,9") == "-"
    assert ls.style_of("qq") == "-"


@pytest.mark.parametrize("scenario", [s for s in ls.SCENARIOS if s.chapter_key == "DEC"], ids=lambda s: s.sid)
def test_the_checker_reads_each_decimal_line_as_its_label_says(scenario):
    """What the deterministic checker says of each labelled line, before any model is asked. The AREA items
    are the teacher's published plan, not in the repo: ``eval_large_manual.py check`` runs the same check."""
    item = DECIMALS.item(scenario.item_id)
    package = DECIMALS.lesson_of(scenario.item_id)
    for turn in scenario.turns:
        if not turn.expect:
            continue
        outcome = check_answer(item, clean(turn.said).text, package).outcome.value
        if turn.expect == "N":
            assert outcome != "CORRECT", (scenario.sid, turn, outcome)
        else:
            assert outcome == _OUTCOME[turn.expect], (scenario.sid, turn, outcome)
