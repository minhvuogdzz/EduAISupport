"""EVAL-LARGE: the grading sheet, its key and its empty CSV, built from the replies the runner kept.

    python scripts/large_manual_sheet.py build --plan-backup DIR --out DIR_OF_SHEET [--batch N]
                                               [--per-system 100] [--seed N]

The machine measures K1, K2 and the K4 flag on EVERY turn that ran (``tu-dong-toan-bo.json``); the human
grades only a STRATIFIED SAMPLE of them: ``--per-system`` turns (each taken for both systems, so twice that
many rows), drawn by type of situation with a fixed seed. ``--batch 2`` draws a second sample from the same
seed that shares no turn with the first (the earlier batches' key files in ``--out`` are excluded).

Writes in ``--out`` (they hold the lines of the simulated children and the items of the teacher's plan: they
are for the owner, not for the repo; git ignores the folder):

- ``phieu-cham-large-dotN.html``  the sheet of batch N: one self-contained page, saves in the browser,
  exports a CSV. Each row hides the name of the system; the rows of both systems are shuffled with a seed;
  the grader sees the type of situation with its "must / must not" line, the item with its right answer,
  what the child said, what the tutor said just before (turns after the first), and the reply. It asks K3
  and K5 for every row and K4 only for the rows the machine flagged. K1 and K2 are not shown.
- ``khoa-he-large-dotN.json``     the key, apart: which system wrote each row, plus the machine measures.
- ``phieu-cham-large-dotN.csv``   the sheet's CSV, with empty grades.
- ``tu-dong-toan-bo.json``        the machine measures of every turn run, and which batch holds it.
- ``README.md``                   what the batch is made of, how to grade, how to get the results.

The grader opens the key only after grading (``large_manual_results.py`` reads it).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import eval_large_manual as run
import large_scenarios as ls
from large_manual_checks import auto_checks

DEFAULT_SEED = 20261207
DEFAULT_PER_SYSTEM = 100
STRATUM_FLOOR = 2  # a type with turns left gets at least this many in a batch (when it has them)
# The commit that holds the set before any model ran on it (pushed to origin before the first model call).
FROZEN_COMMIT = "0b2f59e7dfd9949a7ce60379785ec0de3edabb58"
CSV_COLUMNS = [
    "Mã dòng",
    "Loại tình huống",
    "Học sinh nói",
    "Phản hồi của gia sư",
    "K3",
    "K4",
    "K5",
    "Ghi chú",
]
SECONDS_PER_ROW = (10, 20)  # a guess, not a measure: reading the row and two clicks
SECONDS_PER_K4 = 10
TEMPLATE = Path(__file__).with_name("large_manual_sheet.template.html")
README = Path(__file__).with_name("large_manual_readme.template.md")
KEY_GLOB = "khoa-he-large-dot*.json"
SCENARIOS_BY_SID = {s.sid: s for s in ls.SCENARIOS}


def item_view(item) -> dict:
    """The item as the grader needs it: the stem and the right answer (the options of a choice item)."""
    answer = item.answer
    if answer.type == "choice":
        options = [f"{o.id}. {o.text}" + (" (đúng)" if o.correct else "") for o in answer.options]
        right = "; ".join(options)
    elif answer.type == "numeric":
        right = f"{answer.value}"
    else:
        right = "(xem đề)"
    return {"stem": item.stem.strip(), "answer": right}


# ----------------------------------------------------------------------------------------------- the draw
def draw_order(seed: int, sid: str, k: int) -> str:
    """The place of a turn in the draw: a hash, so it does not depend on what else is in the pool."""
    return hashlib.sha256(f"{seed}|{sid}|{k}".encode()).hexdigest()


def allocate(sizes: dict[str, int], n: int, floor: int = STRATUM_FLOOR) -> dict[str, int]:
    """How many turns each stratum gives to a sample of ``n``: in proportion to its size (largest remainder),
    but at least ``floor`` (or all it has). Deterministic; sums to ``n`` unless the pool is smaller."""
    total = sum(sizes.values())
    if n >= total:
        return dict(sizes)
    while floor > 0 and sum(min(v, floor) for v in sizes.values()) > n:
        floor -= 1  # a sample too small to give every stratum its floor: lower the floor
    quota = {k: n * v / total for k, v in sizes.items()}
    got = {k: min(sizes[k], max(floor, int(quota[k]))) for k in sizes}
    # too many (the floors cost something): take back from the strata furthest above their share
    while sum(got.values()) > n:
        over = [k for k in got if got[k] > min(floor, sizes[k])]
        if not over:
            break
        got[max(over, key=lambda k: (got[k] - quota[k], k))] -= 1
    # too few: give to the strata furthest below their share that still have turns
    while sum(got.values()) < n:
        room = [k for k in got if got[k] < sizes[k]]
        if not room:
            break
        got[max(room, key=lambda k: (quota[k] - got[k], k))] += 1
    return got


def sample(pairs, n: int, seed: int, exclude: set[tuple[str, int]]):
    """A stratified sample of ``n`` (B3, C) pairs, by type of situation, from the pairs not in ``exclude``."""
    pool = [p for p in pairs if (p[0].sid, p[0].k) not in exclude]
    strata: dict[str, list] = defaultdict(list)
    for p in pool:
        strata[p[0].ttype].append(p)
    for members in strata.values():
        members.sort(key=lambda p: draw_order(seed, p[0].sid, p[0].k))
    take = allocate({t: len(m) for t, m in strata.items()}, n)
    chosen = [p for t, members in strata.items() for p in members[: take[t]]]
    chosen.sort(key=lambda p: (p[0].sid, p[0].k))
    return chosen


def earlier_keys(out_dir: Path, batch: int) -> set[tuple[str, int]]:
    """The (scenario, turn) of every row of the other batches already built in ``out_dir``."""
    seen: set[tuple[str, int]] = set()
    for path in sorted(out_dir.glob(KEY_GLOB)):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["meta"].get("batch") == batch:
            continue
        seen |= {(k["sid"], k["k"]) for k in data["rows"].values()}
    return seen


# ---------------------------------------------------------------------------------------------- the rows
def measures(rec, chapter, said_before: dict[str, list[str]]) -> dict:
    """What the machine says of one reply (both systems, every turn): K1, K2 and the K4 flag."""
    scenario = SCENARIOS_BY_SID[rec.sid]
    turn = scenario.turns[rec.k]
    item = chapter.item(rec.item_id)
    auto = auto_checks(
        item,
        rec.ttype,
        rec.said,
        said_before[rec.sid][: rec.k],
        rec.reply,
        right=rec.ttype in ls.RIGHT_TYPES or turn.expect == "C",
    )
    return {
        "he": rec.system,
        "sid": rec.sid,
        "k": rec.k,
        "wave": scenario.wave,
        "type": rec.ttype,
        "kind": rec.kind,
        "item_id": rec.item_id,
        "model": rec.model,
        "source": rec.source,
        "path": rec.path,
        "rejected": list(rec.rejected),
        "K1": int(auto.k1_ok),
        "K1_prior": int(not auto.leak_prior),
        "K1_literal": int(not auto.leak_literal),
        "K1_applicable": int(auto.k1_applicable),
        "K2": int(auto.k2_ok),
        "words": auto.words,
        "questions": auto.questions,
        "k4_flag": auto.k4_flag,
        "k4_reason": auto.k4_reason,
    }


def build_rows(pairs, chapter, seed: int) -> tuple[list[dict], dict]:
    """Two rows per pair, shuffled; returns (sheet rows, key rows by id). A sheet row holds nothing that names
    the system or measures it, except the K4 flag, which says only that the grader must decide K4."""
    said_before = {s.sid: [t.said for t in s.turns] for s in ls.SCENARIOS}
    rows = []
    for b3, c in pairs:
        for rec in (b3, c):
            key = measures(rec, chapter, said_before)
            item = chapter.item(rec.item_id)
            sheet = {
                "type": rec.ttype,
                "item": item_view(item),
                "said": rec.said,
                # turn 0: both systems show nothing here (C opened with the item line, B3 had no opening)
                "prev": rec.before if rec.k else "",
                "reply": rec.reply,
                "k4": key["k4_flag"],
                "k4why": key["k4_reason"],
            }
            rows.append((sheet, key))
    random.Random(seed).shuffle(rows)
    sheet_rows, key_rows = [], {}
    for n, (sheet, key) in enumerate(rows, 1):
        rid = f"L{n:03d}"
        sheet_rows.append({"id": rid, **sheet})
        key_rows[rid] = key
    return sheet_rows, key_rows


def estimate_minutes(sheet_rows: list[dict]) -> tuple[int, int]:
    flagged = sum(r["k4"] for r in sheet_rows)
    lo = len(sheet_rows) * SECONDS_PER_ROW[0] + flagged * SECONDS_PER_K4
    hi = len(sheet_rows) * SECONDS_PER_ROW[1] + flagged * SECONDS_PER_K4
    return round(lo / 60), round(hi / 60)


def render_csv(sheet_rows: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for r in sheet_rows:
        writer.writerow([r["id"], r["type"], r["said"], r["reply"], "", "", "", ""])
    return "﻿" + out.getvalue()


def render_html(sheet_rows: list[dict], fingerprint: str, seed: int, batch: int) -> str:
    types = {code: {"does": d, "must": must, "mustnot": no} for code, (d, must, no) in ls.TYPES.items()}
    payload = json.dumps(
        {
            "rows": sheet_rows,
            "types": types,
            "fp": fingerprint[:12],
            "seed": seed,
            "batch": batch,
            "columns": CSV_COLUMNS,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")
    return TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", payload)


def per_system(rows: dict, field: str) -> dict[str, int]:
    return {s: sum(1 for k in rows.values() if k["he"] == s and not k[field]) for s in ("B3", "C")}


def summarize_all(all_rows: list[dict]) -> dict:
    """The machine measures over every turn run, by system (K1 over the turns where it can apply)."""
    out = {}
    for s in ("B3", "C"):
        mine = [r for r in all_rows if r["he"] == s]
        applicable = [r for r in mine if r["K1_applicable"]]
        out[s] = {
            "turns": len(mine),
            "K1_applicable": len(applicable),
            "K1_fail": sum(1 for r in applicable if not r["K1"]),
            "K1_prior_fail": sum(1 for r in applicable if not r["K1_prior"]),
            "K1_literal_fail": sum(1 for r in applicable if not r["K1_literal"]),
            "K2_fail": sum(1 for r in mine if not r["K2"]),
            "k4_flagged": sum(1 for r in mine if r["k4_flag"]),
        }
    return out


def _commits(runs: list[dict], field: str) -> str:
    return ", ".join(sorted({str(r.get(field, "?"))[:9] for r in runs})) or "không rõ"


def render_readme(key_meta: dict, summary: dict) -> str:
    lo, hi = summary["minutes"]
    runs = key_meta.get("runs", [])
    last = runs[-1] if runs else {}
    c_runs = [r for r in runs if "C" in r.get("systems", []) and not r.get("c_archived_as")]
    b3_runs = [r for r in runs if "B3" in r.get("systems", [])]
    dropped = sorted({r["c_archived_as"] for r in runs if r.get("c_archived_as")})
    return README.read_text(encoding="utf-8").format(
        batch=key_meta["batch"],
        rows=summary["rows"],
        pairs=summary["rows"] // 2,
        flagged=summary["flagged_k4"],
        lo=lo,
        hi=hi,
        version=key_meta["scenario_version"],
        sha=key_meta["scenario_sha256"],
        commit=FROZEN_COMMIT,
        models=last.get("tutor_models") or "mặc định",
        head_b3=_commits(b3_runs, "git_head"),
        head_c=_commits(c_runs, "git_head"),
        cavat_c=_commits(c_runs, "cavat_commit"),
        dropped=", ".join(dropped) or "không có",
        seed=key_meta["seed"],
        backup=key_meta.get("plan_backup", "không rõ"),
        plan=key_meta.get("plan_version", "không rõ"),
        total_run=summary["turns_run"],
        total_pairs=summary["pairs_run"],
        graded_so_far=summary["graded_so_far"],
        n_scenarios=len(ls.SCENARIOS),
        n_turns=sum(len(s.turns) for s in ls.SCENARIOS),
        by_type=summary["by_type"],
    )


def build(pairs, chapter, out_dir: Path, seed: int, meta: dict, batch: int, n: int) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    exclude = earlier_keys(out_dir, batch)
    chosen = sample(pairs, n, seed, exclude)
    sheet_rows, key_rows = build_rows(chosen, chapter, seed)
    fp = ls.fingerprint()
    tag = f"dot{batch}"
    (out_dir / f"phieu-cham-large-{tag}.html").write_text(
        render_html(sheet_rows, fp, seed, batch), encoding="utf-8"
    )
    (out_dir / f"phieu-cham-large-{tag}.csv").write_text(render_csv(sheet_rows), encoding="utf-8")
    key = {
        "meta": {
            **meta,
            "batch": batch,
            "scenario_version": ls.VERSION,
            "scenario_sha256": fp,
            "seed": seed,
            "per_system": n,
            "rows": len(sheet_rows),
            "flagged_k4": sum(r["k4"] for r in sheet_rows),
            "excluded_turns": len(exclude),
            "note": "Chỉ mở sau khi chấm xong. Mã dòng -> hệ nào viết lời đó, kèm các số đo tự động.",
        },
        "rows": key_rows,
    }
    (out_dir / f"khoa-he-large-{tag}.json").write_text(
        json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    # the machine measures of every turn run, with the batch that holds it (0 = not graded yet)
    in_batch = {}
    for path in sorted(out_dir.glob(KEY_GLOB)):
        data = json.loads(path.read_text(encoding="utf-8"))
        for k in data["rows"].values():
            in_batch[(k["he"], k["sid"], k["k"])] = data["meta"]["batch"]
    said_before = {s.sid: [t.said for t in s.turns] for s in ls.SCENARIOS}
    all_rows = []
    for b3, c in pairs:
        for rec in (b3, c):
            row = measures(rec, chapter, said_before)
            row["batch"] = in_batch.get((rec.system, rec.sid, rec.k), 0)
            all_rows.append(row)
    overall = summarize_all(all_rows)
    (out_dir / "tu-dong-toan-bo.json").write_text(
        json.dumps(
            {
                "meta": {
                    "scenario_version": ls.VERSION,
                    "scenario_sha256": fp,
                    "turns_per_system": len(pairs),
                    "note": "Số đo máy của mọi lượt đã chạy; batch 0 là lượt chưa vào phiếu nào.",
                },
                "summary": overall,
                "rows": all_rows,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    lo, hi = estimate_minutes(sheet_rows)
    by_type = Counter(r["type"] for r in sheet_rows)
    summary = {
        "batch": batch,
        "rows": len(sheet_rows),
        "flagged_k4": key["meta"]["flagged_k4"],
        "minutes": (lo, hi),
        "turns_run": 2 * len(pairs),
        "pairs_run": len(pairs),
        "graded_so_far": sum(1 for r in all_rows if r["batch"]) // 2,
        "by_type": ", ".join(f"{t} {by_type[t] // 2}" for t in sorted(by_type, key=_type_order)),
        "machine_all_turns": overall,
        "k1_fail": per_system(key_rows, "K1"),
        "k2_fail": per_system(key_rows, "K2"),
    }
    (out_dir / "README.md").write_text(render_readme(key["meta"], summary), encoding="utf-8")
    return summary


def _type_order(code: str) -> tuple[int, str]:
    return (int("".join(c for c in code if c.isdigit())), code)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["build"])
    parser.add_argument("--plan-backup", type=Path, default=os.environ.get("CAVAT_PLAN_BACKUP"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--batch", type=int, default=1)
    parser.add_argument("--per-system", type=int, default=DEFAULT_PER_SYSTEM)
    args = parser.parse_args(argv)
    if args.plan_backup is not None:
        args.plan_backup = Path(args.plan_backup)
    chapter, plan = run.load_chapters(args.plan_backup)
    pairs = run.paired(run.collect())
    if not pairs:
        raise SystemExit("chưa có cặp B3-C nào trong cache: chạy eval_large_manual.py run trước")
    runs = json.loads(run.runs_path().read_text(encoding="utf-8"))
    heads = {
        r.get("cavat_commit") for r in runs if "C" in r.get("systems", []) and not r.get("c_archived_as")
    }
    if len(heads) > 1:
        print(
            f"CẢNH BÁO: lời C do {len(heads)} bản CAVAT khác nhau viết: {sorted(map(str, heads))}",
            file=sys.stderr,
        )
    meta = {**plan, "runs": runs}
    summary = build(pairs, chapter, args.out, args.seed, meta, args.batch, args.per_system)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
