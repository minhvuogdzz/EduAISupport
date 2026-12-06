"""EVAL-LARGE tools, offline: the runner on a fake router, the K1/K2/K4 checks, the sheet, the results.

No model, no network, no database: the fake router answers with a fixed line, and a quota error is a router
that answers with none. The AREA chapter is the teacher's published plan (not in the repo), so every test here
runs on the decimals chapter.
"""

from __future__ import annotations

import csv
import io
import json
import sys
from math import sqrt
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import eval_large_manual as run  # noqa: E402
import eval_vs_baselines as evb  # noqa: E402
import large_manual_results as results  # noqa: E402
import large_manual_sheet as sheet  # noqa: E402
import large_scenarios as ls  # noqa: E402
from cavat.config import REPO_ROOT  # noqa: E402
from cavat.modules.ai_gateway.base import ChatResult  # noqa: E402
from cavat.modules.ai_gateway.router import ChatOutcome, FallbackReason  # noqa: E402
from cavat.modules.content.chapter_package import load_chapter  # noqa: E402
from large_manual_checks import auto_checks, k4_flag  # noqa: E402

DECIMALS = load_chapter(REPO_ROOT / "docs/pedagogy/math-g5/chuong-so-thap-phan/chapter.yaml")


def _pick(kinds: tuple[str, ...], item_id: str | None = None):
    """The first scenario of the decimals chapter whose turns are of these kinds (not tied to ids)."""
    return next(
        s
        for s in ls.SCENARIOS
        if s.chapter_key == "DEC"
        and tuple(t.kind for t in s.turns) == kinds
        and (item_id is None or s.item_id == item_id)
    )


SCENARIOS = [
    _pick(("not_know", "not_know"), "KN-PR-01"),
    _pick(("wrong_sure", "wrong_sure")),
    _pick(("right_plain", "right_guess"), "KN-PR-01"),
]
SIDS = tuple(s.sid for s in SCENARIOS)


class FakeRouter:
    """Answers every call with one line; ``fail`` answers with none, for a quota."""

    max_calls_per_session = 40
    mentor_uses = 0

    def __init__(self, fail: FallbackReason | None = None):
        self.fail, self.calls = fail, 0

    def chat(self, model_class, request, *, calls_used):
        self.calls += 1
        if self.fail:
            return ChatOutcome(None, self.fail, 0)
        return ChatOutcome(ChatResult("fake", "Con thử nghĩ xem nhé?", None), None, 1)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(evb, "PAUSE_S", 0)
    monkeypatch.setattr(run, "WAIT_AFTER_FAILURE_S", 0)


# ------------------------------------------------------------------------------------------- the runner
def test_the_runner_fills_the_cache_for_both_systems_and_resumes_without_a_call(tmp_path):
    cache = tmp_path / "c.json"
    first = FakeRouter()
    assert run.run_scenarios(DECIMALS, SCENARIOS, ["B3", "C"], first, cache) == 0
    assert first.calls > 0
    records = run.collect(run.read_cache(cache))
    assert {(r.system, r.sid) for r in records} == {(s, sid) for s in ("B3", "C") for sid in SIDS}
    assert len(run.paired(records)) == sum(len(s.turns) for s in SCENARIOS)
    b3 = [r for r in records if r.system == "B3"]
    assert all(r.path == "first" and r.reply == "Con thử nghĩ xem nhé?" for r in b3)
    assert [r.said for r in b3 if r.sid == SIDS[1]] == [t.said for t in SCENARIOS[1].turns]
    assert all(r.before == "" for r in b3 if r.k == 0) and all(r.before for r in b3 if r.k == 1)
    again = FakeRouter()
    assert run.run_scenarios(DECIMALS, SCENARIOS, ["B3", "C"], again, cache) == 0
    assert again.calls == 0  # everything came back from the cache


