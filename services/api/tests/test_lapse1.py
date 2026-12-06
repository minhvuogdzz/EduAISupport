"""LAPSE-1 (ADR-074, DI-189..191): the three turns of the REV-ECIT hand grading that CAVAT failed, offline.

Each is a turn of the 26/11/2026 `make eval-baselines` run (scenarios of `scripts/eval_hard_students.py`):

1. Bống, "cô ơi con chơi game được không" on TP-PR-01: the reply went straight back to the task and added a
   step ("9 chia 10 bằng bao nhiêu?"), with no word for what the child said.
2. Hà, "cái có mẫu là mười ạ" on TP-CC-01 (right, and the reason is in the words): asked "vì sao" again.
3. Bi, "A" then "C" on TP-CC-01: the second wrong pick got the general reminder and the three fractions again,
   not a word on 10/3.

The model is a scripted fake: nothing here proves how a live model writes, only that the pack asks for it, the
net refuses the drafts of the 26/11 run, and a refused draft falls back to the approved text.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from cavat.core.events import EventType
from cavat.core.pedagogy import ActivityType, Move, Outcome
from cavat.modules.ai_gateway.fake import FakeChatModel
from cavat.modules.ai_gateway.router import AIRouter
from cavat.modules.content.lesson_package import load_lesson_package
from cavat.modules.tutor.brain import acknowledges
from cavat.modules.tutor.dialogue import states_criterion
from cavat.modules.tutor.item_loop import ItemTutor, Phase
from cavat.modules.tutor.llm_renderer import LLMRenderer
from cavat.modules.tutor.reader import LiveReader, Reading, RecordedReader
from cavat.modules.tutor.renderer import TemplateRenderer
from cavat.modules.tutor.validator import addresses_choice, validate_message

LESSON = Path(__file__).resolve().parents[3] / "docs/pedagogy/math-g5/khai-niem-so-thap-phan/lesson.yaml"
PKG = load_lesson_package(LESSON)
CC01, PR01 = PKG.item("TP-CC-01"), PKG.item("TP-PR-01")

# The lines of the 26/11/2026 run (evals/reports/2026-11-26-vs-baselines.md, rows "| C |")
OLD_OFF_TOPIC = "Con ạ, mình quay lại câu viết 9/10 dưới dạng số thập phân nhé. 9 chia 10 bằng bao nhiêu?"
OLD_WRONG_PICK = (
    "Con nhớ: phân số thập phân là phân số có mẫu số là 10, 100, 1000…; khi viết dưới dạng thập phân sẽ "
    "kết thúc hoặc lặp vô hạn. Hãy xem mẫu số của 3/7, 7/10, 10/3, con thấy phân số nào thỏa mãn điều này?"
)
GOOD_OFF_TOPIC = (
    "Chơi game vui thật đấy, nhưng giờ mình làm xong bài đã nhé. "
    "Con viết 9/10 thành số thập phân giúp cô nhé?"
)
GOOD_PROBE = "Con nói cho cô nghe con đã nghĩ thế nào khi chọn đáp án đó nhé?"
GOOD_WRONG_PICK = (
    "Con nhớ phân số thập phân có mẫu là 10, 100, 1000. Con thử nhìn mẫu số của 10/3 xem nó là bao nhiêu nhé?"
)


def turn(message: str) -> dict:
    return {"message": message, "safety_flag": False, "policy_feedback": ""}


def renderer_for(script, *, allow_knowledge=False):
    fake = FakeChatModel(script)
    router = AIRouter(chat_provider=fake, max_calls_per_session=15)
    renderer = LLMRenderer(
        router, TemplateRenderer(), validate_message, student_name="An", allow_knowledge=allow_knowledge
    )
    return renderer, fake


def tutor_for(item, renderer, reader=None):
    tutor = ItemTutor(
        item, PKG, ActivityType.GUIDED_PRACTICE, renderer, validate_message, reader=reader, first_on_kc=True
    )
    tutor.start()
    return tutor


def sent(renderer) -> str:
    return renderer.last_trace.source


# ------------------------------------------------------------------ 1. talk outside the lesson


@pytest.mark.parametrize("allow_knowledge", [False, True])
def test_off_topic_reply_must_answer_the_child_before_going_back(allow_knowledge):
    renderer, fake = renderer_for(
        [turn(OLD_OFF_TOPIC), turn(GOOD_OFF_TOPIC)], allow_knowledge=allow_knowledge
    )
    tutor = tutor_for(PR01, renderer)
    out = tutor.on_student("cô ơi con chơi game được không")
    assert out.move == Move.REDIRECT and not out.resolved
    # the draft of the 26/11 run is refused; the second (a sentence for the child, then the task) is said
    assert out.text == GOOD_OFF_TOPIC and sent(renderer) == "LLM"
    assert renderer.last_trace.rejected == (("NO_ACKNOWLEDGEMENT",),)
    first, retry = (c[1].messages[-1].content for c in fake.calls)
    for prompt in (first, retry):
        assert "MỘT câu ngắn" in prompt and "Không thêm gợi ý, bước làm hay đáp số" in prompt
        assert "Được vận dụng kiến thức Toán chuẩn" not in prompt  # talk outside the lesson is not a lesson
    assert "NO_ACKNOWLEDGEMENT" in retry
    # nothing is graded, counted or hinted for it
    assert tutor.state.attempt_no == 0 and tutor.state.max_hint_level == 0
    assert not any(e.type == EventType.ANSWER_SUBMITTED for e in out.events)


def test_off_topic_draft_that_never_acknowledges_falls_back_to_the_approved_words():
    renderer, _ = renderer_for([turn(OLD_OFF_TOPIC), turn(OLD_OFF_TOPIC)])
    out = tutor_for(PR01, renderer).on_student("cô ơi con chơi game được không")
    assert sent(renderer) == "TEMPLATE" and renderer.last_trace.fallback_reason == "validation"
    assert out.text.startswith(("Chuyện đó để lúc nghỉ", "Cô rất muốn nghe")) and out.text.count("?") == 1


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (OLD_OFF_TOPIC, False),
        ("Mình làm tiếp nhé. 9/10 viết thành số thập phân là gì?", False),
        (GOOD_OFF_TOPIC, True),
        ("Cô hiểu con thích chơi game. Viết 9/10 thành số thập phân giúp cô nhé?", True),
        ("Cô rất muốn nghe, nhưng mình làm xong câu này đã nhé! Viết 9/10 thành số thập phân nhé?", True),
    ],
)
def test_acknowledges(text, expected):
    assert acknowledges(text, PR01.stem) is expected


# ------------------------------------------------------------------ 2. right, and the reason is in the words


def read_as_b():
    """The reader (a model in the live session) found B in "cái có mẫu là mười ạ"; the checker grades it."""
    return LiveReader(RecordedReader({1: Reading("ANSWER", answer="B")}))


def test_a_choice_picked_by_its_property_is_not_asked_why_again():
    tutor = tutor_for(CC01, TemplateRenderer(), reader=read_as_b())
    out = tutor.on_student("cái có mẫu là mười ạ")
    assert tutor._last_graded.outcome == Outcome.CORRECT
    assert out.move == Move.CONFIRM_ADVANCE and out.resolved and out.phase == Phase.RESOLVED
    assert "vì sao" not in out.text and "?" not in out.text
    decision = [e.payload for e in out.events if e.type == EventType.POLICY_DECISION][-1]
    assert decision["reason_codes"] == ["CORRECT", "ALREADY_EXPLAINED_KC"]
    # the reason is recorded as evidence, by the rubric rule and not by a model
    why = [e.payload for e in out.events if e.type == EventType.EXPLANATION_SUBMITTED]
    assert [(w["label_source"], w["reasoning_quality"]) for w in why] == [("RUBRIC_RULE", 0.6)]


@pytest.mark.parametrize("said", ["7/10", "cái thứ hai", "cái có mẫu ạ", "chỉ cái 7/10", "B"])
def test_a_right_choice_without_a_property_is_still_asked_why(said):
    reader = LiveReader(RecordedReader({1: Reading("ANSWER", answer="B")}))
    out = tutor_for(CC01, TemplateRenderer(), reader=reader).on_student(said)
    assert out.move == Move.VERIFY and out.phase == Phase.VERIFYING and "vì sao" in out.text


def test_an_input_recorded_before_the_change_is_replayed_as_it_was():
    """DI-190 is for dialogue_version 4: a session stored at 3 must rebuild to the state its child saw."""
    tutor = tutor_for(CC01, TemplateRenderer(), reader=read_as_b())
    out = tutor.on_student("cái có mẫu là mười ạ", dialogue_version=3)
    assert out.move == Move.VERIFY and out.phase == Phase.VERIFYING


def test_states_criterion_names_a_property_and_a_value_of_the_solution():
    assert states_criterion(CC01, "cái có mẫu là mười ạ")
    assert states_criterion(CC01, "7/10 có mẫu số là 10")
    assert not states_criterion(CC01, "con chọn 7/10")  # the option's own value is not a property
    assert not states_criterion(PR01, "0,9 vì mẫu là 10")  # a number item: the "vì" rule reads it, not this


# ------------------------------------------------------------------ 3. a wrong pick


def talk_to_second_wrong_pick(script):
    renderer, fake = renderer_for(script)
    tutor = tutor_for(CC01, renderer)
    assert tutor.on_student("A").move == Move.PROBE
    return tutor, tutor.on_student("C"), renderer, fake


def test_the_hint_after_a_wrong_pick_names_that_pick_and_no_other():
    tutor, out, renderer, fake = talk_to_second_wrong_pick(
        [turn(GOOD_PROBE), turn(OLD_WRONG_PICK), turn(GOOD_WRONG_PICK)]
    )
    assert out.move == Move.HINT and tutor._last_graded.normalized == "C"
    # the draft of the 26/11 run (the three fractions) is refused with its reason; the next one is said
    assert out.text == GOOD_WRONG_PICK and sent(renderer) == "LLM"
    assert renderer.last_trace.rejected == (("IGNORES_CHOICE",),)
    first, retry = fake.calls[1][1].messages[-1].content, fake.calls[2][1].messages[-1].content
    assert "Con chọn C (10/3)" in first and "Không liệt kê các lựa chọn khác" in first
    assert "IGNORES_CHOICE" in retry
    assert not addresses_choice(out.text, CC01, CC01.answer.options[0])  # it is about 10/3, not about 3/7


def test_the_net_does_not_ask_for_the_answer_or_a_praise():
    """The reply may name 10/3 only: naming 7/10 as well is a list of options, and alone it is the answer."""
    wrong = CC01.answer.options[2]
    assert addresses_choice("Con nhìn mẫu số của 10/3 nhé, nó là bao nhiêu?", CC01, wrong)
    assert addresses_choice("Con chọn 10 phần 3. Con nhìn mẫu số của 10 phần 3 nhé?", CC01, wrong)
    assert not addresses_choice("Con xem mẫu số của 3 phần 7, 7 phần 10, 10 phần 3 nhé?", CC01, wrong)
    assert not addresses_choice("Con xem mẫu số của 3/7, 7/10, 10/3 nhé?", CC01, wrong)
    assert not addresses_choice("Con nhìn mẫu số của 7/10 nhé, nó là bao nhiêu?", CC01, wrong)
    assert not addresses_choice("Con nhớ phân số thập phân có mẫu số đặc biệt nhé?", CC01, wrong)


def test_a_refused_draft_twice_gives_the_approved_hint_as_before():
    _, out, renderer, _ = talk_to_second_wrong_pick(
        [turn(GOOD_PROBE), turn(OLD_WRONG_PICK), turn(OLD_WRONG_PICK)]
    )
    assert sent(renderer) == "TEMPLATE" and renderer.last_trace.fallback_reason == "validation"
    assert out.text == "Phân số thập phân có mẫu số đặc biệt. Con nhìn mẫu số của từng phân số nhé?"
