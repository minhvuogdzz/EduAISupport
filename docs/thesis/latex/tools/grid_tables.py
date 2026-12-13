#!/usr/bin/env python3
"""Kẻ khung (dọc và ngang) cho mọi bảng của luận văn và tô nổi bật số liệu đáng chú ý.

Dùng chung cho bảng viết tay trong chapters/ và bảng sinh tự động trong figures/tab-*.tex: các công cụ sinh
bảng gọi style() trước khi ghi tệp, nên sinh lại không mất khung và ô tô màu. Chạy lại nhiều lần không đổi.
    python3 tools/grid_tables.py        (áp cho chapters/**/*.tex và figures/tab-*.tex)
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# nhãn bảng -> [(đầu ô thứ nhất của hàng, hoặc None là mọi hàng dữ liệu, các cột cần tô; cột đầu là 0)]
HIGHLIGHT = {
    # so sánh bốn hệ: chỉ tô khi gia sư CAVAT đạt giá trị tốt nhất của hàng (kể cả khi bằng hệ khác)
    "tab:market": [("Giám khảo thấy lộ đáp án", [4]), ("Hơn một câu hỏi", [4]), ("Dài quá", [4]),
                   ("Giám khảo: đáp ứng", [4]), ("Giám khảo: hợp trẻ", [4])],
    "tab:advantage": [("Hơn một câu hỏi", [2]), ("Bác nhầm", [2]), ("Đưa nội dung", [2]), ("Ghi nhớ", [2])],
    "tab:golden-grading": [("Bộ chấm tất định", [1, 2, 3])],
    "tab:rag-components": [("Định tuyến chủ đề", [1, 3])],
    "tab:rag-routing": [(None, [3])],
    "tab:rag-flat": [(None, [3, 5])],
    "tab:db-results": [("Tự làm", [1, 2, 3]), ("Chưa giải quyết", [1, 2, 3])],
    "tab:db-socratic": [("Cộng", [4, 5])],
    "tab:db-rejected": [("lộ đáp án", [2])],
    "tab:db-mastery": [("Số bài đã qua", [1, 2, 3]), ("Điểm hiểu bài", [1, 2, 3])],
    "tab:learner-conformance": [("Sai lệch lớn nhất của $M$", [1, 2]), ("Lệch mức hiểu", [1, 2]), ("Vi phạm", [1, 2])],
    "tab:learner-groups": [("Phụ thuộc gợi ý", [1, 2, 3, 4, 5, 6])],
    "tab:bandit-results": [("Bandit", [1, 2, 3])],
    "tab:chooser": [("trong đó để chọn", [2, 4])],
}


def _group(s, i):
    """Vị trí ngay sau nhóm {...} bắt đầu tại s[i]."""
    depth = 0
    while True:
        depth += {"{": 1, "}": -1}.get(s[i], 0)
        i += 1
        if depth == 0:
            return i


def _columns(spec):
    cols, pre, i = [], "", 0
    while i < len(spec):
        c = spec[i]
        if c in "@!":
            i = _group(spec, i + 1)
        elif c in "><":
            j = _group(spec, i + 1)
            pre += spec[i:j]
            i = j
        elif c in "pmb":
            j = _group(spec, i + 1)
            cols.append(pre + spec[i:j])
            pre, i = "", j
        elif c in "lrcX":
            cols.append(pre + c)
            pre, i = "", i + 1
        else:
            i += 1
    return cols


def _split_cells(row):
    return [c.strip() for c in re.split(r"(?<!\\)&", row)]


def _grid_body(body):
    body = re.sub(r"\\cmidrule(\([lr]+\))?\{(\d+-\d+)\}", r"\\cline{\2}", body)
    body = re.sub(r"\\(toprule|midrule|bottomrule)\b", r"\\hline", body)

    def multi(m):
        before = m.string[: m.start()].rsplit("\n", 1)[-1]
        first = "&" not in before
        spec = m.group(2).replace("|", "")
        return "\\multicolumn{%s}{%s%s|}" % (m.group(1), "|" if first else "", spec)

    body = re.sub(r"\\multicolumn\{(\d+)\}\{([^{}]*)\}", multi, body)
    lines = body.split("\n")
    for k, line in enumerate(lines):
        if not line.rstrip().endswith("\\\\"):
            continue
        nxt = next((x.strip() for x in lines[k + 1:] if x.strip()), "")
        if not nxt.startswith(("\\hline", "\\cline", "\\endfirsthead", "\\endhead", "\\endfoot")):
            lines[k] = line.rstrip() + " \\hline"
    body = "\n".join(lines)
    return re.sub(r"(\\hline)(\s*\\hline)+", r"\1", body)


def _highlight(body, rules):
    out = []
    for line in body.split("\n"):
        m = re.match(r"^(.*?)(\s*\\\\.*)$", line)
        if not m or "\\noibat" in line:
            out.append(line)
            continue
        cells = _split_cells(m.group(1))
        head = cells[0].replace("\\quad", "").replace("\\rid{", "").strip()
        is_header = any(w in cells[0] for w in ("Chỉ số", "Tập", "Thành phần", "Kiểu học sinh", "Chính sách &")) or head in ("", "Tập", "Chính sách", "Hệ chấm", "Điểm so sánh", "Lý do từ chối", "Chiến lược")
        for start, cols in rules:
            if (start is None and is_header) or (start is not None and not head.startswith(start)):
                continue
            if start is None and any(c.startswith("\\multicolumn") for c in cells):
                continue
            for c in cols:
                if c < len(cells) and cells[c]:
                    cells[c] = "\\noibat{" + cells[c] + "}"
            line = " & ".join(cells) + m.group(2)
            break
        out.append(line)
    return "\n".join(out)


def style(tex):
    """Trả về mã LaTeX đã kẻ khung và tô nổi bật."""
    pieces, pos = [], 0
    pattern = re.compile(r"\\begin\{(tabularx|tabular|longtable)\}")
    for m in pattern.finditer(tex):
        if m.start() < pos:
            continue
        env = m.group(1)
        i = m.end()
        if env == "tabularx":
            i = _group(tex, i)
        end_spec = _group(tex, i)
        spec = tex[i + 1: end_spec - 1]
        close = tex.index("\\end{%s}" % env, end_spec)
        if "|" in spec:
            continue
        body = _grid_body(tex[end_spec:close])
        before = tex[:close]
        labels = re.findall(r"\\label\{(tab:[^}]*)\}", before[max(0, m.start() - 1500):] if env != "longtable" else body)
        if labels and labels[-1] in HIGHLIGHT:
            body = _highlight(body, HIGHLIGHT[labels[-1]])
        body = re.sub(r"\\hline(\s*\\endfoot)", r"\1", body)
        pieces.append(tex[pos:i] + "{|" + "|".join(_columns(spec)) + "|}" + body)
        pos = close
    pieces.append(tex[pos:])
    return "".join(pieces)


def main():
    files = sorted(ROOT.glob("chapters/**/*.tex")) + sorted(ROOT.glob("figures/tab-*.tex"))
    for f in files:
        if f.name == "glossary.tex":
            continue
        old = f.read_text(encoding="utf-8")
        new = style(old)
        if new != old:
            f.write_text(new, encoding="utf-8")
            print("đã kẻ khung", f.relative_to(ROOT))


if __name__ == "__main__":
    main()
