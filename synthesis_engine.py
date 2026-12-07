"""Legacy adapter to the complete-response Council synthesis path."""


def synthesize_final_answer(question, members, analysis, agreement, target, deadline):
    from council import _synthesize
    return _synthesize(question, [], members, analysis, agreement, target, None, deadline)