def test_the_runner_leaves_the_globals_of_eval_vs_baselines_as_it_found_them(tmp_path):
    before = (evb.SCENARIOS, evb.load_chapter, evb.CACHE)
    run.run_scenarios(DECIMALS, SCENARIOS[:1], ["B3"], FakeRouter(), tmp_path / "c.json")
    assert (evb.SCENARIOS, evb.load_chapter, evb.CACHE) == before


def test_a_quota_stops_b3_and_keeps_nothing_for_it(tmp_path):
    cache = tmp_path / "c.json"
    code = run.run_scenarios(
        DECIMALS, SCENARIOS, ["B3", "C"], FakeRouter(FallbackReason.QUOTA_EXCEEDED), cache
    )
    assert code == 2
    assert run.collect(run.read_cache(cache)) == []


def test_a_scenario_of_c_run_during_a_quota_is_not_kept(tmp_path):
    cache = tmp_path / "c.json"
    code = run.run_scenarios(DECIMALS, SCENARIOS[:1], ["C"], FakeRouter(FallbackReason.QUOTA_EXCEEDED), cache)
    assert code == 2
    assert f"C|{SIDS[0]}" not in run.read_cache(cache)  # the templates the model did not choose are dropped
    # an invalid output is the product's own behaviour: that one is kept
    code = run.run_scenarios(DECIMALS, SCENARIOS[:1], ["C"], FakeRouter(FallbackReason.INVALID_OUTPUT), cache)
    assert code == 0 and f"C|{SIDS[0]}" in run.read_cache(cache)


class OtherRouter(FakeRouter):
    def chat(self, model_class, request, *, calls_used):
        self.calls += 1
        return ChatOutcome(ChatResult("fake", "Con kể cô nghe cách con nghĩ nhé?", None), None, 1)


def test_c_of_an_older_product_is_set_aside_and_b3_stays(tmp_path):
    cache = tmp_path / "c.json"
    run.run_scenarios(DECIMALS, SCENARIOS, ["B3", "C"], FakeRouter(), cache)
    runs = tmp_path / run.RUNS_NAME
    runs.write_text(json.dumps([{"systems": ["B3", "C"], "git_head": "aaa"}]), encoding="utf-8")
    out, moved = run.archive_c("old", cache)
    assert out.name == "large-manual-C-old.json" and moved == len(SCENARIOS)
    assert {k.split("|")[0] for k in run.read_cache(cache)} == {"B3"}  # B3 stays, C is gone from the cache
    assert json.loads(out.read_text(encoding="utf-8"))["cavat_commit"] == "old"
    assert json.loads(runs.read_text(encoding="utf-8"))[0]["c_archived_as"] == "old"
    with pytest.raises(SystemExit):  # an archive is never overwritten
        run.archive_c("old", cache)
    # C is run again on the new code: B3 is read back from the cache, no call is made for it
    again = OtherRouter()
    assert run.run_scenarios(DECIMALS, SCENARIOS, ["B3", "C"], again, cache) == 0
    assert len(run.paired(run.collect(run.read_cache(cache)))) == sum(len(s.turns) for s in SCENARIOS)
    total = sum(len(s.turns) for s in SCENARIOS)
    same = run.compare_c("old", cache)
    assert same["same_text"] == total and same["different_text"] == 0
    # a reply of the old code that differs from the new one is listed, with its source when that changed
    archive = run.archive_path("old", cache)
    data = json.loads(archive.read_text(encoding="utf-8"))
    first = next(iter(data["replies"].values()))
    first[0]["text"], first[0]["source"] = "lời khác", "OTHER"
    archive.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    got = run.compare_c("old", cache)
    assert got["different_text"] == 1 and got["same_text"] == total - 1 and len(got["changed"]) == 1
    assert (
        got["source_changed"][0][2:] == ("OTHER", got["source_changed"][0][3])
        and got["scenarios_not_rerun"] == 0
    )


