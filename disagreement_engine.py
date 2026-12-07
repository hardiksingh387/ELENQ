"""Legacy adapter; live classification is in agreement_engine and council.

Callers must provide actual Council members to validate claim provenance.
"""
from agreement_engine import extract_json, validate_analysis


def clean_analysis(data, members=None, previous_claims=None):
    return validate_analysis(data, members, previous_claims)


def analyze_disagreements(question, members, deadline, previous_claims=None):
    from council import _remote_analyze
    return _remote_analyze(question, [], members, deadline, previous_claims)
