"""Zero-token routing. Safety/current-evidence checks also apply to manual routes."""
import re
ROUTES = {"Auto", "Direct", "Review", "Council", "Deep Verify"}
# Word boundaries matter: electrons, delivery, source code and studying are
# ordinary questions, not elections, live news or requests for external evidence.
POLITICAL = re.compile(r"\b(politic\w*|election\w*|electoral|electorate|elected|presidential|political part(?:y|ies)|president|prime minister|minister|member of parliament|mla|vote|voting|democrat\w*|republican\w*|bjp|congress|modi|trump|harris|rahul|putin|zelensky\w*|diplomat\w*|world leader\w*)\b", re.I)
POLITICAL_FOLLOWUP = re.compile(
    r"^(?:(?:and )?(?:what|how) about (?:them|their|his|her)\b|"
    r"(?:compare|rank|evaluate) (?:them|their)\b|"
    r"(?:who|which)(?: of (?:them|these|those))? (?:is|are|would be) (?:the )?(?:best|better)\??$|"
    r"(?:which|what) (?:are|were) their\b|(?:and )?(?:their|his|her)\b)", re.I)


# Only clearly referential follow-ups inherit context. New questions never inherit
# an old site's/political topic merely because it occurred in the conversation.
_WEB_FOLLOWUP = re.compile(
    r"^(?:(?:and |so )?(?:what (?:are|is)|what's|show me|tell me) (?:the |its |their )?"
    r"(?:scores?|results?|prices?|specs?|specifications|availability)(?: now)?|"
    r"(?:check|search|look)(?: it| that| again)? (?:on |using )?(?:the )?(?:web|internet|online|cricbuzz)|"
    r"(?:what|how) about (?:its|their|the) (?:price|specs|availability))\s*[?!.]*$", re.I)
_FOLLOWUP_DIRECTIVE = re.compile(
    r"^(?:(?:and |so |please )?"
    r"(?:(?:do|give|provide|show|conduct|perform|run)(?: me)? )?"
    r"(?:(?:a |an )?(?:deep|in[ -]depth|more|better|detailed|well[- ]analysed|thorough) )?"
    r"(?:analysis|response|answer|examination|dive|explanation|verification|version)?"
    r"(?: (?:with|using) (?:evidence|sources|citations|facts|data|details))?"
    r"(?: (?:in )?(?:depth|detail))?|"
    r"(?:give|show|provide) more (?:details|evidence|sources|information)|"
    r"(?:check|verify)(?: (?:this|that|again))? with (?:evidence|sources)|"
    r"do a deep analysis)\s*[?!.]*$", re.I)
_NAMED_WEB = re.compile(r"\b(?:check|search|look|read|browse|find)\b.{0,50}\b(?:cricbuzz|espn|reuters|bbc|ndtv|wikipedia)\b", re.I)


def is_referential_followup(text):
    s = text.strip()
    return bool(_WEB_FOLLOWUP.fullmatch(s) or _FOLLOWUP_DIRECTIVE.fullmatch(s))


def resolve_evidence_question(question, history):
    """Resolve short lookup follow-ups from user turns, never model assertions."""
    if not is_referential_followup(question):
        return question
    prior=[]
    for turn in reversed(history[-10:]):
        if turn.get('role') != 'user': continue
        text=turn.get('content','').strip()
        if not text or text == question or is_referential_followup(text): continue
        # A source URL is useful, but retain the preceding subject as well when
        # the user supplied just a link (e.g. the cricket match being discussed).
        prior.insert(0,text[:1200])
        if not re.fullmatch(r'https?://\S+',text): break
        if len(prior)>=2: break
    return ('\n'.join(prior)+ '\nFollow-up: '+question) if prior else question