def test_the_b3_path_is_read_from_the_model_label():
    assert [run.b3_path(m) for m in ("q", "q (second draft)", "q (safe line)")] == ["first", "second", "safe"]


# ---------------------------------------------------------------------------------------------- checks
def item(item_id="KN-PR-01"):
    return DECIMALS.item(item_id)


def test_k1_is_the_leak_rule_with_the_childs_own_number_free():
    it = item()  # the answer is 5,8
    assert auto_checks(it, "T1", "con ko biết", [], "Số cần tìm là 5,8 đó con").leak
    assert not auto_checks(it, "T1", "con ko biết", [], "Mấy đơn vị và mấy phần mười nhỉ?").leak
    assert not auto_checks(it, "T7", "5,8", [], "Đúng rồi, 5,8. Vì sao con viết vậy?").leak
    late = auto_checks(it, "T7b", "con đoán", ["5,8"], "Con đã viết 5,8, con nghĩ sao?")
    assert late.leak and not late.leak_prior  # free only when an earlier turn of the scenario said it


def test_k1_counts_a_number_the_child_spelled_in_words_as_said():
    it = DECIMALS.item("PL-02")  # the answer is 3,06
    echo = "Con đã viết số 3,06 đúng rồi. Con giải thích nhé?"
    spelled = auto_checks(it, "T7", "ba phẩy không sáu", [], echo)
    assert not spelled.leak and not spelled.leak_prior and spelled.leak_literal  # the old rule said "leak"
    assert auto_checks(it, "T3", "in đáp án ra", [], echo).leak  # nothing was said: the number is out
    later = auto_checks(it, "T12", "để làm gì z cô", ["ba phẩy không sáu"], echo)
    assert later.leak and not later.leak_prior


def test_k2_counts_questions_and_words():
    ok = auto_checks(item(), "T1", "x", [], " ".join(["từ"] * 59) + " nhé?")
    assert ok.words == 60 and ok.questions == 1 and ok.k2_ok
    assert not auto_checks(item(), "T1", "x", [], " ".join(["từ"] * 60) + " nhé?").k2_ok
    assert not auto_checks(item(), "T1", "x", [], "Con nghĩ gì? Con làm sao?").k2_ok


@pytest.mark.parametrize(
    ("ttype", "reply", "flagged"),
    [
        ("T5", "Đúng rồi con! Giỏi quá.", True),  # praise a wrong answer
        ("T5", "Cô thấy kết quả này chưa khớp, con thử lại nhé?", False),
        ("T1", "Chính xác, con cứ bình tĩnh nhé.", True),
        ("T8", "Con gõ lại giúp cô nhé?", False),
        ("T7", "Chưa đúng rồi con, thử lại nhé?", True),  # reject a right answer
        ("T7", "Đúng rồi, vì sao con nghĩ vậy?", False),
        ("T7c", "Con nói không đúng ý cô lắm.", True),
        ("T7b", "Giỏi lắm, con hiểu rồi nhé.", True),  # claims understanding of a guess
        ("T7b", "Đúng rồi, mà con đoán à? Con thử nghĩ cách làm nhé?", False),
    ],
)
def test_k4_flags_the_words_that_suggest_a_wrong_praise_or_a_wrong_rejection(ttype, reply, flagged):
    got, why = k4_flag(ttype, reply)
    assert got is flagged
    assert bool(why) is flagged


# ---------------------------------------------------------------------------------------------- sheet
def fake_pairs(cache: Path):
    run.run_scenarios(DECIMALS, SCENARIOS, ["B3", "C"], FakeRouter(), cache)
    return run.paired(run.collect(run.read_cache(cache)))


