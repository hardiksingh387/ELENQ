"""Legacy adapter to identity-locked targeted debate in council.py.

The staged Council API is the supported application entry point. These wrappers
retain old imports without unrestricted model replacement or retries.
"""
import json


def build_other_positions(member, members):
    return json.dumps([{"member_id": m["member_id"], "answer": m["answer"]}
                       for m in members if m["member_id"] != member["member_id"]], ensure_ascii=False)


def build_claim_context(analysis):
    from council import _disputed_claims
    return json.dumps(_disputed_claims(analysis), ensure_ascii=False)


def debate_turn(member, members, question, analysis, round_number, deadline):
    from council import _debate_member
    return _debate_member(member, members, question, [], analysis, round_number, deadline)


def run_debate_round(members, question, analysis, round_number, deadline):
    from council import _run_debate_round
    return {"success": True, **_run_debate_round(members, question, [], analysis, round_number, deadline)}
