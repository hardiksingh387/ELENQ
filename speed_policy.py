"""Legacy adapter; request_controller and config own budget policy."""
import time
from config import ABSOLUTE_MAX_TIME
from request_controller import get_policy, remaining


def create_deadline(agreement_target, started_at=None):
    started_at = time.time() if started_at is None else started_at
    policy = get_policy(agreement_target)
    budget = min(policy["time_budget"], ABSOLUTE_MAX_TIME)
    return {"started_at": started_at, "deadline": started_at + budget, "budget": budget, "policy": policy}


def remaining_time(deadline):
    return remaining(deadline)


def time_is_up(deadline):
    return remaining(deadline) <= 0
