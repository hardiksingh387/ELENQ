"""Quota-independent public search; indexed excerpts are never verified facts.

Only a bounded query is sent to DuckDuckGo's public HTML search. No account
credentials, history, cookies, browser state or provider keys are used. Challenges
and access denials fail closed; no CAPTCHA solving or access-control bypass.
"""
import http.client
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlsplit, urljoin

from public_web import _fetch, PageRedirect

SEARCH_ORIGIN = 'https://html.duckduckgo.com/html/'
MAX_RESULTS = 4


class SearchResults(HTMLParser):
    """Extract only search-result anchors and snippets, never scripts or HTML."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results, self.current, self.capture, self.end_tag = [], None, None, None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get('class') or '').split()
        if tag == 'a' and 'result__a' in classes:
            self.current = {'url': attributes.get('href', ''), 'title': '', 'excerpt': ''}
            self.results.append(self.current)
            self.capture, self.end_tag = 'title', tag
        elif 'result__snippet' in classes and self.current is not None:
            self.capture, self.end_tag = 'excerpt', tag

    def handle_endtag(self, tag):
        if tag == self.end_tag:
            self.capture, self.end_tag = None, None

    def handle_data(self, text):
        if self.capture and self.current is not None:
            self.current[self.capture] += text[:2000]


def _result_url(value):
    """Unwrap search-engine tracking only; the destination still needs DNS checks."""
    if not isinstance(value, str) or len(value) > 4096:
        return None
    try:
        parts = urlsplit(urljoin(SEARCH_ORIGIN, value))
        if parts.hostname in {'duckduckgo.com', 'www.duckduckgo.com', 'html.duckduckgo.com'}:
            if parts.path != '/l/':
                return None
            links = parse_qs(parts.query, max_num_fields=24).get('uddg', [])
            return links[0] if len(links) == 1 else None
        return value
    except ValueError:
        return None


def search_query(question):
    from evidence_engine import clean_text
    query = clean_text(question, 1200)
    if "\nFollow-up:" in query:
        base, followup = query.split("\nFollow-up:", 1)
        # Strip generic meta requests from followup so search terms reflect the real subject
        clean_followup = re.sub(
            r"\b(?:give|do|provide|show|conduct|perform|run|me|a|an|deep|more|better|detailed|well[- ]analysed|thorough|analysis|response|answer|examination|dive|explanation|verification|version|with|using|in|evidence|sources|citations|facts|data|details|depth|detail|please|check|verify|again)\b",
            "", followup, flags=re.I).strip()
        query = (base.strip() + " " + clean_followup).strip() if clean_followup else base.strip()
    # URL query strings/fragments can contain access tokens; search only the
    # public host and path words. Actual URL retrieval stays in public_web.
    def public_terms(match):
        try:
            parts = urlsplit(match.group())
            return (parts.hostname or '') + ' ' + re.sub(r'[-_/]', ' ', parts.path)
        except ValueError:
            return ''
    query = re.sub(r'https?://[^\s<>]+', public_terms, query)
    query = re.sub(r'\b(?:Bearer\s+\S+|(?:api[_-]?key|password|secret|token)\s*[=:]\s*\S+|(?:sk-|gsk_|AIza)[\w-]{12,})', '', query, flags=re.I)
    # Remove conversational filler and verification meta-requests that degrade search or trigger spam filters.
    query = re.sub(r'\b(?:verify\s+(?:it\s+)?with\s+current\s+evidence|with\s+(?:current\s+)?(?:evidence|citations|sources)|please\s+(?:check|verify|tell\s+me)|what\s+(?:is|are)\s+the|tell\s+me\s+about)\b', '', query, flags=re.I)
    query = re.sub(r'[?!]+|\s+[.,;:]+\s*$|[.,;:]+$', ' ', query)
    return re.sub(r'\s+', ' ', query).strip()[:400]


def _relevant(query, text):
    # Specific model codes must occur; generic search terms need some overlap.
    codes = re.findall(r'\b[a-z]+\d+[a-z0-9-]*\b', query.lower())
    if codes and not any(code in text.lower() for code in codes):
        return False
    stop = {'what','whats','when','where','which','with','from','this','that','please','check','find','read','show','give','about','happening','happens','today','todays','todyas','current','currently','latest','online','internet','search','https','news','tell','some','more','web'}
    words = set(re.findall(r'\b[a-z0-9]{3,}\b', query.lower())) - stop
    return not words or bool(words & set(re.findall(r'\b[a-z0-9]{3,}\b', text.lower())))


def search_public_web(question, deadline):
    from evidence_engine import clean_text, public_source_target, public_source_url, _unavailable
    from search_settings import public_search_enabled
    if not public_search_enabled():
        return _unavailable('Public search is not enabled. The operator must opt in to query-only DuckDuckGo search.')
    query = search_query(question)
    if len(query) < 3 or deadline - time.time() < 1:
        return _unavailable('Public search time or query is unavailable.')
    deadline = min(deadline, time.time() + 6)
    target = public_source_target(SEARCH_ORIGIN + '?' + urlencode({'q': query}), deadline)
    if not target:
        return _unavailable('The public search service could not be reached safely.')
    try:
        body, content_type = _fetch(*target, deadline)
        if content_type != 'text/html' or any(marker in body.lower() for marker in ('challenge-form', 'anomaly-modal', 'anomaly.js')):
            return _unavailable('The public search service requested an interactive browser challenge.')
        parser = SearchResults()
        parser.feed(body)
        parser.close()
        claims, seen = [], set()
        for raw in parser.results[:12]:
            if deadline - time.time() < 0.1:
                break
            title = clean_text(raw['title'], 180)
            excerpt = clean_text(raw['excerpt'], 700)
            if not title or len(excerpt) < 25 or not _relevant(query, title + ' ' + excerpt):
                continue
            url = public_source_url(_result_url(raw['url']), min(deadline, time.time() + 0.7))
            if not url or url in seen:
                continue
            seen.add(url)
            source = {'url': url, 'domain': urlsplit(url).hostname, 'title': title}
            claims.append({'claim': excerpt, 'importance': 3, 'status': 'source_linked', 'support_score': None,
                           'note': 'Search-index excerpt; the destination and current factual accuracy have not been independently verified.',
                           'sources': [source]})
            if len(claims) >= MAX_RESULTS:
                break
        if not claims:
            return _unavailable('Public search returned no usable relevant source excerpts. Try a specific topic, team, or product model.')
        return {'success': True, 'status': 'Checked', 'confidence': None, 'provider': 'public_search',
                'confidence_method': 'Public search actually ran; indexed excerpts are unverified and may be stale.',
                'summary': 'Found public web results below. These are indexed excerpts, not a live feed or independently verified facts. Open the source for its latest details.',
                'claims': claims, 'unresolved': ['Search snippets may be stale. No current score, price, or news event is established solely by these excerpts.'],
                'search_count': 1, 'retrieval_count': 0, 'search_engine': 'DuckDuckGo',
                'retrieved_at': datetime.now(timezone.utc).isoformat()}
    except (OSError, TimeoutError, ValueError, http.client.HTTPException, UnicodeError, PageRedirect):
        return _unavailable('Public search could not be read within its time budget or declined automated access.')


def retrieve_search_source(report, question, deadline):
    """Try up to three distinct public results within one shared retrieval budget."""
    from public_web import read_public_page
    if not report.get('success') or deadline-time.time()<1.5:
        return report
    claims = report.get('claims') or []
    sources, seen = [], set()
    for claim in claims[:MAX_RESULTS]:
        for source in claim.get('sources', [])[:MAX_RESULTS]:
            url = source.get('url')
            if isinstance(url, str) and url not in seen:
                seen.add(url)
                sources.append(url)
    if not sources:
        return report
    retrieval_deadline = min(deadline, time.time() + 3)
    attempts = 0
    for index, url in enumerate(sources[:3]):
        remaining = retrieval_deadline - time.time()
        if remaining < .5:
            break
        # A slow/blocked first result must not consume every alternative's time.
        slots = min(3, len(sources)) - index
        attempt_deadline = min(retrieval_deadline, time.time() + remaining / slots)
        attempts += 1
        page = read_public_page(url, question, attempt_deadline)
        if page.get('success'):
            return {**page, 'provider': 'public_search', 'search_engine': 'DuckDuckGo',
                    'search_count': 1, 'retrieval_count': 1, 'retrieval_attempts': attempts,
                    'confidence': None, 'source_retrieval_status': 'retrieved',
                    'retrieved_at': report.get('retrieved_at'), 'search_results': claims,
                    'unresolved': ['The publisher page was retrieved; its claims are not independently verified.']}
    return {**report, 'source_retrieval_status': 'unavailable',
            'retrieval_count': 0, 'retrieval_attempts': attempts}
