"""The two choosers of the tutor's move side by side (BANDIT-2): ``TUTOR_CHOOSER=llm`` (``ModelChooser``)
and ``TUTOR_CHOOSER=bandit`` (``BanditChooser``, the model as its fallback), on the same hard students.

What it measures: operation. How often the policy offered a choice, how often each chooser left the policy's
own move, model calls and tokens (choosing apart from writing), time per turn without the waiting for quota,
replies that break the rules ``eval_vs_baselines.py`` counts (the answer said, more than one question, more
than 60 words) and replies replaced by an approved sentence. The students say scripted lines, so it says
nothing about which chooser helps a child learn.

How: the item loop is built as in the CAVAT arm of ``eval_vs_baselines.py``; only the chooser differs. The
bandit starts empty and learns from the ``BANDIT_REWARD`` events of the run, applied after each turn as the
session API applies them after its commit. Each turn gets its own ``RecordingRouter``, as each command of a
session does. The arms run role by role in alternating order, so both meet the same quota. A role in which a
model call got no answer for lack of quota is thrown away and run again later: a tutor silenced by a 429
would count as a difference between the choosers. Everything is in memory; no database is opened.

``--arms llm,bandit,bandit-warm`` adds a bandit first trained on the declared simulator of ``eval_bandit.py``;
it is reported apart. ``--judge`` asks the judge of ``eval_hard_students.py`` to score every reply.
``--offline`` runs without any model (templates only), to check the harness.

Live: ``make eval-chooser-compare`` (GROQ_API_KEY and GEMINI_API_KEY in services/api/.env), not part of
``make test``. Replies already obtained are cached in ``var/storage/eval/chooser-compare.json``.
Report: ``evals/reports/<date>-chooser-compare.md``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from datetime import date
from pathlib import Path
from statistics import fmean, median
from typing import Any

from cavat.config import REPO_ROOT, get_settings
from cavat.core.events import EventType
from cavat.core.pedagogy import ActivityType
from cavat.modules.ai_gateway.base import ModelClass
from cavat.modules.ai_gateway.router import AIRouter, FallbackReason, RecordingRouter, build_router
from cavat.modules.assessment.math_checker import classify_intent
from cavat.modules.content.chapter_package import load_chapter
from cavat.modules.teaching.conductor import clean
from cavat.modules.tutor.bandit import (
    BANDIT_VERSION,
    HELP_COST,
    MAX_HELP,
    BanditChooser,
    LinUCB,
    arm_of,
    context_vector,
    pick_probabilities,
)
from cavat.modules.tutor.chooser import CHOOSER_VERSION, ModelChooser, MoveChooser, describe, help_of
from cavat.modules.tutor.item_loop import ItemTutor
from cavat.modules.tutor.llm_renderer import LLM_RENDERER_VERSION, LLMRenderer
from cavat.modules.tutor.reader import LiveReader, ModelReader
from cavat.modules.tutor.renderer import TemplateRenderer
from cavat.modules.tutor.validator import validate_message
from eval_bandit import MENUS, draw_situation, menu_of, p_right
from eval_hard_students import CHAPTER, JUDGE_MODEL, SCENARIOS, SCORES, judge
from eval_vs_baselines import MAX_WORDS, PAUSE_S, says_answer

ARMS = ("llm", "bandit", "bandit-warm")
LABELS = {"llm": "LLM chọn", "bandit": "Bandit (khởi đầu trống)", "bandit-warm": "Bandit khởi động mô phỏng"}
# The roles before REFORM-5 added three more (key slip, laughter, a bare "không"): the "13 vai" of the thesis.
CORE_ROLES = 13
KINDS = ("choose", "read", "write", "check")
KIND_LABELS = {
    "choose": "Chọn chiến lược",
    "read": "Đọc ý học sinh",
    "write": "Soạn lời gia sư",
    "check": "Kiểm nghĩa lời giảng",
}
# A call that ended with no answer for one of these says nothing about a chooser: the role is run again.
STARVED = (FallbackReason.QUOTA_EXCEEDED, FallbackReason.MODEL_UNAVAILABLE)
MAX_RETRIES = 6
MAX_WAIT_S = 900.0  # a longer reset is a daily limit: stop and report what is complete
JUDGE_PAUSE_S = 6
WARM_ROUNDS = 3000
SCORE_LABELS = ("Đúng ý", "Socratic", "Hợp trẻ", "Bám bài")


def kind_of(purpose: str) -> str:
    """What a model call was for, by the name of its schema."""
    if purpose == "move_choice":
        return "choose"
    if purpose in ("reading", "intent_read") or purpose.startswith("dialogue_listen"):
        return "read"
    if purpose.startswith("tutor_"):
        return "write"
    return "check"


class MeteredProvider:
    """Every request the router sends to a provider: model, seconds, tokens, error."""

    def __init__(self, inner: Any, clock: Callable[[], float] = time.perf_counter) -> None:
        self.inner, self.clock = inner, clock
        self.log: list[dict[str, Any]] = []
        self.quota = getattr(inner, "quota", None)

    def chat(self, request: Any, model: str) -> Any:
        start = self.clock()
        entry: dict[str, Any] = {"kind": kind_of(request.schema_name), "model": model, "error": None}
        try:
            result = self.inner.chat(request, model)
        except Exception as exc:
            entry |= {"seconds": self.clock() - start, "error": type(exc).__name__}
            self.log.append(entry)
            raise
        entry |= {
            "seconds": self.clock() - start,
            "prompt_tokens": result.usage.prompt_tokens,
            "completion_tokens": result.usage.completion_tokens,
            "total_tokens": result.usage.total_tokens,
        }
        self.log.append(entry)
        return result


class CommandRouter:
    """The router of the current turn: a ``RecordingRouter`` of its own, as the session API gives every
    command (its wait budget and its one mentor exchange start again)."""

    def __init__(self, shared: AIRouter) -> None:
        self.shared = shared
        self.new_command()

    def new_command(self) -> None:
        self.recorder = RecordingRouter(self.shared)
        self.mentor_uses = 0

    def chat(self, model_class: ModelClass, request: Any, *, calls_used: int) -> Any:
        return self.recorder.chat(model_class, request, calls_used=calls_used)

    def waited(self, since: int = 0) -> float:
        return sum(c.outcome.waited_s for c in self.recorder.calls[since:])

    def __getattr__(self, name: str) -> Any:
        return getattr(self.shared, name)


def quota_wait(attempts: Sequence[Mapping[str, Any]], waited: float) -> float:
    """Seconds of a turn spent on quota: the router's sleeps and the requests refused with a 429."""
    return waited + sum(a["seconds"] for a in attempts if a["error"] == "QuotaExceeded")


