"""LAPSE-2 (ADR-075, DI-192): a fraction picked by the term it has ("cái có mẫu là mười ạ"), offline.

Hà's turn of the 26/11/2026 `make eval-baselines` run (TP-CC-01, "Phân số nào … 3/7, 7/10 hay 10/3?"): right,
and said by what sets 7/10 apart. LAPSE-1 (DI-190) made the tutor take that as the reason when the reader
finds the option; the model reader found it in 4 of 11 live runs. The rule here finds it with no model, and
the checker still grades it.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from cavat.core.events import EventType
from cavat.core.pedagogy import ActivityType, Move, Outcome
from cavat.modules.ai_gateway.fake import FakeChatModel
from cavat.modules.ai_gateway.router import AIRouter
from cavat.modules.content.lesson_package import load_lesson_package
from cavat.modules.tutor.dialogue import CURRENT_DIALOGUE_VERSION
from cavat.modules.tutor.item_loop import ItemTutor, Phase
from cavat.modules.tutor.reader import LiveReader, ModelReader, rule_property_reading
from cavat.modules.tutor.renderer import TemplateRenderer
from cavat.modules.tutor.validator import validate_message

LESSON = Path(__file__).resolve().parents[3] / "docs/pedagogy/math-g5/khai-niem-so-thap-phan/lesson.yaml"
PKG = load_lesson_package(LESSON)
CC01, PR02, KN02 = PKG.item("TP-CC-01"), PKG.item("TP-PR-02"), PKG.item("KN-PR-02")
HINT = "Phân số thập phân có mẫu số đặc biệt. Con nhìn mẫu số của từng phân số nhé?"


def pick(item, said, last_tutor=None):
    reading = rule_property_reading(item, said, item.stem if last_tutor is None else last_tutor)
    return reading.answer if reading else None


def tutor_for(item, reader=None, package=PKG):
    tutor = ItemTutor(
        item, package, ActivityType.GUIDED_PRACTICE, TemplateRenderer(), validate_message, reader=reader,
        first_on_kc=True,
    )  # fmt: skip
    tutor.start()
    return tutor


# ------------------------------------------------------------------ the rule


@pytest.mark.parametrize(
    ("item", "said", "option"),
    [
        (CC01, "cái có mẫu là mười ạ", "B"),
        (CC01, "cái có mẫu số là 10", "B"),
        (CC01, "con nghĩ là cái có mẫu mười ạ", "B"),  # the owner's own words, live (CTX-1)
        (CC01, "có mẫu 10", "B"),
        (CC01, "mẫu là mười ạ", "B"),  # no hint yet: the task is the last thing said
        (CC01, "cái có mẫu là 7", "A"),
        (CC01, "cái có tử là mười", "C"),
        (CC01, "cái có mẫu là 10 và tử là 7", "B"),
        (PR02, "cái có mẫu là một trăm ạ", "B"),
        (PR02, "mẫu là một nghìn", "C"),
    ],
)
def test_the_rule_names_the_one_option_a_term_sets_apart(item, said, option):
    assert pick(item, said) == option


@pytest.mark.parametrize(
    "said",
    [
        "cái có mẫu là 5",  # no option has it
        "cái có mẫu là 10 và tử là 3",  # no option has both
        "cái có mẫu là 10 và mẫu là 7",  # two values of one term
        "cái nào có mẫu là mười",  # asks
        "cái có mẫu là mười đúng không ạ",  # asks
        "cái không có mẫu là mười",  # negates
        "chắc cái có mẫu là 10 hay 7",  # leaves it open
        "7/10 có mẫu là 10",  # names a fraction: the checker reads it
        "bảy phần mười có mẫu là 10",
        "cái có mẫu là mười bảy",  # 17, not 10
        "cái có mẫu là một trăm linh năm",  # 105, not 100
        "con chọn B",  # nothing about a term
    ],
)
def test_the_rule_stands_down(said):
    assert pick(CC01, said) is None


def test_the_rule_does_not_choose_between_options_that_share_the_term():
    """7/10, 7/100 and 7/1000 all have the numerator 7: "cái có tử là 7" does not say which."""
    assert pick(PR02, "cái có tử là 7") is None
    assert pick(PR02, "cái có tử là 7 và mẫu là 100") == "B"


def test_after_a_hint_on_the_term_a_bare_value_is_the_answer_to_the_hint():
    """ "mẫu là 3" after "nhìn mẫu số của 10/3 nhé" says what the denominator of 10/3 is (a step), not "C"."""
    assert pick(CC01, "mẫu là 3", "Con nhìn mẫu số của 10/3 nhé, mẫu số là bao nhiêu?") is None
    assert pick(CC01, "mẫu là 3", HINT) is None
    # "có mẫu …" says which fraction is meant: a pick after a hint too
    assert pick(CC01, "cái có mẫu là 10", HINT) == "B"
    # a hint that does not speak of the term leaves a bare value a pick
    assert pick(CC01, "mẫu là 10", "Con thử nhớ lại phân số thập phân là gì nhé?") == "B"


def test_only_a_choice_among_bare_fractions_is_read():
    assert pick(KN02, "cái có mẫu là mười") is None  # the options are words
    assert pick(PKG.item("TP-PR-01"), "mẫu là mười") is None  # not a choice at all


# ------------------------------------------------------------------ in the tutor


def test_a_right_pick_by_term_is_graded_and_not_asked_why_again():
    tutor = tutor_for(CC01)  # no reader, no model: the rule needs neither
    out = tutor.on_student("cái có mẫu là mười ạ")
    assert tutor._last_graded.outcome == Outcome.CORRECT and tutor._last_graded.normalized == "B"
    assert out.move == Move.CONFIRM_ADVANCE and out.resolved and out.phase == Phase.RESOLVED
    assert "vì sao" not in out.text and "?" not in out.text
    read = [e.payload for e in out.events if e.type == EventType.MESSAGE_READ]
    assert [(r["label"], r["answer"], r["source"]) for r in read] == [("ANSWER", "B", "RULE")]
    submitted = [e.payload for e in out.events if e.type == EventType.ANSWER_SUBMITTED]
    assert [(s["raw_text"], s["normalized"], s["outcome"]) for s in submitted] == [
        ("cái có mẫu là mười ạ", "B", "CORRECT")
    ]
    why = [e.payload for e in out.events if e.type == EventType.EXPLANATION_SUBMITTED]
    assert [(w["label_source"], w["reasoning_quality"]) for w in why] == [("RUBRIC_RULE", 0.6)]


def test_a_wrong_pick_by_term_is_graded_wrong_by_the_checker():
    tutor = tutor_for(CC01)
    out = tutor.on_student("cái có mẫu là 7")
    assert tutor._last_graded.outcome == Outcome.WRONG and tutor._last_graded.normalized == "A"
    assert out.move == Move.PROBE and not out.resolved


def test_the_listener_is_not_asked_about_a_pick():
    """A live session reads with the listener first (semantic): it once took such a sentence for a request."""
    fake = FakeChatModel([])
    router = AIRouter(chat_provider=fake, max_calls_per_session=15)
    tutor = tutor_for(CC01, reader=LiveReader(ModelReader(router), semantic=True))
    out = tutor.on_student("cái có mẫu là mười ạ")
    assert fake.calls == []
    assert out.move == Move.CONFIRM_ADVANCE and out.resolved


def test_an_input_recorded_before_the_change_is_replayed_as_it_was():
    """DI-192 is for dialogue_version 5: a session stored at 4 must rebuild to the state its child saw."""
    out = tutor_for(CC01).on_student("cái có mẫu là mười ạ", dialogue_version=4)
    assert out.move == Move.REDIRECT and not out.resolved


def test_an_exit_item_and_an_english_package_are_not_read_by_it():
    english = PKG.model_copy(update={"subject": "english"})
    exit_item = CC01.model_copy(update={"purpose": "EXIT"})
    assert exit_item.is_assessment
    for item, package, found in ((CC01, PKG, True), (exit_item, PKG, False), (CC01, english, False)):
        tutor = tutor_for(item, package=package)
        tutor._dialogue_version = CURRENT_DIALOGUE_VERSION  # what on_student sets
        assert (tutor._property_reading("cái có mẫu là mười ạ") is not None) is found
