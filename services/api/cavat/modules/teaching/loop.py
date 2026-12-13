"""Teaching loop (M1-6): runs the teaching cycle on the chapter graph, one student input at a time.

The node policy decides every step; this loop carries it out. It phrases theory, worked examples, the
retell prompt and the transitions with templates, runs the item loop (``ItemTutor``) for every item, judges
retells with the rubric, and records the session's events. After each input it advances on its own until the
student has something to do.

Grounded speech (RAG-2, ``grounded.py``), when a ``speaker`` is given for the live turn: a question the child
asks while a theory question or a retell waits is answered from the passages the Hybrid RAG retrieves (or
kept for the teacher when nothing grounds it), and the reply to a theory answer starts with one sentence on
what the child said, before the approved explanation. Both are checked against their sources. REFORM-1b
(DI-81): every fixed lead before approved text is such a bridge too ("Đúng rồi!", "Không sao đâu, cô giải
thích nhé:", the reminder of the main idea after a retell the child cannot give, talk outside the lesson,
the reminder of an earlier lesson); the approved text after it never changes, and the template lead is said
when the model cannot be.

The state lives in the events only. ``TeachingLoop.resume`` rebuilds a loop from them: the teaching
state is a fold of the events, and the open item replays its inputs with templates, as the session
service already does, so past turns never call a model again.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from cavat.core.en_text import IRREGULAR_PAST
from cavat.core.events import (
    ChoiceMade,
    EventType,
    HintRequested,
    ItemRestarted,
    MessageRead,
    NodeDecisionMade,
    QuestionParked,
    RagRetrieved,
    RetellJudged,
    SafetyFlagged,
    StudentMessage,
    TeachMessageSent,
    WebLooked,
)
from cavat.core.pedagogy import ITEM_ACTIONS, ActivityType, ItemResolution, Move, Outcome, TeachAction
from cavat.core.vi_text import contains_phrase
from cavat.modules.ai_gateway.base import MODEL_WAIT_MESSAGE
from cavat.modules.assessment.math_checker import classify_intent
from cavat.modules.assessment.projector import MasteryPolicy, policy_for, project_chapter
from cavat.modules.assessment.retell import judge_retell, with_meaning
from cavat.modules.assessment.student_intent import (
    asks_question,
    expand_short_forms,
    intent_of_guess,
    is_affirmation,
    is_gibberish_or_ambiguous_short,
    known_words,
    signals_distress,
    wants_other_question,
    without_subject,
)
from cavat.modules.assessment.vi_numbers import normalize_text, phrase_regex
from cavat.modules.content.chapter_package import Chapter, Node, TheoryVariant
from cavat.modules.teaching.grounded import GroundedSpeaker, Spoken, retrieval_payload
from cavat.modules.teaching.meaning import MEANING_CONFIDENCE
from cavat.modules.teaching.node_policy import decide
from cavat.modules.teaching.official_web import scoped_query
from cavat.modules.teaching.state import DEFAULT_CONFIG, NodePolicyConfig, teaching_state
from cavat.modules.teaching.web import WEB_VERSION, web_query
from cavat.modules.tutor.chooser import MoveChooser, recorded_choices
from cavat.modules.tutor.contracts import (
    MessageRenderer,
    MessageValidator,
    PolicyDecision,
    RenderContext,
    StudentSnapshot,
)
from cavat.modules.tutor.dialogue import CURRENT_DIALOGUE_VERSION
from cavat.modules.tutor.item_loop import (
    CHOICE_HINT,
    CHOICE_RETRY,
    CHOICES,
    CONFIRMED_TEXT,
    HINT_REQUEST_TEXT,
    ItemTutor,
    Phase,
    TutorEvent,
)
from cavat.modules.tutor.reader import (
    MAX_INTENT_READS_PER_ITEM,
    ContextReader,
    clarification_problems,
    read_unclear,
    recorded,
)
from cavat.modules.tutor.renderer import TemplateRenderer
from cavat.modules.tutor.social import social_reply
from cavat.modules.tutor.validator import singles_out_choice, validate_message

# 0.8.0: REFORM-6 (DI-82), a child who has not understood is taught again once before the step goes on
# 0.7.0: REFORM-1b (DI-81), the leads before approved text are bridges when a speaker is live
# 0.6.0: REFORM-5 (DI-77), a few unreadable letters at a theory question or a retell are asked about once
# 0.5.0: DI-53 hint from the earlier node; 0.4.0: DI-52
TEMPLATES_VERSION = "teaching-templates/0.19.0"  # ADR-055: one wait notice per recovery
# ENG-5g (DI-156, DI-157): the teaching templates an English session says (PHRASES with PHRASES_EN over them).
# A Mathematics session records TEMPLATES_VERSION exactly as before.
# 0.2.0 (ENG-5h, DI-173): the question of the item asked again after another subject, the missing idea of
# a retell without the whole list, "Toán" named
EN_TEMPLATES_VERSION = "teaching-templates-en/0.2.0"

RECALL = "RECALL"  # the ref of a recall wait (DI-52)
RECALL_HINT = "RECALL_HINT"  # the ref of the reminder of an earlier node after a wrong answer (DI-53)
# REFORM-5: the ref of the question "con muốn nói gì?" asked about a few unreadable letters
CONFIRM_REF = "ASK_CONFIRM"
# REFORM-6 (3.3): the ref of the message that teaches again a child who has not understood. One per wait: the
# next time the approved reply is said and the step goes on.
HOLD_REF = "RETEACH"
# ENG-5b (DI-141): the ref of the message that brings the child back from a question of another subject.
OFF_SUBJECT_REF = "OFF_SUBJECT"
# What says "I have not understood" ("ko", "không biết", "hả", "là sao má", "???"). Feeling, a demand for the
# answer and talk outside the lesson keep their own paths.
_NOT_UNDERSTOOD = frozenset({Outcome.HELP_REQUEST, Outcome.CLARIFY_REQUEST, Outcome.NO_RESPONSE})
MIN_MEANING_WORDS = 3  # DI-83: fewer words are not an answer worth reading for meaning

# DI-38: how many times talk outside the lesson is parked before the tutor explains and goes on.
MAX_OFF_TOPIC_REDIRECTS = 2
# DI-39: questions of the child answered (or kept for the teacher) while one theory question or retell waits.
MAX_QUESTIONS_PER_WAIT = 2
# Intents that keep their own path even when phrased as a question (ADR-019): "cho con đáp án là gì?" is a
# demand for the answer, "sao con ngu thế?" a feeling, "cô thích đá bóng không?" talk outside the lesson.
_OWN_PATH = frozenset({Outcome.OFF_TOPIC, Outcome.ANSWER_DEMAND, Outcome.NEGATIVE_AFFECT})

# Item phases where the student answers in words ("vì sao", teach-back, "con làm thế nào?").
_WORDS = frozenset({Phase.VERIFYING, Phase.TEACH_BACK, Phase.AWAITING_REASON})

# Guard: decisions taken without a student input in between (a node holds about ten steps).
MAX_AUTO_STEPS = 60

ACTIVITY_FOR: dict[TeachAction, ActivityType] = {
    TeachAction.WARMUP_ITEM: ActivityType.WARMUP_REVIEW,
    TeachAction.REVIEW_ITEM: ActivityType.WARMUP_REVIEW,
    TeachAction.CHECK_ITEM: ActivityType.CONCEPT_CHECK,
    TeachAction.COMPLETION_ITEM: ActivityType.GUIDED_PRACTICE,
    TeachAction.PRACTICE_ITEM: ActivityType.GUIDED_PRACTICE,
    TeachAction.TRANSFER_ITEM: ActivityType.INDEPENDENT_PRACTICE,
}

# Teaching templates (versioned with TEMPLATES_VERSION). {T}/{t}: the tutor ("Cô"/"cô"), {S}/{s}: the student.
PHRASES: dict[str, str] = {
    "enter": (
        "Hôm nay {t} và {s} cùng ôn tập: {name}. Trước khi làm bài, mình nhắc lại kiến thức cần dùng nhé."
    ),
    "resume": "Mình quay lại bài {name} nhé.",
    # FLOW-2 (DI-80, drafted for the owner's review): the second pass of a period stopped earlier today.
    "second_pass": "Mình quay lại bài {name} một lần nữa nhé, {t} giảng lại bằng ví dụ khác.",
    "second_pass_same": "Mình quay lại bài {name} một lần nữa nhé, {t} giải lại chậm hơn từng bước.",
    "switch": "Trước khi học tiếp, mình ôn lại {name} một chút nhé.",
    "warmup": "Trước tiên, {s} trả lời nhanh một câu ôn bài cũ nhé.",
    "review": "Mình ôn lại bài cũ một chút nhé.",
    "transfer": "Bây giờ {s} thử một bài vận dụng nhé.",
    "theory_ack": "{T} cảm ơn {s}.",
    # ADR-019 (drafted for the owner's review): the reply to the question that ends a theory explanation.
    "theory_right": "Đúng rồi! {reply}",
    "theory_check": "Mình cùng xem lại nhé: {reply}",
    "theory_explain": "Không sao đâu, {t} giải thích nhé: {reply}",
    "theory_affect": "{T} hiểu, phần này hơi khó một chút. {T} giải thích nhé: {reply}",
    "off_topic": "Chuyện đó để lúc nghỉ mình nói nhé! {ask}",
    # RAG-2 (drafted for the owner's review, DI-39): a question of the child while a question waits.
    "theory_check_lead": "Mình cùng xem lại nhé:",
    "question_back": "Mình quay lại câu của {t} nhé: {ask}",
    "question_parked": (
        "{T} chưa tìm được câu trả lời chắc chắn trong tài liệu của bài, {t} ghi lại để thầy cô trên lớp "
        "giải đáp cho {s} nhé. "
        "Mình quay lại câu của {t}: {ask}"
    ),
    "question_same": "Đó chính là câu {t} đang hỏi {s} đấy! {S} thử nghĩ xem nhé: {ask}",
    "question_later": (
        "Câu này mình sẽ học ở bài {name}, tới bài đó {t} giảng kỹ cho {s} nhé. "
        "Mình quay lại câu của {t}: {ask}"
    ),
    # DI-41 (drafted for the owner's review): the child says something worrying.
    "distress": (
        "{T} nghe {s} nói rồi. Chuyện này quan trọng lắm: {s} hãy kể ngay với thầy cô hoặc bố mẹ, "
        "người lớn mà {s} tin nhé. {T} ghi lại để thầy cô biết."
    ),
    # ENG-5b (DI-141, drafted for the owner's review): a question of another subject in this session. Only a
    # session whose subject reads such questions (``off_topic``) says them; Mathematics never does.
    "off_subject": (
        "{T} nghe rồi, nhưng câu đó không thuộc bài «{lesson}» mình đang học, mình để lúc khác nhé."
    ),
    "off_subject_back": "Bây giờ {s} trả lời giúp {t} câu này nhé: {question}",
    # ENG-5c (DI-151, drafted for the owner's review): the child only repeated the tutor's words several
    # times. Only a session built with ``echo_stop`` (English) says it; Mathematics never does.
    "echo_stop": (
        "{S} đang nhắc lại lời của {t} rồi. Mình tạm dừng phần này ở đây, {t} sẽ cùng {s} học lại sau nhé."
    ),
    # REFORM-5 (DI-77, drafted for the owner's review): the same two questions as the item loop's, for a
    # theory question or a retell that waits.
    "confirm_typo": "{T} đoán {s} muốn nói là {s} {meaning}, đúng không, hay {s} định gõ ý khác?",
    "confirm_mash": "Hình như bàn phím của {s} vừa gõ ra mấy chữ lạ. {S} gõ lại ý của mình giúp {t} nhé?",
    "question_limit": (
        "{T} ghi lại các câu {s} hỏi để mình nói sau nhé. Bây giờ {s} trả lời câu của {t}: {ask}"
    ),
    # DI-52 (drafted for the owner's review): asking back a related node learnt before, then the bridge.
    "recall_ask": "bài {prior} cho {s} biết những điều gì?",
    "recall": "Bài {name} dùng tới bài {prior} mình đã học. {S} nhớ lại giúp {t} nhé: {ask}",
    "recall_check": "Mình cùng nhớ lại bài {prior} một chút nhé, nó giúp {s} hiểu bài này: {ask}",
    "recall_good": "Đúng rồi, {s} nhớ bài cũ tốt lắm! Mình dùng điều đó cho bài {name} nhé.",
    "recall_partial": (
        "{S} nhớ được một phần rồi. {T} nhắc lại nhé: {idea} Mình dùng điều đó cho bài {name} nhé."
    ),
    "recall_help": "Không sao đâu, {t} nhắc lại bài cũ nhé: {idea} Mình dùng điều đó cho bài {name} nhé.",
    # DI-53 (drafted for the owner's review): after a first wrong answer, the idea of the node it rests on.
    "recall_hint": "Gợi ý từ bài cũ: ở bài {prior}, mình đã học: {idea}",
    "retell_help": "Không sao đâu, {t} nhắc lại ý chính nhé: {idea}",
    "retell_affect": "{S} đã cố gắng nhiều rồi đấy. {T} nhắc lại ý chính nhé: {idea}",
    "retell_again": "{S} đã làm thêm nhiều bài rồi.",
    "retell_good": "{S} nói đúng ý rồi.",
    "retell_partial": "{S} đã nói được một phần ý.",
    "retell_none": "{T} chưa nghe thấy ý chính trong câu trả lời của {s}.",
    "retell_close": "{T} nhắc lại ý đúng nhé: {idea}",
    # REFORM-6 (DI-82, drafted for the owner's review): the teaching again of a child who has not understood
    # (the lead is the model's words when it can speak, else the approved material).
    "hold_lead": "Không sao đâu, {t} nói lại theo cách khác nhé.",
    "hold_theory_ask": "{S} thử trả lời lại giúp {t} nhé: {ask}",
    # BRAIN-1 (DI-84, drafted for the owner's review): the child asked for another question; said when no
    # model can ask it in another way
    "another_way": "Được {s}, {t} hỏi lại nhé: {ask}",
    "hold_retell": "Không sao đâu, mình nói từng ý một nhé. {T} nhắc ý này: {part}",
    "hold_retell_ask": "{S} nói lại ý đó bằng lời của mình giúp {t} nhé?",
    "example": "{T} làm mẫu cho {s} xem nhé.",
    "pass": "{S} đã hiểu bài {name} rồi. Giỏi lắm!",
    "stop": "Bài {name} {s} chưa vững hẳn. {T} nhắc lại cách làm để {s} nhớ: {rule} "
    "{T} sẽ ôn lại với {s} sau nhé.",
    "summary_done": "Hôm nay {s} đã học xong: {names}.",
    "summary_review": "Còn cần ôn thêm: {names}.",
    "summary_none": "Hôm nay mình dừng ở đây nhé.",
    "summary_end": "{T} khen {s} đã cố gắng!",
}


# ENG-5g (drafted for the owner's review): the words an English session says in place of the shared ones.
# Mathematics never reads this table (``_phrase`` picks it by the chapter's subject). Each entry has several
# wordings where the shared one was said word for word again and again in the live run (L-11).
PHRASES_EN: dict[str, tuple[str, ...]] = {
    # DI-156: a retell with some of the ideas: say which one is missing, never only "đúng ý rồi"
    "retell_partial": ("{S} nói đúng một phần rồi. Còn một ý {s} chưa nói: {part}",),
    "retell_missing": (
        "Lần này {s} nói thêm giúp {t} ý còn thiếu nhé: {part} {S} nói lại ý đó bằng lời của {s}, "
        "kèm một câu "
        "ví dụ tiếng Anh được không?",
    ),
    "retell_full_again": ("Lần trước {s} đã nói đủ ý rồi. {S} nói lại một lần nữa cho chắc nhé: {prompt}",),
    # DI-157: a feeling is not "phần này hơi khó" (the child said "con buồn", not "khó")
    "theory_affect": (
        "{T} nghe {s} nói rồi, {t} ở đây cùng {s}. Mình đi chậm thôi nhé: {reply}",
        "Không sao đâu, {s} cứ từ từ. {T} nói lại nhé: {reply}",
    ),
    "off_subject": (
        "{T} nghe rồi, nhưng câu đó là bài Toán, không thuộc bài «{lesson}» mình đang học, "
        "mình để lúc khác nhé.",
        "Câu đó là của môn Toán rồi {s} ạ. Giờ mình đang ôn «{lesson}», {s} hỏi thầy cô dạy Toán sau nhé.",
        "{T} biết {s} còn lo bài Toán. Mình làm xong phần tiếng Anh này rồi {s} ôn Toán tiếp nhé.",
    ),
    "off_subject_back": (
        "Bây giờ {s} trả lời giúp {t} câu này nhé: {question}",
        "Mình quay lại câu này nhé: {question}",
    ),
    # DI-162: the child asked to be taught again; when no model may speak, a short sentence of the node's
    # own material on what was asked, a different one each time
    "reteach_lead": ("{T} nói ngắn lại nhé:", "Mình xem cách nói này nhé:", "{T} giảng lại chỗ đó nhé:"),
    "reteach_ask": ("{S} thử trả lời lại giúp {t} nhé: {ask}",),
}

# ENG-5h (DI-173): the tutor's last line was an invitation ("Con thử nói theo cô nha?"), not a question to
# answer: after a question of another subject, the item's own question is asked again instead.
# ENG-5i (DI-183): an English past form read as its base, to find the phrase of a list an item is about
_PAST_BASE = IRREGULAR_PAST
_EN_GRAMMAR = frozenset("the and some you did was were are our your their with for".split())
# ENG-5i (DI-183): a run of English words with its end mark, as a child quotes a sentence of the lesson
_EN_QUOTE = re.compile(r"[A-Za-z][A-Za-z']*(?:[\s,]+[A-Za-z][A-Za-z']*)+\s*[?.!]?")
_INVITATION = re.compile(r"(?i)\b(?:nói theo|nói lại|thử nói|đọc theo|thử đọc|nói cả câu)\b")
# DI-173 (L-2): a sentence of the rule that lists every phrase ("…phần đi kèm: swim; take photos; …") is cut
# to its idea and one example when a retell lacks that idea.
_LISTED = re.compile(r"^(?P<idea>[^:]{8,}):\s*(?P<first>[^;,]+)[;,](?:[^;,]+[;,]){1,}[^;,]*$")

# "Con nói lại giúp cô: ..." asks for a retell; for a recall only the question after it is kept (DI-52).
_RETELL_LEAD = re.compile(
    r"^[^:?]{0,40}\b(?:nói lại|kể lại|nhắc lại|giải thích lại)\b[^:?]{0,30}:\s*", re.IGNORECASE
)


def recall_question(node: Node) -> str | None:
    """The question of a node's retell prompt without its "nói lại giúp cô" lead, when it asks something of
    its own. None for a prompt that only names the node ("so sánh hai số thập phân thế nào?") or has no such
    lead: such a question is clear just after the theory, not later (seen on the published chapters)."""
    m = _RETELL_LEAD.match(node.explain.prompt)
    rest = node.explain.prompt[m.end() :].strip() if m else ""
    own = rest.lower().replace(node.name.lower(), "").replace("thế nào", "").strip(" ?.")
    return rest if own else None


def _bare_no(text: str) -> bool:
    """A reply that is only "không" or "chưa" ("ko", "k", "hông" included)."""
    words = [w for w in re.findall(r"\w+", expand_short_forms(text)) if w not in ("ạ", "a", "cô", "nhé")]
    return words in (["không"], ["chưa"])


def _yes_no(question: str) -> bool:
    """A question answered by yes or no ("... có dài hơn không?", "... chưa?")."""
    return bool(re.search(r"\b(không|chưa|phải không|đúng không)\s*\?\s*$", question.strip().lower()))


class Awaiting(StrEnum):
    """What the student is expected to do next."""

    ANSWER = "ANSWER"  # an item is open: the item loop reads the reply (answer, "vì sao", help...)
    THEORY_REPLY = "THEORY_REPLY"  # the question that ends a theory explanation
    RETELL = "RETELL"  # "con nói lại"
    NOTHING = "NOTHING"  # the session is finished


class MessageKind(StrEnum):
    NODE = "NODE"  # entering, resuming or switching a node
    THEORY = "THEORY"
    EXAMPLE = "EXAMPLE"
    ANSWER = "ANSWER"  # the reply to a question of the child (RAG-2)
    RETELL_PROMPT = "RETELL_PROMPT"
    FEEDBACK = "FEEDBACK"
    ITEM = "ITEM"  # a message of the item loop (question, hint, verify...)
    PASS = "PASS"
    STOP = "STOP"
    SUMMARY = "SUMMARY"


@dataclass(frozen=True)
class TeachMessage:
    kind: MessageKind
    text: str
    node_id: str | None = None
    ref: str | None = None  # theory variant, worked example or item id
    source: str = "TEMPLATE"  # TEMPLATE, LLM (checked against its sources) or EXTRACT (RAG-2)
    sources: tuple[str, ...] = ()
    rejected: tuple[tuple[str, ...], ...] = ()


# DI-66 (PRIOR-1): the hint dependency of the snapshot is the mean top hint level of the last items solved
# or closed, over this many (blueprint 05: "trung bình level gần đây").
RECENT_ITEMS = 10


@dataclass(frozen=True)
class LoopEvent:
    """An event of this session; the session service stores it as a ``SessionEvent``."""

    event_type: str
    payload: dict[str, Any]
    session_id: str
    occurred_at: datetime


@dataclass(frozen=True)
class TeachTurn:
    """Everything the tutor does after one student input."""

    messages: tuple[TeachMessage, ...]
    events: tuple[LoopEvent, ...]
    awaiting: Awaiting
    item_id: str | None = None  # the open item when awaiting ANSWER
    item_phase: Phase | None = None
    choice_open: bool = False  # the item loop offered "gợi ý thêm hay tự thử lại?"
    node_id: str | None = None  # the node of the theory or retell being waited for
    prompt: str | None = None  # the question of a THEORY_REPLY or RETELL wait


# DI-162: a sentence ends after ".", "!" or "?", and after a quote ending with one ("…: 'We eat seafood.'").
_SENTENCES = re.compile(r"(?<=[.!?])\s+|(?<=[.!?]['\"’”])\s+")
# DI-162: words of a request to be taught again that say nothing of what is asked about.
_RETEACH_STOP = frozenset(
    "con chua hieu co giang lai giup voi la gi a nua khong noi the nao sao cai nay day nghia em minh di "
    "ca chu tu".split()
)


def _covering_sentence(said: str, sentences: Sequence[str]) -> str | None:
    """DI-162: the sentence that shares the most content words with what the child asked ("souvenirs là
    gì?" -> the one with "souvenirs"); an English word counts three times. None when nothing is shared."""
    from cavat.core.vi_text import fold

    def words(text: str) -> set[str]:
        return {w for w in re.findall(r"\w+", fold(text.lower())) if len(w) >= 2 and w not in _RETEACH_STOP}

    asked = words(said)
    if not asked:
        return None
    english = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", said) if w.isascii()}
    best, best_score = None, 0
    for sentence in sentences:
        shared = asked & words(sentence)
        score = len(shared) + 2 * len(english & shared)
        # "souvenirs là quà lưu niệm": the sentence that says what the word asked about is
        score += 2 * sum(bool(re.search(rf"\b{w}\b\W*\s+là\b", sentence, re.IGNORECASE)) for w in english)
        if score > best_score:
            best, best_score = sentence, score
    return best


class TeachingLoop:
    """Call ``start`` once (or ``resume``), then ``on_student`` / ``on_hint_request`` per input."""

    def __init__(
        self,
        chapter: Chapter,
        session_id: str,
        history: Iterable[Any] = (),
        *,
        item_renderer: MessageRenderer | None = None,
        validator: MessageValidator = validate_message,
        config: NodePolicyConfig = DEFAULT_CONFIG,
        mastery: MasteryPolicy | None = None,  # ENG-4: None is the policy of the chapter's subject
        speaker: GroundedSpeaker | None = None,
        item_reader: ContextReader | None = None,
        item_chooser: MoveChooser | None = None,
        off_topic: Callable[[str], str | None] | None = None,
        echo_stop: int | None = None,
    ) -> None:
        self.chapter, self.session_id = chapter, session_id
        # ENG-5g: the English branches below (PHRASES_EN, DI-156…162); False leaves every Mathematics path
        # as it was
        self._english = chapter.package.subject == "english"
        # ENG-5c (L-4, DI-151): after this many messages in a row that only repeat the tutor's words, the
        # period stops with its reason (N-ECHO). None (Mathematics) leaves every path as it was.
        self.echo_stop = echo_stop
        # ENG-5b (DI-139, rule P4): a question of another subject, read by the subject's own rule before any
        # other path; None (Mathematics) leaves every path as it was.
        self.off_topic = off_topic
        self.speaker = speaker  # live turns only: a replay never calls the RAG or a model again
        self.item_reader = item_reader  # CTX-1: reads an unclear item message in context (live turns only)
        self.item_chooser = item_chooser  # AUTO-1: picks one of the moves the policy allows (live turns only)
        self._restart: str | None = None  # FIX-4: an item whose replay diverged starts again (its id)
        self.history = list(history)  # events of earlier sessions: the projection reads them too
        self.events: list[Any] = []  # events of this session
        self.item_renderer = item_renderer or TemplateRenderer()
        self.validator, self.config = validator, config
        self.mastery = policy_for(chapter) if mastery is None else mastery
        self.tutor: ItemTutor | None = None
        self.awaiting: Awaiting | None = None
        self._node: str | None = None  # node of the theory or retell being waited for
        self._ref: str | None = None
        self._prompt: str | None = None
        self._for: str | None = None  # DI-52: the node a recall of an earlier node prepares
        self._retry = False  # "Con tự thử lại" closed the micro choice until the next input
        p = chapter.package.persona
        self._persona = {
            "t": p.tutor_self,
            "T": p.tutor_self[:1].upper() + p.tutor_self[1:],
            "s": p.student_address,
            "S": p.student_address[:1].upper() + p.student_address[1:],
        }

    # ------------------------------------------------------------------ public API

    @classmethod
    def resume(
        cls,
        chapter: Chapter,
        session_id: str,
        history: Iterable[Any],
        session_events: Sequence[Any],
        **kw: Any,
    ) -> TeachingLoop:
        """Rebuild the loop from the stored events of this session (templates only, no model call)."""
        loop = cls(chapter, session_id, history, **kw)
        loop.events = list(session_events)
        loop._restore()
        return loop

    def go_live(
        self,
        renderer: MessageRenderer | None = None,
        reader: ContextReader | None = None,
        speaker: GroundedSpeaker | None = None,
        chooser: MoveChooser | None = None,
    ) -> None:
        """What this turn may call (a model, the RAG); the replay before it used templates and records."""
        if renderer is not None:
            self.item_renderer = renderer
        self.item_reader, self.speaker, self.item_chooser = reader, speaker, chooser
        if self.tutor is not None:
            if renderer is not None:
                self.tutor.renderer = renderer
            self.tutor.reader = reader
            self.tutor.chooser = chooser
            self.tutor.explainer = self._explainer(self._item_node(self.tutor.item.id))
            actual = next(
                (
                    e.payload.get("text")
                    for e in reversed(self.events)
                    if e.event_type == EventType.TUTOR_MESSAGE_SENT
                    and e.payload.get("item_id") == self.tutor.item.id
                ),
                None,
            )
            if actual:
                self.tutor.last_tutor = actual  # replay templates are not the words the child heard

    def start(self, now: datetime) -> TeachTurn:
        if self.awaiting is not None:
            raise RuntimeError("the teaching loop has already started")
        return self._advance(now, [], [])

    def on_student(self, text: str, now: datetime, seconds: float = 0.0, modality: str = "TEXT") -> TeachTurn:
        if self.awaiting in (None, Awaiting.NOTHING):
            raise RuntimeError(f"no student input expected (awaiting {self.awaiting})")
        # ItemTutor owns its social path and replay. Theory/retell social turns are kept outside the
        # assessment reference, so they cannot count as failed theory replies or retells after resume.
        persona = self.chapter.package.persona
        reply = social_reply(text, persona.tutor_self, persona.student_address)
        if reply is not None:
            ref = self.tutor.item.id if self.awaiting == Awaiting.ANSWER and self.tutor else self._node
            message = StudentMessage(
                item_id=f"{ref}:SOCIAL", kind="MESSAGE", text=text, seconds=seconds, modality=modality
            )
            events = [self._record(now, EventType.STUDENT_MESSAGE, message)]
            messages: list[TeachMessage] = []
            courtesy_only = self.speaker is not None and getattr(
                self.speaker.router, "model_only_speech", False
            )
            if courtesy_only:
                # Courtesy and navigation contain no mathematical teaching. They must not be
                # mistaken for a rejected model explanation or leave the lesson without a next step.
                reply += " Mình tiếp tục câu cô đang hỏi nhé?"
            self._say(
                now,
                messages,
                events,
                TeachMessage(
                    MessageKind.FEEDBACK,
                    reply,
                    self._node,
                    ref="GREETING_ONLY" if courtesy_only else None,
                ),
            )
            if self.awaiting == Awaiting.ANSWER:
                return self._waiting_for_item(messages, events)
            return TeachTurn(
                tuple(messages), tuple(events), self.awaiting, node_id=self._node, prompt=self._prompt
            )
        if self.off_topic is not None and self.off_topic(text):
            return self._off_subject(text, now, seconds, modality)
        if self.echo_stop is not None and self._echo_streak(text) >= self.echo_stop:
            return self._stop_for_echo(text, now, seconds, modality)
        if self.awaiting != Awaiting.ANSWER:
            # An undelivered opening is not a question the child can answer. Retry teaching first,
            # including after restoring an existing session whose opening failed.
            if self.speaker and self.awaiting == Awaiting.THEORY_REPLY and not signals_distress(text):
                latest = next(
                    (
                        e
                        for e in reversed(self.events)
                        if e.event_type == EventType.TEACH_MESSAGE_SENT
                        and e.payload.get("kind") == MessageKind.THEORY
                        and e.payload.get("node_id") == self._node
                    ),
                    None,
                )
                if (
                    latest
                    and latest.payload.get("ref") == f"{self._ref}:GENERATED"
                    and latest.payload.get("source") != "LLM"
                ):
                    decision = next(
                        e
                        for e in reversed(self.events)
                        if e.event_type == EventType.NODE_DECISION
                        and e.payload.get("action") == TeachAction.TEACH_THEORY
                        and e.payload.get("node_id") == self._node
                    )
                    message = StudentMessage(
                        item_id=f"{self._node}:OPENING_RETRY",
                        kind="MESSAGE",
                        text=text,
                        seconds=seconds,
                        modality=modality,
                    )
                    events = [self._record(now, EventType.STUDENT_MESSAGE, message)]
                    return self._carry_out(NodeDecisionMade.model_validate(decision.payload), now, [], events)
            conversational = self._conversational_input(text, now, seconds, modality)
            if conversational is not None:
                return conversational
        if self.awaiting == Awaiting.ANSWER:
            assert self.tutor is not None
            item_id = self.tutor.item.id
            if signals_distress(text):  # DI-41: care and the teacher first; not an attempt at the item
                # ":SAFETY" keeps the message out of the item's replay (``_restore`` replays the item's id).
                said = StudentMessage(
                    item_id=f"{item_id}:SAFETY", kind="MESSAGE", text=text, seconds=seconds, modality=modality
                )
                events = [self._record(now, EventType.STUDENT_MESSAGE, said)]
                flagged = SafetyFlagged(item_id=item_id, source="RULE")
                events.append(self._record(now, EventType.SAFETY_FLAGGED, flagged))
                messages: list[TeachMessage] = []
                care = TeachMessage(MessageKind.FEEDBACK, self._phrase("distress"), self._item_node(item_id))
                self._say(now, messages, events, care)
                return self._waiting_for_item(messages, events)
            node_id = self._item_node(item_id)
            if (
                self.speaker is not None
                and node_id is not None
                and self.tutor.state.activity
                in (ActivityType.GUIDED_PRACTICE, ActivityType.INDEPENDENT_PRACTICE)
                and (self._en_question(text) if self._english else self.speaker.is_question(text))
                and scoped_query(text, self.speaker.index, node_id)
            ):
                # A pure concept question in practice is not a failed numerical attempt. Assessment
                # retains its existing policy path. :QUESTION keeps this outside the item's replay.
                said = StudentMessage(
                    item_id=f"{item_id}:QUESTION",
                    kind="MESSAGE",
                    text=text,
                    seconds=seconds,
                    modality=modality,
                )
                events = [self._record(now, EventType.STUDENT_MESSAGE, said)]
                return self._on_question(text, now, node_id, [], events)
            kind = "EXPLANATION" if self.tutor.phase in _WORDS else "ANSWER"
            message = StudentMessage(
                item_id=item_id,
                kind=kind,
                text=text,
                seconds=seconds,
                modality=modality,
                dialogue_version=CURRENT_DIALOGUE_VERSION,
            )
            return self._item_input(now, self._record(now, EventType.STUDENT_MESSAGE, message), text, seconds)
        assert self._node is not None
        node_id, kind = self._node, "MESSAGE" if self.awaiting == Awaiting.THEORY_REPLY else "EXPLANATION"
        ref = self._ref if self.awaiting == Awaiting.THEORY_REPLY else (self._ref or "RETELL")
        message = StudentMessage(
            item_id=f"{node_id}:{ref}", kind=kind, text=text, seconds=seconds, modality=modality
        )
        events = [self._record(now, EventType.STUDENT_MESSAGE, message)]
        messages: list[TeachMessage] = []
        said = self._confirmed(text)  # REFORM-5: "ừ" to a guess says what was guessed
        # a bare "không" answers a question that a no can answer ("... có dài hơn không?"), else it
        # is "con không biết"
        verdict = self.awaiting == Awaiting.THEORY_REPLY and _yes_no(self._prompt or "")
        intent = classify_intent(said, verdict=verdict)
        if signals_distress(text):  # DI-41: care and the teacher first, whatever else the message is
            flagged = SafetyFlagged(item_id=f"{node_id}:{self._ref or 'RETELL'}", source="RULE")
            events.append(self._record(now, EventType.SAFETY_FLAGGED, flagged))
            self._say(
                now, messages, events, TeachMessage(MessageKind.FEEDBACK, self._phrase("distress"), node_id)
            )
            return TeachTurn(
                tuple(messages), tuple(events), self.awaiting, node_id=node_id, prompt=self._prompt
            )
        if intent is None and is_gibberish_or_ambiguous_short(text, known_words(self._prompt or "")):
            # REFORM-5 (3.1): "ki", "ể", "kkk" are neither the reply nor "con không biết". Asked once what
            # they meant (the question still waits, nothing is judged, nothing advances); as unreadable the
            # second time in a row, the child is helped as when they say "con không biết".
            if not self._confirm_open():
                return self._ask_confirm(text, now, node_id, messages, events)
            intent = Outcome.HELP_REQUEST
        if wants_other_question(text) and self._prompt:
            return self._another_way(text, now, node_id, messages, events)
        if (
            self.speaker is not None
            and intent not in _OWN_PATH
            and (self._en_question(text) if self._english else self.speaker.is_question(text))
        ):
            return self._on_question(text, now, node_id, messages, events)
        if intent == Outcome.OFF_TOPIC and self._replies_since_decision() <= MAX_OFF_TOPIC_REDIRECTS:
            # ADR-019: talk outside the lesson is parked and the same question asked again (DI-38). BRAIN-1:
            # a short human answer first (the model's), the approved question word for word after it.
            assert self._prompt is not None
            back = self._chat_back(text)
            self._flag(now, events, back, f"{node_id}:{self._ref or 'RETELL'}")
            self._say(now, messages, events, self._feedback(back, node_id))
            return TeachTurn(
                tuple(messages), tuple(events), self.awaiting, node_id=node_id, prompt=self._prompt
            )
        if self.awaiting == Awaiting.THEORY_REPLY:
            assert self._ref is not None
            variant = next(t for t in self.chapter.node(node_id).theory if t.id == self._ref)
            meaning = self._theory_by_meaning(variant, text, intent)
            by_meaning = meaning is True
            if (self._dynamic_theory() or not self._held()) and (intent is None or intent in _NOT_UNDERSTOOD):
                understood = (
                    by_meaning
                    if meaning is not None
                    else False
                    if self._dynamic_theory()
                    else self._theory_understood(variant, text, intent)
                )
                if not understood:
                    return self._hold_theory(
                        variant, text, now, messages, events, wrong_answer=meaning is False
                    )
            spoken = self._theory_feedback(
                variant, text, intent, by_meaning, meaning_checked=meaning is not None
            )
            self._flag(now, events, spoken, f"{node_id}:{self._ref}")
            feedback = TeachMessage(
                MessageKind.FEEDBACK, spoken.text, node_id, source=spoken.source, rejected=spoken.rejected
            )
            self._say(now, messages, events, feedback)
            return self._advance(now, messages, events)
        node = self.chapter.node(node_id)
        if self._ref == RECALL:
            return self._on_recall(
                judge_retell(node_id, text, node.explain), intent, now, messages, events, text
            )
        words = self._retell_words(node_id)  # REFORM-6: what the child said in this wait, read together
        judged = self._judge_meaning(judge_retell(node_id, words, node.explain), node, intent)
        closing = self._held() and not self._model_teaching()
        if (
            not closing
            and judged.score < self.config.retell_pass
            and (intent is None or intent in _NOT_UNDERSTOOD)
        ):
            return self._hold_retell(judged, node, text, now, messages, events)
        events.append(self._record(now, EventType.RETELL_JUDGED, judged))
        if self._model_teaching() and judged.score >= self.config.retell_pass:
            spoken = self.speaker.bridge(
                text,
                asked=self._prompt or node.explain.prompt,
                explanation=self._idea(node),
                judged="đúng",
                lead="",
                recent=self._recent(4),
            )
            self._say(now, messages, events, self._feedback(spoken, node_id))
            return self._advance(now, messages, events)
        if intent is not None and not judged.ideas_found:
            # "Con không biết", "là sao ạ?", "chán quá": remind the main idea instead of only saying that
            # it was not heard; the node policy then asks again or moves on, as for any retell.
            key = "retell_affect" if intent == Outcome.NEGATIVE_AFFECT else "retell_help"
            idea = self._en_idea(node, text) if self._english else self._idea(node)  # DI-183: not the list
            spoken = self._bridged(key, "idea", idea, text, asked=node.explain.prompt, judged="chưa rõ")
            self._flag(now, events, spoken, f"{node_id}:{self._ref or 'RETELL'}")
            self._say(now, messages, events, self._feedback(spoken, node_id))
            return self._advance(now, messages, events)
        if self._english:  # ENG-5i (DI-180): the model's lead, the missing idea word for word after it
            spoken = self._en_retell(judged, node, text, closing)
            self._say(now, messages, events, self._feedback(spoken, node_id))
            return self._advance(now, messages, events)
        if judged.score >= self.config.retell_pass:
            said = self._phrase("retell_good")
            if self._english and len(judged.ideas_found) < judged.ideas_total:
                # DI-156 (L-2): enough to go on, not every idea: the child hears which one is missing instead
                # of "đúng ý rồi" and the same question again
                said = self._phrase("retell_partial", part=self._rule_part(node, judged.ideas_found))
        else:
            said = self._phrase("retell_partial" if judged.ideas_found else "retell_none")
            if self._english and judged.ideas_found:
                said = self._phrase("retell_partial", part=self._rule_part(node, judged.ideas_found))
            if closing:  # taught again once already: the right idea is said, then the step goes on
                said = f"{said} {self._phrase('retell_close', idea=self._idea(node))}"
        self._say(now, messages, events, TeachMessage(MessageKind.FEEDBACK, said, node_id))
        return self._advance(now, messages, events)

    def _en_retell(self, judged: RetellJudged, node: Node, text: str, closing: bool) -> Spoken:
        """DI-180 (with DI-156): the judged retell of an English session. The lead is the model's on what the
        child said; the idea still missing (or the right idea, closing) is the approved sentence after it."""
        asked = self._prompt or node.explain.prompt
        s = self._persona["s"]
        if judged.score >= self.config.retell_pass and len(judged.ideas_found) >= judged.ideas_total:
            return self._en_lead(
                "retell_good", text, approved="", asked=asked, fallback=self._phrase("retell_good")
            )
        if judged.ideas_found:
            part = self._rule_part(node, judged.ideas_found)
            approved = f"Còn một ý {s} chưa nói: {part}"
            fallback = self._phrase("retell_partial", part="\x00").partition("\x00")[0]
            fallback = fallback.rsplit("Còn một ý", 1)[0].strip()
            key = "retell_partial"
        else:
            approved, fallback, key = "", self._phrase("retell_none"), "retell_none"
        if closing and judged.score < self.config.retell_pass:
            approved = f"{approved} {self._phrase('retell_close', idea=self._en_idea(node, text))}".strip()
        return self._en_lead(
            key, text, approved=approved, asked=asked, fallback=fallback, ground=self._en_idea(node, text)
        )

    # ------------------------------------------------------------------ REFORM-6: taught again, meaning

    def _model_teaching(self) -> bool:
        return bool(self.speaker and self.speaker.allow_knowledge and self.speaker.router is not None)

    def _held(self) -> bool:
        """The child was already taught again in this wait (read from the events: a resumed session knows)."""
        last = max(
            (i for i, e in enumerate(self.events) if e.event_type == EventType.NODE_DECISION), default=-1
        )
        return any(
            e.event_type == EventType.TEACH_MESSAGE_SENT and e.payload.get("ref") == HOLD_REF
            for e in self.events[last + 1 :]
        )

    def _has_content(self, text: str) -> bool:
        """Words worth reading for meaning: not a question and not a few words."""
        n = len(re.findall(r"[^\W\d_]+", text))  # words: a number alone is no sentence
        return n >= MIN_MEANING_WORDS and not (asks_question(text) and n <= MIN_MEANING_WORDS + 1)

    def _accepts(self, variant: TheoryVariant, text: str) -> bool:
        accept = phrase_regex(variant.accept) if variant.accept else None
        # "ko" is "không": the short forms children type count as the words they stand for
        return accept is not None and any(
            accept.search(t) for t in (normalize_text(text), expand_short_forms(text))
        )

    def _theory_understood(self, variant: TheoryVariant, text: str, intent: Outcome | None) -> bool:
        """3.3: the child showed the idea (or the answer is not graded and not a question). The rest is taught
        again once."""
        if intent in _NOT_UNDERSTOOD:
            return False
        if variant.accept:
            return self._accepts(variant, text)
        return not asks_question(text)  # ADR-019: no list of right answers, so a reply is not judged

    def _dynamic_theory(self):
        return any(
            e.event_type == EventType.TEACH_MESSAGE_SENT
            and e.payload.get("node_id") == self._node
            and (
                e.payload.get("ref") == f"{self._ref}:GENERATED"
                or e.payload.get("ref") == f"{self._node}:GUIDED_THEORY"
            )
            for e in self.events
        )

    def _theory_by_meaning(self, variant: TheoryVariant, text: str, intent: Outcome | None) -> bool | None:
        """4.1: an answer in other words than the teacher's phrasings, shown right by a quote of the child."""
        if self.speaker is None or intent is not None:
            return None
        if not self.speaker.allow_knowledge:
            # Legacy strict-source sessions keep their original fallback and call ordering.
            if (
                not variant.accept
                or not variant.reply
                or self._accepts(variant, text)
                or not self._has_content(text)
            ):
                return None
        elif self._dynamic_theory():
            if asks_question(text):
                return None
            node = self.chapter.node(self._node)
            return self.speaker.theory_understanding(
                text, asked=self._prompt or "", node=node, recent=self._recent(6, include_last=True)
            )
        elif len(text.split()) < 2 or asks_question(text):
            return None
        assert self._node is not None
        node = self.chapter.node(self._node)
        ideas, _ = self.speaker.judge_meaning(
            text,
            asked=self._prompt or variant.ask,
            rule=node.method.rule,
            reference=[variant.reply or node.method.rule],
            ideas=[[variant.reply or node.method.rule]],
            found=[],
        )
        return bool(ideas) if getattr(self.speaker, "meaning_available", False) else None

    def _retell_words(self, node_id: str) -> str:
        """Everything the child said to the retell in this wait: the second try completes the first."""
        last = max(
            (i for i, e in enumerate(self.events) if e.event_type == EventType.NODE_DECISION), default=-1
        )
        mine = f"{node_id}:{self._ref or 'RETELL'}"
        return " ".join(
            e.payload["text"]
            for e in self.events[last + 1 :]
            if e.event_type == EventType.STUDENT_MESSAGE and e.payload.get("item_id") == mine
        )

    def _judge_meaning(self, judged: RetellJudged, node: Node, intent: Outcome | None) -> RetellJudged:
        """4.1: the model reads what the keywords did not find, once, only for a reply with content that
        is not yet enough. It adds ideas that carry a quote of the child, never takes one away."""
        if (
            self.speaker is None
            or intent is not None
            or judged.score >= self.config.retell_pass
            or not self._has_content(judged.text)
        ):
            return judged
        ideas, quotes = self.speaker.judge_meaning(
            judged.text,
            asked=node.explain.prompt,
            rule=node.method.rule,
            reference=[node.description, *[t.reply for t in node.theory if t.reply][:2]],
            ideas=node.explain.key_ideas,
            found=judged.ideas_found,
        )
        return with_meaning(judged, ideas, quotes, MEANING_CONFIDENCE)

    def _reteach_words(
        self,
        text: str,
        asked: str,
        node: Node,
        material: str,
        hide: re.Pattern[str] | None,
        forbid: Sequence[str],
    ) -> Spoken | None:
        if self.speaker is None:
            return None
        return self.speaker.reteach(
            text, asked=asked, rule=node.method.rule, material=material, forbid=forbid, answer=hide
        )

    def _hold_theory(
        self,
        variant: TheoryVariant,
        text: str,
        now: datetime,
        messages: list[TeachMessage],
        events: list[LoopEvent],
        *,
        wrong_answer: bool = False,
    ) -> TeachTurn:
        """3.3: the question stays; the idea is said again another way (the model's words, else another
        approved variant or the rule, one that does not give the answer), then asked again. Nothing is
        judged."""
        assert self._node is not None
        node = self.chapter.node(self._node)
        if self._dynamic_theory() and self.speaker and self.speaker.allow_knowledge:
            spoken = self.speaker.conversation_reply(
                text,
                asked=self._prompt or "",
                node=node,
                label="REPAIR",
                focus=(
                    "Con vừa trả lời sai: nhắc MỘT ý lý thuyết liên quan trước rồi giúp sửa một bước"
                    if wrong_answer
                    else "đáp vào điều con vừa nói, giúp một bước rõ hơn"
                ),
                recent=self._recent(6, include_last=True),
                ground=node.method.rule,
                objective_driven=True,
            )
            from cavat.modules.tutor.dialogue import question_tail

            if spoken.source == "LLM" and (actual := question_tail(spoken.text)):
                self._prompt = actual
            self._flag(now, events, spoken, HOLD_REF)
            self._say(
                now,
                messages,
                events,
                TeachMessage(
                    MessageKind.FEEDBACK,
                    spoken.text,
                    self._node,
                    HOLD_REF,
                    spoken.source,
                    rejected=spoken.rejected,
                ),
            )
            return TeachTurn(
                tuple(messages), tuple(events), self.awaiting, node_id=self._node, prompt=self._prompt
            )
        accept = phrase_regex(variant.accept) if variant.accept else None

        def reveals(t: str) -> bool:
            return accept is not None and any(
                accept.search(x) for x in (normalize_text(t), expand_short_forms(t))
            )

        if self._english:
            # DI-162 (L-8): what the child asked ("souvenirs là gì"), taught again short: the English brain's
            # words when it may speak (checked), else one sentence of the node's material on it
            spoken = self._english_reteach(text, node, self._prompt or variant.ask, reveals=reveals)
            return self._hold(now, spoken.text, spoken.source, spoken, messages, events)
        others = [t.text.strip() for t in node.theory if t.id != variant.id]
        pieces = [p for p in (*others, node.method.rule.strip()) if p and not reveals(p)]
        material = pieces[0] if pieces else variant.text.strip()
        spoken = self._reteach_words(
            text, self._prompt or variant.ask, node, material, accept, (variant.reply,)
        )
        lead = spoken.text if spoken else f"{self._phrase('hold_lead')} {material}"
        asked = self._phrase("hold_theory_ask", ask=self._prompt or variant.ask)
        source = spoken.source if spoken else "TEMPLATE"
        if spoken is not None:
            self._flag(now, events, spoken, f"{self._node}:{self._ref}")
        return self._hold(now, f"{lead} {asked}", source, spoken, messages, events)

    def _node_sentences(self, node: Node, reveals: Callable[[str], bool] | None = None) -> list[str]:
        """DI-162: the statements of a node's approved material (theory, replies, rule, worked steps), in
        order, once each; never a question, never one that gives away the answer that waits."""
        current = next((t for t in node.theory if t.id == self._ref), None)
        # the approved explanation of what waits first (the reply of the theory asked, the rule), then others
        texts = [current.reply if current else "", node.method.rule]
        texts += [*(t.reply for t in node.theory if t.reply), *(t.text for t in node.theory)]
        texts += [step for w in node.worked_examples for step in w.steps]
        out: list[str] = []
        for text in texts:
            for sentence in _SENTENCES.split(" ".join((text or "").split())):
                sentence = sentence.strip()
                if (
                    len(sentence.split()) >= 4
                    and not sentence.endswith("?")
                    and sentence not in out
                    and not (reveals and reveals(sentence))
                ):
                    out.append(sentence)
        return out

    def _english_reteach(
        self, text: str, node: Node, asked: str, *, reveals: Callable[[str], bool] | None = None
    ) -> Spoken:
        """DI-162 (L-8): the child asked to be taught again ("con chưa hiểu, cô giảng lại", "souvenirs là
        gì?"). The English brain says it short, on what was asked, with the node's material as ground and its
        validator as the net (``EnglishRenderer.explain_again``). Without a model, or when its words fail the
        checks: the sentence of the material that shares the most words with what was asked, else the first
        one the child has not heard in the last turns; then the question that waits. Never "cô chưa thể giải
        thích", never the whole theory again."""
        from cavat.modules.tutor.dialogue import question_tail

        ask = question_tail(asked) or asked
        variant = next((t for t in node.theory if t.id == self._ref), None)
        if reveals is None and self.awaiting == Awaiting.THEORY_REPLY and variant and variant.accept:
            accept = phrase_regex(variant.accept)

            def reveals(t: str) -> bool:  # the theory question's own answer is not taught "again"
                return any(accept.search(x) for x in (normalize_text(t), expand_short_forms(t)))

        material = self._node_sentences(node, reveals)
        covering = _covering_sentence(text, material)
        rejected: tuple[tuple[str, ...], ...] = ()
        explain = getattr(self.item_renderer, "explain_again", None)
        anchor = next(iter((*node.checks, *node.completion, *node.practice)), None)
        if callable(explain) and anchor is not None:
            grounds = tuple(dict.fromkeys(g for g in (covering, self._idea(node), *material[:2]) if g))
            said = explain(
                student_text=text,
                asked=ask,
                grounds=grounds,
                recent=self._recent(6),
                item=self.chapter.item(anchor),  # the validator's leak check: the node's own check item
                package=self.chapter.lesson_of(anchor),
            )
            if said is not None and said.text and not (reveals and reveals(said.text)):
                return said
            rejected = said.rejected if said is not None else ()
        heard = " ".join(t for role, t in self._recent(10, include_last=True) if role == "tutor")
        fresh = [m for m in material if m not in heard]
        sentence = (
            covering if covering and covering not in heard else (fresh or material or [self._idea(node)])[0]
        )
        back = self._phrase("reteach_ask", ask=ask) if ask else ""
        return Spoken(f"{self._phrase('reteach_lead')} {sentence} {back}".strip(), "TEMPLATE", (), rejected)

    def _item_words(self, item_id: str) -> str:
        item = self.chapter.item(item_id)
        accept = getattr(item.answer, "accept", None) or ()
        return " ".join([item.stem, *(str(a) for a in accept)])

    def _en_idea(self, node: Node, about: str, *, strict: bool = False) -> str:
        """ENG-5i (DI-183): the idea of an English node said for one question. A rule that lists every phrase
        ("…: swim; take photos; collect seashells; …") is cut to its idea and the phrases that share an
        English word with ``about`` (else the first one; with ``strict``, nothing at all)."""
        rule = self._idea(node)
        listed = _LISTED.match(rule.strip())
        if not listed:
            return rule
        idea = listed.group("idea").strip()
        phrases = [p.strip(" .") for p in rule.split(":", 1)[1].split(";") if p.strip(" .")]
        if len(phrases) < 2:
            phrases = [p.strip(" .") for p in rule.split(":", 1)[1].split(",") if p.strip(" .")]

        def content(text: str) -> set[str]:
            found = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", text)} - _EN_GRAMMAR
            return found | {_PAST_BASE.get(w, w) for w in found}

        words = content(about)
        scored = sorted(((len(content(p) & words), -i, p) for i, p in enumerate(phrases)), reverse=True)
        if not scored or scored[0][0] == 0:
            return "" if strict else f"{idea}, ví dụ: {phrases[0]}."
        return f"{idea}, ví dụ: {scored[0][2]}."

    def _idea(self, node: Node) -> str:
        """An actual explanation, never a goal such as 'Con xác định đúng…' read out as teaching."""
        return node.method.rule or next((t.reply for t in node.theory if t.reply), "")

    def _chat_back(self, text: str) -> Spoken:
        """Talk outside the lesson: the model answers like a person and rejoins the step, else the approved
        sentence; the question that waits is said after either."""
        assert self._prompt is not None
        if self.speaker is not None:
            said = self.speaker.chat(text, asked=self._prompt, recent=self._recent(4))
            if said.text:
                return Spoken(f"{said.text} {self._prompt}", "LLM", (), said.rejected, said.safety_flag)
            if said.rejected:
                back = self._bridged(
                    "off_topic", "ask", self._prompt, text, asked=self._prompt, judged="chưa rõ"
                )
                return Spoken(
                    back.text, back.source, back.sources, said.rejected, said.safety_flag, back.refused
                )
        return self._bridged("off_topic", "ask", self._prompt, text, asked=self._prompt, judged="chưa rõ")

    def _another_way(
        self, text: str, now: datetime, node_id: str, messages: list[TeachMessage], events: list[LoopEvent]
    ) -> TeachTurn:
        """BRAIN-1: "hỏi cái khác mà": the same idea asked in another way (the model's), else the approved
        question after a sentence that agrees. Nothing is judged; the wait stays."""
        assert self._prompt is not None
        spoken = (
            self.speaker.ask_another_way(
                text, asked=self._prompt, node_name=self.chapter.node(node_id).name, recent=self._recent(4)
            )
            if self.speaker is not None
            else Spoken("", "TEMPLATE")
        )
        said = spoken.text or self._phrase("another_way", ask=self._prompt)
        self._flag(now, events, spoken, f"{node_id}:{self._ref or 'RETELL'}")
        feedback = TeachMessage(
            MessageKind.FEEDBACK,
            said,
            node_id,
            source="LLM" if spoken.text else "TEMPLATE",
            rejected=spoken.rejected,
        )
        self._say(now, messages, events, feedback)
        return TeachTurn(tuple(messages), tuple(events), self.awaiting, node_id=node_id, prompt=self._prompt)

    def _hold_retell(
        self,
        judged: RetellJudged,
        node: Node,
        text: str,
        now: datetime,
        messages: list[TeachMessage],
        events: list[LoopEvent],
    ) -> TeachTurn:
        """3.3: the retell stays; the part of the rule the child has not said is given and asked back in the
        child's own words (a small question instead of the sample said twice)."""
        part = self._rule_part(node, judged.ideas_found)
        if self._english:
            # ENG-5i (DI-180): the model's lead on what the child said, then the missing idea and the ask
            approved = f"{self._persona['T']} nhắc ý này: {part} {self._phrase('hold_retell_ask')}"
            fallback = self._phrase("hold_retell", part="\x00").partition("\x00")[0]
            fallback = fallback.rsplit(f"{self._persona['T']} nhắc ý này", 1)[0].strip()
            if judged.ideas_found:
                fallback = f"Ý đó {self._persona['s']} nói đúng rồi. {fallback}"
            spoken = self._en_lead(
                "hold_retell", text, approved=approved, asked=self._prompt or node.explain.prompt,
                fallback=fallback, ground=part,
            )  # fmt: skip
            return self._hold(now, spoken.text, spoken.source, spoken, messages, events)
        if self._model_teaching():
            spoken = self.speaker.conversation_reply(
                text,
                asked=self._pending_question(self._prompt or node.explain.prompt),
                node=node,
                label="REPAIR",
                focus="Giúp con hiểu ý còn thiếu rồi mời con giải thích lại ý đó; chưa đủ bằng chứng KC",
                ground=part,
                recent=self._recent(6, include_last=True),
                objective_driven=False,
            )
            return self._hold(now, spoken.text, spoken.source, spoken, messages, events)
        spoken = self._reteach_words(text, node.explain.prompt, node, part, None, ())
        lead = spoken.text if spoken else self._phrase("hold_retell", part=part)
        if judged.ideas_found and spoken is None:
            lead = f"Ý đó con nói đúng rồi. {lead}"
        source = spoken.source if spoken else "TEMPLATE"
        if spoken is not None:
            self._flag(now, events, spoken, f"{self._node}:RETELL")
        return self._hold(now, f"{lead} {self._phrase('hold_retell_ask')}", source, spoken, messages, events)

    def _last_retell(self, node_id: str) -> RetellJudged | None:
        """DI-156: the last retell of ``node_id`` judged in this session (not a recall of it)."""
        for e in reversed(self.events):
            if (
                e.event_type == EventType.RETELL_JUDGED
                and e.payload.get("node_id") == node_id
                and e.payload.get("purpose", "RETELL") != RECALL
            ):
                return RetellJudged.model_validate(e.payload)
        return None

    def _rule_part(self, node: Node, found: Sequence[int]) -> str:
        """The sentence of the rule that says the first idea not said yet (else the first sentence). ENG-5h
        (DI-173): a sentence that lists every phrase of the node keeps its idea and the first example."""
        part = self._rule_sentence(node, found)
        listed = _LISTED.match(part.strip()) if self._english else None
        if listed:
            return f"{listed['idea'].strip()}, ví dụ: {listed['first'].strip()}."
        return part

    def _rule_sentence(self, node: Node, found: Sequence[int]) -> str:
        source = " ".join([node.method.rule, *(t.reply for t in node.theory if t.reply)])
        sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", source.strip()) if x.strip()]
        for i, phrasings in enumerate(node.explain.key_ideas):
            if i in found:
                continue
            for sentence in sentences:
                if any(contains_phrase(sentence, p) for p in phrasings):
                    return sentence
            break
        return sentences[0] if sentences else self._idea(node)

    def _hold(
        self,
        now: datetime,
        text: str,
        source: str,
        spoken: Spoken | None,
        messages: list[TeachMessage],
        events: list[LoopEvent],
    ) -> TeachTurn:
        assert self._node is not None
        rejected = spoken.rejected if spoken else ()
        self._say(
            now,
            messages,
            events,
            TeachMessage(MessageKind.FEEDBACK, text, self._node, HOLD_REF, source, rejected=rejected),
        )
        return TeachTurn(
            tuple(messages), tuple(events), self.awaiting, node_id=self._node, prompt=self._prompt
        )

    def _confirm_open(self) -> bool:
        """REFORM-5: the last thing the tutor said, before the message being read, was the question about
        a few unreadable letters. Read from the events, so a resumed session knows it too."""
        for e in reversed(self.events[:-1]):  # the last event is the message being read
            if e.event_type == EventType.TEACH_MESSAGE_SENT:
                return e.payload.get("ref") == CONFIRM_REF
        return False

    def _confirmed(self, text: str) -> str:
        """REFORM-5: "ừ", "đúng rồi" after "cô đoán con muốn nói là con chưa biết làm, đúng không?" is read
        as the guess it confirms ("con không biết"); anywhere else it is read as typed."""
        if not is_affirmation(text) or not self._confirm_open():
            return text
        guess = next(
            (e.payload for e in reversed(self.events) if e.event_type == EventType.MESSAGE_READ), None
        )
        intent = intent_of_guess((guess or {}).get("guessed_meaning", ""))
        return CONFIRMED_TEXT[intent] if intent is not None else text

    def _ask_confirm(
        self, text: str, now: datetime, node_id: str, messages: list[TeachMessage], events: list[LoopEvent]
    ) -> TeachTurn:
        """REFORM-5 (3.1): ask what a few unreadable letters meant, in the question's own wait. The reading
        (a rule's, or the model's guess and question) is recorded; the question the model proposed is said
        only if ``clarification_problems`` finds nothing wrong with it."""
        ref = f"{node_id}:{self._ref or 'RETELL'}"
        turn = self._replies_since_decision()
        last = max(
            (i for i, e in enumerate(self.events) if e.event_type == EventType.NODE_DECISION), default=-1
        )
        spent = sum(
            1
            for e in self.events[last + 1 :]
            if e.event_type == EventType.MESSAGE_READ and e.payload.get("source") == "LLM"
        )
        reading = read_unclear(
            self.item_reader,
            stem=self._prompt or "",
            last_tutor=self._prompt or "",
            said=text,
            turn=turn,
            allow_model=spent < MAX_INTENT_READS_PER_ITEM,
        )
        events.append(
            self._record(
                now,
                EventType.MESSAGE_READ,
                MessageRead(
                    item_id=ref,
                    turn=turn,
                    label=reading.label,  # type: ignore[arg-type]
                    source=reading.source,
                    guessed_meaning=reading.guessed_meaning,
                    clarification=reading.clarification,
                ),
            )
        )
        question, source = reading.clarification, "LLM"
        if not question or clarification_problems(question, self._persona["s"]):
            meaning = without_subject(reading.guessed_meaning)
            if reading.label == "AMBIGUOUS_TYPO" and meaning:
                question = self._phrase("confirm_typo", meaning=meaning)
            else:
                question = self._phrase("confirm_mash")
            source = "TEMPLATE"
        self._say(
            now, messages, events, TeachMessage(MessageKind.FEEDBACK, question, node_id, CONFIRM_REF, source)
        )
        return TeachTurn(tuple(messages), tuple(events), self.awaiting, node_id=node_id, prompt=self._prompt)

    def _on_recall(
        self,
        judged: RetellJudged,
        intent: Outcome | None,
        now: datetime,
        messages: list[TeachMessage],
        events: list[LoopEvent],
        text: str = "",
    ) -> TeachTurn:
        """DI-52: the recall of an earlier node is judged like a retell (evidence on that node), then bridged
        to the node being learnt; a recall not good enough gets the earlier node's main idea first."""
        prior = self.chapter.node(judged.node_id)
        if self._model_teaching() and judged.score < self.config.retell_pass:
            return self._hold_retell(judged, prior, text, now, messages, events)
        judged = judged.model_copy(update={"purpose": RECALL})
        events.append(self._record(now, EventType.RETELL_JUDGED, judged))
        if self._model_teaching():
            spoken = self.speaker.bridge(
                text,
                asked=self._prompt or self._recall_ask(prior.id),
                explanation=self._idea(prior),
                judged="đúng",
                lead="",
                recent=self._recent(4),
            )
            self._say(now, messages, events, self._feedback(spoken, prior.id, RECALL))
            return self._advance(now, messages, events)
        name = self.chapter.node(self._for).name if self._for else prior.name
        if self._english and (
            judged.score >= self.config.retell_pass or (judged.ideas_found and intent is None)
        ):
            good = judged.score >= self.config.retell_pass
            key = "recall_good" if good else "recall_partial"
            tail = f"Mình dùng điều đó cho bài {name} nhé."
            idea = self._en_idea(prior, text)
            approved = tail if good else f"{self._persona['T']} nhắc lại nhé: {idea} {tail}"
            cut = " Mình dùng" if good else f" {self._persona['T']} nhắc"
            spoken = self._en_lead(
                key,
                text,
                approved=approved,
                asked=self._recall_ask(prior.id),
                fallback=self._phrase(key, name=name, idea=idea).split(cut)[0],
                ground=idea,
            )
            self._say(now, messages, events, self._feedback(spoken, prior.id, RECALL))
            return self._advance(now, messages, events)
        if judged.score >= self.config.retell_pass:
            said = self._phrase("recall_good", name=name)
        elif judged.ideas_found and intent is None:
            said = self._phrase("recall_partial", idea=self._idea(prior), name=name)
        else:
            asked = self._recall_ask(prior.id)
            idea = self._en_idea(prior, text) if self._english else self._idea(prior)  # DI-183: not the list
            spoken = self._bridged(
                "recall_help", "idea", idea, text, asked=asked, judged="chưa rõ", name=name
            )
            self._flag(now, events, spoken, f"{prior.id}:{RECALL}")
            self._say(now, messages, events, self._feedback(spoken, prior.id, RECALL))
            return self._advance(now, messages, events)
        self._say(now, messages, events, TeachMessage(MessageKind.FEEDBACK, said, prior.id, RECALL))
        return self._advance(now, messages, events)

    def _recall_ask(self, prior_id: str) -> str:
        prior = self.chapter.node(prior_id)
        return recall_question(prior) or self._phrase("recall_ask", prior=prior.name)

    def _theory_feedback(
        self,
        variant: TheoryVariant,
        text: str,
        intent: Outcome | None,
        by_meaning: bool = False,
        *,
        meaning_checked: bool = False,
    ) -> Spoken:
        """Right, not quite, or no attempt: the reason (`reply`) in each case. Never graded (ADR-019).

        An attempt that is not right gets, with a speaker, one sentence on what the child said before the
        approved reply (RAG-2): the reply itself stays word for word.
        """
        if self._dynamic_theory() and self.speaker and self.speaker.allow_knowledge:
            return self.speaker.theory_feedback(
                text,
                asked=self._prompt or "",
                node=self.chapter.node(self._node),
                correct=by_meaning,
                recent=self._recent(6, include_last=True),
            )
        if not variant.reply:
            if self._english:  # DI-180
                return self._en_lead(
                    "theory_ack", text, approved="", asked=self._prompt or variant.ask,
                    fallback=self._phrase("theory_ack"),
                )  # fmt: skip
            return Spoken(self._phrase("theory_ack"), "TEMPLATE")
        reply = variant.reply
        if intent == Outcome.NEGATIVE_AFFECT:
            return self._bridged(
                "theory_affect", "reply", reply, text, asked=self._prompt or variant.ask, judged="chưa rõ"
            )
        if intent is not None or (_bare_no(text) and not _yes_no(variant.ask)):
            # "ko" to "phân số nào?" is "con không biết" (seen live), not a wrong answer; to "có dài hơn
            # không?" it is an answer and goes on to the check below.
            return self._bridged(
                "theory_explain", "reply", reply, text, asked=self._prompt or variant.ask, judged="chưa rõ"
            )
        # REFORM-6 (4.1): right by the keywords, or by words a quote of the child shows carry the idea
        if by_meaning or (not meaning_checked and self._accepts(variant, text)):
            return self._bridged(
                "theory_right", "reply", reply, text, asked=self._prompt or variant.ask, judged="đúng"
            )
        judged, lead = ("chưa đúng", "theory_check_lead") if variant.accept else ("chưa rõ", "theory_ack")
        if self._english:  # DI-180
            key = "theory_check" if variant.accept else "theory_ack"
            return self._en_lead(
                key,
                text,
                approved=variant.reply,
                asked=self._prompt or variant.ask,
                fallback=self._phrase(lead),
            )
        if self.speaker is None:
            return Spoken(f"{self._phrase(lead)} {variant.reply}", "TEMPLATE")
        return self.speaker.bridge(
            text,
            asked=self._prompt or variant.ask,
            explanation=variant.reply,
            judged=judged,
            lead=self._phrase(lead),
            recent=self._recent(4),
        )

    def _conversational_input(self, text, now, seconds, modality):
        if (
            not self.speaker
            or not getattr(self.item_reader, "semantic", False)
            or not self._node
            or signals_distress(text)
            or not text.strip()
        ):
            return None
        from cavat.modules.assessment.student_intent import is_bare_negation
        from cavat.modules.tutor.prompt_builder import Turn
        from cavat.modules.tutor.reader import Reading

        # Named theory questions keep the RAG/internet path and its source log.
        if self.speaker.is_question(text) and scoped_query(text, self.speaker.index, self._node):
            return None
        recent = self._recent(6, include_last=True)
        from cavat.core.vi_text import fold, normalize
        from cavat.modules.tutor.conversation import conversation_signal

        if (
            self.awaiting == Awaiting.THEORY_REPLY
            and _yes_no(self._prompt or "")
            and fold(normalize(text)) in {"u", "vang", "dung", "phai", "co", "khong", "sai"}
        ):
            return None  # these may answer the mathematics, rather than acknowledge instruction
        last = next((said for role, said in reversed(recent) if role == "tutor"), self._prompt or "")
        reading = conversation_signal(text, last)
        if (reading is None or reading.label != "CONTINUE") and not self.speaker.allow_knowledge:
            return None  # strict-source mode still resumes a pending question without teaching outside RAG
        if reading is None:
            if not self.speaker.knowledge_active:
                return None
            reading = self.item_reader.read_dialogue(
                stem=self._prompt or "",
                last_tutor=last,
                said=text,
                turn=self._replies_since_decision() + 1,
                recent=[Turn(role, said) for role, said in recent],
                phase=str(self.awaiting),
            )
        if reading is None and is_bare_negation(text):
            reading = Reading("AMBIGUOUS_REPLY")
        if not reading or reading.label not in (
            "AMBIGUOUS_REPLY",
            "REPAIR",
            "DECLINE",
            "CONTINUE",
            "REACTION",
        ):
            return None
        ref = f"{self._node}:DIALOGUE"
        message = StudentMessage(
            item_id=ref, kind="MESSAGE", text=text, seconds=seconds, modality=modality, dialogue_version=3
        )
        events = [self._record(now, EventType.STUDENT_MESSAGE, message)]
        node = self.chapter.node(self._node)
        if reading.label == "CONTINUE" and not self.speaker.knowledge_active:
            spoken = Spoken(
                "Cô xin lỗi vì đã lạc đề. Mình quay lại bài nhé. Con làm tiếp câu đang chờ trên màn hình."
                if "nhận lỗi lạc đề" in reading.focus
                else f"Ừ, mình thử nhé. {self._prompt}",
                "TEMPLATE",
            )
        elif self._english and reading.label == "REPAIR":
            # DI-162 (L-8): "con chưa hiểu, cô giảng lại giúp con" in an English lesson is taught again short;
            # the grounded speaker has no model in an English session (DI-140) and said "cô chưa thể giải
            # thích"
            asked = (
                self._pending_question(self._prompt or "")
                if self.awaiting == Awaiting.RETELL
                else self._prompt or ""
            )
            spoken = self._english_reteach(text, node, asked)
        else:
            ground = next((t.reply for t in node.theory if t.id == self._ref), "") or node.method.rule
            spoken = self.speaker.conversation_reply(
                text,
                asked=self._pending_question(self._prompt or "")
                if self.awaiting == Awaiting.RETELL
                else self._prompt or "",
                node=node,
                focus=reading.focus,
                label=reading.label,
                recent=recent,
                ground=ground,
                objective_driven=self.awaiting == Awaiting.THEORY_REPLY,
            )
        if (
            self.awaiting == Awaiting.THEORY_REPLY
            and reading.label in ("CONTINUE", "REPAIR", "REACTION")
            and spoken.source == "LLM"
            and not self._english  # DI-162: the English reteach ends with the question that waits, unchanged
        ):
            from cavat.modules.tutor.dialogue import question_tail

            if actual := question_tail(spoken.text):
                self._prompt = actual
                ref = f"{self._node}:GUIDED_THEORY"
        messages = []
        self._flag(now, events, spoken, ref)
        self._say(
            now,
            messages,
            events,
            TeachMessage(
                MessageKind.FEEDBACK, spoken.text, self._node, ref, spoken.source, rejected=spoken.rejected
            ),
        )
        return TeachTurn(
            tuple(messages), tuple(events), self.awaiting, node_id=self._node, prompt=self._prompt
        )

    def _on_question(
        self, text: str, now: datetime, node_id: str, messages: list[TeachMessage], events: list[LoopEvent]
    ) -> TeachTurn:
        """A question of the child while a theory question or a retell waits (RAG-2, DI-39): answered from the
        retrieved passages, or kept for the teacher; then the question that waits is asked again."""
        assert self.speaker is not None
        if self.awaiting == Awaiting.ANSWER:
            assert self.tutor is not None
            from cavat.modules.tutor.dialogue import question_tail

            ask = question_tail(self.tutor.last_tutor) or self.tutor._resume_question()
            ref = f"{self.tutor.item.id}:QUESTION"
        else:
            assert self._prompt is not None
            ask, ref = self._prompt, f"{node_id}:{self._ref or 'RETELL'}"
        if not self.speaker.knowledge_active and self._answers_since_decision() >= MAX_QUESTIONS_PER_WAIT:
            parked = QuestionParked(node_id=node_id, text=text, reason="LIMIT")
            events.append(self._record(now, EventType.QUESTION_PARKED, parked))
            said = TeachMessage(MessageKind.ANSWER, self._phrase("question_limit", ask=ask), node_id)
        elif self._english and self.awaiting != Awaiting.ANSWER:
            # ENG-5i (DI-180): a question in a theory or retell wait of an English session is answered by the
            # English brain from the node's material (checked; DI-162), else by its closest sentence, then
            # the question that waits; never "cô chưa tìm được câu trả lời chắc chắn trong tài liệu".
            spoken = self._english_reteach(text, self.chapter.node(node_id), ask)
            said = TeachMessage(
                MessageKind.ANSWER, spoken.text, node_id, source=spoken.source, rejected=spoken.rejected
            )
        else:
            hide = []
            if self.awaiting == Awaiting.THEORY_REPLY and self._ref is not None:
                variant = next(t for t in self.chapter.node(node_id).theory if t.id == self._ref)
                hide = [variant.reply]  # the question that waits keeps its answer to itself
            guard = None
            if self.awaiting == Awaiting.ANSWER:
                assert self.tutor is not None
                graded = self.tutor._last_graded
                ctx = RenderContext(
                    decision=PolicyDecision(Move.EXPLAIN),
                    item=self.tutor.item,
                    package=self.tutor.package,
                    state=self.tutor.state,
                    persona=self.tutor.package.persona,
                    free_numbers=True,
                    solved=graded is not None and graded.outcome == Outcome.CORRECT,
                )

                def guard(message: str) -> Sequence[str]:
                    if ctx.solved:
                        return ()
                    codes = tuple(
                        c
                        for c in validate_message(message, ctx).codes
                        if c in ("ANSWER_LEAK", "WRONG_PRAISE")
                    )
                    return (*codes, "ANSWER_LEAK") if singles_out_choice(message, ctx.item) else codes

            turn = self.speaker.answer(
                text, node_id=node_id, pending=ask, hide=hide, recent=self._recent(4), output_guard=guard
            )
            if turn.retrieval is not None:
                payload = RagRetrieved(**retrieval_payload(turn.retrieval, "QUESTION", node_id))
                events.append(self._record(now, EventType.RAG_RETRIEVED, payload))
            if turn.web is not None:  # WEB-1: what was looked up, and whether the child heard it
                looked = WebLooked(
                    node_id=node_id,
                    query=turn.web.asked or web_query(text),
                    source=turn.web.publisher or (self.speaker.web.name if self.speaker.web else ""),
                    title=turn.web.title,
                    url=turn.web.url,
                    answered=turn.kind == "ANSWERED",
                    version=WEB_VERSION,
                    excerpt=turn.web.text,
                    excerpt_hash=turn.web.excerpt_hash,
                    retrieval=turn.web.retrieval,
                    search_engine=turn.web.search_engine,
                )
                events.append(self._record(now, EventType.WEB_LOOKED, looked))
            if turn.kind == "ANSWERED":
                assert turn.spoken is not None
                self._flag(now, events, turn.spoken, ref)
                said = TeachMessage(
                    MessageKind.ANSWER,
                    (
                        f"{turn.spoken.text} {ask}"
                        if self.speaker.allow_knowledge
                        else f"{turn.spoken.text} {self._phrase('question_back', ask=ask)}"
                    ),
                    node_id,
                    source=turn.spoken.source,
                    sources=turn.spoken.sources,
                    rejected=turn.spoken.rejected,
                )
            else:
                reason = {"PARKED": "NOT_GROUNDED", "SAME_AS_CHECK": "SAME_AS_CHECK", "LATER": "LATER"}[
                    turn.kind
                ]
                parked = QuestionParked(node_id=node_id, text=text, reason=reason, later_node=turn.later_node)
                events.append(self._record(now, EventType.QUESTION_PARKED, parked))
                if turn.kind == "LATER":
                    assert turn.later_node is not None
                    name = self.chapter.node(turn.later_node).name
                    said = TeachMessage(
                        MessageKind.ANSWER, self._phrase("question_later", name=name, ask=ask), node_id
                    )
                else:
                    key = "question_parked" if turn.kind == "PARKED" else "question_same"
                    said = TeachMessage(MessageKind.ANSWER, self._phrase(key, ask=ask), node_id)
        self._say(now, messages, events, said)
        if self.awaiting == Awaiting.ANSWER:
            return self._waiting_for_item(messages, events)
        return TeachTurn(tuple(messages), tuple(events), self.awaiting, node_id=node_id, prompt=ask)

    def _pending_question(self, fallback: str) -> str:
        """Protect the question the child actually heard, including an ungraded retell scaffold."""
        from cavat.modules.tutor.dialogue import question_tail
        from cavat.modules.tutor.socratic import readiness_only

        for event in reversed(self.events):
            p = event.payload
            if event.event_type not in (EventType.TEACH_MESSAGE_SENT, EventType.TUTOR_MESSAGE_SENT):
                continue
            if p.get("operational") or p.get("ref") in ("MODEL_WAIT", "GREETING_ONLY"):
                continue
            if p.get("node_id") not in (None, self._node):
                continue
            if question := question_tail(p.get("text", "")):
                if readiness_only(question):
                    continue
                return question
        return fallback

    def _recent(self, n: int, *, include_last: bool = False) -> list[tuple[str, str]]:
        """The last ``n`` turns before the message being answered: (role, text), oldest first."""
        said = []
        for e in self.events if include_last else self.events[:-1]:
            if (
                e.payload.get("operational")
                or e.payload.get("ref") == "MODEL_WAIT"
                or str(e.payload.get("item_id", "")).endswith((":MODEL_WAIT", ":OPENING_RETRY"))
            ):
                continue
            if e.event_type in (EventType.TEACH_MESSAGE_SENT, EventType.TUTOR_MESSAGE_SENT):
                said.append(("tutor", e.payload.get("text", "")))
            elif e.event_type == EventType.STUDENT_MESSAGE:
                said.append(("student", e.payload.get("text", "")))
        return said[-n:]

    def _answers_since_decision(self) -> int:
        """Replies to the child's questions since the last teaching decision."""
        last = max(
            (i for i, e in enumerate(self.events) if e.event_type == EventType.NODE_DECISION), default=-1
        )
        return sum(
            1
            for e in self.events[last + 1 :]
            if e.event_type == EventType.TEACH_MESSAGE_SENT and e.payload.get("kind") == MessageKind.ANSWER
        )

    def _flag(self, now: datetime, events: list[LoopEvent], spoken: Spoken, ref: str) -> None:
        """The model judged the child's words worrying (constitution rule 8): for the teacher to review."""
        if spoken.safety_flag:
            events.append(self._record(now, EventType.SAFETY_FLAGGED, SafetyFlagged(item_id=ref)))

    def _off_subject(self, text: str, now: datetime, seconds: float, modality: str) -> TeachTurn:
        """ENG-5b (DI-139, DI-141): a question of another subject. Not an attempt, not graded, no evidence,
        no hint: ``:OFF_TOPIC`` keeps it out of the item's replay and of the waits' counts. The tutor says
        the question belongs elsewhere and asks again what waits, word for word; nothing of the other
        subject is answered, looked up or sent to a model."""
        ref = self.tutor.item.id if self.awaiting == Awaiting.ANSWER and self.tutor else self._node
        said = StudentMessage(
            item_id=f"{ref}:OFF_TOPIC", kind="MESSAGE", text=text, seconds=seconds, modality=modality
        )
        events = [self._record(now, EventType.STUDENT_MESSAGE, said)]
        messages: list[TeachMessage] = []
        if self.awaiting == Awaiting.ANSWER and self.tutor is not None:
            from cavat.modules.tutor.dialogue import question_tail

            # the question the child was last asked on the item ("vì sao…?"), else the item itself
            pending = question_tail(self.tutor.last_tutor or "") or self.tutor.item.stem
            if self._english and _INVITATION.search(pending):
                pending = self.tutor.item.stem  # DI-173: "trả lời giúp cô câu này: Con thử nói theo cô nha?"
            if self._english and not self._item_question(pending):
                # ENG-5i (DI-183): the last words of the tutor were not the item's question (a reply to a
                # feeling: "…hay mình học tiếp thật nhẹ nhàng nhé?"): the question the item waits for
                pending = self.tutor._resume_question()
            if pending in self.tutor.item.stem:
                # ENG-5c (L-6): the item's own question is asked again whole, not its last sentence ("Nếu
                # chưa, con sửa giúp bạn nhé?" lost what was to be corrected).
                pending = self.tutor.item.stem
            node_id = self._item_node(self.tutor.item.id)
        else:
            pending, node_id = self._prompt or "", self._node
        back = self._phrase("off_subject", lesson=self.chapter.package.title)
        source, rejected = "TEMPLATE", ()
        if pending and self._english:
            from cavat.modules.tutor.renderer import visible_stem

            # DI-157 (L-11): a long reading passage is not printed again whole, and from the second question
            # of another subject in a row only the question that waits is asked again
            asked_before = any(
                e.event_type == EventType.TEACH_MESSAGE_SENT and e.payload.get("ref") == OFF_SUBJECT_REF
                for e in self.events[-8:-1]
            )
            if asked_before:
                from cavat.modules.tutor.dialogue import question_tail

                pending = question_tail(pending) or visible_stem(pending)
            elif len(pending.split()) > 60:
                pending = visible_stem(pending)
        if pending and self._english:
            # ENG-5i (DI-180): the model's words on it (never the other subject's content: the question
            # itself does not reach it, DI-139), then the question that waits, word for word
            spoken = self._en_lead(
                "off_subject", text, approved=self._phrase("off_subject_back", question=pending),
                asked=pending, fallback=back,
            )  # fmt: skip
            back, source, rejected = spoken.text, spoken.source, spoken.rejected
        elif pending:
            back = f"{back} {self._phrase('off_subject_back', question=pending)}"
        self._say(
            now,
            messages,
            events,
            TeachMessage(
                MessageKind.FEEDBACK, back, node_id, ref=OFF_SUBJECT_REF, source=source, rejected=rejected
            ),
        )
        if self.awaiting == Awaiting.ANSWER:
            return self._waiting_for_item(messages, events)
        return TeachTurn(
            tuple(messages), tuple(events), self.awaiting, node_id=self._node, prompt=self._prompt
        )

    def _echo_streak(self, text: str) -> int:
        """ENG-5c (DI-151): how many student messages in a row, ``text`` the last, only repeat words the
        tutor said just before them. A graded right or partly right answer ends the run: repeating the
        tutor's model sentence is what a "nói theo cô" item asks for."""
        streak, last_tutor = 0, ""
        for e in self.events:
            if e.event_type in (EventType.TEACH_MESSAGE_SENT, EventType.TUTOR_MESSAGE_SENT):
                last_tutor = e.payload.get("text") or last_tutor
            elif e.event_type == EventType.STUDENT_MESSAGE:
                streak = streak + 1 if _echoes(e.payload.get("text", ""), last_tutor) else 0
            elif e.event_type == EventType.ANSWER_SUBMITTED and e.payload.get("outcome") in (
                Outcome.CORRECT,
                Outcome.PARTIAL,
            ):
                streak = 0
            elif e.event_type == EventType.NODE_DECISION and e.payload.get("action") == TeachAction.STOP_NODE:
                streak = 0
        return streak + 1 if _echoes(text, last_tutor) else 0

    def _stop_for_echo(self, text: str, now: datetime, seconds: float, modality: str) -> TeachTurn:
        """ENG-5c (L-4, DI-151): the child only repeats the tutor. The period stops with its reason
        (STOP_NODE, N-ECHO, "cần học lại" in the report) instead of turning on to the turn cap; the node
        policy then goes on as after any stopped period. ``:ECHO`` keeps the message out of the item's
        replay: the open item is left unresolved, nothing is graded."""
        state = teaching_state(self.events, self.config)
        ref = self.tutor.item.id if self.awaiting == Awaiting.ANSWER and self.tutor else self._node
        said = StudentMessage(
            item_id=f"{ref}:ECHO", kind="MESSAGE", text=text, seconds=seconds, modality=modality
        )
        events = [self._record(now, EventType.STUDENT_MESSAGE, said)]
        messages: list[TeachMessage] = []
        node_id = state.current.node_id if state.current is not None else self._node
        self._say(
            now, messages, events, TeachMessage(MessageKind.FEEDBACK, self._phrase("echo_stop"), node_id)
        )
        decision = NodeDecisionMade(
            action=TeachAction.STOP_NODE,
            node_id=node_id,
            rule_ids=["N-ECHO"],
            reason_codes=["ECHO_ONLY"],
            policy_version=self.config.version,
        )
        events.append(self._record(now, EventType.NODE_DECISION, decision))
        self.tutor, self.awaiting = None, None
        self._carry_out(decision, now, messages, events)
        return self._advance(now, messages, events)

    def _replies_since_decision(self) -> int:
        """Student messages since the last teaching decision, the current one included."""
        last = max(
            (i for i, e in enumerate(self.events) if e.event_type == EventType.NODE_DECISION), default=-1
        )
        return sum(
            1
            for e in self.events[last + 1 :]
            if e.event_type == EventType.STUDENT_MESSAGE
            and not str(e.payload.get("item_id", "")).endswith(
                (":SOCIAL", ":MODEL_WAIT", ":OPENING_RETRY", ":OFF_TOPIC")
            )
        )

    def on_hint_request(self, now: datetime, seconds: float = 0.0, *, source="BUTTON") -> TeachTurn:
        if self.awaiting != Awaiting.ANSWER or self.tutor is None:
            raise RuntimeError("a hint needs an open item")
        requested = HintRequested(item_id=self.tutor.item.id, seconds=seconds, source=source)
        return self._item_input(
            now, self._record(now, EventType.HINT_REQUESTED, requested), HINT_REQUEST_TEXT, seconds
        )

    def on_choice(self, choice_id: str, now: datetime, seconds: float = 0.0) -> TeachTurn:
        """A micro choice after OFFER_CHOICE: HINT asks for the next hint, RETRY only closes the choice
        (the item loop already reads the next message as a normal attempt)."""
        if not self.choice_open or choice_id not in CHOICES:
            raise RuntimeError(f"choice {choice_id!r} is not open")
        assert self.tutor is not None
        made = ChoiceMade(item_id=self.tutor.item.id, choice_id=choice_id, label=CHOICES[choice_id])
        recorded = self._record(now, EventType.CHOICE_MADE, made)
        if choice_id == CHOICE_RETRY:
            self._retry = True
            return self._waiting_for_item([], [*self._restart_mark(now, recorded), recorded])
        return self._item_input(now, recorded, HINT_REQUEST_TEXT, seconds)

    @property
    def choice_open(self) -> bool:
        return self.tutor is not None and self.tutor.phase == Phase.AWAITING_CHOICE and not self._retry

    def projection(self):
        return project_chapter([*self.history, *self.events], self.chapter, self.mastery)

    # ------------------------------------------------------------------ steps

    def _restart_mark(self, now: datetime, recorded: LoopEvent) -> list[LoopEvent]:
        """FIX-4: the ITEM_RESTARTED mark of an item that starts again, put before this input."""
        if self._restart is None:
            return []
        mark = self._event(now, EventType.ITEM_RESTARTED, ItemRestarted(item_id=self._restart))
        self.events.insert(self.events.index(recorded), mark)
        self._restart = None
        return [mark]

    def _item_input(self, now: datetime, recorded: LoopEvent, text: str, seconds: float) -> TeachTurn:
        assert self.tutor is not None
        self._retry = False
        marks = self._restart_mark(now, recorded)
        turn = self.tutor.on_student(text, seconds)
        events = [*marks, recorded, *self._tutor_events(now, turn.events)]
        item_id = self.tutor.item.id
        node_id = self._item_node(item_id)
        messages = [TeachMessage(MessageKind.ITEM, turn.text, node_id, item_id)]
        if not turn.resolved:
            prior = self._hint_from_earlier(item_id, node_id, turn.events)
            if prior is not None and not self._model_teaching():
                idea = self._idea(self.chapter.node(prior))
                if self._english:
                    # ENG-5i (DI-183): only what of the earlier lesson bears on this item, never its whole
                    # list of phrases; nothing when none of it does
                    about = self._item_words(item_id)
                    idea = self._en_idea(self.chapter.node(prior), about, strict=True)
                if idea:
                    text = self._phrase("recall_hint", prior=self.chapter.node(prior).name, idea=idea)
                    self._say(
                        now, messages, events, TeachMessage(MessageKind.FEEDBACK, text, prior, RECALL_HINT)
                    )
            return self._waiting_for_item(messages, events)
        self.tutor = None
        return self._advance(now, messages, events)

    def _advance(self, now: datetime, messages: list[TeachMessage], events: list[LoopEvent]) -> TeachTurn:
        """Decide and carry out steps until the student has something to do. Every event created here
        is already in ``self.events``; ``events`` collects the ones of this turn."""
        for _ in range(MAX_AUTO_STEPS):
            state = teaching_state(self.events, self.config)
            decision = decide(self.chapter, self.projection(), state, self.config)
            events.append(self._record(now, EventType.NODE_DECISION, decision))
            waiting = self._carry_out(decision, now, messages, events)
            if waiting is not None:
                return waiting
        raise RuntimeError("the node policy took too many steps without a student input")

    def _carry_out(
        self, d: NodeDecisionMade, now: datetime, messages: list[TeachMessage], events: list[LoopEvent]
    ) -> TeachTurn | None:
        a, node_id = d.action, d.node_id
        name = self.chapter.node(node_id).name if node_id else ""

        def say(message: TeachMessage) -> None:
            self._say(now, messages, events, message)

        if a == TeachAction.ENTER_NODE:
            key = "resume" if "RESUME" in d.reason_codes else "enter"
            if "SECOND_PASS" in d.reason_codes:
                key = (
                    "second_pass_same"
                    if {"SAME_EXAMPLE", "SAME_VARIANT"} & set(d.reason_codes)
                    else "second_pass"
                )
            say(TeachMessage(MessageKind.NODE, self._phrase(key, name=name), node_id))
        elif a == TeachAction.SWITCH_TO_PREREQUISITE:
            say(TeachMessage(MessageKind.NODE, self._phrase("switch", name=name), node_id))
        elif a == TeachAction.TEACH_THEORY:
            node = self.chapter.node(node_id)
            variant = next(t for t in node.theory if t.id == d.ref)
            # Live teaching is authored from the node objective; legacy offline sessions retain their scripts.
            lecture = (
                self.speaker.lesson_opening(
                    node,
                    variant.text,
                    recent=self._recent(4),
                    session_entry=not any(
                        e.event_type == EventType.TEACH_MESSAGE_SENT
                        and e.payload.get("kind") == MessageKind.THEORY
                        and e.payload.get("source") == "LLM"
                        for e in self.events
                    ),
                )
                if self.speaker is not None
                and self.speaker.allow_knowledge
                and self.speaker.router is not None
                else self.speaker.lecture(
                    variant.text,
                    ask=variant.ask,
                    node_name=node.name,
                    rule=node.method.rule,
                    recent=self._recent(4),
                    include_question=self.speaker.allow_knowledge,
                )
                if self.speaker is not None
                else Spoken("", "TEMPLATE")
            )
            self._flag(now, events, lecture, f"{node_id}:{d.ref}")
            # Never expose a teacher's activity script when generation is unavailable.
            from cavat.modules.tutor import brain

            generated = (
                self.speaker is not None and self.speaker.allow_knowledge and self.speaker.router is not None
            )
            body = lecture.text or (MODEL_WAIT_MESSAGE if generated else variant.text)
            if brain.teacher_voice(body):
                body = brain.child_voice(node.method.rule or variant.reply)
            if not body or brain.teacher_voice(body):
                body = f"Mình bắt đầu từng chút với bài {node.name} nhé."
            from cavat.modules.tutor.dialogue import question_tail

            actual_ask = question_tail(lecture.text) if lecture.text else ""
            actual_ask = actual_ask or ("" if generated else variant.ask)
            full_text = (
                body
                if generated or (lecture.text and question_tail(lecture.text))
                else f"{body} {actual_ask}"
            )
            say(
                TeachMessage(
                    MessageKind.THEORY,
                    full_text,
                    node_id,
                    f"{d.ref}:GENERATED" if generated else d.ref,
                    source="LLM" if lecture.text else "TEMPLATE",
                    rejected=lecture.rejected,
                )
            )
            return self._wait(Awaiting.THEORY_REPLY, node_id, d.ref, actual_ask, messages, events)
        elif a == TeachAction.ASK_RETELL:
            node = self.chapter.node(node_id)
            prompt = node.explain.prompt
            invite = (
                self.speaker.invite_retell(node, prompt=prompt, recent=self._recent(4))
                if self.speaker is not None
                else Spoken("", "TEMPLATE")
            )
            self._flag(now, events, invite, f"{node_id}:RETELL")
            if invite.text:
                prompt = invite.text  # BRAIN-1: said for what the child has just done; this is what waits
            elif (
                "EXPLANATION_MISSING" in d.reason_codes
                and self._english
                and (last := self._last_retell(node_id))
            ):
                # DI-156 (L-2): asked again, the retell says what the last one lacked, not the same words
                if len(last.ideas_found) < last.ideas_total:
                    prompt = self._phrase("retell_missing", part=self._rule_part(node, last.ideas_found))
                else:
                    prompt = self._phrase("retell_full_again", prompt=prompt)
            elif "EXPLANATION_MISSING" in d.reason_codes:
                prompt = f"{self._phrase('retell_again')} {prompt}"
            say(
                TeachMessage(
                    MessageKind.RETELL_PROMPT,
                    prompt,
                    node_id,
                    source="LLM" if invite.text else "TEMPLATE",
                    rejected=invite.rejected,
                )
            )
            return self._wait(Awaiting.RETELL, node_id, None, prompt, messages, events)
        elif a == TeachAction.RECALL_PRIOR:
            assert d.ref is not None and node_id is not None
            ask = self._recall_ask(d.ref)
            key = "recall_check" if "CHECK_FAILED" in d.reason_codes else "recall"
            text = self._phrase(key, name=name, prior=self.chapter.node(d.ref).name, ask=ask)
            if self._model_teaching():
                spoken = self.speaker.conversation_reply(
                    "",
                    asked=ask,
                    node=self.chapter.node(d.ref),
                    label="CONTINUE",
                    focus="Nhắc con vận dụng kiến thức nền này trước khi học phần đang chọn",
                    recent=self._recent(4),
                    objective_driven=False,
                )
                text = spoken.text
                say(
                    TeachMessage(
                        MessageKind.RETELL_PROMPT,
                        text,
                        d.ref,
                        RECALL,
                        spoken.source,
                        rejected=spoken.rejected,
                    )
                )
            else:
                say(TeachMessage(MessageKind.RETELL_PROMPT, text, d.ref, RECALL))
            self._for = node_id
            return self._wait(Awaiting.RETELL, d.ref, RECALL, ask, messages, events)
        elif a == TeachAction.SHOW_WORKED_EXAMPLE:
            example = next(w for w in self.chapter.node(node_id).worked_examples if w.id == d.ref)
            steps = "\n".join(f"Bước {i}: {step}" for i, step in enumerate(example.steps, 1))
            text = f"{self._phrase('example')}\nBài: {example.problem}\n{steps}\nĐáp số: {example.answer}."
            say(TeachMessage(MessageKind.EXAMPLE, text, node_id, d.ref))
        elif a in ITEM_ACTIONS:
            intro = {TeachAction.WARMUP_ITEM: "warmup", TeachAction.REVIEW_ITEM: "review"}.get(a)
            intro = intro or ("transfer" if a == TeachAction.TRANSFER_ITEM else None)
            if intro:
                say(TeachMessage(MessageKind.NODE, self._phrase(intro), node_id))
            return self._open_item(d, now, messages, events)
        elif a == TeachAction.PASS_NODE:
            say(TeachMessage(MessageKind.PASS, self._phrase("pass", name=name), node_id))
        elif a == TeachAction.STOP_NODE:
            rule = self.chapter.node(node_id).method.rule.strip()
            rule += "" if rule.endswith((".", "!", "?")) else "."
            say(TeachMessage(MessageKind.STOP, self._phrase("stop", name=name, rule=rule), node_id))
        elif a == TeachAction.FINISH:
            say(TeachMessage(MessageKind.SUMMARY, self._summary()))
            self.awaiting = Awaiting.NOTHING
            return TeachTurn(tuple(messages), tuple(events), Awaiting.NOTHING)
        return None

    def _open_item(
        self, d: NodeDecisionMade, now: datetime, messages: list[TeachMessage], events: list[LoopEvent]
    ) -> TeachTurn:
        assert d.ref is not None
        self.tutor = self._new_tutor(d)
        turn = self.tutor.start()
        events.extend(self._tutor_events(now, turn.events))
        messages.append(TeachMessage(MessageKind.ITEM, turn.text, self._item_node(d.ref), d.ref))
        return self._waiting_for_item(messages, events)

    def _new_tutor(
        self, d: NodeDecisionMade, reader: ContextReader | None = None, chooser: MoveChooser | None = None
    ) -> ItemTutor:
        assert d.ref is not None
        item, lesson = self.chapter.item(d.ref), self.chapter.lesson_of(d.ref)
        first_on_kc, kc_mastery, snapshot = self._kc_facts(d.ref)
        visit_start = max(
            (
                i
                for i, e in enumerate(self.events)
                if e.event_type == EventType.NODE_DECISION
                and e.payload.get("action") == TeachAction.TEACH_THEORY
            ),
            default=-1,
        )
        prior_items = {
            e.payload.get("item_id")
            for e in self.events[visit_start + 1 :]
            if e.event_type == EventType.EXPLANATION_SUBMITTED
            and (e.payload.get("reasoning_quality") or 0) >= 0.6
        }
        previous = next((e for e in reversed(self.events) if e.event_type == EventType.ITEM_RESOLVED), None)
        reason_seen = bool(
            previous
            and previous.payload.get("item_id") in prior_items
            and previous.payload.get("resolution") in (ItemResolution.INDEPENDENT, ItemResolution.SUPPORTED)
            and set(previous.payload.get("kc_ids", ())) & set(item.kc_ids)
            and item.transfer == "none"
            and self.chapter.item(previous.payload["item_id"]).answer.type == item.answer.type
            and self.chapter.item(previous.payload["item_id"]).cognitive_level == item.cognitive_level
        )
        node_id = self._item_node(d.ref)
        node = self.chapter.node(node_id) if node_id else None
        knowledge = (
            (node.method.rule, *(t.text for t in node.theory), *(t.reply for t in node.theory))
            if node
            else ()
        )
        return ItemTutor(
            item,
            lesson,
            ACTIVITY_FOR[d.action],
            self.item_renderer,
            self.validator,
            reader=reader or self.item_reader,
            explainer=self._explainer(self._item_node(d.ref)),
            chooser=chooser or self.item_chooser,
            first_on_kc=first_on_kc,
            kc_mastery=kc_mastery,
            snapshot=snapshot,
            reason_seen=reason_seen,
            knowledge=knowledge if not item.is_assessment else (),
        )

    def _kc_facts(self, item_id: str) -> tuple[bool, float | None, StudentSnapshot]:
        """DI-65: is no item of this session solved yet on one of the item's KCs, and the mastery of its node.
        PRIOR-1 (DI-66): the Student Model snapshot the policy's R-STRONG-PRIOR and R-WEAK-PRIOR read
        (blueprint 25.3: frozen at the start, updated within the session), from the same projection.
        Read from the events up to the item's decision, which is the last one live and on a rebuild alike."""
        last = max(
            (i for i, e in enumerate(self.events) if e.event_type == EventType.NODE_DECISION), default=-1
        )
        before = self.events[: last + 1]
        solved = {
            k
            for e in before
            if e.event_type == EventType.ITEM_RESOLVED
            and e.payload.get("resolution") in (ItemResolution.INDEPENDENT, ItemResolution.SUPPORTED)
            for k in e.payload.get("kc_ids", [])
        }
        first = any(k not in solved for k in self.chapter.item(item_id).kc_ids)
        node = self._item_node(item_id)
        nodes = project_chapter([*self.history, *before], self.chapter, self.mastery).nodes
        state = nodes.get(node or "")
        mastery = state.mastery / 100 if state is not None and state.mastery is not None else None
        known = {k: n for k, n in nodes.items() if n.mastery is not None}
        levels = [
            e.payload.get("max_hint_level", 0)
            for e in [*self.history, *before]
            if e.event_type == EventType.ITEM_RESOLVED
        ][-RECENT_ITEMS:]
        snapshot = StudentSnapshot(
            kc_mastery={k: n.mastery / 100 for k, n in known.items()},
            kc_confidence={k: n.confidence / 100 for k, n in known.items()},
            hint_dependency=sum(levels) / len(levels) / 7 if levels else 0.0,
        )
        return first, mastery, snapshot

    def _explainer(self, node_id: str | None) -> Callable[[str, str], Sequence[str]] | None:
        """Approved passages on what the child asks about in an item (CTX-1), from the speaker's index."""
        speaker = self.speaker
        if speaker is None:
            return None
        return lambda focus, last_tutor: speaker.passages(focus, node_id, context=last_tutor)

    def _hint_from_earlier(self, item_id: str, node_id: str | None, new: Iterable[TutorEvent]) -> str | None:
        """DI-53: the first wrong answer to an item of the current node brings back the idea of the earlier
        node it rests on: the home of the misconception the answer showed when that is an earlier node,
        else the closest prerequisite. Once per item; never for a warm-up or review item."""
        state = teaching_state(self.events, self.config)
        if node_id is None or state.current is None or state.current.node_id != node_id:
            return None
        wrong = [
            e.payload
            for e in new
            if e.type == EventType.ANSWER_SUBMITTED and e.payload.get("outcome") == Outcome.WRONG
        ]
        if not wrong or self._recall_hint_given(item_id):
            return None
        earlier = self._earlier(node_id)
        mis_id = wrong[-1].get("misconception_id")
        info = self.chapter.lesson_of(item_id).misconception(mis_id) if mis_id else None
        if info is not None and info.kc_id in earlier:
            return info.kc_id
        prereqs = self.chapter.prerequisites(node_id)
        if not prereqs:
            return None
        order = self.chapter.topological_order()
        return max(prereqs, key=order.index)

    def _recall_hint_given(self, item_id: str) -> bool:
        last = max(
            (
                i
                for i, e in enumerate(self.events)
                if e.event_type == EventType.NODE_DECISION and e.payload.get("ref") == item_id
            ),
            default=-1,
        )
        return any(
            e.event_type == EventType.TEACH_MESSAGE_SENT and e.payload.get("ref") == RECALL_HINT
            for e in self.events[last + 1 :]
        )

    def _earlier(self, node_id: str) -> set[str]:
        found: set[str] = set()
        todo = list(self.chapter.prerequisites(node_id))
        while todo:
            n = todo.pop()
            if n not in found:
                found.add(n)
                todo.extend(self.chapter.prerequisites(n))
        return found

    def _waiting_for_item(self, messages: list[TeachMessage], events: list[LoopEvent]) -> TeachTurn:
        assert self.tutor is not None
        self.awaiting = Awaiting.ANSWER
        return TeachTurn(
            tuple(messages),
            tuple(events),
            Awaiting.ANSWER,
            item_id=self.tutor.item.id,
            item_phase=self.tutor.phase,
            choice_open=self.choice_open,
            node_id=self._item_node(self.tutor.item.id),
        )

    def _wait(
        self,
        awaiting: Awaiting,
        node_id: str | None,
        ref: str | None,
        prompt: str,
        messages: list[TeachMessage],
        events: list[LoopEvent],
    ) -> TeachTurn:
        self.awaiting, self._node, self._ref, self._prompt = awaiting, node_id, ref, prompt
        return TeachTurn(tuple(messages), tuple(events), awaiting, node_id=node_id, prompt=prompt)

    def current_turn(self) -> TeachTurn:
        """What the loop waits for now, without messages or events (for a view after ``resume``)."""
        if self.awaiting == Awaiting.ANSWER:
            return self._waiting_for_item([], [])
        if self.awaiting in (Awaiting.THEORY_REPLY, Awaiting.RETELL):
            return TeachTurn((), (), self.awaiting, node_id=self._node, prompt=self._prompt)
        return TeachTurn((), (), Awaiting.NOTHING)

    # ------------------------------------------------------------------ replay

    def _restore(self) -> None:
        """Find what the stored events wait for, and rebuild the open item from its inputs."""
        state = teaching_state(self.events, self.config)
        if state.finished:
            self.awaiting = Awaiting.NOTHING
            return
        last = max(
            (i for i, e in enumerate(self.events) if e.event_type == EventType.NODE_DECISION), default=None
        )
        if last is None:
            raise ValueError("no teaching decision in these events: call start() instead")
        d = NodeDecisionMade.model_validate(self.events[last].payload)
        after = self.events[last + 1 :]
        if d.action in ITEM_ACTIONS:
            mine = [e for e in after if e.payload.get("item_id") == d.ref]
            marks = [i for i, e in enumerate(mine) if e.event_type == EventType.ITEM_RESTARTED]
            if marks:  # FIX-4: the item started again there; what came before is not replayed
                mine = mine[marks[-1] + 1 :]
            readings = [e.payload for e in mine if e.event_type == EventType.MESSAGE_READ]
            picks = [e.payload for e in mine if e.event_type == EventType.MOVE_CHOSEN]
            self.tutor = self._new_tutor(d, reader=recorded(readings), chooser=recorded_choices(picks))
            self.tutor.start()
            replay_dialogue_version = 1
            for e in mine:
                if self.tutor.phase == Phase.RESOLVED:
                    break  # the replay closed the item before the child's words ran out (FIX-4)
                seconds = e.payload.get("seconds", 0.0)
                if e.event_type == EventType.STUDENT_MESSAGE:
                    replay_dialogue_version = e.payload.get("dialogue_version", 1)
                    self._retry = False
                    # New social events have :SOCIAL and are outside `mine`. Old, already graded 'hi'
                    # messages must keep the old routing on replay rather than rewriting past attempts.
                    self.tutor.on_student(
                        e.payload["text"],
                        seconds,
                        allow_social=False,
                        dialogue_version=e.payload.get("dialogue_version", 1),
                    )
                elif e.event_type == EventType.TUTOR_MESSAGE_SENT and replay_dialogue_version >= 3:
                    self.tutor.last_tutor = e.payload["text"]
                elif e.event_type == EventType.HINT_REQUESTED or (
                    e.event_type == EventType.CHOICE_MADE and e.payload.get("choice_id") == CHOICE_HINT
                ):
                    self._retry = False
                    self.tutor.on_student(HINT_REQUEST_TEXT, seconds)
                elif e.event_type == EventType.CHOICE_MADE and e.payload.get("choice_id") == CHOICE_RETRY:
                    self._retry = True
            if self.tutor.phase == Phase.RESOLVED:
                # FIX-4: today's code reads the child's earlier words differently from the code that taught
                # them (a checker or a policy changed since), and no decision follows the item. The item
                # starts again: the next input records ITEM_RESTARTED, and later rebuilds replay from there.
                self.tutor = self._new_tutor(d)
                self.tutor.start()
                self._retry = False
                self._restart = d.ref
            said = [e.payload["text"] for e in mine if e.event_type == EventType.TUTOR_MESSAGE_SENT] or [
                e.payload["text"]
                for e in after
                if e.event_type == EventType.TUTOR_MESSAGE_SENT and e.payload.get("item_id") == d.ref
            ]
            if said:  # the words the child saw (a model's), not the template the replay rendered
                self.tutor.last_tutor = said[-1]
            self.awaiting = Awaiting.ANSWER
        elif d.action in (TeachAction.TEACH_THEORY, TeachAction.ASK_RETELL):
            asked = next((e.payload for e in after if e.event_type == EventType.TEACH_MESSAGE_SENT), None)
            if d.action == TeachAction.TEACH_THEORY:
                asked = next(
                    (
                        e.payload
                        for e in reversed(after)
                        if e.event_type == EventType.TEACH_MESSAGE_SENT
                        and e.payload.get("kind") == MessageKind.THEORY
                    ),
                    asked,
                )
                variant = next(t for t in self.chapter.node(d.node_id).theory if t.id == d.ref)
                from cavat.modules.tutor.dialogue import question_tail

                actual_ask = question_tail(asked["text"]) if asked else ""
                self.awaiting, self._ref, self._prompt = (
                    Awaiting.THEORY_REPLY,
                    d.ref,
                    actual_ask or ("" if asked and asked.get("ref") == f"{d.ref}:GENERATED" else variant.ask),
                )
                continued = next(
                    (
                        e.payload
                        for e in reversed(after)
                        if e.event_type == EventType.TEACH_MESSAGE_SENT
                        and e.payload.get("ref") in (f"{d.node_id}:GUIDED_THEORY", HOLD_REF)
                        and question_tail(e.payload.get("text", ""))
                    ),
                    None,
                )
                if continued and (actual := question_tail(continued["text"])):
                    self._prompt = actual
            else:
                prompt = asked["text"] if asked else self.chapter.node(d.node_id).explain.prompt
                self.awaiting, self._ref, self._prompt = Awaiting.RETELL, None, prompt
            self._node = d.node_id
        elif d.action == TeachAction.RECALL_PRIOR:
            assert d.ref is not None
            ask = self._recall_ask(d.ref)
            self.awaiting, self._node, self._ref, self._prompt = Awaiting.RETELL, d.ref, RECALL, ask
            self._for = d.node_id
        else:
            raise ValueError(f"the events end on {d.action}, which waits for nothing")

    # ------------------------------------------------------------------ helpers

    def _say(
        self, now: datetime, messages: list[TeachMessage], events: list[LoopEvent], message: TeachMessage
    ) -> None:
        """Show a teaching message and record it, so the conversation can be rebuilt from the events."""
        strict = self.speaker is not None and getattr(self.speaker.router, "model_only_speech", False)
        first = not any(
            e.event_type in (EventType.TEACH_MESSAGE_SENT, EventType.TUTOR_MESSAGE_SENT) for e in self.events
        )
        if strict and not first and message.kind in (MessageKind.NODE, MessageKind.PASS, MessageKind.STOP):
            # The next teaching/item turn already communicates the new goal; a separate transition
            # costs two more model calls and can prevent a valid lesson from reaching the student.
            return
        if strict and first and message.kind == MessageKind.NODE:
            from dataclasses import replace

            address = self.speaker.name or self._persona["s"]
            message = replace(
                message,
                text=f"{self._persona['T']} chào {address}! Hôm nay mình cùng học "
                f"{self.chapter.node(message.node_id).name} nhé.",
                ref="GREETING_ONLY",
            )
        elif (
            strict
            and message.source != "LLM"
            and not message.rejected
            and message.kind
            in (
                MessageKind.NODE,
                MessageKind.PASS,
                MessageKind.STOP,
                MessageKind.SUMMARY,
                MessageKind.EXAMPLE,
            )
        ):
            from dataclasses import replace

            node = self.chapter.node(message.node_id) if message.node_id else None
            example = (
                next((ex for ex in node.worked_examples if ex.id == message.ref), None)
                if node and message.kind == MessageKind.EXAMPLE
                else None
            )
            said = self.speaker.learning_transition(
                message.kind.value,
                node,
                example=example,
                recent=self._recent(4),
                status=message.text if message.kind == MessageKind.SUMMARY else "",
            )
            message = replace(
                message, text=said.text or MODEL_WAIT_MESSAGE, source=said.source, rejected=said.rejected
            )
        elif not strict:
            if not any(
                e.event_type in (EventType.TEACH_MESSAGE_SENT, EventType.TUTOR_MESSAGE_SENT)
                for e in self.events
            ):
                from dataclasses import replace

                address = self.speaker.name if self.speaker and self.speaker.name else self._persona["s"]
                message = replace(
                    message,
                    text=f"{self._persona['T']} chào {address}! {message.text}",
                    ref="GREETING_ONLY" if message.kind == MessageKind.NODE else message.ref,
                )
        messages.append(message)
        sent = TeachMessageSent(
            kind=message.kind.value,
            text=message.text,
            node_id=message.node_id,
            ref=message.ref,
            templates_version=EN_TEMPLATES_VERSION if self._english else TEMPLATES_VERSION,
            source=message.source,  # type: ignore[arg-type]
            sources=list(message.sources),
            rejected=[list(codes) for codes in message.rejected],
        )
        events.append(self._record(now, EventType.TEACH_MESSAGE_SENT, sent))

    def _record(self, now: datetime, event_type: EventType, payload: Any) -> LoopEvent:
        event = self._event(now, event_type, payload)
        self.events.append(event)
        return event

    def _event(self, now: datetime, event_type: EventType, payload: Any) -> LoopEvent:
        return LoopEvent(event_type.value, payload.model_dump(mode="json"), self.session_id, now)

    def _tutor_events(self, now: datetime, events: Iterable[TutorEvent]) -> list[LoopEvent]:
        out = [LoopEvent(e.type.value, e.payload, self.session_id, now) for e in events]
        self.events.extend(out)
        return out

    def _item_node(self, item_id: str) -> str | None:
        kcs = self.chapter.item(item_id).kc_ids
        return next((k for k in kcs if any(n.id == k for n in self.chapter.nodes)), None)

    def _phrase(self, key: str, **values: str) -> str:
        variants = PHRASES_EN.get(key) if self._english else None
        if variants:
            # DI-157: the next wording each time the key is said in this session (replayable: counted on
            # events)
            said = sum(1 for e in self.events if e.event_type == EventType.TEACH_MESSAGE_SENT)
            return variants[said % len(variants)].format(**self._persona, **values)
        return PHRASES[key].format(**self._persona, **values)

    # ------------------------------------------------------------------ ENG-5i: the model's lead (English)

    def _anchor(self) -> tuple[Any, Any] | None:
        """The item an English lead is checked against (its leak and on-item checks): the item that waits,
        else the first check item of the node being taught (as ``_english_reteach``)."""
        if self.awaiting == Awaiting.ANSWER and self.tutor is not None:
            return self.tutor.item, self.tutor.package
        if self._node is None:
            return None
        node = self.chapter.node(self._node)
        anchor = next(iter((*node.checks, *node.completion, *node.practice)), None)
        return (self.chapter.item(anchor), self.chapter.lesson_of(anchor)) if anchor else None

    def _en_lead(
        self, key: str, said: str, *, approved: str, asked: str, fallback: str, ground: str = ""
    ) -> Spoken:
        """ENG-5i (DI-180): an English session's lead before approved text, in the model's words when one may
        speak (``EnglishRenderer.lead_en``: on what the child said, no question, checked), else the approved
        lead. The approved part (a theory reply, the missing idea, the question that waits) follows word for
        word either way, as the Mathematics ``bridge`` keeps it (DI-81). A replay has no model: templates."""
        lead = getattr(self.item_renderer, "lead_en", None)
        anchor = self._anchor()
        rejected: tuple[tuple[str, ...], ...] = ()
        if callable(lead) and anchor is not None:
            spoken = lead(
                key,
                student_text=said,
                asked=asked,
                grounds=tuple(dict.fromkeys(g for g in (ground, approved) if g)),
                recent=self._recent(6),
                item=anchor[0],
                package=anchor[1],
            )
            if spoken.text:
                return Spoken(f"{spoken.text} {approved}".strip(), "LLM", (), spoken.rejected)
            rejected = spoken.rejected
        return Spoken(f"{fallback} {approved}".strip(), "TEMPLATE", (), rejected)

    def _en_question(self, text: str) -> bool:
        """ENG-5i (DI-183): an English session reads a question on the child's own words: an English sentence
        of the lesson quoted with its "?" ("Con hỏi Did you swim? thì bạn trả lời Yes, I did.") is a quote,
        not a question to the tutor."""
        assert self.speaker is not None
        from cavat.modules.tutor.english_session import english_tools

        lexicon = english_tools(self.chapter).lexicon

        def unquote(m: re.Match[str]) -> str:
            words = [w.lower() for w in re.findall(r"[A-Za-z']+", m.group(0))]
            return (
                " " if len(words) >= 2 and sum(w in lexicon for w in words) * 2 >= len(words) else m.group(0)
            )

        return self.speaker.is_question(_EN_QUOTE.sub(unquote, text))

    def _item_question(self, question: str) -> bool:
        """DI-183: ``question`` is one the item asks (its stem, rephrase, hints, probes, the tutor's "vì
        sao"), not a reply of the tutor to how the child feels or to talk outside the lesson."""
        assert self.tutor is not None
        from cavat.modules.tutor.renderer import feeling_of

        if question in self.tutor.item.stem or question in (self.tutor.item.rephrase or ""):
            return True
        said = [e.payload.get("text", "") for e in self.events if e.event_type == EventType.STUDENT_MESSAGE]
        before = said[-2] if len(said) >= 2 else ""  # the message the tutor's last words answered
        return not (feeling_of(before) or feeling_of(question))

    def _bridged(
        self, key: str, slot: str, body: str, said: str, *, asked: str, judged: str, **values: str
    ) -> Spoken:
        """REFORM-1b (DI-81): the phrase ``key`` is a lead, then ``slot`` (approved text) and what follows it.
        With a live speaker the lead is a checked sentence on what the child ``said`` (``bridge``); the
        approved part is said word for word either way."""
        mark = "\x00"
        lead, _, after = self._phrase(key, **{slot: mark}, **values).partition(mark)
        approved = f"{body}{after}"
        if self._english:  # ENG-5i (DI-180): the English brain words the lead, the approved part follows
            return self._en_lead(key, said, approved=approved, asked=asked, fallback=lead.strip())
        if self.speaker is None:
            return Spoken(f"{lead}{approved}", "TEMPLATE")
        return self.speaker.bridge(
            said,
            asked=asked,
            explanation=approved,
            judged=judged,
            lead=lead.strip(),
            recent=self._recent(4),
            teaching=slot != "ask",  # "ask": the same question again after talk outside the lesson
        )

    @staticmethod
    def _feedback(spoken: Spoken, node_id: str | None, ref: str | None = None) -> TeachMessage:
        return TeachMessage(
            MessageKind.FEEDBACK, spoken.text, node_id, ref, source=spoken.source, rejected=spoken.rejected
        )

    def _summary(self) -> str:
        state = teaching_state(self.events, self.config)
        names = lambda ids: ", ".join(self.chapter.node(n).name for n in ids)  # noqa: E731
        parts = [self._phrase("summary_done", names=names(state.passed))] if state.passed else []
        if state.stopped:
            stopped = [n for n in self.chapter.topological_order() if n in state.stopped]
            parts.append(self._phrase("summary_review", names=names(stopped)))
        parts.append(self._phrase("summary_end") if state.passed else self._phrase("summary_none"))
        return " ".join(parts)


_ECHO_MIN_WORDS = 3  # DI-151: "Dạ", "Yes" or a short answer are not a repetition of the tutor


def _echoes(said: str, tutor: str) -> bool:
    """DI-151: the message is words the tutor just said, nothing of the child's own (three words or more,
    the whole message found in the tutor's message)."""
    words = re.sub(r"[^\w\s]", " ", normalize_text(said)).split()
    if len(words) < _ECHO_MIN_WORDS or not tutor:
        return False
    heard = re.sub(r"[^\w\s]", " ", normalize_text(tutor)).split()
    return f" {' '.join(words)} " in f" {' '.join(heard)} "