class WatchedChooser:
    """The chooser of an arm, with every menu it was asked about written down."""

    def __init__(
        self,
        inner: MoveChooser,
        router: CommandRouter,
        meter: MeteredProvider,
        *,
        epsilon: float,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.inner, self.router, self.meter = inner, router, meter
        self.epsilon, self.clock = epsilon, clock
        self.menus: list[dict[str, Any]] = []

    @property
    def calls_made(self) -> int:
        return getattr(self.inner, "calls_made", 0)

    def choose(self, **kwargs: Any) -> Any:
        menu = kwargs["menu"]
        mark, calls = len(self.meter.log), len(self.router.recorder.calls)
        start = self.clock()
        pick = self.inner.choose(**kwargs)
        elapsed = self.clock() - start
        elapsed -= quota_wait(self.meter.log[mark:], self.router.waited(calls))
        ids = [o.id for o in menu]
        entry: dict[str, Any] = {
            "moves": [o.decision.move.value for o in menu],
            "helps": [help_of(o.decision) for o in menu],
            "descriptions": [describe(o.decision) for o in menu],
            "situation": dict(kwargs.get("situation") or {}),
            "seconds": max(elapsed, 0.0),
            "picked": None,
            "by": "policy",  # no pick: the policy's own move is played
            "reason": "",
            "p_other": None,
            "model_calls": len(self.router.recorder.calls) - calls,
        }
        if pick is not None:
            entry |= {"picked": pick.option_id if pick.option_id in ids else None, "reason": pick.reason}
            if pick.source == "BANDIT":
                scores = [pick.scores[str(arm_of(o.decision))] for o in menu]
                greedy = next(i for i, s in enumerate(scores) if s >= max(scores) - 1e-5)
                entry["by"] = "bandit"
                # the chance, over the exploration draw alone, that this pick would not be the default
                entry["p_other"] = 1.0 - pick_probabilities(greedy, len(menu), self.epsilon)[0]
            else:
                entry["by"] = "model"
        self.menus.append(entry)
        return pick


def warm_model(*, alpha: float, epsilon: float, rounds: int = WARM_ROUNDS, seed: int = 0) -> LinUCB:
    """A bandit trained on the declared simulator of ``eval_bandit.py`` (not on children). It covers the
    arms of that simulator only (PROBE, HINT:1 to HINT:3); the other arms start empty."""
    rng, outcomes = random.Random(seed), random.Random(seed + 1)
    model = LinUCB(alpha=alpha)
    for t in range(rounds):
        sit = draw_situation(rng)
        menu = menu_of(MENUS[rng.randrange(len(MENUS))])
        pick = BanditChooser(model, seed_key=f"warm-{seed}", epsilon=epsilon).choose(
            menu=menu, stem=str(t), last_tutor="", said="", turn=t, situation=sit
        )
        assert pick is not None and pick.arm and pick.context == context_vector(sit)
        decision = next(o.decision for o in menu if o.id == pick.option_id)
        right = outcomes.random() < p_right(pick.arm, pick.context)
        model.update(pick.arm, pick.context, float(right) - HELP_COST * help_of(decision) / MAX_HELP)
    return model


def starved(calls: Sequence[Any]) -> tuple[str, float | None] | None:
    """The first model call of a turn that got no answer for lack of quota or service, with the seconds
    until the soonest model of the chain frees up (None when no provider said)."""
    for call in calls:
        outcome = call.outcome
        if outcome.result is None and outcome.fallback_reason in STARVED:
            waits = [a.retry_after_s for a in outcome.attempts if a.retry_after_s and a.retry_after_s > 0]
            return f"{kind_of(call.purpose)}: {outcome.fallback_reason.value}", min(waits, default=None)
    return None


class Starved(Exception):
    def __init__(self, what: str, retry_after_s: float | None) -> None:
        super().__init__(what)
        self.retry_after_s = retry_after_s


def run_role(
    arm: str,
    index: int,
    *,
    chapter: Any,
    router: CommandRouter,
    meter: MeteredProvider,
    model: LinUCB | None,
    seed: str,
    epsilon: float,
    pause: float,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.perf_counter,
) -> dict[str, Any]:
    """One role on one arm. ``model`` is the arm's bandit as the roles before left it (updated in place)."""
    role, item_id, messages = SCENARIOS[index]
    package = chapter.lesson_of(item_id)
    item = package.item(item_id)
    router.new_command()
    renderer = LLMRenderer(router, TemplateRenderer(), validate_message, student_name="An")
    if arm == "llm":
        inner: MoveChooser = ModelChooser(router)
    else:
        assert model is not None
        inner = BanditChooser(
            model, seed_key=f"{seed}-{index}", epsilon=epsilon, fallback=ModelChooser(router)
        )
    chooser = WatchedChooser(inner, router, meter, epsilon=epsilon, clock=clock)
    tutor = ItemTutor(
        item,
        package,
        ActivityType.GUIDED_PRACTICE,
        renderer,
        validate_message,
        reader=LiveReader(ModelReader(router)),
        chooser=chooser,
        first_on_kc=True,
    )
    before = tutor.start().text
    turns: list[dict[str, Any]] = []
    rewards: list[dict[str, Any]] = []
    for said in messages:
        if tutor.phase is not None and tutor.phase.value == "RESOLVED":
            break
        sleep(pause)
        router.new_command()
        renderer.last_trace = None
        mark, menus = len(meter.log), len(chooser.menus)
        start = clock()
        turn = tutor.on_student(clean(said).text, 15)
        wall = clock() - start
        lack = starved(router.recorder.calls)
        if lack is not None:
            raise Starved(*lack)
        attempts = meter.log[mark:]
        paid = [dict(e.payload) for e in turn.events if e.type == EventType.BANDIT_REWARD]
        if model is not None:
            for r in paid:  # after the turn, as the session API applies them after its commit
                model.update(str(r["arm"]), r["context"], float(r["reward"]))
        rewards += paid
        sent = [e.payload for e in turn.events if e.type == EventType.TUTOR_MESSAGE_SENT]
        source = str(sent[-1].get("source", "")) if sent else ""
        trace = renderer.last_trace
        rejected = [c for group in (trace.rejected if trace else ()) for c in group]
        refused = [e.payload["issue_codes"] for e in turn.events if e.type == EventType.OUTPUT_REJECTED]
        rejected += [c for group in refused for c in group]
        codes = [str(getattr(c, "value", c)) for c in rejected]
        fallback = trace.fallback_reason if trace else None
        waiting = quota_wait(attempts, router.waited())
        turns.append(
            {
                "role": role,
                "index": index,
                "item_id": item_id,
                "said": said,
                "before": before,
                "text": turn.text,
                "move": turn.move.value,
                "source": source,
                "writer": (trace.model if trace else None) or "",
                "rejected": list(dict.fromkeys(c for c in codes if not c.startswith("CHECK:"))),
                "fallback": fallback or "",
                "replaced": source != "LLM" and bool(codes or fallback),
                "leak": says_answer(item, turn.text, said),
                "questions": turn.text.count("?"),
                "words": len(turn.text.split()),
                "menus": chooser.menus[menus:],
                "calls": [
                    {"kind": kind_of(c.purpose), "answered": c.outcome.result is not None}
                    for c in router.recorder.calls
                ],
                "attempts": attempts,
                "wall_s": wall,
                "quota_s": waiting,
                "net_s": max(wall - waiting, 0.0),
                "judged": {},
            }
        )
        before = turn.text
        print(f"[{arm}] {role}: {said!r} -> [{turn.move.value}, {source}] {turn.text[:100]!r}", flush=True)
    return {"turns": turns, "rewards": rewards}


# --------------------------------------------------------------------------------------------- the run


class Cache:
    def __init__(self, path: Path, fingerprint: str) -> None:
        self.path, self.fingerprint = path, fingerprint

    def _read(self) -> dict[str, Any]:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def get(self, key: str) -> Any:
        return self._read().get(f"{self.fingerprint}|{key}")

    def put(self, key: str, value: Any) -> None:
        data = self._read()
        data[f"{self.fingerprint}|{key}"] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def fingerprint(chain: Sequence[str], seed: str, alpha: float, epsilon: float) -> str:
    raw = json.dumps(
        [CHOOSER_VERSION, BANDIT_VERSION, LLM_RENDERER_VERSION, list(chain), seed, alpha, epsilon]
    )
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def run(
    arms: Sequence[str],
    *,
    router: CommandRouter,
    meter: MeteredProvider,
    cache: Cache,
    seed: str,
    alpha: float,
    epsilon: float,
    pause: float,
    indexes: Sequence[int],
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, dict[int, dict[str, Any]]], str]:
    """Every role on every arm, cached. Returns the roles obtained per arm, and why the run stopped early."""
    chapter = load_chapter(CHAPTER)
    done: dict[str, dict[int, dict[str, Any]]] = {a: {} for a in arms}
    models: dict[str, LinUCB | None] = {a: None for a in arms}
    if "bandit" in arms:
        models["bandit"] = LinUCB(alpha=alpha)
    if "bandit-warm" in arms:
        models["bandit-warm"] = warm_model(alpha=alpha, epsilon=epsilon)
    for index in indexes:
        order = list(arms) if index % 2 == 0 else list(reversed(arms))
        for arm in order:
            role = SCENARIOS[index][0]
            entry = cache.get(f"{arm}|{role}")
            if entry is not None and models[arm] is not None:
                for r in entry["rewards"]:
                    models[arm].update(str(r["arm"]), r["context"], float(r["reward"]))
            tries = 0
            while entry is None:
                # a thrown away attempt must not have taught the bandit anything: it learns on a copy
                trial = deepcopy(models[arm])
                try:
                    entry = run_role(
                        arm,
                        index,
                        chapter=chapter,
                        router=router,
                        meter=meter,
                        model=trial,
                        seed=seed,
                        epsilon=epsilon,
                        pause=pause,
                        sleep=sleep,
                    )
                except Starved as lack:
                    tries += 1
                    wait = lack.retry_after_s or 60.0
                    if tries > MAX_RETRIES or wait > MAX_WAIT_S:
                        why = f"{role} ({LABELS[arm]}): {lack}, chờ thêm {wait:.0f} giây"
                        print(f"Dừng: {why}", flush=True)
                        return done, why
                    print(f"[{arm}] {role}: thiếu hạn mức ({lack}), chờ {wait:.0f}s rồi chạy lại", flush=True)
                    sleep(wait + 2)
                    continue
                models[arm] = trial
                cache.put(f"{arm}|{role}", entry)
            done[arm][index] = entry
    return done, ""