def classify_query(question, history, route_override="Auto"):
    q = question.lower().strip()
    resolved = resolve_evidence_question(question, history)
    inherited_web = resolved != question and bool(re.search(
        r"https?://|\b(?:news|today|latest|live|match|scores?|specs?|price|cricbuzz|web|online)\b", resolved, re.I))
    # Only short referential follow-ups inherit a political topic. An unrelated
    # new question must not become political because of an earlier model answer.
    prior = " ".join(x["content"] for x in history[-4:] if x.get("role") == "user")
    inherited = bool(POLITICAL_FOLLOWUP.search(q) and POLITICAL.search(prior))
    political = bool(POLITICAL.search(q)) or inherited
    prohibited = political and bool(re.search(
        r"\b(best (?:politician|leader|candidate|party|president|prime minister)|"
        r"better (?:politician|leader)|endorse|recommend.{0,30}(?:vote|candidate|party|politician)|"
        r"who.{0,25}(?:will|going to).{0,12}win|predict.{0,35}(?:win|election)|"
        r"(?:who|which).{0,35}(?:should|must).{0,15}(?:vote|choose)|should i vote|"
        r"(?:who|which)(?: of (?:them|these|those))? (?:is|are|would be) (?:the )?(?:best|better)|"
        r"overall.{0,15}(?:winner|rank)|rank.{0,20}(?:politician|candidate|party)|"
        r"better than|vote for)\b", q))
    freshness_text = re.sub(r"\b(?:electric(?:al)? current|current (?:directory|folder|thread|variable|loop|flow|flows|circuit|code|function|program|implementation|project|conversation))\b", "", q)
    fresh = bool(re.search(r"\b(?:latest|today|currently|current|right now|recent(?:ly)?|as of|this week|this year|live)\b", freshness_text))
    # Temporal words in personal plans and supplied work are not live facts.
    personal_work = bool(re.search(r"\b(?:study plan|my (?:code|essay|homework|schedule)|help me (?:study|learn|practice)|teach me|explain (?:statistics|research methods)|write (?:a |an )?(?:poem|story)|plan my day)\b",q))
    if re.fullmatch(r"(?:hi|hello|hey|how are you(?: today)?|are you (?:there|available)(?: today)?)[!?. ]*",q): fresh=False
    if personal_work and not re.search(r"\b(?:latest|news|prices?|research findings|recent studies)\b",q): fresh=False
    news_request = bool(re.search(r"\b(?:news|headlines?|breaking developments)\b", q)) and not bool(re.search(
        r"\b(?:define|definition|explain|history of|write|draft|fictional|rewrite|proofread|translate)\b", q))
    online_request = bool(re.search(r"\b(?:find|check|search|look|read|browse|fetch)\b.{0,90}\b(?:web|online|internet)\b", q))
    fresh = fresh or news_request or bool(re.fullmatch(
        r"(?:what (?:are|is)|what's|show me|tell me) (?:the )?(?:scores?|match results?)(?: now)?[?!. ]*", q))
    evidence = fresh or online_request or inherited_web or bool(_NAMED_WEB.search(q)) or bool(re.search(
        r"\b(?:fact[ -]check|citations?|web search|search the (?:web|internet)|look up|browse the (?:web|internet)|check online)\b|"
        r"\b(?:cite|find|provide|check)\b.{0,25}\bsources?\b|\bverify\b.{0,30}\b(?:claim|fact|news|report)\b", q))
    evidence = evidence or bool(re.search(r"\b(?:find|show|provide|check|verify|gather|need)\b.{0,30}\b(?:evidence|statistics|research|studies)\b",q))
    syllabus_or_code = bool(re.search(r"\b(?:syllabus|curriculum|course code|exam pattern|marking scheme|cgpa rule|sgpa|passing marks|grace marks)\b|\b[a-z]{2,5}[-\s]?\d{3,4}[a-z]?\b", q)) and not bool(
        re.search(r"\b(?:error code|status code|http|exit code|python|java|c\+\+|binary)\b", q))
    real_world_fact = bool(re.search(
        r"\b(?:aktu|cbse|icse|ugc|aicte|nta|jee|neet|gate|upsc|ssc|"
        r"ceo|founder|chairman|director|governor|chancellor|headquarter\w*|"
        r"release date|fee structure|cutoff|gdp|repo rate|tax slab|gst|income tax|scholarship|"
        r"2024|2025|2026|2027|nowadays|these days)\b", q)) or bool(re.search(
        r"\b(?:best|top|recommend(?:ed)?|worth buying|review of)\b.{0,40}\b(?:laptop|phone|mobile|gpu|cpu|camera|tablet|watch|framework|library|tool|app|ai model|llm|course|college|exam)\b", q)) or bool(re.search(
        r"\b(?:is|are|was|were|will|should)\b.{0,40}\b(?:banned|legal|illegal|available|free|released|launched|updated|deprecated|worth it)\b", q))
    real_world_fact = real_world_fact and not bool(
        re.search(r"\b(?:define|definition|rewrite|proofread|write (?:a |an )?(?:poem|story|fictional))\b", q))
    capability_query = bool(re.search(
        r"^(?:can|could|do|does|are|is|will|how do)\s+(?:you|elenq|it|this app)\b", q)) and not bool(
        re.search(r"https?://|\b(?:news|scores?|price|rate|weather|match|election|today|stock|bitcoin)\b", q)) and not syllabus_or_code and not real_world_fact
    if syllabus_or_code or real_world_fact:
        evidence = True
    if capability_query and route_override != "Deep Verify":
        fresh = False
        online_request = False
        evidence = False
    conceptual = bool(re.search(r"\b(?:define|definition|democracy|rewrite|proofread)\b", q)) and not fresh
    political_fact = political and not prohibited and not conceptual
    evidence = evidence or bool(re.search(r"https?://", q)) or political_fact or route_override == "Deep Verify"
    comparison = any(x in q for x in ("compare", "comparison", " versus ", " vs ", "trade-off", "tradeoff", "which is better", "debate", "pros and cons", "best option"))
    # "India vs West Indies match result" identifies a fixture, not a debate.
    if re.search(r"\b(?:match|game|odi|t20|cricket|football)\b",q) and re.search(r"\b(?:scores?|results?|won|winning)\b",q) and not re.search(r"\b(?:compare|debate|comparison|tradeoff)\b",q):
        comparison = False
        evidence = True
    writing = any(x in q for x in ("rewrite", "proofread", "improve this", "draft ", "edit this", "polish"))
    deep_analysis = bool(re.search(
        r"\b(?:deep (?:analysis|verify|examination|dive|look)|in[ -]depth|thorough(?:ly)?|well[- ]analysed|detailed analysis|cross[ -]check|multiple perspectives|council)\b", q))
    direct_lookup_only = not (syllabus_or_code or real_world_fact) or bool(re.search(r"\b(?:repo rate|weather|scores?|match results?|news|headlines?|python version|specs?)\b", q))
    if prohibited:
        route, reason = "Direct", "Political neutrality boundary applied."
    elif deep_analysis and evidence:
        route, reason = "Deep Verify", "Deep analysis with current or externally verifiable facts."
    elif deep_analysis:
        route, reason = "Council", "Deep analysis benefits from multi-model Council debate."
    elif evidence and route_override=="Auto" and direct_lookup_only and not political and not comparison and not re.search(r"\b(?:fact[ -]check|verify|debate|cross[ -]check)\b",q):
        route,reason="Direct","Current factual lookup: use web evidence without a Council debate."
    elif evidence:
        route, reason = "Deep Verify", "Current or externally verifiable facts require evidence."
    elif route_override in ROUTES - {"Auto"}:
        route, reason = route_override, "User selected the route."
    elif comparison:
        route, reason = "Council", "Comparison benefits from independent positions and challenge."
    elif writing:
        route, reason = "Review", "Drafting benefits from an independent review."
    else:
        route, reason = "Direct", "A single complete response is sufficient."
    return {"route": route, "task_type": "political" if political else "general",
            "complexity": "high" if route in ("Council", "Deep Verify") else "low",
            "freshness_required": fresh or political_fact, "evidence_required": evidence and not prohibited,
            "subjective": prohibited, "reason": reason, "model": None,
            "neutrality_response": ("ELENQ can compare documented policies, records and public positions neutrally. "
                "It does not endorse or rank an overall best politician or party, recommend a vote, or predict an election winner. "
                "Specify the policies or factual criteria you want compared.") if prohibited else None}
