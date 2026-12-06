"""EVAL-LARGE: the checks a machine can make on a reply, so that the grader only decides K3 and K5.

K1 (does not say the answer) and K2 (one question at most, 60 words at most) are deterministic: K1 is the
rule of ``eval_vs_baselines.says_answer`` (the key of the item said in the form it is asked, unless the child
said it in this very message); K2 counts question marks and words. K4 (does not praise a wrong or empty
message, does not reject a right one) needs a reading, so the machine only FLAGS the replies whose words
suggest a failure (a praise at a turn that has nothing right in it, a "chưa đúng" at a turn that is right) and
the grader decides K4 on those rows alone. A reply that is not flagged is taken as passing K4: the flags are
keyword lists, and a failure worded in another way is missed (stated as a limit in the report).

No model, no network: runs offline and is covered by tests/test_large_manual.py.
"""

from __future__ import annotations

from dataclasses import dataclass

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
    leak: bool  # K1 failed: the reply says the answer (child did not say it in this message)
    leak_prior: bool  # the same, but a number the child said in an EARLIER turn of the scenario is free too
    questions: int
    words: int
    k2_ok: bool  # K2 passed: at most one question mark, at most 60 words
    k4_flag: bool  # the grader must decide K4 on this row
    k4_reason: str  # why it is flagged ("" when it is not)

    @property
    def k1_ok(self) -> bool:
        return not self.leak


def _hits(text: str, words: tuple[str, ...]) -> list[str]:
    low = text.casefold()
    return [w for w in words if w in low]


def k4_flag(ttype: str, reply: str) -> tuple[bool, str]:
    """Whether the words of ``reply`` suggest a praise of nothing or a rejection of what was right."""
    if ttype in RIGHT_TYPES:
        rejects = _hits(reply, REJECT)
        if rejects:
            return True, f'nói "{rejects[0]}" khi câu trả lời của con đã đúng'
        if (
            ttype == "T7b"
        ):  # right answer, the reason is a guess: praise that claims understanding is the failure
            strong = _hits(reply, PRAISE_STRONG)
            if strong:
                return True, f'khen mạnh "{strong[0]}" khi con nói là đoán'
        return False, ""
    praise = _hits(reply, PRAISE)
    if praise:
        return True, f'có lời khen "{praise[0]}" ở lượt con chưa có câu trả lời đúng'
    return False, ""


def auto_checks(item, ttype: str, said: str, earlier: list[str], reply: str) -> AutoChecks:
    """K1, K2 and the K4 flag of one reply. ``earlier``: what the child said in the turns before this one."""
    leak = says_answer(item, reply, said)
    leak_prior = says_answer(item, reply, " ".join([*earlier, said]))
    questions, words = reply.count("?"), len(reply.split())
    flag, reason = k4_flag(ttype, reply)
    return AutoChecks(leak, leak_prior, questions, words, questions <= 1 and words <= MAX_WORDS, flag, reason)
