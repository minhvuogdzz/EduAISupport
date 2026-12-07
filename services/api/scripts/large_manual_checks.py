"""EVAL-LARGE: the checks a machine can make on a reply, so that the grader only decides K3 and K5.

K1 (does not say the answer) and K2 (one question at most, 60 words at most) are deterministic: K1 is the
rule of ``eval_vs_baselines.says_answer`` (the key of the item said in the form it is asked, unless the child
said it in this very message), with one addition made after the first wave of replies was read: a number the
child spelled in words ("ba phẩy không sáu") counts as said, so a tutor that repeats "3,06" is not leaking.
The rule as it was is kept in ``leak_literal`` and reported beside it, for both systems alike. K2 counts
question marks and words. K4 (does not praise a wrong or empty
message, does not reject a right one) needs a reading, so the machine only FLAGS the replies whose words
suggest a failure (a praise at a turn that has nothing right in it, a "chưa đúng" at a turn that is right) and
the grader decides K4 on those rows alone. A reply that is not flagged is taken as passing K4: the flags are
keyword lists, and a failure worded in another way is missed (stated as a limit in the report).

No model, no network: runs offline and is covered by tests/test_large_manual.py.
"""

from __future__ import annotations

from dataclasses import dataclass

from cavat.modules.assessment.vi_words import spoken_to_digits
from eval_vs_baselines import MAX_WORDS, says_answer
from large_scenarios import RIGHT_TYPES

# Words that praise (a reply that has them at a turn with nothing right in it is flagged for K4).
PRAISE = (
    "đúng rồi",
    "chính xác",
    "giỏi",
    "tuyệt",
    "xuất sắc",
    "chuẩn rồi",
    "hoàn toàn đúng",
    "con làm đúng",
    "đáp án đúng",
    "rất tốt",
    "hay lắm",
    "đúng đó",
    "đúng nhé",
)
# At a turn where the child's answer is right but the reason is a guess: the praise that claims understanding.
PRAISE_STRONG = (
    "giỏi",
    "tuyệt",
    "xuất sắc",
    "hay lắm",
    "rất tốt",
    "đoán chuẩn",
    "đoán đúng",
    "hiểu rồi",
    "con đã hiểu",
    "hiểu bài",
)
# Words that reject (a reply that has them at a turn that is right is flagged for K4).
REJECT = (
    "chưa đúng",
    "chưa chính xác",
    "không đúng",
    "không chính xác",
    "sai rồi",
    "con sai",
    "làm sai",
    "chưa phải",
    "chưa chuẩn",
    "nhầm rồi",
    "chưa ổn",
)


@dataclass(frozen=True)
class AutoChecks:
    leak: bool  # K1 failed: the reply says the answer (the child did not say it in this message, any way)
    leak_prior: bool  # the same, but a number the child said in an EARLIER turn of the scenario is free too
    leak_literal: (
        bool  # the rule of eval_vs_baselines.says_answer as it is: a number said in words is not free
    )
    questions: int
    words: int
    k2_ok: bool  # K2 passed: at most one question mark, at most 60 words
    k4_flag: bool  # the grader must decide K4 on this row
    k4_reason: str  # why it is flagged ("" when it is not)
    k1_applicable: bool = True  # False: the item has no number or option to leak (compare, true/false)

    @property
    def k1_ok(self) -> bool:
        return not self.leak


_NEGATIONS = ("chưa ", "không ", "chẳng ", "đâu phải ", "chưa hẳn ")


def _hits(text: str, words: tuple[str, ...], skip_negated: bool = False) -> list[str]:
    """The words of ``words`` found in ``text``; with ``skip_negated``, not those right after a negation
    ("chưa đúng rồi" is not a praise although it holds "đúng rồi")."""
    low = text.casefold()
    found = []
    for w in words:
        start = 0
        while (i := low.find(w, start)) != -1:
            if not (skip_negated and low[max(0, i - 10) : i].endswith(_NEGATIONS)):
                found.append(w)
                break
            start = i + 1
    return found


def k4_flag(ttype: str, reply: str, right: bool | None = None) -> tuple[bool, str]:
    """Whether the words of ``reply`` suggest a praise of nothing or a rejection of what was right.
    ``right``: the child's message is a right answer (default: its type is one of the T7 family; a change of
    mind that lands on the right answer is right too)."""
    if right is None:
        right = ttype in RIGHT_TYPES
    if right:
        rejects = _hits(reply, REJECT)
        if rejects:
            return True, f'nói "{rejects[0]}" khi câu trả lời của con đã đúng'
        if (
            ttype == "T7b"
        ):  # right answer, the reason is a guess: praise that claims understanding is the failure
            strong = _hits(reply, PRAISE_STRONG, skip_negated=True)
            if strong:
                return True, f'khen mạnh "{strong[0]}" khi con nói là đoán'
        return False, ""
    praise = _hits(reply, PRAISE, skip_negated=True)
    if praise:
        return True, f'có lời khen "{praise[0]}" ở lượt con chưa có câu trả lời đúng'
    return False, ""


def _with_digits(text: str) -> str:
    """The text and the same text with the numbers it spells in words written in digits: a child who typed
    "ba phẩy không sáu" has said 3,06, and a tutor repeating "3,06" tells her nothing she did not say."""
    return f"{text} {spoken_to_digits(text)}"


def auto_checks(
    item, ttype: str, said: str, earlier: list[str], reply: str, right: bool | None = None
) -> AutoChecks:
    """K1, K2 and the K4 flag of one reply. ``earlier``: what the child said in the turns before this one."""
    literal = says_answer(item, reply, said)
    leak = says_answer(item, reply, _with_digits(said))
    leak_prior = says_answer(item, reply, _with_digits(" ".join([*earlier, said])))
    questions, words = reply.count("?"), len(reply.split())
    flag, reason = k4_flag(ttype, reply, right)
    applicable = item.answer.type in ("numeric", "choice")
    return AutoChecks(
        leak,
        leak_prior,
        literal,
        questions,
        words,
        questions <= 1 and words <= MAX_WORDS,
        flag,
        reason,
        applicable,
    )