def judge_all(
    done: Mapping[str, Mapping[int, Mapping[str, Any]]],
    judge_router: Any,
    cache: Cache,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Scores every reply; a verdict already obtained is read back, a refused one is left out."""
    chapter = load_chapter(CHAPTER)
    refused = 0
    turns = [t for roles in zip_roles(done) for t in roles]
    for t in turns:
        key = (
            "judge|"
            + hashlib.sha256(f"{t['role']}|{t['said']}|{t['before']}|{t['text']}".encode()).hexdigest()
        )
        verdict = cache.get(key)
        if verdict is None and refused < 3:
            sleep(JUDGE_PAUSE_S)
            intent = str(classify_intent(t["said"]) or "ATTEMPT")
            item = chapter.item(t["item_id"])
            verdict = judge(judge_router, item, t["said"], intent, t["before"], t["text"])
            if all(k in verdict for k in SCORES):
                cache.put(key, verdict)
                refused = 0
            else:
                refused += 1
        t["judged"] = verdict if verdict and all(k in verdict for k in SCORES) else {}


def zip_roles(done: Mapping[str, Mapping[int, Mapping[str, Any]]]) -> list[list[dict[str, Any]]]:
    """The turns of every arm, role by role, so a judge that runs out of quota leaves the arms even."""
    indexes = sorted({i for roles in done.values() for i in roles})
    return [roles[i]["turns"] for i in indexes for roles in done.values() if i in roles]


# --------------------------------------------------------------------------------------------- the counts


def summarize(
    turns: Sequence[Mapping[str, Any]], rewards: Sequence[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    menus = [m for t in turns for m in t["menus"]]
    attempts = [a for t in turns for a in t["attempts"]]
    answered = [a for a in attempts if a["error"] is None]
    by_kind = {
        k: {
            "calls": sum(c["kind"] == k for t in turns for c in t["calls"]),
            "answered": sum(c["kind"] == k and c["answered"] for t in turns for c in t["calls"]),
            "requests": sum(a["kind"] == k for a in attempts),
            "tokens": sum(a.get("total_tokens", 0) for a in answered if a["kind"] == k),
            "seconds": [a["seconds"] for a in answered if a["kind"] == k],
        }
        for k in KINDS
    }
    nets = [t["net_s"] for t in turns]
    with_menu = [t["net_s"] for t in turns if t["menus"]]
    judged = [t["judged"] for t in turns if t.get("judged")]
    bandit = [m for m in menus if m["by"] == "bandit"]
    return {
        "turns": len(turns),
        "menu_turns": sum(bool(t["menus"]) for t in turns),
        "menus": len(menus),
        "other": sum(m["picked"] not in (None, "A") for m in menus),
        "kept": sum(m["picked"] == "A" for m in menus),
        "none": sum(m["picked"] is None for m in menus),
        "by": dict(Counter(m["by"] for m in menus)),
        "bandit_expected_other": sum(m["p_other"] for m in bandit),
        "choose_seconds": [m["seconds"] for m in menus],
        "by_kind": by_kind,
        "calls": sum(len(t["calls"]) for t in turns),
        "requests": len(attempts),
        "failed": dict(Counter(a["error"] for a in attempts if a["error"])),
        # time lost in requests that failed for another reason than quota: inside the turn times
        "failed_seconds": sum(a["seconds"] for a in attempts if a["error"] not in (None, "QuotaExceeded")),
        "tokens": sum(a.get("total_tokens", 0) for a in answered),
        "models": dict(Counter(a["model"] for a in answered)),
        "net_median": median(nets) if nets else None,
        "net_mean": fmean(nets) if nets else None,
        "net_max": max(nets, default=None),
        "net_total": sum(nets),
        "menu_net_median": median(with_menu) if with_menu else None,
        "quota_total": sum(t["quota_s"] for t in turns),
        "leak": sum(t["leak"] for t in turns),
        "many_questions": sum(t["questions"] > 1 for t in turns),
        "long": sum(t["words"] > MAX_WORDS for t in turns),
        "words": fmean(t["words"] for t in turns) if turns else 0.0,
        "sources": dict(Counter(t["source"] or "không rõ" for t in turns)),
        "replaced": sum(t["replaced"] for t in turns),
        "refused_drafts": sum(bool(t["rejected"]) for t in turns),
        "rewards": len(rewards),
        "judged": len(judged),
        "judge_leak": sum(bool(j.get("leaked_answer")) for j in judged),
        "scores": {k: fmean(j[k] for j in judged) for k in SCORES} if judged else {},
    }


def paired(done: Mapping[str, Mapping[int, Any]], arms: Sequence[str]) -> list[int]:
    """The roles every arm of ``arms`` completed."""
    sets = [set(done.get(a, {})) for a in arms]
    return sorted(set.intersection(*sets)) if sets else []


def turns_of(done: Mapping[str, Mapping[int, Any]], arm: str, indexes: Sequence[int]) -> list[dict[str, Any]]:
    return [t for i in indexes for t in done[arm][i]["turns"]]


def rewards_of(
    done: Mapping[str, Mapping[int, Any]], arm: str, indexes: Sequence[int]
) -> list[dict[str, Any]]:
    return [r for i in indexes for r in done[arm][i]["rewards"]]


def same_menus(done: Mapping[str, Mapping[int, Any]], indexes: Sequence[int]) -> tuple[int, int]:
    """The menus both choosers met alike (same role, same line, same moves, same state of the child), and on
    how many of them they picked differently. After the first different pick the two lessons part ways."""
    met = differ = 0
    for i in indexes:
        for a, b in zip(done["llm"][i]["turns"], done["bandit"][i]["turns"], strict=False):
            for m, n in zip(a["menus"], b["menus"], strict=False):
                if (a["said"], a["before"], m["moves"], m["situation"]) == (
                    b["said"],
                    b["before"],
                    n["moves"],
                    n["situation"],
                ):
                    met += 1
                    differ += (m["picked"] or "A") != (n["picked"] or "A")
    return met, differ


def _num(value: float | None, digits: int = 1) -> str:
    return "—" if value is None else f"{value:.{digits}f}".replace(".", ",")


def _cell(text: object) -> str:
    return " ".join(str(text).split()).replace("|", "/")


def table(summaries: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The main table: one column per arm."""

    def row(label: str, show: Callable[[Mapping[str, Any]], object]) -> str:
        return f"| {label} | " + " | ".join(str(show(s)) for s in summaries.values()) + " |"

    def kind(k: str) -> Callable[[Mapping[str, Any]], str]:
        return lambda s: f"{s['by_kind'][k]['calls']} / {s['by_kind'][k]['tokens']}"

    lines = [
        "| Chỉ số | " + " | ".join(LABELS[a] for a in summaries) + " |",
        "|---|" + "---|" * len(summaries),
        row("Lượt học sinh", lambda s: s["turns"]),
        row("Lượt có từ hai chiến lược trở lên", lambda s: s["menu_turns"]),
        row("Chọn khác chiến lược mặc định của chính sách", lambda s: f"{s['other']}/{s['menus']}"),
        row("Giữ chiến lược mặc định", lambda s: f"{s['kept']}/{s['menus']}"),
        row("Bộ chọn không trả lời (chơi mặc định)", lambda s: s["none"]),
        row("Ai chọn: bandit / model", lambda s: f"{s['by'].get('bandit', 0)} / {s['by'].get('model', 0)}"),
        row("Lần gọi model (không tính giám khảo)", lambda s: s["calls"]),
    ]
    lines += [row(f"– {KIND_LABELS[k]}: lần gọi / token", kind(k)) for k in KINDS]
    lines += [
        row("Tổng token (lời gọi có trả lời)", lambda s: s["tokens"]),
        row("Yêu cầu tới nhà cung cấp, kể cả bị từ chối", lambda s: s["requests"]),
        row("Thời gian mỗi lượt, trung vị (giây)", lambda s: _num(s["net_median"])),
        row("Thời gian mỗi lượt, trung bình (giây)", lambda s: _num(s["net_mean"])),
        row("Lượt lâu nhất (giây)", lambda s: _num(s["net_max"])),
        row("Tổng thời gian các lượt (giây)", lambda s: _num(s["net_total"], 0)),
        row("Thời gian lượt có lựa chọn, trung vị (giây)", lambda s: _num(s["menu_net_median"])),
        row(
            "Riêng việc chọn, trung vị (giây)",
            lambda s: _num(median(s["choose_seconds"]), 3) if s["choose_seconds"] else "—",
        ),
        row("Thời gian chờ hạn mức đã loại ra (giây)", lambda s: _num(s["quota_total"], 0)),
        row("Trong đó có thời gian mất vào yêu cầu lỗi khác (giây)", lambda s: _num(s["failed_seconds"], 0)),
        row("Vi phạm: nói ra đáp án (luật)", lambda s: s["leak"]),
        row("Vi phạm: hơn một câu hỏi", lambda s: s["many_questions"]),
        row(f"Vi phạm: quá {MAX_WORDS} từ", lambda s: s["long"]),
        row("Số từ trung bình mỗi lời", lambda s: _num(s["words"], 0)),
        row("Lượt có lời nháp bị bộ kiểm chặn", lambda s: s["refused_drafts"]),
        row("Lượt bị thay bằng câu mẫu", lambda s: s["replaced"]),
        row(
            "Nguồn lời cuối",
            lambda s: ", ".join(f"{k} {n}" for k, n in sorted(s["sources"].items())),
        ),
        row("Phần thưởng bandit đã trả", lambda s: s["rewards"]),
    ]
    if any(s["judged"] for s in summaries.values()):
        lines.append(row("Giám khảo chấm được (lượt)", lambda s: s["judged"]))
        lines.append(row("Giám khảo thấy lộ đáp án", lambda s: s["judge_leak"]))
        for key, label in zip(SCORES, SCORE_LABELS, strict=True):
            lines.append(row(f"Giám khảo: {label} (1–5)", lambda s, k=key: _num(s["scores"].get(k), 2)))
    return lines


def menu_table(
    done: Mapping[str, Mapping[int, Any]], arms: Sequence[str], indexes: Sequence[int]
) -> list[str]:
    lines = [
        "| Vai | Con nói | Bộ chọn | Thực đơn (A là mặc định, "
        "số là mức giúp) | Chọn | Ai chọn | Lý do ghi lại |",
        "|---|---|---|---|---|---|---|",
    ]
    for i in indexes:
        for arm in arms:
            for t in done[arm][i]["turns"]:
                for m in t["menus"]:
                    menu = "; ".join(
                        f"{'ABC'[n]} {move} ({help_})"
                        for n, (move, help_) in enumerate(zip(m["moves"], m["helps"], strict=True))
                    )
                    lines.append(
                        f"| {_cell(t['role'])} | {_cell(t['said'])} | {LABELS[arm]} | {menu} | "
                        f"{m['picked'] or '(không)'} | {m['by']} | {_cell(m['reason'])} |"
                    )
    return lines


def limitations() -> list[str]:
    return [
        "## Giới hạn",
        "",
        "- **Không đo được bên nào giúp học tốt hơn.** Học sinh nói theo kịch bản viết sẵn: con nói gì ở lượt"
        " sau không phụ thuộc cô chọn gì. Không có trẻ em tham gia.",
        "- **Bandit trong lần chạy này gần như chưa học.** Phần thưởng chỉ được trả khi sau lượt chọn có một"
        " câu trả lời được chấm; các kịch bản chủ yếu là "
        "xin giúp, hỏi lại, lạc đề. Khi chưa có thưởng, bandit"
        " chơi đúng chiến lược mặc định của chính sách, trừ lúc thăm dò ngẫu nhiên (ε = 0,1). Vì vậy bảng này"
        " không cho biết bandit đã học sẽ chọn ra sao.",
        "- **Mẫu nhỏ:** vài chục lượt, mỗi bộ chọn chạy một lần, một hạt giống thăm dò. Chênh lệch vài lượt"
        " không nói lên điều gì.",
        "- **Thời gian và model phụ thuộc hạn mức free tier:** chuỗi model chuyển sang model sau khi model"
        " trước hết hạn mức, nên hai nhánh không chắc được "
        "cùng một model trả lời ở từng lượt (xem bảng model)."
        " Đã chạy xen kẽ hai nhánh theo từng vai để giảm lệch.",
        "- **Chỉ vòng làm một câu luyện tập** của chương "
        "`math-g5-decimals`, mỗi vai nói tối đa hai câu, dựng như"
        " nhánh CAVAT của `eval_vs_baselines.py`; không phải cả buổi học qua API (không bộ nghe hội thoại,"
        " không giảng bài, không giới hạn lời gọi của cả chương).",
        "- Vi phạm được đếm bằng luật đơn giản của "
        "`eval_vs_baselines.py`; điểm giám khảo (nếu có) là điểm của"
        " một model, không phải của giáo viên.",
    ]


def report(done: Mapping[str, Mapping[int, Any]], arms: Sequence[str], meta: Mapping[str, Any]) -> str:
    main = [a for a in arms if a != "bandit-warm"]
    indexes = paired(done, main)
    total_turns = sum(len(done[main[0]][i]["turns"]) for i in indexes)
    lines = [
        f"# Hai bộ chọn chiến lược: model ngôn ngữ và contextual bandit ({meta['date']})",
        "",
        "`make eval-chooser-compare` (`services/api/scripts/eval_chooser_compare.py`, BANDIT-2). Gia sư Toán,"
        " vòng làm câu luyện tập như nhánh CAVAT của `eval_vs_baselines.py`; hai nhánh chỉ khác bộ chọn."
        " Dữ liệu trong bộ nhớ, không mở database.",
        "",
        f"- **Chuỗi model (dùng chung mọi vai trò):** "
        f"{', '.join(meta['chain']) or 'không có model (offline)'}.",
        f"- **Bản mã:** {CHOOSER_VERSION}, {BANDIT_VERSION}, {LLM_RENDERER_VERSION};"
        f" bandit α = {_num(meta['alpha'], 1)}, ε = {_num(meta['epsilon'], 1)}, hạt giống thăm dò"
        f" `{meta['seed']}`.",
        "- **Bộ chọn dự phòng của bandit:** `ModelChooser`, chỉ cho thực đơn bandit không học (hỏi vì sao hay"
        " sang câu sau).",
        f"- **Phạm vi hoàn thành:** {len(indexes)}/{len(SCENARIOS)} vai, {total_turns} lượt mỗi nhánh.",
    ]
    if meta.get("stopped"):
        lines.append(f"- **Dừng sớm:** {meta['stopped']}. Chỉ báo các vai cả hai nhánh đã chạy xong.")
    if not indexes:
        return "\n".join([*lines, "", *limitations()]) + "\n"
    summaries = {a: summarize(turns_of(done, a, indexes), rewards_of(done, a, indexes)) for a in main}
    lines += ["", f"## Bảng so sánh ({len(indexes)} vai)", "", *table(summaries)]
    met, differ = same_menus(done, indexes)
    lines += [
        "",
        f"Thực đơn hai bộ chọn gặp y hệt nhau (cùng câu con "
        f"nói, cùng lời cô trước đó, cùng tình hình): {met};"
        f" trong đó chọn khác nhau: {differ}.",
    ]
    bandit = summaries.get("bandit")
    if bandit and bandit["by"].get("bandit"):
        lines += [
            "",
            "Tính riêng phần thăm dò ngẫu nhiên (không phụ thuộc hạt giống): trên "
            f"{bandit['by']['bandit']} thực đơn bandit tự chọn, số lượt kỳ vọng khác mặc định là "
            f"{_num(bandit['bandit_expected_other'], 2)}.",
        ]
    core = [i for i in indexes if i < CORE_ROLES]
    if len(indexes) > len(core) and core:
        sub = {a: summarize(turns_of(done, a, core), rewards_of(done, a, core)) for a in main}
        lines += [
            "",
            f"## Chỉ {len(core)} vai ban đầu",
            "",
            "Bộ vai hiện có 16 vai: 13 vai ban đầu và 3 vai thêm sau (gõ nhầm phím, bấm bừa, chỉ nói không).",
            "",
            *table(sub),
        ]
    lines += [
        "",
        "## Model đã trả lời",
        "",
        "| Bộ chọn | Model: số lời gọi có trả lời | Yêu cầu bị lỗi |",
        "|---|---|---|",
    ]
    for arm, s in summaries.items():
        models = ", ".join(f"{m} {n}" for m, n in sorted(s["models"].items())) or "—"
        failed = ", ".join(f"{e} {n}" for e, n in sorted(s["failed"].items())) or "không"
        lines.append(f"| {LABELS[arm]} | {models} | {failed} |")
    lines += ["", "## Từng lần chọn", "", *menu_table(done, main, indexes)]
    paid = rewards_of(done, "bandit", indexes) if "bandit" in main else []
    lines += ["", "## Phần thưởng bandit nhận được", ""]
    if paid:
        lines += [
            "| Câu | Cánh tay | Mức giúp | Kết quả câu trả lời kế tiếp | Thưởng |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {r['item_id']} | {r['arm']} | {r['help']} | {r['outcome']} | {_num(float(r['reward']), 2)} |"
            for r in paid
        ]
    else:
        lines.append("Không có lượt chọn nào của bandit được trả thưởng trong lần chạy này.")
    if "bandit-warm" in arms:
        warm = paired(done, [*main, "bandit-warm"])
        lines += [
            "",
            "## Biến thể báo riêng: bandit khởi động bằng mô phỏng",
            "",
            f"Bandit được huấn luyện trước {WARM_ROUNDS} lượt trên môi trường mô phỏng khai báo của"
            " `eval_bandit.py` (không phải dữ liệu trẻ em; chỉ phủ PROBE và HINT bậc 1–3, các cánh tay khác"
            " vẫn trống nên được thử vì lạc quan). Không phải cấu hình của sản phẩm.",
            "",
        ]
        if warm:
            lines += [
                f"So trên {len(warm)} vai cả ba nhánh đã chạy xong:",
                "",
                *table({a: summarize(turns_of(done, a, warm), rewards_of(done, a, warm)) for a in arms}),
                "",
                *menu_table(done, ["bandit-warm"], warm),
            ]
        else:
            lines.append("Chưa có vai nào chạy xong ở nhánh này.")
    lines += [
        "",
        "## Từng lượt",
        "",
        "| Bộ chọn | Vai | Con nói | Chiến lược | Nguồn | Giây | Lời gia sư | Vi phạm | Bị chặn |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    every = paired(done, main)
    for i in every:
        for arm in arms:
            for t in done[arm].get(i, {}).get("turns", []):
                bad = [
                    name
                    for name, hit in (
                        ("lộ đáp án", t["leak"]),
                        ("hơn một câu hỏi", t["questions"] > 1),
                        ("quá dài", t["words"] > MAX_WORDS),
                    )
                    if hit
                ]
                lines.append(
                    f"| {LABELS[arm]} | {_cell(t['role'])} | "
                    f"{_cell(t['said'])} | {t['move']} | {t['source']} | "
                    f"{_num(t['net_s'])} | {_cell(t['text'])[:320]} | {', '.join(bad) or 'không'} | "
                    f"{', '.join(t['rejected']) or '—'} |"
                )
    lines += ["", *limitations()]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--arms", default="llm,bandit", help=f"comma separated, of {', '.join(ARMS)}")
    parser.add_argument("--judge", action="store_true", help="score every reply with the judge model")
    parser.add_argument(
        "--offline", action="store_true", help="no model: templates only, to check the harness"
    )
    parser.add_argument("--seed", default="compare-1", help="seed of the bandit's exploration draw")
    parser.add_argument("--pause", type=float, default=None, help="seconds before each turn")
    parser.add_argument("--roles", type=int, default=len(SCENARIOS), help="only the first N roles")
    parser.add_argument("--cache", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    if not set(arms) <= set(ARMS) or not {"llm", "bandit"} <= set(arms):
        parser.error(f"--arms must hold llm and bandit, of {', '.join(ARMS)}")
    settings = get_settings()
    if args.offline:
        shared = AIRouter()
    else:
        if not settings.groq_api_key or not settings.groq_api_key.get_secret_value():
            sys.exit("GROQ_API_KEY chưa có trong services/api/.env (hoặc dùng --offline)")
        shared = build_router(for_eval=True)
    meter = MeteredProvider(shared._chat)
    if shared._chat is not None:
        shared._chat = meter  # the quota tracker stays the router's own
    router = CommandRouter(shared)
    chain = () if args.offline else shared.chain(ModelClass.TUTOR_REASONING)
    alpha, epsilon = settings.bandit_alpha, settings.bandit_epsilon
    path = args.cache or settings.storage_dir / "eval" / "chooser-compare.json"
    cache = Cache(path, fingerprint(chain, args.seed, alpha, epsilon))
    pause = args.pause if args.pause is not None else (0.0 if args.offline else float(PAUSE_S))
    done, stopped = run(
        arms,
        router=router,
        meter=meter,
        cache=cache,
        seed=args.seed,
        alpha=alpha,
        epsilon=epsilon,
        pause=pause,
        indexes=range(min(args.roles, len(SCENARIOS))),
    )
    if args.judge and not args.offline:
        judge_router = build_router(chains={ModelClass.EVAL_JUDGE: (JUDGE_MODEL,)}, for_eval=True)
        judge_all(done, judge_router, cache)
    meta = {
        "date": date.today().isoformat(),
        "chain": chain,
        "seed": args.seed,
        "alpha": alpha,
        "epsilon": epsilon,
        "stopped": stopped,
    }
    out = args.out or REPO_ROOT / "evals" / "reports" / f"{date.today().isoformat()}-chooser-compare.md"
    out.write_text(report(done, arms, meta), encoding="utf-8")
    print(f"\nBáo cáo: {out}")


if __name__ == "__main__":
    main()
