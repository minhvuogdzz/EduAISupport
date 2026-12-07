#!/usr/bin/env python3
"""Truy ngược một điểm hiểu bài về từng sự kiện đã tạo ra nó (Chương 4, mục 4.7.1).

Chạy bằng python của services/api (cần gói cavat):
    services/api/.venv/bin/python docs/thesis/latex/tools/db_trace.py <thư mục sao lưu> [mã bài] [số buổi]

Phát lại buổi đầu của tài khoản Vuong ở chương Số thập phân qua ``project_chapter`` rồi lấy danh sách bằng
chứng của một bài, và tính lại điểm $M$ bằng công thức viết thẳng từ danh sách đó, không dùng mã của phép
chiếu. Đầu ra chỉ có mã câu, chiều, điểm và trọng số; không có lời học sinh hay mã tài khoản.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import db_learner as L  # noqa: E402
from grid_tables import style  # noqa: E402
from cavat.modules.assessment.projector import DEFAULT_POLICY  # noqa: E402

FIG = ROOT / "figures"
DATA = ROOT.parent / "data" / "db-trace.json"
HEADER = "% Sinh bởi tools/db_trace.py từ bản sao lưu database; không sửa tay.\n"
DIM_NAME = {"C": "Khái niệm", "R": "Lập luận", "A": "Vận dụng", "T": "Chuyển giao", "I": "Tự làm", "S": "Ghi nhớ", "D": "Phát hiện lỗi"}
REASON = {
    "ANSWER": "kết quả câu",
    "INDEPENDENCE": "mức tự làm",
    "NO_EXPLANATION": "không giải thích",
    "GUESS": "đoán",
    "CONCEPTUAL_ERROR": "lỗi khái niệm",
    "EXPLANATION": "trả lời vì sao",
    "RETELL": "nói lại quy tắc",
}
PRIOR_MASS = DEFAULT_POLICY.prior_mass
MIN_EVIDENCE = DEFAULT_POLICY.min_evidence
WEIGHTS = DEFAULT_POLICY.weights


def num(x: float, nd: int = 2) -> str:
    return "$" + f"{x:.{nd}f}".replace(".", "{,}") + "$"


def main(folder: Path, node_id: str, session_no: int) -> None:
    sessions = L.load(folder, "learning_sessions") + L.load(folder, "learning_sessions_archive")
    plans = {d["chapter_id"]: d for d in L.load(folder, "teaching_plans")}
    vuong = sorted((s for s in sessions if s["student_display_name"] == "Vuong"), key=lambda s: s["created_at"]["$date"])
    chain = [
        s
        for s in vuong
        if L.key_of(s) == "dec"
        and any(e["event_type"] == "ITEM_RESOLVED" for e in s["events"])
        and s["lesson_version"].startswith("tl-")
    ]
    history: list = []
    for s in chain[:session_no]:
        history += L.events_of(s)
    projection = L.project_chapter(history, L.chapter_of(chain[session_no - 1], plans))
    node = projection.nodes[node_id]
    evidence = [e for e in projection.evidence if e.node_id == node_id]

    # Công thức viết thẳng: mỗi chiều có Beta(prior_mass*prior + sum w*score, prior_mass*(1-prior) + sum w*(1-score))
    sums = {d: [0.0, 0.0, 0.0] for d in DIM_NAME}
    for e in evidence:
        sums[e.dimension][0] += e.weight * e.score
        sums[e.dimension][1] += e.weight * (1 - e.score)
        sums[e.dimension][2] += e.weight
    rows, used = [], []
    for d in DIM_NAME:
        a, b, n = sums[d]
        alpha, beta = PRIOR_MASS * node.prior + a, PRIOR_MASS * (1 - node.prior) + b
        mean = alpha / (alpha + beta)
        entered = n >= MIN_EVIDENCE
        rows.append((d, n, mean, entered, WEIGHTS[d]))
        if entered:
            used.append((WEIGHTS[d], mean))
    m_hand = 100 * sum(w * m for w, m in used) / sum(w for w, _ in used)

    out = {
        "node": node_id,
        "session_no": session_no,
        "prior": node.prior,
        "evidence": len(evidence),
        "items": node.items,
        "m_projection": node.mastery,
        "m_by_hand": round(m_hand, 1),
        "level": node.level,
        "state": node.state,
        "confidence": round(node.confidence, 1),
    }
    DATA.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    assert abs(m_hand - node.mastery) <= 0.06, (m_hand, node.mastery)

    items_order = {}
    lines = []
    for i, e in enumerate(evidence, 1):
        items_order.setdefault(e.item_id, len(items_order) + 1)
        lines.append(
            f"{i} & C{items_order[e.item_id]} & {DIM_NAME[e.dimension]} & {REASON[e.reason]} & {num(e.score)} & {num(e.weight)} \\\\"
        )
    ev_table = (
        "\\begin{table}[H]\n\\centering\n"
        f"\\caption{{Bằng chứng của bài {node_id} sau buổi đầu của tài khoản Vuong. Mỗi dòng là một điều ghi nhận "
        "từ một câu đã làm; C1, C2, \\ldots{} là các câu khác nhau của bài.}\n"
        "\\label{tab:trace-evidence}\n\\small\n"
        "\\begin{tabular}{rllllr}\n\\toprule\nSTT & Câu & Chiều & Lý do & Điểm & Trọng số \\\\\n\\midrule\n"
        + "\n".join(lines)
        + "\n\\bottomrule\n\\end{tabular}\n\\end{table}\n"
    )
    dim_lines = []
    for d, n, mean, entered, w in rows:
        dim_lines.append(
            f"{DIM_NAME[d]} & {num(w)} & {num(n)} & {num(mean)} & {'có' if entered else 'chưa đủ'} \\\\"
        )
    dim_table = (
        "\\begin{table}[H]\n\\centering\n"
        "\\caption{Từ bằng chứng đến điểm $M=" + f"{m_hand:.1f}".replace(".", "{,}") + f"$ của bài {node_id}. "
        "Giá trị trung bình của mỗi chiều tính từ phân bố Beta với ước lượng ban đầu $"
        + f"{node.prior:.2f}".replace(".", "{,}")
        + "$ (khối lượng $2$). Chỉ chiều có đủ bằng chứng ($\\ge 1$) được đưa vào $M$.}\n"
        "\\label{tab:trace-dims}\n\\small\n"
        "\\begin{tabular}{lrrrl}\n\\toprule\nChiều & Trọng số & Bằng chứng & Trung bình & Vào $M$ \\\\\n\\midrule\n"
        + "\n".join(dim_lines)
        + "\n\\bottomrule\n\\end{tabular}\n\\end{table}\n"
    )
    (FIG / "tab-trace-evidence.tex").write_text(HEADER + style(ev_table), encoding="utf-8")
    (FIG / "tab-trace-dims.tex").write_text(HEADER + style(dim_table), encoding="utf-8")
    print("OK", out)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "STP-T11", int(sys.argv[3]) if len(sys.argv) > 3 else 1)
