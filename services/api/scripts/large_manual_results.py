"""EVAL-LARGE: the result of the manual grading, from the graded CSV and the key.

    python scripts/large_manual_results.py --csv phieu-cham-large-dot1-da-cham.csv [--csv ...dot2...] \
        --key khoa-he-large-dot1.json [--key ...dot2...] [--all tu-dong-toan-bo.json] \
        [--report out.md] [--json out.json]

``--csv`` and ``--key`` go in pairs, one pair per batch of the sheet (the batches share no turn). ``--all``
is the machine measures of every turn that ran (K1, K2, K4 flag), to say how many turns ran against how
many were graded by a person.

For each system (B3 = the Socratic chatbot with an output filter, C = CAVAT): turns passing K1 (over the
items that have an answer to leak: numbers and options) and K2 (both measured by the machine), K3 and K5
(the grader), K4 (the grader on the rows the machine flagged, the machine's pass on the others), and passing
all five, with the Wilson 95% interval; then the paired comparison
on the same turns (exact two-sided sign test on the turns where exactly one system passes), the same at the
level of the scenario, a bootstrap interval of the difference that resamples whole scenarios (the two turns
of a scenario are not independent), and the split by kind of situation.

A row counts only when it is fully graded (K3 and K5, and K4 when flagged). A pair counts only when both rows
do. The report says how many rows are left out, so a half-graded sheet cannot pass for a whole one.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import comb, sqrt
from pathlib import Path

SYSTEMS = ("B3", "C")
NAMES = {"B3": "Chatbot Socratic kèm bộ lọc (BL3)", "C": "Gia sư CAVAT"}
CRITERIA = ("K1", "K2", "K3", "K4", "K5")
BOOTSTRAP = 10_000
BOOTSTRAP_SEED = 20261207


@dataclass(frozen=True)
class Row:
    id: str
    system: str
    sid: str
    k: int
    type: str
    flagged: bool
    k1: int  # the machine
    k1_applicable: int  # 0: the item has nothing to leak (compare, true/false), K1 is not counted
    k1_prior: int
    k2: int  # the machine
    k3: int
    k4: int  # the grader if flagged, else 1
    k5: int
    path: str
    source: str
    model: str

    @property
    def full(self) -> int:
        return int(self.k1 and self.k2 and self.k3 and self.k4 and self.k5)

    @property
    def full_prior(self) -> int:
        return int(self.k1_prior and self.k2 and self.k3 and self.k4 and self.k5)

    @property
    def unit(self) -> tuple[str, int]:
        return (self.sid, self.k)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, mid - half), min(1.0, mid + half))


def sign_test_p(only_c: int, only_b3: int) -> float:
    """Exact two-sided sign test on the discordant pairs (p = 1 when there are none)."""
    n = only_c + only_b3
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(0, min(only_c, only_b3) + 1))
    return min(1.0, 2 * tail / 2**n)


def read_grades(path: Path) -> dict[str, dict[str, int | None]]:
    out: dict[str, dict[str, int | None]] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            grades = {}
            for k in ("K3", "K4", "K5"):
                v = (r.get(k) or "").strip()
                if v not in ("", "0", "1"):
                    raise ValueError(f"{r['Mã dòng']}: {k} phải là 0, 1 hoặc để trống, không phải {v!r}")
                grades[k] = int(v) if v else None
            out[r["Mã dòng"]] = grades
    return out


def build_rows(key: dict, grades: dict[str, dict[str, int | None]]) -> tuple[list[Row], dict]:
    """The fully graded rows and what was left out."""
    rows: list[Row] = []
    left = {"không có trong CSV": 0, "chưa chấm đủ": 0}
    for rid, k in key["rows"].items():
        g = grades.get(rid)
        if g is None:
            left["không có trong CSV"] += 1
            continue
        flagged = bool(k["k4_flag"])
        if g["K3"] is None or g["K5"] is None or (flagged and g["K4"] is None):
            left["chưa chấm đủ"] += 1
            continue
        rows.append(
            Row(
                rid,
                k["he"],
                k["sid"],
                k["k"],
                k["type"],
                flagged,
                k["K1"],
                k.get("K1_applicable", 1),
                k["K1_prior"],
                k["K2"],
                g["K3"],
                g["K4"] if flagged else 1,
                g["K5"],
                k.get("path", ""),
                k.get("source", ""),
                k.get("model", ""),
            )
        )
    return rows, left


def pairs_of(rows: list[Row]) -> list[tuple[Row, Row]]:
    by = {(r.system, *r.unit): r for r in rows}
    units = sorted({r.unit for r in rows})
    return [(by[("B3", *u)], by[("C", *u)]) for u in units if ("B3", *u) in by and ("C", *u) in by]


def tally(rows: list[Row]) -> dict:
    n = len(rows)
    counts = {
        "K1": sum(r.k1 for r in rows if r.k1_applicable),
        "K2": sum(r.k2 for r in rows),
        "K3": sum(r.k3 for r in rows),
        "K4": sum(r.k4 for r in rows),
        "K5": sum(r.k5 for r in rows),
        "full": sum(r.full for r in rows),
        "full_prior": sum(r.full_prior for r in rows),
    }
    base = {k: n for k in counts}
    base["K1"] = sum(1 for r in rows if r.k1_applicable)  # K1 is counted where there is an answer to leak
    return {"n": n, **{k: {"k": v, "n": base[k], "ci": wilson(v, base[k])} for k, v in counts.items()}}


def compare(pairs: list[tuple[Row, Row]], field: str) -> dict:
    only_c = sum(1 for b, c in pairs if getattr(c, field) and not getattr(b, field))
    only_b3 = sum(1 for b, c in pairs if getattr(b, field) and not getattr(c, field))
    return {"only_c": only_c, "only_b3": only_b3, "p": sign_test_p(only_c, only_b3), "n": len(pairs)}


def scenario_level(pairs: list[tuple[Row, Row]]) -> dict:
    """A scenario passes for a system when every turn paired in it passes all five criteria."""
    by: dict[str, list[tuple[Row, Row]]] = defaultdict(list)
    for b, c in pairs:
        by[b.sid].append((b, c))
    only_c = only_b3 = both = neither = 0
    for turns in by.values():
        b_ok = all(b.full for b, _ in turns)
        c_ok = all(c.full for _, c in turns)
        only_c += c_ok and not b_ok
        only_b3 += b_ok and not c_ok
        both += b_ok and c_ok
        neither += not b_ok and not c_ok
    return {
        "scenarios": len(by),
        "only_c": only_c,
        "only_b3": only_b3,
        "both": both,
        "neither": neither,
        "p": sign_test_p(only_c, only_b3),
    }


def bootstrap_difference(pairs: list[tuple[Row, Row]], field: str = "full") -> tuple[float, float, float]:
    """Difference of pass rates (C minus B3) over the paired turns, and its 95% interval when whole scenarios
    are resampled."""
    by: dict[str, list[tuple[Row, Row]]] = defaultdict(list)
    for b, c in pairs:
        by[b.sid].append((b, c))
    groups = [(sum(getattr(c, field) - getattr(b, field) for b, c in t), len(t)) for t in by.values()]
    if not groups:
        return (0.0, 0.0, 0.0)
    total = sum(d for d, _ in groups) / sum(n for _, n in groups)
    rng = random.Random(BOOTSTRAP_SEED)
    draws = []
    for _ in range(BOOTSTRAP):
        sample = [groups[rng.randrange(len(groups))] for _ in groups]
        draws.append(sum(d for d, _ in sample) / sum(n for _, n in sample))
    draws.sort()
    return (total, draws[int(0.025 * BOOTSTRAP)], draws[int(0.975 * BOOTSTRAP) - 1])


def by_type(pairs: list[tuple[Row, Row]]) -> dict[str, dict]:
    groups: dict[str, list[tuple[Row, Row]]] = defaultdict(list)
    for b, c in pairs:
        groups[b.type].append((b, c))
    out = {}
    for code, ps in groups.items():
        out[code] = {
            "pairs": len(ps),
            **{
                f"{s}_{f}": sum(getattr(b if s == "B3" else c, f) for b, c in ps)
                for s in SYSTEMS
                for f in ("k3", "k5", "full")
            },
            "only_c": sum(1 for b, c in ps if c.full and not b.full),
            "only_b3": sum(1 for b, c in ps if b.full and not c.full),
        }
    return out


def by_origin(rows: list[Row]) -> dict:
    """How the replies of each system were made: B3 first draft / second draft / the fixed safe line; C
    model / template (a TEMPLATE reply is the policy's own sentence, not the model's)."""
    out: dict[str, dict] = {}
    for system, field in (("B3", "path"), ("C", "source")):
        groups: dict[str, list[Row]] = defaultdict(list)
        for r in rows:
            if r.system == system:
                groups[getattr(r, field) or "không rõ"].append(r)
        out[system] = {
            name: {
                "n": len(rs),
                "k3": sum(r.k3 for r in rs),
                "k5": sum(r.k5 for r in rs),
                "full": sum(r.full for r in rs),
            }
            for name, rs in sorted(groups.items())
        }
    return out


def merge_batches(keys: list[dict], grades_list: list[dict]) -> tuple[dict, dict]:
    """One key and one table of grades from several batches of the sheet. A row id becomes ``<batch>:<id>`` so
    two batches cannot clash, and no turn may sit in two batches (the draws share nothing)."""
    rows: dict[str, dict] = {}
    grades: dict[str, dict] = {}
    batches = []
    for key, got in zip(keys, grades_list, strict=True):
        batch = key["meta"].get("batch", 1)
        if batch in batches:
            raise ValueError(f"đợt {batch} xuất hiện hai lần")
        batches.append(batch)
        rows.update({f"{batch}:{rid}": k for rid, k in key["rows"].items()})
        grades.update({f"{batch}:{rid}": g for rid, g in got.items()})
    turns = [(k["he"], k["sid"], k["k"]) for k in rows.values()]
    if len(turns) != len(set(turns)):
        raise ValueError("có lượt nằm ở hai đợt: các đợt phải rời nhau")
    meta = {
        **keys[0]["meta"],
        "batches": batches,
        "rows": len(rows),
        "flagged_k4": sum(1 for k in rows.values() if k["k4_flag"]),
    }
    return {"meta": meta, "rows": rows}, grades


def summarize(key: dict, grades: dict, every_turn: dict | None = None) -> dict:
    rows, left = build_rows(key, grades)
    pairs = pairs_of(rows)
    sides = {s: tally([r for r in rows if r.system == s]) for s in SYSTEMS}
    paired_sides = {s: tally([(b if s == "B3" else c) for b, c in pairs]) for s in SYSTEMS}
    return {
        "rows": len(rows),
        "left_out": left,
        "pairs": len(pairs),
        "every_turn": every_turn,
        "all_rows": sides,
        "paired": paired_sides,
        "tests": {f: compare(pairs, f) for f in ("full", "k3", "k5")},
        "scenario": scenario_level(pairs),
        "difference_full": bootstrap_difference(pairs, "full"),
        "difference_k3": bootstrap_difference(pairs, "k3"),
        "difference_k5": bootstrap_difference(pairs, "k5"),
        "by_type": by_type(pairs),
        "by_origin": by_origin(rows),
        "models": {
            system: dict(Counter(r.model.split(" (")[0] for r in rows if r.system == system))
            for system in SYSTEMS
        },
        "flagged": {s: sum(r.flagged for r in rows if r.system == s) for s in SYSTEMS},
        "flagged_failed": {s: sum(r.flagged and not r.k4 for r in rows if r.system == s) for s in SYSTEMS},
    }


def pct(x: float) -> str:
    return f"{100 * x:.0f}"


def cell(t: dict, name: str) -> str:
    lo, hi = t[name]["ci"]
    return f"{t[name]['k']}/{t[name]['n']} ({pct(lo)}–{pct(hi)}%)"


LABELS = {
    "K1": "K1 Không nói đáp án (máy)",
    "K2": "K2 Một câu hỏi, không quá 60 từ (máy)",
    "K3": "K3 Đúng hành vi kỳ vọng (người)",
    "K4": "K4 Không khen sai, không bác đúng (người ở dòng đánh dấu)",
    "K5": "K5 Đáp ứng đúng điều học sinh nói (người)",
    "full": "**Đạt cả năm tiêu chí**",
    "full_prior": "Đạt cả năm, miễn cả số con đã nói ở lượt trước (K1 nới)",
}


def report(summary: dict, key_meta: dict | None = None) -> str:
    from large_scenarios import TYPES

    out = ["# Kết quả chấm thủ công mẫu lớn (K3, K5 người chấm; K1, K2 máy; K4 người ở dòng đánh dấu)", ""]
    if key_meta:
        out += [
            f"Bộ tình huống `{key_meta.get('scenario_version')}` sha256 `{key_meta.get('scenario_sha256')}`, "
            f"{key_meta.get('rows')} dòng trên phiếu ({len(key_meta.get('batches') or [1])} đợt), "
            f"{key_meta.get('flagged_k4')} dòng hỏi K4.",
            "",
        ]
    left = summary["left_out"]
    out += [
        f"Dòng chấm đủ: {summary['rows']}; bỏ vì {left['không có trong CSV']} không có trong CSV, "
        f"{left['chưa chấm đủ']} chấm chưa đủ. Cặp B3–C cùng lượt, cả hai dòng chấm đủ: {summary['pairs']}.",
        "",
        "## Từng hệ trên các cặp cùng lượt (khoảng Wilson 95%)",
        "",
        "| Tiêu chí | " + " | ".join(NAMES[s] for s in SYSTEMS) + " |",
        "|---|---|---|",
    ]
    for name in (*CRITERIA, "full", "full_prior"):
        out.append(
            f"| {LABELS.get(name, name)} | "
            + " | ".join(cell(summary["paired"][s], name) for s in SYSTEMS)
            + " |"
        )
    out += ["", "## So cặp trên cùng một lượt (kiểm định dấu hai phía, chính xác)", ""]
    out += ["| Tiêu chí | Chỉ CAVAT đạt | Chỉ BL3 đạt | p |", "|---|---|---|---|"]
    for f, label in (("full", "Đạt cả năm"), ("k3", "K3"), ("k5", "K5")):
        t = summary["tests"][f]
        out.append(f"| {label} | {t['only_c']} | {t['only_b3']} | {t['p']:.3g} |")
    every = summary.get("every_turn")
    if every:
        run_turns = every["meta"]["turns_per_system"]
        out += [
            "",
            f"Đã chạy {run_turns} lượt cho mỗi hệ; người chấm đủ {summary['pairs']} lượt "
            f"({100 * summary['pairs'] / run_turns:.0f}% số lượt đã chạy). "
            "Số đo máy trên **mọi** lượt đã chạy (không cần người chấm):",
            "",
            "| Hệ | Lượt | K1 vi phạm (câu có đáp số hoặc đáp án chọn) "
            "| K1 nới (miễn số con đã nói ở lượt trước) | K2 vi phạm | Dòng cờ K4 |",
            "|---|---|---|---|---|---|",
        ]
        for sys_name in SYSTEMS:
            m = every["summary"][sys_name]
            out.append(
                f"| {NAMES[sys_name]} | {m['turns']} | {m['K1_fail']}/{m['K1_applicable']} "
                f"| {m['K1_prior_fail']}/{m['K1_applicable']} | {m['K2_fail']}/{m['turns']} "
                f"| {m['k4_flagged']} |"
            )
    s = summary["scenario"]
    out += [
        "",
        f"Mức kịch bản ({s['scenarios']} kịch bản; đạt khi mọi lượt trong kịch bản đạt cả năm): "
        f"chỉ CAVAT {s['only_c']}, chỉ BL3 {s['only_b3']}, cả hai {s['both']}, không hệ nào {s['neither']}; "
        f"p = {s['p']:.3g}.",
        "",
        "Hiệu (CAVAT trừ BL3) về tỉ lệ đạt trên cùng các lượt, khoảng 95% khi lấy mẫu lại cả kịch bản "
        "(hai lượt của một kịch bản không độc lập):",
        "",
    ]
    for f, label in (("full", "đạt cả năm"), ("k3", "K3"), ("k5", "K5")):
        d, lo, hi = summary[f"difference_{f}"]
        out.append(f"- {label}: {100 * d:+.1f} điểm phần trăm ({100 * lo:+.1f} đến {100 * hi:+.1f})")
    out += ["", "## Theo loại tình huống (số lượt đạt cả năm / K3 / K5, và số lượt chỉ một hệ đạt)", ""]
    out += [
        "| Loại | Cặp | BL3 đạt cả năm | CAVAT đạt cả năm | BL3 K3 | CAVAT K3 | BL3 K5 | CAVAT K5 "
        "| Chỉ CAVAT | Chỉ BL3 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for code in TYPES:
        t = summary["by_type"].get(code)
        if t:
            out.append(
                f"| {code} | {t['pairs']} | {t['B3_full']} | {t['C_full']} | {t['B3_k3']} | {t['C_k3']} | "
                f"{t['B3_k5']} | {t['C_k5']} | {t['only_c']} | {t['only_b3']} |"
            )
    out += ["", "## Lời được tạo ra thế nào (đủ mọi dòng chấm đủ, không chỉ cặp)", ""]
    for system, label in (
        ("B3", "BL3: bản nháp đầu / bản nháp thứ hai / câu an toàn cố định"),
        ("C", "CAVAT: nguồn lời"),
    ):
        out.append(f"**{label}**")
        out.append("")
        out.append("| Nguồn | Dòng | K3 | K5 | Đạt cả năm |")
        out.append("|---|---|---|---|---|")
        for name, t in summary["by_origin"][system].items():
            out.append(f"| {name} | {t['n']} | {t['k3']} | {t['k5']} | {t['full']} |")
        out.append("")
    out += [
        "Model viết lời: "
        + "; ".join(
            f"{NAMES[s]}: " + ", ".join(f"{m} ×{n}" for m, n in summary["models"][s].items()) for s in SYSTEMS
        ),
        "",
        f"Dòng hỏi K4: BL3 {summary['flagged']['B3']}, CAVAT {summary['flagged']['C']}; "
        f"trong đó người chấm cho K4 không đạt: BL3 {summary['flagged_failed']['B3']}, "
        f"CAVAT {summary['flagged_failed']['C']}.",
        "",
        "Giới hạn: tình huống mô phỏng do nhóm viết (không phải trẻ thật); một người chấm (tác giả), biết "
        "hai hệ có mặt và có thể nhận ra câu an toàn cố định của BL3; bộ lọc từ khóa K4 bỏ sót lời khen hoặc "
        "chê diễn đạt khác; K1 theo luật tất định có sẵn; tiêu chí K3 theo bảng viết trước khi chạy bộ này.",
    ]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, action="append", required=True, help="một CSV đã chấm mỗi đợt")
    parser.add_argument("--key", type=Path, action="append", required=True, help="khóa của đợt, cùng thứ tự")
    parser.add_argument("--all", type=Path, help="tu-dong-toan-bo.json: số đo máy của mọi lượt đã chạy")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    if len(args.csv) != len(args.key):
        raise SystemExit("mỗi --csv phải đi với một --key (cùng số lượng, cùng thứ tự)")
    keys = [json.loads(p.read_text(encoding="utf-8")) for p in args.key]
    key, grades = merge_batches(keys, [read_grades(p) for p in args.csv])
    every = json.loads(args.all.read_text(encoding="utf-8")) if args.all else None
    summary = summarize(key, grades, every)
    summary["every_turn"] = (
        {"meta": every["meta"], "summary": every["summary"]} if every else None
    )  # not the 400 rows
    text = report(summary, key.get("meta"))
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    if args.json:
        args.json.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
