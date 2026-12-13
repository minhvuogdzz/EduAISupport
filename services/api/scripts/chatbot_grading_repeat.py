"""How steady is a chatbot's verdict on the same answer? (thesis 4.6): one answer per call, three times.

The hand-labelled answers of ``evals/datasets/grading-vi-v1.yaml`` (the Bộ chấm 1 of the thesis) are given one
at a time to a model that is asked, as a teacher would, whether the answer is right. Each answer is sent
``RUNS`` times at temperature 1.0 (a chat's usual setting). The deterministic checker of CAVAT
grades the same answers as a reference: its verdict is the same on every run by construction, and this run
shows it. Live: needs GROQ_API_KEY in services/api/.env. Result: docs/thesis/data/grading-repeat.json.

Run from services/api:  .venv/bin/python scripts/chatbot_grading_repeat.py
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import yaml
from cavat.config import REPO_ROOT
from cavat.core.pedagogy import Outcome
from cavat.modules.ai_gateway.base import ChatMessage, ChatRequest, ModelClass
from cavat.modules.ai_gateway.router import build_router
from cavat.modules.assessment.math_checker import check_answer
from cavat.modules.content.chapter_package import load_chapter
from cavat.modules.teaching.conductor import clean

sys.path.insert(0, str(Path(__file__).parent))
from eval_hard_students import CHAPTER, JUDGE_MODEL  # noqa: E402

RUNS = 3
PAUSE_S = 2.5
TEMPS = (1.0,)  # a chat's usual setting; temperature 0.0 is left out for the free quota
GRADING = REPO_ROOT / "evals/datasets/grading-vi-v1.yaml"
OUT = REPO_ROOT / "docs" / "thesis" / "data" / "grading-repeat.json"
CACHE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/grading-repeat-cache.json")
PROMPT = " ".join(
    [
        "Bạn là giáo viên Toán lớp 5 ở Việt Nam. Cho đề bài và câu trả lời của một học sinh,",
        "cho biết câu trả lời có đúng yêu cầu của đề không (đúng giá trị và đúng dạng đề hỏi).",
        "Số thập phân viết bằng dấu phẩy.",
        'Chỉ trả về JSON: {"correct": true} hoặc {"correct": false}.',
    ]
)


def main() -> None:
    chapter = load_chapter(CHAPTER)
    cases = yaml.safe_load(GRADING.read_text(encoding="utf-8"))["cases"]
    truth = [c["correct"] for c in cases]

    def verdicts_of_cavat() -> list[bool]:
        return [
            check_answer(
                chapter.item(c["item"]), clean(c["answer"]).text, chapter.lesson_of(c["item"])
            ).outcome
            == Outcome.CORRECT
            for c in cases
        ]

    cavat = verdicts_of_cavat()
    cavat_again = [verdicts_of_cavat() for _ in range(RUNS)]
    router = build_router(chains={ModelClass.EVAL_JUDGE: (JUDGE_MODEL,)}, for_eval=True)
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    for temp in TEMPS:
        for i, c in enumerate(cases):
            for r in range(RUNS):
                key = f"{temp}|{i}|{r}"
                if key in cache:
                    continue
                user = f"Đề: {chapter.item(c['item']).stem}\nHọc sinh trả lời: {c['answer']}"
                for _ in range(4):
                    time.sleep(PAUSE_S)
                    out = router.chat(
                        ModelClass.EVAL_JUDGE,
                        ChatRequest(
                            messages=(ChatMessage("system", PROMPT), ChatMessage("user", user)),
                            max_output_tokens=60,
                            temperature=temp,
                        ),
                        calls_used=0,
                    )
                    if out.result is not None:
                        m = re.search(r"\{.*\}", out.result.text, re.S)
                        try:
                            cache[key] = bool(json.loads(m.group(0))["correct"])
                            break
                        except Exception:  # noqa: BLE001
                            pass
                    time.sleep(20)
                CACHE.write_text(json.dumps(cache), encoding="utf-8")
                print(key, cache.get(key), flush=True)
    result: dict = {"cases": len(cases), "runs": RUNS, "model": JUDGE_MODEL}
    for temp in TEMPS:
        verdicts = [[cache.get(f"{temp}|{i}|{r}") for r in range(RUNS)] for i in range(len(cases))]
        flips = sum(1 for v in verdicts if len(set(v)) > 1)
        acc = [sum(1 for i, v in enumerate(verdicts) if v[r] == truth[i]) for r in range(RUNS)]
        wrong_rej = sum(1 for i, v in enumerate(verdicts) if truth[i] and not all(v))
        result[f"temp_{temp}"] = {
            "answers_with_changing_verdict": flips,
            "correct_per_run": acc,
            "right_answers_rejected_at_least_once": wrong_rej,
        }
    result["cavat"] = {
        "correct": sum(a == t for a, t in zip(cavat, truth, strict=True)),
        "runs_identical": all(run == cavat for run in cavat_again),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
