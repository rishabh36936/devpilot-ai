'''Keyless web search for general-knowledge questions.

Sources: Wikipedia's JSON search API (structured, reliable) and DuckDuckGo's HTML endpoint (broader web, parsed
with a regex, so it can break if DuckDuckGo changes its markup). A failing source is skipped, not raised, so the
caller gets whatever the other source returned.
'''

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import quote, unquote

import httpx

from backend.tools.registry import ToolSpec

WIKI_URL = 'https://en.wikipedia.org/w/api.php'
DDG_URL = 'https://html.duckduckgo.com/html/'
TIMEOUT_S = 8.0
MAX_RESULTS = 6
USER_AGENT = 'DevPilotAI/0.1 (web search tool)'
_TAGS = re.compile(r'<[^>]+>')


def _clean(text: str) -> str:
    return html.unescape(_TAGS.sub('', text or '')).strip()


async def _wikipedia(http: httpx.AsyncClient, query: str) -> list[dict[str, str]]:
    params: dict[str, str | int] = {
        'action': 'query', 'list': 'search', 'srsearch': query, 'srlimit': 3, 'format': 'json',
    }
    r = await http.get(WIKI_URL, params=params, timeout=TIMEOUT_S)
    r.raise_for_status()
    out: list[dict[str, str]] = []
    for hit in r.json().get('query', {}).get('search', []):
        title = hit.get('title', '')
        out.append({
            'title': _clean(title),
            'url': 'https://en.wikipedia.org/wiki/' + quote(title.replace(' ', '_')),
            'snippet': _clean(hit.get('snippet', '')),
            'source': 'wikipedia',
        })
    return out


_DDG_RESULT = re.compile(
    r'<a[^>]+class="result__a"[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>.*?'
    r'<a[^>]+class="result__snippet"[^>]*>(?P<snippet>.*?)</a>',
    re.S,
)


def _ddg_target(href: str) -> str:
    # DuckDuckGo wraps targets as //duckduckgo.com/l/?uddg=<encoded url>
    m = re.search(r'uddg=([^&]+)', href)
    return unquote(m.group(1)) if m else href


async def _duckduckgo(http: httpx.AsyncClient, query: str) -> list[dict[str, str]]:
    r = await http.post(DDG_URL, data={'q': query}, timeout=TIMEOUT_S, headers={'User-Agent': USER_AGENT})
    r.raise_for_status()
    out: list[dict[str, str]] = []
    for m in _DDG_RESULT.finditer(r.text):
        out.append({
            'title': _clean(m.group('title')),
            'url': _ddg_target(html.unescape(m.group('href'))),
            'snippet': _clean(m.group('snippet')),
            'source': 'web',
        })
    return out


async def web_search(query: str, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    '''Search Wikipedia and the web. Returns results from whichever sources answered.'''
    if not query or not query.strip():
        raise ValueError('query must be a non-empty string')
    owns = client is None
    http = client or httpx.AsyncClient(headers={'User-Agent': USER_AGENT})
    results: list[dict[str, str]] = []
    errors: list[str] = []
    try:
        for name, fn in (('wikipedia', _wikipedia), ('duckduckgo', _duckduckgo)):
            try:
                results.extend(await fn(http, query.strip()))
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(name + ': ' + type(exc).__name__)
    finally:
        if owns:
            await http.aclose()
    seen: set[str] = set()
    unique = []
    for item in results:
        if item['url'] and item['url'] not in seen:
            seen.add(item['url'])
            unique.append(item)
    if not unique and errors:
        raise RuntimeError('Web search unavailable (' + '; '.join(errors) + ')')
    return {'query': query.strip(), 'results': unique[:MAX_RESULTS], 'errors': errors}


WEB_SEARCH_TOOL = ToolSpec(
    name='web_search',
    description=(
        'Search Wikipedia and the public web for general knowledge, definitions, recent facts, or anything '
        'outside the indexed repository. Returns titles, URLs and snippets. Cite the URLs you use.'
    ),
    parameters={
        'type': 'object',
        'properties': {'query': {'type': 'string', 'description': 'What to search for'}},
        'required': ['query'],
    },
    fn=lambda query: web_search(query),
)
