"""Read a user-supplied public page without spending model tokens.

DNS is checked once; the connection is pinned to that public address. No proxy,
cookies, credentials, automatic redirects, subresources or scripts are used. Retrieved text
is untrusted publisher content, not independently verified evidence.
"""
import http.client
import re
import socket
import ssl
import threading
import time
import zlib
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import quote, urlsplit, urljoin

MAX_BYTES = 512 * 1024
MAX_TEXT = 16000


class PageRedirect(Exception):
    def __init__(self, location):
        self.location = location


class PageHTTPError(ValueError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"The website declined automated reading (HTTP {status}).")


def requested_url(question):
    match = re.search(r'https?://[^\s<>"\x00-\x1f]+', question, re.I)
    if not match:
        return None
    url = match.group(0).rstrip('.,;!?')
    for opening, closing in (('(', ')'), ('[', ']'), ('{', '}')):
        while url.endswith(closing) and url.count(closing) > url.count(opening):
            url = url[:-1]
    return url


class PageText(HTMLParser):
    """Bounded text extraction, never HTML rendering or instruction execution."""
    SKIP = {'script', 'style', 'noscript', 'svg', 'template', 'iframe'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = []
        self.in_title = False
        self.title = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.hidden.append(tag)
        if tag == 'title':
            self.in_title = True
        if tag in {'p', 'div', 'li', 'tr', 'h1', 'h2', 'h3', 'br'}:
            self.text.append('\n')

    def handle_endtag(self, tag):
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()
        if tag == 'title':
            self.in_title = False

    def handle_data(self, text):
        if self.hidden:
            return
        if self.in_title:
            self.title.append(text)
        else:
            self.text.append(text + ' ')


def _fetch(url, addresses, deadline):
    """No DNS occurs after validation. A watchdog also bounds slow headers/body."""
    parts = urlsplit(url)
    host = parts.hostname.encode('idna').decode('ascii')
    address = addresses[0]
    port = parts.port or (443 if parts.scheme == 'https' else 80)
    remaining = deadline - time.time()
    if remaining <= 0:
        raise TimeoutError()
    sock = socket.socket(socket.AF_INET6 if address.version == 6 else socket.AF_INET, socket.SOCK_STREAM)
    sockets = [sock]
    connection = None

    def abort():
        for item in list(sockets):
            try:
                item.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            item.close()

    timer = threading.Timer(remaining, abort)
    timer.daemon = True
    timer.start()
    try:
        sock.settimeout(min(3, remaining))
        sock.connect((str(address), port))
        if parts.scheme == 'https':
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            sockets.append(sock)
        connection = http.client.HTTPConnection(host, port, timeout=min(3, remaining))
        connection.sock = sock
        target = quote(parts.path or '/', safe='/%:@!$&\'()*+,;=-._~')
        if parts.query:
            target += '?' + quote(parts.query, safe='/%?:@!$&\'()*+,;=-._~')
        connection.request('GET', target, headers={
            'User-Agent': 'ELENQ/1.0 (user-requested public page reader)',
            'Accept': 'text/html, text/plain', 'Accept-Encoding': 'gzip, deflate', 'Connection': 'close'})
        response = connection.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            location = response.getheader('Location')
            if not isinstance(location, str) or not location or len(location) > 2048 or re.search(r'[\s\x00-\x1f]', location):
                raise ValueError('The website returned an invalid redirect.')
            raise PageRedirect(location)
        if response.status != 200:
            raise PageHTTPError(response.status)
        encoding = response.getheader('Content-Encoding', 'identity').lower()
        if encoding not in ('identity', '', 'gzip', 'deflate'):
            raise ValueError('The page requires an unsupported compressed response.')
        content_type = response.getheader('Content-Type', '').split(';')[0].strip().lower()
        if content_type not in ('text/html', 'text/plain'):
            raise ValueError('Only public HTML and plain-text pages can be read.')
        size = response.getheader('Content-Length')
        if size and (not size.isdecimal() or int(size) > MAX_BYTES):
            raise ValueError('The page exceeded the safe retrieval size limit.')
        data = bytearray()
        while len(data) <= MAX_BYTES:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError()
            sock.settimeout(min(3, remaining))
            block = response.read1(min(16384, MAX_BYTES + 1 - len(data)))
            if not block:
                break
            data.extend(block)
            if response.isclosed():
                break  # HTTPResponse may close the socket after the last body byte.
        if len(data) > MAX_BYTES:
            raise ValueError('The page exceeded the safe retrieval size limit.')
        if size and len(data) != int(size):
            raise ValueError('The page response was incomplete.')
        if encoding in ('gzip', 'deflate'):
            decoder = zlib.decompressobj(31 if encoding == 'gzip' else zlib.MAX_WBITS)
            try:
                data = decoder.decompress(bytes(data), MAX_BYTES + 1)
            except zlib.error:
                raise ValueError('The page response was incomplete.') from None
            if len(data) > MAX_BYTES or decoder.unconsumed_tail:
                raise ValueError('The page exceeded the safe retrieval size limit.')
            if not decoder.eof or decoder.unused_data:
                raise ValueError('The page response was incomplete.')
        charset = response.headers.get_content_charset() or 'utf-8'
        if charset.lower() not in ('utf-8', 'utf8', 'ascii', 'iso-8859-1', 'windows-1252'):
            charset = 'utf-8'
        return bytes(data).decode(charset, errors='replace'), content_type
    finally:
        timer.cancel()
        if connection:
            connection.close()
        abort()


def read_public_page(url, question, deadline):
    from evidence_engine import clean_text, public_source_target, _unavailable
    deadline = min(deadline, time.time() + 6)
    target = public_source_target(url, deadline)
    if not target:
        return {**_unavailable('The supplied URL is not an accessible public HTTP/HTTPS address.'), 'error_kind': 'unsafe_url'}
    url, addresses = target
    try:
        seen = {url}
        for hop in range(3):
            try:
                body, kind = _fetch(url, addresses, deadline)
                break
            except PageRedirect as redirect:
                if hop == 2:
                    return _unavailable('The website exceeded the two-redirect limit.')
                next_url = urljoin(url, redirect.location)
                if urlsplit(url).scheme == 'https' and urlsplit(next_url).scheme != 'https':
                    return {**_unavailable('An insecure website redirect was rejected.'), 'error_kind': 'unsafe_url'}
                target = public_source_target(next_url, deadline)
                if not target:
                    return {**_unavailable('A website redirect to an unsafe or inaccessible address was rejected.'), 'error_kind': 'unsafe_url'}
                url, addresses = target
                if url in seen:
                    return _unavailable('The website returned a redirect loop.')
                seen.add(url)
        if kind == 'text/html':
            page = PageText()
            page.feed(body)
            title, text = ''.join(page.title), ''.join(page.text)
        else:
            title, text = urlsplit(url).hostname, body
        lines = [re.sub(r'\s+', ' ', clean_text(line, MAX_TEXT)).strip() for line in text.splitlines()]
        lines = list(dict.fromkeys(line for line in lines if len(line) >= 20))
        if sum(map(len, lines)) < 80:
            return _unavailable('This page has insufficient readable text; it may require login or JavaScript.')
        # Pick actual passages, not invented answers or numeric confidence.
        words = set(re.findall(r'\b[a-z]{4,}\b', question.lower().replace(url.lower(), '')))
        words -= {'read', 'from', 'this', 'that', 'page', 'information', 'about', 'please', 'what', 'show', 'give', 'with', 'website', 'https'}
        chosen = sorted(enumerate(lines), key=lambda item: (-len(words & set(re.findall(r'\b[a-z]{4,}\b', item[1].lower()))), -min(len(item[1]), 200)))[:4]
        source = {'url': url, 'domain': urlsplit(url).hostname, 'title': clean_text(title, 200) or urlsplit(url).hostname}
        claims = [{'claim': line[:1200], 'importance': 3, 'status': 'source_linked',
                   'support_score': None, 'note': 'Publisher excerpt; not independently corroborated.',
                   'sources': [source]} for _, line in sorted(chosen)]
        return {'success': True, 'status': 'Checked', 'confidence': None, 'provider': 'public_web',
                'confidence_method': 'Page retrieved; publisher claims have not been independently corroborated.',
                'summary': 'Retrieved public-page excerpts. These are the publisher’s statements, not independent fact verification.',
                'claims': claims, 'unresolved': [], 'search_count': 0, 'retrieval_count': 1,
                'redirect_count': len(seen) - 1, 'retrieved_at': datetime.now(timezone.utc).isoformat()}
    except PageHTTPError as error:
        return {**_unavailable(str(error)), 'error_kind': 'page_blocked', 'http_status': error.status}
    except ValueError as error:
        # Only fixed messages originate in _fetch; never echo network exceptions.
        allowed = {'The website returned an invalid redirect.',
                   'The page requires an unsupported compressed response.',
                   'Only public HTML and plain-text pages can be read.',
                   'The page exceeded the safe retrieval size limit.', 'The page response was incomplete.'}
        return _unavailable(str(error) if str(error) in allowed else 'The page returned an unreadable response.')
    except (OSError, TimeoutError, http.client.HTTPException, UnicodeError):
        return _unavailable('The public page could not be read within its time budget. It may restrict automated access.')
