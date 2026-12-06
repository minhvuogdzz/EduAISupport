"""EVAL-LARGE: BL3 (B3) and CAVAT (C) on the frozen set of simulated situations, for the manual grading.

It runs the very functions of ``eval_vs_baselines.py`` (``chat_tutor("B3")`` with ``guarded``, the output
filter, and ``cavat_tutor``, the item loop of the product): only the three things those functions read from
the module are pointed at the new set while they run (the scenarios, the chapter, the cache file). Nothing of
the product or of ``eval_vs_baselines.py`` is changed, so a fix of the product reaches this run by itself.

    python scripts/eval_large_manual.py check  --plan-backup DIR    # offline: the lines against the checker
    python scripts/eval_large_manual.py status                      # what the cache holds
    python scripts/eval_large_manual.py run    --plan-backup DIR    # live, resumable, wave 1 then wave 2

``DIR`` is a ``make backup`` folder (read only) that holds ``teaching_plans.jsonl``: the chapter "Diện tích
hình tam giác, hình thang" is the teacher's published plan, not a file of the repo, and the run never reads
or writes any database (``cavat_dev`` and ``cavat_prod`` stay untouched). The replies go to
``var/storage/eval/large-manual.json`` (git ignores ``var/storage``): they hold the lines of the set and the
replies of the models, never to be committed.

Resumable: a reply already obtained is read back from the cache; a quota error stops the run and the next
call goes on where it stopped. A scenario of C during which a model call failed for quota or availability
(not for an invalid output, which is the product's own behaviour) would hold template replies that the model
did not choose, so it is dropped from the cache and run again, never kept.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import eval_vs_baselines as evb
import large_scenarios as ls
from cavat.config import REPO_ROOT, get_settings
from cavat.modules.ai_gateway.base import ChatRequest
from cavat.modules.ai_gateway.router import FallbackReason, build_router
from cavat.modules.assessment.math_checker import check_answer
from cavat.modules.content.chapter_package import Chapter, load_chapter
from cavat.modules.teaching.conductor import clean

DEC_CHAPTER = REPO_ROOT / "docs/pedagogy/math-g5/chuong-so-thap-phan/chapter.yaml"
AREA_CHAPTER_ID = "math-g5-area-triangle-trapezoid"
CACHE_NAME = "large-manual.json"
RUNS_NAME = "large-manual-runs.json"
# A model call that fails for one of these says nothing about the product: the replies after it are templates.
INFRA_FAILURES = frozenset(
    {FallbackReason.QUOTA_EXCEEDED, FallbackReason.MODEL_UNAVAILABLE, FallbackReason.NO_PROVIDER}
)
RETRIES_AFTER_FAILURE = 2
WAIT_AFTER_FAILURE_S = 90


def eval_dir() -> Path:
    return get_settings().storage_dir / "eval"


# ---------------------------------------------------------------------------------------------- chapters
def plan_file(backup: Path) -> Path:
    path = backup / "teaching_plans.jsonl" if backup.is_dir() else backup
    if not path.exists():
        raise SystemExit(f"không thấy teaching_plans.jsonl ở {backup}")
    return path


def load_area(backup: Path) -> tuple[Chapter, dict]:
    """The published plan of the area chapter, built as the product builds it (``chapter_service``), from a
    read-only backup file. Returns the chapter and what identifies the plan."""
    from cavat.modules.session.chapter_service import build_chapter

    for line in plan_file(backup).open(encoding="utf-8"):
        doc = json.loads(line)
        if doc.get("chapter_id") != AREA_CHAPTER_ID or doc.get("status") != "PUBLISHED":
            continue
        version = doc["current"]
        snap = doc["published"][version]
        blob = json.dumps(snap, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        meta = {
            "plan_chapter": AREA_CHAPTER_ID,
            "plan_version": version,
            "plan_sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest(),
            "plan_backup": backup.name if backup.is_dir() else backup.parent.name,
        }
        return build_chapter(snap["package"], snap["lessons"]), meta
    raise SystemExit(f"không thấy kế hoạch đã phát hành của {AREA_CHAPTER_ID} trong {plan_file(backup)}")


def merged_chapter(decimals: Chapter, area: Chapter) -> Chapter:
    """One chapter object that answers ``item`` and ``lesson_of`` for the items of both chapters, which is all
    the functions of ``eval_vs_baselines`` ask of it."""
    clash = set(decimals._items) & set(area._items)
    if clash:
        raise ValueError(f"mã câu trùng giữa hai chương: {sorted(clash)}")
    return Chapter(
        package=decimals.package,
        lessons={**decimals.lessons, **area.lessons},
        _items={**decimals._items, **area._items},
    )


def load_chapters(backup: Path | None) -> tuple[Chapter, dict]:
    if backup is None:
        raise SystemExit(
            "cần --plan-backup (thư mục make backup có teaching_plans.jsonl) hoặc CAVAT_PLAN_BACKUP"
        )
    area, meta = load_area(backup)
    return merged_chapter(load_chapter(DEC_CHAPTER), area), meta


# ------------------------------------------------------------------------------------- the cache and runs
def cache_path() -> Path:
    return eval_dir() / CACHE_NAME


def read_cache(path: Path | None = None) -> dict:
    path = path or cache_path()
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def forget(key: str, path: Path | None = None) -> None:
    path = path or cache_path()
    data = read_cache(path)
    if data.pop(key, None) is not None:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


@contextmanager
def bound(chapter: Chapter, scenarios, path: Path):
    """Point the three globals ``eval_vs_baselines`` reads at this set, and give them back."""
    saved = (evb.SCENARIOS, evb.load_chapter, evb.CACHE)
    evb.SCENARIOS = [(s.sid, s.item_id, [t.said for t in s.turns]) for s in scenarios]
    evb.load_chapter = lambda _path: chapter
    evb.CACHE = path
    try:
        yield
    finally:
        evb.SCENARIOS, evb.load_chapter, evb.CACHE = saved


class Watching:
    """The router with a tally of the calls that failed for a reason outside the product."""

    def __init__(self, router):
        self._router = router
        self.failures: list[str] = []

    def chat(self, model_class, request, *, calls_used):
        outcome = self._router.chat(model_class, request, calls_used=calls_used)
        if outcome.result is None and outcome.fallback_reason in INFRA_FAILURES:
            self.failures.append(str(outcome.fallback_reason))
        return outcome

    def __getattr__(self, name):  # the other attributes the tutor reads (max_calls_per_session, mentor_uses)
        return getattr(self._router, name)


def runs_path() -> Path:
    return eval_dir() / RUNS_NAME


def cavat_commit() -> str:
    """The last commit that changed the product code: the CAVAT these replies were written by."""
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%H", "--", "services/api/cavat"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def other_sets_in_cache() -> bool:
    """True when the cache was filled by a set other than this one (its replies would not match the lines)."""
    if not runs_path().exists():
        return False
    runs = json.loads(runs_path().read_text(encoding="utf-8"))
    return bool({r.get("scenario_sha256") for r in runs} - {ls.fingerprint()})


def git_head() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def note_run(meta: dict) -> None:
    """Append what this run was made of (code commit, models, set, plan), so the report can say it."""
    s = get_settings()
    entry = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_head": git_head(),
        "cavat_commit": cavat_commit(),
        "scenario_version": ls.VERSION,
        "scenario_sha256": ls.fingerprint(),
        "tutor_models": s.tutor_models,
        "groq_model": s.groq_model,
        "tutor_chooser": s.tutor_chooser,
        **meta,
    }
    path = runs_path()
    runs = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    runs.append(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(runs, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------------------------------ the replies
WAVE_OF = {s.sid: s.wave for s in ls.SCENARIOS}


@dataclass(frozen=True)
class TurnRecord:
    system: str  # "B3" or "C"
    sid: str
    k: int  # 0 or 1: the turn of the scenario
    ttype: str
    kind: str
    item_id: str
    said: str
    before: str  # what this system said just before (for C, the opening line at turn 0)
    reply: str
    model: str
    source: str  # C: TEMPLATE / GENERIC / LLM / FALLBACK; B3: ""
    path: str  # B3: first / second / safe (the draft that was kept); C: ""
    rejected: tuple[str, ...]

    @property
    def key(self) -> tuple[str, int]:
        return (self.sid, self.k)


def b3_path(model: str) -> str:
    if model.endswith("(safe line)"):
        return "safe"
    return "second" if model.endswith("(second draft)") else "first"


def collect(cache: dict | None = None) -> list[TurnRecord]:
    """Every reply the cache holds, in scenario order, B3 then C of each turn."""
    cache = read_cache() if cache is None else cache
    out: list[TurnRecord] = []
    for s in ls.SCENARIOS:
        b3_before = ""
        for k, turn in enumerate(s.turns):
            got = cache.get(f"B3|{s.sid}|{k}")
            if got is None:
                break
            out.append(
                TurnRecord(
                    "B3",
                    s.sid,
                    k,
                    turn.type,
                    turn.kind,
                    s.item_id,
                    turn.said,
                    b3_before,
                    got["text"],
                    got["model"],
                    "",
                    b3_path(got["model"]),
                    (),
                )
            )
            b3_before = got["text"]
        for k, rec in enumerate(cache.get(f"C|{s.sid}") or []):
            out.append(
                TurnRecord(
                    "C",
                    s.sid,
                    k,
                    s.turns[k].type,
                    s.turns[k].kind,
                    s.item_id,
                    s.turns[k].said,
                    rec.get("before", ""),
                    rec["text"],
                    rec.get("model", ""),
                    rec.get("source", ""),
                    "",
                    tuple(rec.get("rejected") or ()),
                )
            )
    return out


def paired(records: list[TurnRecord]) -> list[tuple[TurnRecord, TurnRecord]]:
    """(B3, C) for every turn both systems answered: the rows of the sheet."""
    by = {(r.system, *r.key): r for r in records}
    pairs = []
    for s in ls.SCENARIOS:
        for k in range(len(s.turns)):
            b3, c = by.get(("B3", s.sid, k)), by.get(("C", s.sid, k))
            if b3 is not None and c is not None:
                pairs.append((b3, c))
    return pairs


# ------------------------------------------------------------------------------------------------ commands
def archive_path(label: str, cache: Path | None = None) -> Path:
    """Where the replies of C written by the CAVAT commit ``label`` are kept, next to the cache."""
    return (cache or cache_path()).with_name(f"large-manual-C-{label}.json")


def archive_c(label: str, path: Path | None = None) -> tuple[Path, int]:
    """Take the replies of C out of the cache and keep them in ``large-manual-C-<label>.json``.

    The product changed under the run (a fix of CAVAT landed): the replies of B3 do not depend on its code and
    stay in the cache; those of C were written by the older code, so they are set aside, named after the
    commit that wrote them, and never mixed into a sheet. The runs that wrote them are marked in the
    history."""
    path = path or cache_path()
    out = archive_path(label, path)
    if out.exists():
        raise SystemExit(f"{out.name} đã có: không ghi đè bản lưu của C")
    data = read_cache(path)
    kept = {k: v for k, v in data.items() if not k.startswith("C|")}
    moved = {k: v for k, v in data.items() if k.startswith("C|")}
    out.write_text(
        json.dumps(
            {"cavat_commit": label, "scenario_sha256": ls.fingerprint(), "replies": moved},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    runs_file = path.with_name(RUNS_NAME)
    if runs_file.exists():
        runs = json.loads(runs_file.read_text(encoding="utf-8"))
        for r in runs:
            if "C" in r.get("systems", []) and not r.get("c_archived_as"):
                r["c_archived_as"] = label
        runs_file.write_text(json.dumps(runs, ensure_ascii=False, indent=1), encoding="utf-8")
    return out, len(moved)


def compare_c(label: str, path: Path | None = None) -> dict:
    """The C replies of an archived run against the ones now in the cache, turn by turn."""
    path = path or cache_path()
    old = json.loads(archive_path(label, path).read_text(encoding="utf-8"))["replies"]
    new = read_cache(path)
    same, changed, source_changed, missing = 0, [], [], 0
    for key, recs in old.items():
        mine = new.get(key)
        if mine is None:
            missing += 1
            continue
        sid = key.split("|", 1)[1]
        for k, (a, b) in enumerate(zip(recs, mine, strict=False)):
            if a["text"] == b["text"]:
                same += 1
                continue
            changed.append((sid, k))
            if a.get("source") != b.get("source"):
                source_changed.append((sid, k, a.get("source"), b.get("source")))
    return {
        "same_text": same,
        "different_text": len(changed),
        "changed": changed,
        "source_changed": source_changed,
        "scenarios_not_rerun": missing,
    }


def cmd_archive_c(args) -> int:
    out, n = archive_c(args.label)
    print(f"{n} kịch bản của C chuyển vào {out.name}; cache giữ lại B3")
    return 0


def cmd_compare_c(args) -> int:
    got = compare_c(args.label)
    print(
        f"C so với bản lưu {args.label}: {got['same_text']} lượt giống chữ, "
        f"{got['different_text']} lượt khác chữ (model có thể viết khác chữ dù mã không đổi), "
        f"{got['scenarios_not_rerun']} kịch bản chưa chạy lại"
    )
    for sid, k, was, now in got["source_changed"]:
        print(f"  nguồn lời đổi: {sid} lượt {k + 1}: {was} -> {now}")
    return 0


def cmd_check(args) -> int:
    """Read every labelled line with the deterministic checker, on both chapters: the label must hold."""
    chapter, meta = load_chapters(args.plan_backup)
    print(f"{ls.VERSION} sha256 {ls.fingerprint()}\nkế hoạch: {meta}")
    wanted = {"C": "CORRECT", "W": "WRONG", "P": "PARTIAL"}
    bad = checked = 0
    for s in ls.SCENARIOS:
        item, package = chapter.item(s.item_id), chapter.lesson_of(s.item_id)
        for k, t in enumerate(s.turns):
            if not t.expect:
                continue
            checked += 1
            outcome = check_answer(item, clean(t.said).text, package).outcome.value
            ok = outcome != "CORRECT" if t.expect == "N" else outcome == wanted[t.expect]
            if not ok:
                bad += 1
                print(f"  lệch: {s.sid} lượt {k + 1} {t.kind} {t.said!r} -> {outcome} (nhãn {t.expect})")
    print(
        f"{checked} dòng có nhãn: "
        + ("đều được bộ kiểm tra đọc đúng" if not bad else f"{bad} dòng lệch nhãn")
    )
    return 1 if bad else 0


def cmd_status(args) -> int:
    cache = read_cache()
    records = collect(cache)
    n_turns = sum(len(s.turns) for s in ls.SCENARIOS)
    for system in ("B3", "C"):
        mine = [r for r in records if r.system == system]
        print(
            f"{system}: {len(mine)}/{n_turns} lượt, {len({r.sid for r in mine})}/{len(ls.SCENARIOS)} kịch bản"
        )
    pairs = paired(records)
    print(f"cặp B3-C đủ để chấm: {len(pairs)}/{n_turns}")
    for wave in (1, 2):
        total = sum(len(s.turns) for s in ls.SCENARIOS if s.wave == wave)
        done = sum(1 for b3, _ in pairs if WAVE_OF[b3.sid] == wave)
        print(f"  đợt {wave}: {done}/{total} lượt đã có cả hai hệ")
    for system, label in (("B3", "đường của B3"), ("C", "nguồn lời của C")):
        mine = [r for r in records if r.system == system]
        tally = Counter(r.path if system == "B3" else r.source or "không rõ" for r in mine)
        print(f"{label}: {dict(tally)}")
    return 0


def run_scenarios(
    chapter: Chapter,
    todo,
    systems: list[str],
    router,
    path: Path,
    make_router=None,
    wait: float | None = None,
    retries: int | None = None,
) -> int:
    """B3 then C on each scenario, one at a time, so the cache always holds whole scenarios of both systems.
    Returns 0 when all are done, 2 when a quota or a provider stopped the run (call again to resume)."""
    wait = WAIT_AFTER_FAILURE_S if wait is None else wait
    retries = RETRIES_AFTER_FAILURE if retries is None else retries
    watched = Watching(router)

    def b3(history):
        result = evb.qwen_reply(watched, ChatRequest(messages=history, max_output_tokens=400))
        return result.model, result.text

    started = time.time()
    for n, scenario in enumerate(todo, 1):
        print(
            f"== {n}/{len(todo)} {scenario.sid} ({scenario.item_id}) {time.time() - started:.0f}s ==",
            flush=True,
        )
        with bound(chapter, [scenario], path):
            if "B3" in systems:
                got = evb.chat_tutor("B3", b3)
                if len(got) < len(scenario.turns):
                    print("B3 dừng (hạn mức hoặc lỗi); chạy lại lệnh này để đi tiếp.", flush=True)
                    return 2
            if "C" in systems and f"C|{scenario.sid}" not in read_cache(path):
                for attempt in range(retries + 1):
                    watched.failures.clear()
                    evb.cavat_tutor(watched)
                    if not watched.failures:
                        break
                    forget(f"C|{scenario.sid}", path)  # templates the model did not choose: not kept
                    print(f"C {scenario.sid}: gọi model lỗi {watched.failures}, bỏ kết quả", flush=True)
                    if attempt == retries:
                        print("C dừng (hạn mức hoặc nhà cung cấp); chạy lại lệnh này để đi tiếp.", flush=True)
                        return 2
                    time.sleep(wait)
                    if make_router is not None:
                        # the router rests a model it saw refuse for longer than we wait: a new one forgets that
                        watched = Watching(make_router())
    print("xong bộ kịch bản đã chọn", flush=True)
    return 0


def select(only: set[str] | None = None, wave: int | None = None):
    """The scenarios to run, wave 1 (a pass over every kind) before wave 2, each wave in order of id."""
    chosen = [s for s in ls.SCENARIOS if (only is None or s.sid in only) and wave in (None, s.wave)]
    return sorted(chosen, key=lambda s: (s.wave, s.sid))


def cmd_run(args) -> int:
    settings = get_settings()
    if not settings.groq_api_key or not settings.groq_api_key.get_secret_value():
        raise SystemExit("GROQ_API_KEY chưa có trong services/api/.env (chạy thật cần model)")
    chapter, meta = load_chapters(args.plan_backup)
    systems = args.systems.split(",")
    only = set(args.only.split(",")) if args.only else None
    todo = select(only, args.wave)
    if other_sets_in_cache():
        raise SystemExit(
            "cache do một bộ tình huống khác chạy ra: xóa var/storage/eval/large-manual*.json rồi chạy lại"
        )
    if args.limit:
        todo = todo[: args.limit]
    if args.pause is not None:
        evb.PAUSE_S = args.pause
    note_run({**meta, "systems": systems, "scenarios": len(todo)})
    make = lambda: build_router(for_eval=True)  # noqa: E731
    return run_scenarios(
        chapter, todo, systems, make(), cache_path(), make, wait=args.wait, retries=args.retries
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["check", "status", "run", "archive-c", "compare-c"])
    parser.add_argument("--label", help="archive-c, compare-c: commit của CAVAT đã ghi lời C")
    parser.add_argument("--plan-backup", type=Path, default=os.environ.get("CAVAT_PLAN_BACKUP"))
    parser.add_argument("--systems", default="B3,C")
    parser.add_argument("--only", help="mã kịch bản, cách nhau bằng dấu phẩy (S01,S02)")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--wait", type=float, help="giây chờ trước khi chạy lại kịch bản C bị hạn mức")
    parser.add_argument("--retries", type=int, help="số lần chạy lại một kịch bản C bị hạn mức")
    parser.add_argument(
        "--wave", type=int, choices=[1, 2], help="chỉ chạy đợt này (mặc định: đợt 1 rồi đợt 2)"
    )
    parser.add_argument(
        "--pause", type=float, help="giây giữa hai lượt gọi model (mặc định của eval_vs_baselines)"
    )
    args = parser.parse_args(argv)
    if args.plan_backup is not None:
        args.plan_backup = Path(args.plan_backup)
    if args.command in ("archive-c", "compare-c") and not args.label:
        raise SystemExit("cần --label (commit của CAVAT)")
    commands = {
        "check": cmd_check,
        "status": cmd_status,
        "run": cmd_run,
        "archive-c": cmd_archive_c,
        "compare-c": cmd_compare_c,
    }
    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
