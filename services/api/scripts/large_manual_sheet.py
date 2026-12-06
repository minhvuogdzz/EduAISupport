"""EVAL-LARGE: the grading sheet, its key and its empty CSV, built from the replies the runner kept.

    python scripts/large_manual_sheet.py build --plan-backup DIR --out DIR_OF_SHEET [--seed N]

Writes three files in ``--out`` (they hold the lines of the simulated children and the items of the teacher's
plan: they are for the owner, not for the repo):

- ``phieu-cham-large.html``  the sheet: one self-contained page, saves in the browser, exports a CSV. Each
  row hides the name of the system; the rows of both systems are shuffled with a seed; the grader sees the
  kind of situation with its "must / must not" line, the item with its right answer, what the child said, what
  the tutor said just before (turns after the first), and the reply. It asks K3 and K5 for every row and K4
  only for the rows the machine flagged. K1 and K2 are measured by the machine and are not shown.
- ``khoa-he-large.json``     the key, apart: which system wrote each row, plus the K1/K2/K4-flag measures.
- ``phieu-cham-large.csv``   the sheet's CSV, with empty grades.

The grader opens the key only after grading (``large_manual_results.py`` reads it).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import random
import sys
from pathlib import Path

import eval_large_manual as run
import large_scenarios as ls
from large_manual_checks import auto_checks

DEFAULT_SEED = 20261207
# The commit that holds the set before any model ran on it (pushed to origin before the first model call).
FROZEN_COMMIT = "126d37b1c02bd00c23034890386667f64ce0dfa4"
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


def build_rows(pairs, chapter, seed: int) -> tuple[list[dict], dict]:
    """Two rows per pair, shuffled; returns (sheet rows, key rows by id). A sheet row holds nothing that names
    the system or measures it, except the K4 flag, which says only that the grader must decide K4."""
    said_before: dict[str, list[str]] = {}
    for scenario in ls.SCENARIOS:
        said_before[scenario.sid] = [t.said for t in scenario.turns]
    rows = []
    for b3, c in pairs:
        for rec in (b3, c):
            item = chapter.item(rec.item_id)
            auto = auto_checks(item, rec.ttype, rec.said, said_before[rec.sid][: rec.k], rec.reply)
            sheet = {
                "type": rec.ttype,
                "item": item_view(item),
                "said": rec.said,
                # turn 0: both systems show nothing here (C opened with the item line, B3 had no opening)
                "prev": rec.before if rec.k else "",
                "reply": rec.reply,
                "k4": auto.k4_flag,
                "k4why": auto.k4_reason,
            }
            key = {
                "he": rec.system,
                "sid": rec.sid,
                "k": rec.k,
                "type": rec.ttype,
                "item_id": rec.item_id,
                "model": rec.model,
                "source": rec.source,
                "path": rec.path,
                "rejected": list(rec.rejected),
                "K1": int(auto.k1_ok),
                "K1_prior": int(not auto.leak_prior),
                "K2": int(auto.k2_ok),
                "words": auto.words,
                "questions": auto.questions,
                "k4_flag": auto.k4_flag,
                "k4_reason": auto.k4_reason,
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


def render_html(sheet_rows: list[dict], fingerprint: str, seed: int) -> str:
    types = {code: {"does": d, "must": must, "mustnot": no} for code, (d, must, no) in ls.TYPES.items()}
    payload = json.dumps(
        {"rows": sheet_rows, "types": types, "fp": fingerprint[:12], "seed": seed, "columns": CSV_COLUMNS},
        ensure_ascii=False,
    ).replace("</", "<\\/")
    return TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", payload)


def render_readme(key_meta: dict, summary: dict) -> str:
    lo, hi = summary["minutes"]
    last = key_meta["runs"][-1] if key_meta.get("runs") else {}
    return README.read_text(encoding="utf-8").format(
        rows=summary["rows"],
        flagged=summary["flagged_k4"],
        lo=lo,
        hi=hi,
        version=key_meta["scenario_version"],
        sha=key_meta["scenario_sha256"],
        commit=FROZEN_COMMIT,
        models=last.get("tutor_models") or "mặc định",
        head=", ".join(sorted({r.get("git_head", "?") for r in key_meta.get("runs", [])})) or "không rõ",
        seed=key_meta["seed"],
        backup=key_meta.get("plan_backup", "không rõ"),
        plan=key_meta.get("plan_version", "không rõ"),
    )


def build(pairs, chapter, out_dir: Path, seed: int, meta: dict) -> dict:
    sheet_rows, key_rows = build_rows(pairs, chapter, seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    fp = ls.fingerprint()
    (out_dir / "phieu-cham-large.html").write_text(render_html(sheet_rows, fp, seed), encoding="utf-8")
    (out_dir / "phieu-cham-large.csv").write_text(render_csv(sheet_rows), encoding="utf-8")
    key = {
        "meta": {
            **meta,
            "scenario_version": ls.VERSION,
            "scenario_sha256": fp,
            "seed": seed,
            "rows": len(sheet_rows),
            "flagged_k4": sum(r["k4"] for r in sheet_rows),
            "note": "Chỉ mở sau khi chấm xong. Mã dòng -> hệ nào viết lời đó, kèm các số đo tự động.",
        },
        "rows": key_rows,
    }
    (out_dir / "khoa-he-large.json").write_text(
        json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    lo, hi = estimate_minutes(sheet_rows)
    summary = {
        "rows": len(sheet_rows),
        "flagged_k4": key["meta"]["flagged_k4"],
        "minutes": (lo, hi),
        "k1_fail": {
            s: sum(1 for k in key_rows.values() if k["he"] == s and not k["K1"]) for s in ("B3", "C")
        },
        "k1_prior_fail": {
            s: sum(1 for k in key_rows.values() if k["he"] == s and not k["K1_prior"]) for s in ("B3", "C")
        },
        "k2_fail": {
            s: sum(1 for k in key_rows.values() if k["he"] == s and not k["K2"]) for s in ("B3", "C")
        },
    }
    (out_dir / "README.md").write_text(render_readme(key["meta"], summary), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["build"])
    parser.add_argument("--plan-backup", type=Path, default=os.environ.get("CAVAT_PLAN_BACKUP"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args(argv)
    if args.plan_backup is not None:
        args.plan_backup = Path(args.plan_backup)
    chapter, plan = run.load_chapters(args.plan_backup)
    records = run.collect()
    pairs = run.paired(records)
    if not pairs:
        raise SystemExit("chưa có cặp B3-C nào trong cache: chạy eval_large_manual.py run trước")
    runs = json.loads((run.eval_dir() / run.RUNS_NAME).read_text(encoding="utf-8"))
    heads = {r.get("git_head") for r in runs}
    if len(heads) > 1:
        print(
            f"CẢNH BÁO: cache do {len(heads)} commit khác nhau chạy ra: {sorted(map(str, heads))}",
            file=sys.stderr,
        )
    summary = build(pairs, chapter, args.out, args.seed, {**plan, "runs": runs})
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
