"""BANDIT-2: the two choosers side by side (``scripts/eval_chooser_compare.py``). Offline: the harness on a
scripted provider, both arms on the same lines, the bandit kept untaught by a role thrown away for lack of
quota, and the counts of the report."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cavat.modules.ai_gateway.base import ChatResult, QuotaExceeded, Usage
from cavat.modules.ai_gateway.router import AIRouter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))  # the eval scripts import siblings

import eval_chooser_compare as compare  # noqa: E402


class Scripted:
    """A provider that picks "B" when asked to choose and writes one plain question otherwise."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def chat(self, request, model):
        self.asked.append(request.schema_name)
        if request.schema_name == "move_choice":
            data = {"choice": "B", "reason": "Con cần một gợi ý."}
        else:
            data = {
                "message": "Con đọc phân số này giúp cô nhé?",
                "safety_flag": False,
                "policy_feedback": "",
            }
        return ChatResult(model=model, text="{}", data=data, usage=Usage(80, 20, 100))


class Exhausted:
    def chat(self, request, model):
        raise QuotaExceeded("daily limit", model=model, reset_at=datetime.now(UTC) + timedelta(days=1))


def harness(provider, tmp_path, arms=("llm", "bandit"), roles=1):
    shared = AIRouter(chat_provider=provider)
    meter = compare.MeteredProvider(shared._chat)
    if provider is not None:
        shared._chat = meter
    done, stopped = compare.run(
        arms,
        router=compare.CommandRouter(shared),
        meter=meter,
        cache=compare.Cache(tmp_path / "cache.json", "test"),
        seed="t",
        alpha=0.5,
        epsilon=0.0,
        pause=0,
        indexes=range(roles),
        sleep=lambda _: None,
    )
    return done, stopped


def test_the_schema_name_says_what_a_call_was_for():
    names = ("move_choice", "reading", "intent_read", "dialogue_listen_v6", "tutor_turn", "tutor_mentor_turn")
    assert [compare.kind_of(n) for n in names] == ["choose", "read", "read", "read", "write", "write"]
    assert compare.kind_of("classroom_support_v1") == "check"


def test_a_refused_request_is_quota_time_not_turn_time():
    attempts = [{"seconds": 2.0, "error": "QuotaExceeded"}, {"seconds": 3.0, "error": None}]
    assert compare.quota_wait(attempts, 5.0) == 7.0


def test_both_arms_run_the_same_lines_and_are_counted_apart(tmp_path):
    done, stopped = harness(Scripted(), tmp_path)
    assert stopped == "" and compare.paired(done, ["llm", "bandit"]) == [0]
    llm, bandit = (compare.summarize(compare.turns_of(done, a, [0])) for a in ("llm", "bandit"))
    assert llm["turns"] == bandit["turns"] == 2
    # the model's arm asks the model to choose and plays "B"; the empty bandit plays the policy's own move
    assert llm["other"] == llm["menus"] >= 1 and llm["by"] == {"model": llm["menus"]}
    assert llm["by_kind"]["choose"]["tokens"] == 100 * llm["menus"]
    assert bandit["kept"] == bandit["menus"] >= 1 and bandit["by"] == {"bandit": bandit["menus"]}
    assert bandit["by_kind"]["choose"]["calls"] == 0 and bandit["bandit_expected_other"] == 0
    assert llm["leak"] == bandit["leak"] == 0
    # the first menu of a role is met alike by both, and here they part on it
    assert compare.same_menus(done, [0]) == (1, 1)


def test_the_cache_gives_the_same_roles_back_without_a_model(tmp_path):
    first, _ = harness(Scripted(), tmp_path)
    again = Scripted()
    second, _ = harness(again, tmp_path)
    assert again.asked == [] and second == first


def test_a_role_without_quota_is_not_kept_and_the_run_says_why(tmp_path):
    done, stopped = harness(Exhausted(), tmp_path)
    assert done == {"llm": {}, "bandit": {}} and "quota_exceeded" in stopped
    assert not (tmp_path / "cache.json").exists()
    meta = {
        "date": "2026-12-04",
        "chain": ("m",),
        "seed": "t",
        "alpha": 0.5,
        "epsilon": 0.1,
        "stopped": stopped,
    }
    text = compare.report(done, ["llm", "bandit"], meta)
    assert "0/16 vai" in text and "Dừng sớm" in text and "## Giới hạn" in text


def test_the_report_keeps_the_warm_bandit_apart(tmp_path):
    arms = ("llm", "bandit", "bandit-warm")
    done, _ = harness(Scripted(), tmp_path, arms=arms)
    meta = {"date": "2026-12-04", "chain": ("m",), "seed": "t", "alpha": 0.5, "epsilon": 0.0, "stopped": ""}
    main, _, apart = compare.report(done, list(arms), meta).partition("## Biến thể báo riêng")
    assert compare.LABELS["bandit-warm"] not in main and compare.LABELS["bandit-warm"] in apart


@pytest.mark.parametrize("arm", ["PROBE", "HINT:1", "HINT:2", "HINT:3"])
def test_the_warm_bandit_has_learned_the_arms_of_the_simulator(arm):
    model = compare.warm_model(alpha=0.5, epsilon=0.1, rounds=200)
    assert model.count(arm) > 0 and model.count("OFFER_CHOICE") == 0
