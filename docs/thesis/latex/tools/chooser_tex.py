"""Dựng bảng so sánh hai bộ chọn chiến lược (Chương 4) từ docs/thesis/data/chooser-compare.json.

Số liệu là số tổng hợp của scripts/eval_chooser_compare.py (BANDIT-2), không chứa lời hội thoại.
Chạy: python3 docs/thesis/latex/tools/chooser_tex.py
"""

import json
from pathlib import Path

from grid_tables import style

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT.parent / "data" / "chooser-compare.json"
report = json.loads(DATA.read_text(encoding="utf-8"))
RUNS = ("product_chain", "pinned_qwen")
ARMS = ("llm", "bandit")


def whole(x):
    return "$" + f"{x:,}".replace(",", "\\,") + "$"


def real(digits):
    return lambda x: "$" + f"{x:.{digits}f}".replace(".", "{,}") + "$"


def seconds_to_choose(x):
    return real(3 if x < 0.01 else 2)(x)


ROWS = [
    ("Lượt có từ hai chiến lược trở lên", lambda a: whole(a["multi_option_turns"])),
    ("Chọn khác chiến lược mặc định", lambda a: whole(a["differs_from_default"])),
    ("Bộ chọn không trả lời", lambda a: whole(a["chooser_no_answer"])),
    ("Lần gọi mô hình", lambda a: whole(a["model_calls"])),
    ("\\quad trong đó để chọn chiến lược", lambda a: whole(a["choose_calls"])),
    ("Tổng token", lambda a: whole(a["tokens"])),
    ("\\quad trong đó để chọn chiến lược", lambda a: whole(a["choose_tokens"])),
    ("Thời gian chọn, trung vị (giây)", lambda a: seconds_to_choose(a["choose_seconds_median"])),
    ("Thời gian mỗi lượt, trung vị (giây)", lambda a: real(1)(a["turn_seconds_median"])),
    ("Lượt lộ đáp án theo luật", lambda a: whole(a["leak_flags"])),
    ("Lượt hơn một câu hỏi hoặc quá $60$ từ", lambda a: whole(a["over_one_question"] + a["over_60_words"])),
    ("Lượt dùng câu mẫu", lambda a: whole(a["template_replaced"])),
]

rows = [
    " & ".join([label] + [cell(report["runs"][run][arm]) for run in RUNS for arm in ARMS]) + " \\\\"
    for label, cell in ROWS
]
column = ">{\\raggedleft\\arraybackslash}p{1.85cm}"
table = (
    "% Sinh bởi tools/chooser_tex.py từ docs/thesis/data/chooser-compare.json; không sửa tay.\n"
    "\\begin{table}[H]\n\\centering\n"
    f"\\caption{{Hai bộ chọn chiến lược trên cùng ${report['roles']}$ vai học sinh theo kịch bản "
    f"(${report['turns']}$ lượt mỗi bộ), đo ngày 04/12/2026. Lần 1 dùng chuỗi nhiều mô hình; lần 2 chỉ dùng một "
    "mô hình Qwen. Token chỉ tính các lời gọi có trả lời.}\n"
    "\\label{tab:chooser}\n\\small\n"
    "\\begin{tabularx}{\\linewidth}{@{}>{\\raggedright\\arraybackslash}X" + column * 4 + "@{}}\n\\toprule\n"
    "Chỉ số & \\multicolumn{2}{c}{Lần 1: nhiều mô hình} & \\multicolumn{2}{c}{Lần 2: chỉ Qwen} \\\\\n"
    " & Mô hình chọn & Bandit & Mô hình chọn & Bandit \\\\\n\\midrule\n"
    + "\n".join(rows)
    + "\n\\bottomrule\n\\end{tabularx}\n\\end{table}\n"
)
(ROOT / "figures" / "tab-chooser.tex").write_text(style(table), encoding="utf-8")
print("ok figures/tab-chooser.tex")
