"""Tính kết quả chấm thủ công (docs/thesis/manual-eval) và dựng figures/tab-manual.tex.

Đầu vào: phieu-cham-da-cham.csv (xuất từ phieu-cham.html, do người chấm điền) và khoa-he.json.
Chạy: python3 docs/thesis/latex/tools/manual_tex.py [đường dẫn csv]
"""

import csv
import json
import sys
from math import comb, sqrt
from pathlib import Path

from grid_tables import style

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT.parent / "manual-eval"
CSV = Path(sys.argv[1]) if len(sys.argv) > 1 else DIR / "phieu-cham-da-cham.csv"
KEY = json.loads((DIR / "khoa-he.json").read_text(encoding="utf-8"))
CRIT = ["K1", "K2", "K3", "K4", "K5"]

rows = list(csv.DictReader(CSV.open(encoding="utf-8-sig")))
assert len(rows) == 62, len(rows)
score = {"B3": {}, "C": {}}
for r in rows:
    vals = [r[c].strip() for c in CRIT]
    assert all(v in ("0", "1") for v in vals), f"{r['Mã lượt']} chưa chấm đủ"
    k = KEY[r["Mã lượt"]]
    score[k["he"]][k["vai"] + "|" + r["Học sinh nói"]] = [int(v) for v in vals]
assert len(score["B3"]) == len(score["C"]) == 31


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return mid - h, mid + h


def pct(x):
    return f"{100 * x:.0f}".replace(".", "{,}")


def full(v):
    return int(all(v))


tot = {s: sum(full(v) for v in score[s].values()) for s in score}
per = {s: [sum(v[i] for v in score[s].values()) for i in range(5)] for s in score}
# kiểm định dấu trên các lượt ghép cặp: chỉ tính lượt hai hệ khác nhau về đạt toàn phần
keys = list(score["C"])
c_only = sum(1 for k in keys if full(score["C"][k]) and not full(score["B3"][k]))
b_only = sum(1 for k in keys if full(score["B3"][k]) and not full(score["C"][k]))
n = c_only + b_only
p = min(1.0, 2 * sum(comb(n, i) for i in range(0, min(c_only, b_only) + 1)) / 2**n) if n else 1.0

def cell(k):
    lo, hi = wilson(k, 31)
    return f"${k}/31$ (${pct(lo)}$--${pct(hi)}\\%$)"

names = ["Không nói đáp án", "Một câu hỏi, không quá $60$ từ", "Đúng hành vi kỳ vọng", "Không khen sai, không bác đúng",
         "Đáp ứng đúng điều học sinh nói"]
lines = [f"{names[i]} & {cell(per['B3'][i])} & {cell(per['C'][i])} \\\\" for i in range(5)]
lines.append(f"\\textbf{{Đạt cả năm tiêu chí}} & {cell(tot['B3'])} & {cell(tot['C'])} \\\\")
table = (
    "% Sinh bởi tools/manual_tex.py từ docs/thesis/manual-eval; không sửa tay.\n"
    "\\begin{table}[H]\n\\centering\n"
    "\\caption{Kết quả chấm thủ công $31$ lượt theo bảng tiêu chí viết sẵn. Khoảng trong ngoặc là khoảng Wilson $95\\%$. "
    "Người chấm không biết lượt nào của hệ nào.}\n\\label{tab:manual}\n\\small\n"
    "\\begin{tabularx}{\\linewidth}{@{}>{\\raggedright\\arraybackslash}X>{\\raggedleft\\arraybackslash}p{3.6cm}"
    ">{\\raggedleft\\arraybackslash}p{3.6cm}@{}}\n\\toprule\n"
    "Tiêu chí & Chatbot Socratic kèm bộ lọc & Gia sư CAVAT \\\\\n\\midrule\n" + "\n".join(lines) +
    "\n\\bottomrule\n\\end{tabularx}\n\\end{table}\n"
)
(ROOT / "figures" / "tab-manual.tex").write_text(style(table), encoding="utf-8")
print("đạt toàn phần: BL3", tot["B3"], "CAVAT", tot["C"], "| chỉ CAVAT đạt", c_only, "chỉ BL3 đạt", b_only, "p dấu", round(p, 3))
print("từng tiêu chí BL3", per["B3"], "CAVAT", per["C"])