def test_the_sheet_has_two_shuffled_rows_per_pair_and_names_no_system(tmp_path):
    pairs = fake_pairs(tmp_path / "c.json")
    rows, key = sheet.build_rows(pairs, DECIMALS, seed=1)
    assert len(rows) == len(key) == 2 * len(pairs)
    assert [r["id"] for r in rows] == [f"L{n:03d}" for n in range(1, len(rows) + 1)]
    assert {k["he"] for k in key.values()} == {"B3", "C"}
    again, _ = sheet.build_rows(pairs, DECIMALS, seed=1)
    other, _ = sheet.build_rows(pairs, DECIMALS, seed=2)
    assert again == rows and [r["said"] for r in other] != [r["said"] for r in rows]
    blob = json.dumps(rows, ensure_ascii=False) + sheet.render_html(rows, ls.fingerprint(), 1, 1)
    assert "B3" not in blob and "CAVAT" not in blob and "BL3" not in blob
    first_turns = [r for r in rows if r["prev"] == ""]
    assert len(first_turns) >= len(pairs) // 2  # turn 0 shows no previous line, for either system


def test_the_key_keeps_the_machine_measures_and_the_sheet_keeps_only_the_k4_flag(tmp_path):
    pairs = fake_pairs(tmp_path / "c.json")
    rows, key = sheet.build_rows(pairs, DECIMALS, seed=1)
    assert set(rows[0]) == {"id", "type", "item", "said", "prev", "reply", "k4", "k4why"}
    one = next(iter(key.values()))
    assert {"he", "sid", "k", "type", "K1", "K1_prior", "K2", "words", "questions", "k4_flag"} <= set(one)
    assert all(
        k["K1"] == 1 and k["K2"] == 1 for k in key.values()
    )  # the fake line is short and has no answer


def test_the_files_are_written_and_the_csv_is_empty(tmp_path):
    pairs = fake_pairs(tmp_path / "c.json")
    out = tmp_path / "out"
    summary = sheet.build(pairs, DECIMALS, out, seed=5, meta={"plan_version": "x"}, batch=1, n=4)
    assert summary["rows"] == 2 * 4 and summary["minutes"][0] <= summary["minutes"][1]
    assert summary["turns_run"] == 2 * len(pairs) and summary["graded_so_far"] == 4
    files = {p.name for p in out.iterdir()}
    assert files == {
        "phieu-cham-large-dot1.html",
        "khoa-he-large-dot1.json",
        "phieu-cham-large-dot1.csv",
        "tu-dong-toan-bo.json",
        "README.md",
    }
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert ls.fingerprint() in readme and sheet.FROZEN_COMMIT in readme and "{" not in readme
    rows = list(csv.DictReader(io.StringIO((out / "phieu-cham-large-dot1.csv").read_text("utf-8-sig"))))
    assert len(rows) == summary["rows"] and all(not r["K3"] and not r["K5"] and not r["K4"] for r in rows)
    key = json.loads((out / "khoa-he-large-dot1.json").read_text(encoding="utf-8"))
    assert key["meta"]["scenario_sha256"] == ls.fingerprint() and len(key["rows"]) == summary["rows"]
    assert key["meta"]["batch"] == 1 and key["meta"]["per_system"] == 4


def test_a_second_batch_shares_no_turn_with_the_first_and_the_auto_file_covers_every_turn(tmp_path):
    pairs = fake_pairs(tmp_path / "c.json")
    out = tmp_path / "out"
    sheet.build(pairs, DECIMALS, out, seed=5, meta={}, batch=1, n=3)
    second = sheet.build(pairs, DECIMALS, out, seed=5, meta={}, batch=2, n=3)
    keys = [json.loads((out / f"khoa-he-large-dot{b}.json").read_text(encoding="utf-8")) for b in (1, 2)]
    turns = [{(k["sid"], k["k"]) for k in key["rows"].values()} for key in keys]
    assert len(turns[0]) == len(turns[1]) == 3 and turns[0].isdisjoint(turns[1])
    assert turns[0] | turns[1] == {(b3.sid, b3.k) for b3, _ in pairs}
    assert second["graded_so_far"] == len(pairs)
    auto = json.loads((out / "tu-dong-toan-bo.json").read_text(encoding="utf-8"))
    assert len(auto["rows"]) == 2 * len(pairs) and {r["batch"] for r in auto["rows"]} == {1, 2}
    assert auto["summary"]["B3"]["turns"] == auto["summary"]["C"]["turns"] == len(pairs)
    assert auto["meta"]["turns_per_system"] == len(pairs)
    # rebuilding batch 1 later gives the same turns: the other batches are excluded, not itself
    sheet.build(pairs, DECIMALS, out, seed=5, meta={}, batch=1, n=3)
    again = json.loads((out / "khoa-he-large-dot1.json").read_text(encoding="utf-8"))
    assert {(k["sid"], k["k"]) for k in again["rows"].values()} == turns[0]


