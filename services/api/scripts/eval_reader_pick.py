"""LAPSE-2 (ADR-075): how often a child's pick by term ("cái có mẫu là mười ạ") is read as B, before
(``dialogue_version`` 4) and after (5), with the reader of a live session (semantic: the listener first) and
the one of ``make eval-baselines``. Reads ``.env`` for the models, no database.

Usage (from services/api): python scripts/eval_reader_pick.py [runs of the old reading, default 3]
One JSON line per run, then a table. The renderer is the template: the move is the policy's, and only the
reader spends tokens (version 5 spends none: the rule reads it). ``runs`` 0 is an offline check of the rule.
"""

from __future__ import annotations

import json
import sys
import time
from collections import defaultdict

from cavat.config import REPO_ROOT
from cavat.core.pedagogy import ActivityType
from cavat.modules.ai_gateway.router import build_router
from cavat.modules.content.lesson_package import load_lesson_package
from cavat.modules.teaching.conductor import clean
from cavat.modules.tutor.item_loop import ItemTutor
from cavat.modules.tutor.reader import LiveReader, ModelReader
from cavat.modules.tutor.renderer import TemplateRenderer
from cavat.modules.tutor.validator import validate_message

LESSON = REPO_ROOT / "docs/pedagogy/math-g5/khai-niem-so-thap-phan/lesson.yaml"
PKG = load_lesson_package(LESSON)
ITEM = PKG.item("TP-CC-01")
SAID = [
    "cái có mẫu là mười ạ",  # Hà, 26/11
    "con chọn cái có mẫu số 10",
    "cái mẫu là 10 ạ",
    "mẫu số là mười ạ",
]
runs = int(sys.argv[1]) if len(sys.argv) > 1 else 3
router = build_router(for_eval=True)
rows = []
for said in SAID:
    for semantic in (True, False):
        for version in (4, 5):
            for k in range(runs if version == 4 else 1):
                reader = LiveReader(ModelReader(router), semantic=semantic)
                tutor = ItemTutor(
                    ITEM, PKG, ActivityType.GUIDED_PRACTICE, TemplateRenderer(), validate_message,
                    reader=reader, first_on_kc=True,
                )  # fmt: skip
                tutor.start()
                time.sleep(8 if version == 4 else 0)
                out = tutor.on_student(clean(said).text, 15, dialogue_version=version)
                graded = tutor._last_graded.normalized if tutor._last_graded else None
                row = {
                    "said": said, "semantic": semantic, "version": version, "run": k + 1,
                    "move": out.move.value, "read_as": graded, "calls": reader.calls_made,
                    "ok": out.move.value == "CONFIRM_ADVANCE" and graded == "B",
                }  # fmt: skip
                rows.append(row)
                print(json.dumps(row, ensure_ascii=False), flush=True)

table: dict[tuple, list[bool]] = defaultdict(list)
for r in rows:
    table[(r["semantic"], r["version"])].append(r["ok"])
print("\n| reader | dialogue_version | right and moved on | runs |")
print("|---|---|---|---|")
for (semantic, version), oks in sorted(table.items()):
    reader = "live session (semantic)" if semantic else "eval harness"
    print(f"| {reader} | {version} | {sum(oks)}/{len(oks)} | {len(oks)} |")
