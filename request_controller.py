import re
import time
from config import ABSOLUTE_MAX_TIME, DEFAULT_AGREEMENT_TARGET, TARGET_POLICIES

def normalize_target(value):
    try:
        value = int(value)
    except Exception:
        value = DEFAULT_AGREEMENT_TARGET
    return value if value in TARGET_POLICIES else DEFAULT_AGREEMENT_TARGET

def get_policy(target):
    target = normalize_target(target)
    policy = dict(TARGET_POLICIES[target])
    policy["agreement_target"] = target
    return policy

def council_size_for_query(question, target, evidence_required=False):
    """Choose 3-5 openings; the agreement target never sets the measured score.

    Evidence-heavy and multi-constraint questions benefit from more viewpoints.
    A larger target increases breadth only when the question already needs it.
    """
    words = re.findall(r"\b[\w-]+\b", question.lower())
    axes = sum(bool(re.search(pattern, question.lower())) for pattern in (
        r"\b(cost|budget|price|financial|economic)\w*\b",
        r"\b(risk|safety|security|privacy)\w*\b",
        r"\b(reliab|maintain|scalab|performance)\w*\b",
        r"\b(legal|regulat|policy|policies|compliance)\w*\b",
        r"\b(environment|climate|emission|sustainab)\w*\b",
        r"\b(social|ethical|accessibility|equity)\w*\b",
    ))
    broad = len(words) >= 80 or axes >= 3 or question.count('?') >= 3
    if len(words) >= 160 or axes >= 5 or (normalize_target(target) >= 90 and (evidence_required or broad)):
        return 5
    return 4 if evidence_required or broad else 3


def create_request_context(target):
    target = normalize_target(target)
    policy = get_policy(target)
    started_at = time.time()
    budget = min(policy["time_budget"], ABSOLUTE_MAX_TIME)
    return {"started_at": started_at, "deadline": started_at + budget, "budget": budget, "policy": policy}

def remaining(deadline):
    return max(0.0, deadline - time.time())

def phase_deadline(global_deadline, seconds):
    return min(global_deadline, time.time() + seconds)