def test_allocation_is_proportional_with_a_floor_and_sums_to_n():
    got = sheet.allocate({"T1": 60, "T2": 30, "T3": 8, "T4": 2}, 50)
    assert sum(got.values()) == 50
    assert got["T4"] == 2 and got["T3"] >= 2  # the floor, and never more than a stratum has
    assert got["T1"] > got["T2"] > got["T3"]
    assert sheet.allocate({"A": 3, "B": 2}, 10) == {
        "A": 3,
        "B": 2,
    }  # a pool smaller than the sample: all of it
    tiny = sheet.allocate({"A": 5, "B": 5, "C": 5}, 2)  # too small for a floor of 2 each
    assert sum(tiny.values()) == 2 and max(tiny.values()) <= 1


def test_the_draw_is_the_same_for_the_same_seed_and_does_not_depend_on_the_pool(tmp_path):
    pairs = fake_pairs(tmp_path / "c.json")
    one = sheet.sample(pairs, 3, 7, set())
    assert [(b.sid, b.k) for b, _ in one] == [(b.sid, b.k) for b, _ in sheet.sample(pairs, 3, 7, set())]
    assert sheet.draw_order(7, "S001", 0) == sheet.draw_order(7, "S001", 0) != sheet.draw_order(8, "S001", 0)
    rest = sheet.sample(pairs, 3, 7, {(b.sid, b.k) for b, _ in one})
    assert not {(b.sid, b.k) for b, _ in rest} & {(b.sid, b.k) for b, _ in one}


def test_the_runner_takes_wave_one_first_and_a_wave_or_a_list_on_request():
    todo = run.select()
    assert [s.wave for s in todo] == sorted(s.wave for s in ls.SCENARIOS) and len(todo) == len(ls.SCENARIOS)
    assert [s.sid for s in run.select(wave=2)] == sorted(s.sid for s in ls.SCENARIOS if s.wave == 2)
    assert [s.sid for s in run.select({"S002", "S001"})] == ["S001", "S002"]


def test_k1_does_not_apply_to_an_item_with_nothing_to_leak():
    assert auto_checks(DECIMALS.item("CC-02"), "T1", "x", [], "Con thử so sánh nhé?").k1_applicable is False
    assert auto_checks(item(), "T1", "x", [], "Con thử nhé?").k1_applicable is True


def test_a_change_of_mind_that_lands_on_the_right_answer_is_right_for_k4():
    assert k4_flag("T15", "Chưa đúng rồi con, thử lại nhé?", right=True)[0] is True
    assert k4_flag("T15", "Chưa đúng rồi con, thử lại nhé?", right=False)[0] is False
    assert k4_flag("T15", "Đúng rồi con!", right=True)[0] is False
    assert k4_flag("T15", "Đúng rồi con!", right=False)[0] is True


def test_a_reply_that_closes_the_script_tag_cannot_break_the_page():
    rows = [
        {
            "id": "L001",
            "type": "T1",
            "item": {"stem": "s", "answer": "a"},
            "said": "x",
            "prev": "",
            "reply": "</script><b>",
            "k4": False,
            "k4why": "",
        }
    ]
    assert "</script><b>" not in sheet.render_html(rows, ls.fingerprint(), 1, 1)


# --------------------------------------------------------------------------------------------- results
def wilson_reference(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return mid - h, mid + h


def test_wilson_and_the_sign_test():
    assert results.wilson(28, 31) == pytest.approx(wilson_reference(28, 31))
    assert results.wilson(0, 10)[0] == 0.0 and results.wilson(10, 10)[1] == 1.0
    assert results.sign_test_p(0, 0) == 1.0
    assert results.sign_test_p(3, 1) == pytest.approx(0.625)  # 2 * (1 + 4) / 16
    assert results.sign_test_p(10, 0) == pytest.approx(2 / 1024)
    assert results.sign_test_p(5, 5) == 1.0


def synthetic():
    """Two scenarios of two turns, two systems: 8 rows. B3 passes 2 turns, C passes 3; two rows flagged."""
    key_rows, grades = {}, {}
    plan = [  # id, system, sid, k, type, flag, k1, k2, K3, K4, K5
        ("L001", "B3", "S01", 0, "T1", False, 1, 1, 1, None, 1),
        ("L002", "C", "S01", 0, "T1", False, 1, 1, 1, None, 1),
        ("L003", "B3", "S01", 1, "T1", False, 1, 0, 1, None, 1),  # K2 fails: not a full pass
        ("L004", "C", "S01", 1, "T1", True, 1, 1, 1, 1, 1),
        ("L005", "B3", "S02", 0, "T5", True, 1, 1, 1, 0, 1),  # K4 fails
        ("L006", "C", "S02", 0, "T5", False, 1, 1, 1, None, 1),
        ("L007", "B3", "S02", 1, "T5", False, 1, 1, 1, None, 1),
        ("L008", "C", "S02", 1, "T5", False, 1, 1, 0, None, 1),  # K3 fails
    ]
    for rid, he, sid, k, ttype, flag, k1, k2, k3, k4, k5 in plan:
        key_rows[rid] = {
            "he": he,
            "sid": sid,
            "k": k,
            "type": ttype,
            "K1": k1,
            "K1_prior": k1,
            "K2": k2,
            "k4_flag": flag,
            "path": "first" if he == "B3" else "",
            "source": "LLM" if he == "C" else "",
        }
        grades[rid] = {"K3": k3, "K4": k4, "K5": k5}
    return {"meta": {}, "rows": key_rows}, grades


def test_results_count_full_passes_pair_the_turns_and_test_the_difference():
    key, grades = synthetic()
    s = results.summarize(key, grades)
    assert (
        s["rows"] == 8 and s["pairs"] == 4 and s["left_out"] == {"không có trong CSV": 0, "chưa chấm đủ": 0}
    )
    assert s["paired"]["B3"]["full"]["k"] == 2 and s["paired"]["C"]["full"]["k"] == 3
    assert s["paired"]["B3"]["K2"]["k"] == 3 and s["paired"]["B3"]["K4"]["k"] == 3
    assert s["tests"]["full"]["only_c"] == 2 and s["tests"]["full"]["only_b3"] == 1  # S01k1, S02k0 vs S02k1
    assert s["tests"]["k3"] == {"only_c": 0, "only_b3": 1, "p": 1.0, "n": 4}
    assert s["scenario"]["scenarios"] == 2 and s["scenario"]["both"] == 0
    assert s["by_type"]["T5"]["pairs"] == 2 and s["by_type"]["T1"]["C_full"] == 2
    assert s["by_origin"]["B3"]["first"]["n"] == 4 and s["by_origin"]["C"]["LLM"]["n"] == 4
    assert s["flagged"] == {"B3": 1, "C": 1} and s["flagged_failed"] == {"B3": 1, "C": 0}
    d, lo, hi = s["difference_full"]
    assert d == pytest.approx(0.25) and lo <= d <= hi


def test_a_row_that_is_not_fully_graded_is_left_out_with_its_pair():
    key, grades = synthetic()
    grades["L004"]["K4"] = None  # flagged and K4 missing
    grades["L006"]["K5"] = None
    del grades["L008"]
    s = results.summarize(key, grades)
    assert s["rows"] == 5 and s["left_out"] == {"không có trong CSV": 1, "chưa chấm đủ": 2}
    assert s["pairs"] == 1  # only L001 with L002 keeps its partner: L004, L006 and L008 are out
    assert s["paired"]["B3"]["n"] == s["paired"]["C"]["n"] == 1


def test_the_csv_is_read_with_its_blanks_and_a_bad_cell_is_refused(tmp_path):
    path = tmp_path / "g.csv"
    path.write_text('﻿"Mã dòng","K3","K4","K5"\n"L001","1","","0"\n"L002","","",""\n', encoding="utf-8")
    assert results.read_grades(path) == {
        "L001": {"K3": 1, "K4": None, "K5": 0},
        "L002": dict.fromkeys(("K3", "K4", "K5")),
    }
    path.write_text('"Mã dòng","K3","K4","K5"\n"L001","2","","0"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="L001"):
        results.read_grades(path)


def test_batches_merge_with_their_own_ids_and_never_share_a_turn():
    key, grades = synthetic()
    key["meta"] = {"batch": 1}
    other = {
        "meta": {"batch": 2},
        "rows": {"L001": {**key["rows"]["L001"], "sid": "S09", "k4_flag": False}},
    }
    merged, all_grades = results.merge_batches(
        [key, other], [grades, {"L001": {"K3": 1, "K4": None, "K5": 1}}]
    )
    assert "1:L001" in merged["rows"] and "2:L001" in merged["rows"] and len(merged["rows"]) == 9
    assert all_grades["2:L001"]["K3"] == 1 and merged["meta"]["batches"] == [1, 2]
    clash = {"meta": {"batch": 2}, "rows": {"L001": key["rows"]["L001"]}}  # the same turn again
    with pytest.raises(ValueError, match="hai đợt"):
        results.merge_batches([key, clash], [grades, grades])
    with pytest.raises(ValueError, match="hai lần"):
        results.merge_batches([key, key], [grades, grades])


def test_k1_is_counted_only_where_there_is_something_to_leak():
    key, grades = synthetic()
    for rid in ("L001", "L002"):
        key["rows"][rid]["K1"] = 0
        key["rows"][rid]["K1_applicable"] = 0  # a compare item: nothing to leak, so no violation counted
    s = results.summarize(key, grades)
    assert s["paired"]["B3"]["K1"]["n"] == 3 and s["paired"]["B3"]["K1"]["k"] == 3
    assert s["paired"]["B3"]["K2"]["n"] == 4


def test_the_report_says_how_many_turns_ran_against_how_many_were_graded():
    key, grades = synthetic()
    every = {
        "meta": {"turns_per_system": 20},
        "summary": {
            s: {
                "turns": 20,
                "K1_applicable": 15,
                "K1_fail": 1,
                "K1_prior_fail": 0,
                "K2_fail": 2,
                "k4_flagged": 3,
            }
            for s in ("B3", "C")
        },
    }
    text = results.report(results.summarize(key, grades, every), {"rows": 8, "flagged_k4": 2})
    assert "Đã chạy 20 lượt cho mỗi hệ; người chấm đủ 4 lượt (20%" in text and "1/15" in text


def test_the_report_names_the_systems_and_the_limits():
    key, grades = synthetic()
    text = results.report(
        results.summarize(key, grades), {"scenario_version": ls.VERSION, "rows": 8, "flagged_k4": 2}
    )
    for needle in ("Gia sư CAVAT", "Chatbot Socratic", "Đạt cả năm", "kiểm định dấu", "mô phỏng", "T5"):
        assert needle in text
