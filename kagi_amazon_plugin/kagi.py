# Kagi API client + Amazon markdown book parser for Calibre
# License: GPLv3
from __future__ import absolute_import, division, print_function, unicode_literals

import json
import re
from urllib.parse import urlparse

KAGI_API_BASE = 'https://kagi.com/api/v1'


def _get_browser():
    from calibre import browser as _browser
    br = _browser()
    br.set_handle_gzip(True)
    return br


def kagi_post(br, api_key, endpoint, payload, timeout=60):
    from mechanize import Request as MRequest
    url = KAGI_API_BASE + '/' + endpoint
    data = json.dumps(payload).encode('utf-8')
    req = MRequest(url, data)
    req.add_header('Content-Type', 'application/json')
    req.add_header('Authorization', 'Bearer ' + api_key)
    raw = br.open_novisit(req, timeout=timeout).read()
    if isinstance(raw, bytes):
        raw = raw.decode('utf-8')
    return json.loads(raw)


class KagiError(Exception):
    pass


class KagiAuthError(KagiError):
    pass


class KagiRateLimitError(KagiError):
    pass


def _check_resp(resp):
    err = resp.get('error')
    if err:
        raise KagiError('Kagi API error: {}'.format(err))


def kagi_search(api_key, query, limit=10, sites_included=None, log=None, timeout=60, br=None):
    br = br or _get_browser()
    payload = {
        'query': query,
        'limit': min(limit, 1024),
    }
    if sites_included:
        payload['lens'] = {'sites_included': sites_included}
    resp = kagi_post(br, api_key, 'search', payload, timeout=timeout)
    meta = resp.get('meta', {})
    data = resp.get('data', {})
    if log:
        log('Kagi search completed in', meta.get('ms', '?'), 'ms')
    results = []
    for r in data.get('search', []):
        url = r.get('url', '')
        if url:
            results.append({
                'url': url,
                'title': r.get('title', ''),
                'snippet': r.get('snippet', ''),
            })
    return results


def kagi_extract(api_key, urls, log=None, timeout=60, br=None):
    br = br or _get_browser()
    pages = [{'url': u} for u in urls]
    extract_timeout = min(max(timeout, 0.5), 10.0)
    payload = {
        'pages': pages,
        'timeout': extract_timeout,
        'format': 'json',
    }
    resp = kagi_post(br, api_key, 'extract', payload, timeout=timeout)
    meta = resp.get('meta', {})
    if log:
        log('Kagi extract completed in', meta.get('ms', '?'), 'ms')
    result = {}
    for entry in resp.get('data', []):
        url = entry.get('url', '')
        markdown = entry.get('markdown')
        error = entry.get('error')
        if error:
            if log:
                log('Kagi extract error for', url, ':', error)
            result[url] = None
        else:
            result[url] = markdown
    return result


def kagi_extract_one(api_key, url, log=None, timeout=60, br=None):
    br = br or _get_browser()
    result = kagi_extract(api_key, [url], log=log, timeout=timeout, br=br)
    return result.get(url)


# --- URL helpers ---

def asin_from_url(url):
    m = re.search(r'/dp/([A-Z0-9]{10})', url)
    return m.group(1) if m else None


def isbn_from_url(url):
    m = re.search(r'/dp/([0-9]{10,13})', url)
    return m.group(1) if m else None


def normalize_product_url(url):
    '''Reduce an Amazon product URL to the canonical short form
    https://www.amazon.<tld>/dp/<ASIN or ISBN>. The stock plugin uses this
    form and Kagi returns a consistently complete extract for it, whereas the
    long-form slug URLs from search can yield truncated pages.'''
    m = re.search(
        r'(https?://www\.amazon\.[^/]+/)(?:-[A-Za-z-]{2,12}/)?[^/]*/dp/([A-Z0-9]{10})',
        url,
    )
    return m.group(1) + 'dp/' + m.group(2) if m else url


def is_valid_asin(asin, markdown=''):
    '''An Amazon ASIN is a 10 character base62 code; older books reuse their
    ISBN-10 as the ASIN, so an all-digit value is legal. A 10 digit value that
    is the leading part of an ISBN-13 found on the page is a URL-substring
    artifact rather than a real ASIN.'''
    if not asin or not re.match(r'^[A-Z0-9]{10}$', asin):
        return False
    if len(asin) == 10 and asin.isdigit() and markdown:
        m = re.search(r'[0-9]{13}', markdown)
        if m and m.group(0)[:10] == asin:
            return False
    return True


_LOCALE_PATH_RE = re.compile(r'^/-\/[A-Za-z-]{2,12}/')


def has_locale_prefix(url):
    '''Return True if the URL carries an Amazon display-locale prefix like
    /-/es/ or /-/en/ (e.g. www.amazon.com/-/es/...). Such URLs are the same
    product, served with a different UI language.'''
    path = urlparse(url).path
    return bool(_LOCALE_PATH_RE.match(path))


def website_domain_from_amazon_domain(domain):
    return {'uk': 'co.uk', 'jp': 'co.jp', 'br': 'com.br', 'au': 'com.au'}.get(domain, domain)


# --- Markdown book parser ---

_TITLE_SUFFIXES = re.compile(
    r'\s*[\[\(](?:'
    r'Kindle Edition|Paperback|Hardcover|Hardcover ?\d+|'
    r'Audio CD|Audiobook|MP3 CD|Audible Audio Edition|'
    r'Mass Market Paperback|Turtleback|'
    r'Kindle|eBook|Taschenbuch|Gebundene Ausgabe|'
    r'Libro de bolsillo|Relié|'
    r'\d+ (?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+\d{4}|'
    r'\d{4}(?:年\d{1,2}月\d{1,2}日)?'
    r'[\]\)])',
    re.IGNORECASE
)

_AUTHOR_PATTERNS = [
    re.compile(r'^(?:by|von|par|di|por|door)\s+(.+)', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^Author:\s*(.+)', re.IGNORECASE | re.MULTILINE),
]

_RTL_STRIP_RE = re.compile(r'[\u200e\u200f\u200b\u2060\u200d]')

_PUBLISHER_RE = re.compile(
    r'(?:Publisher|Verlag|Editore|Editeur|Editor|Editora|Uitgever)\s*:\s*(.+)',
    re.IGNORECASE
)

_PUBDATE_RE = re.compile(
    r'(?:Publication date|Pub\.?\s*date|Published|Release Date|'
    r'Erscheinungstermin|Date de publication|Data di pubblicazione|Fecha de publicación)'
    r'\s*:\s*(.+?)(?:\s*\||\s*$)',
    re.IGNORECASE | re.MULTILINE
)

_PUBDATE_RE2 = re.compile(
    r'(?:Publisher|Verlag|Editore|Editeur|Editor|Editora)\s*:\s*.*?\(([^)]+)\)',
    re.IGNORECASE
)

_LANG_RE = re.compile(
    r'(?:Language|Sprache|Lingua|Idioma|Langue|言語|Taal)\s*:\s*(.+?)(?:\s*\||\s*$)',
    re.IGNORECASE | re.MULTILINE
)

_SERIES_RE = re.compile(
    r'(?:Series|Collection|Reihe|Serie)\s*:\s*(.+?)(?:\s*\||\s*$)',
    re.IGNORECASE | re.MULTILINE
)

_SERIES_BOOK_RE = re.compile(
    r'(?:Book|Band|Vol\.?|Volume)\s+(\d+)(?:\s+(?:of|von|de)\s+(\d+))?',
    re.IGNORECASE
)

_ISBN_RE = re.compile(
    r'(?:ISBN[- ]?(?:1[03])?[- :]?)\s*([0-9Xx\-]{10,17})',
    re.IGNORECASE
)

_DETAIL_BULLET_RE = re.compile(
    r'^\*\s*([A-Za-z][A-Za-z0-9 .,\-()]{1,40}?)\s*:\s*(.+)$',
    re.MULTILINE
)

_BULLET_LABELS = {
    'publisher': 'publisher',
    'verlag': 'publisher',
    'editore': 'publisher',
    'editeur': 'publisher',
    'editora': 'publisher',
    'uitgever': 'publisher',
    'publication date': 'pubdate',
    'pub. date': 'pubdate',
    'published': 'pubdate',
    'release date': 'pubdate',
    'erscheinungstermin': 'pubdate',
    'date de publication': 'pubdate',
    'data di pubblicazione': 'pubdate',
    'fecha de publicaci': 'pubdate',
    'language': 'language',
    'sprache': 'language',
    'lingua': 'language',
    'idioma': 'language',
    'langue': 'language',
    'taal': 'language',
    'series': 'series',
    'collection': 'series',
    'reihe': 'series',
    'isbn': 'isbn',
    'isbn-10': 'isbn',
    'isbn-13': 'isbn',
    'asin': 'asin',
}

_TITLE_NOISE_RE = re.compile(
    r'^(?:Follow the authors?|Sigue a los autores|Suivez les auteurs|'
    r'Folgen Sie den Autoren|Segui gli autori|Siga os autores|'
    r'About the authors?|Editorial Reviews|Customers?|'
    r'New releases|Sponsored|Something went wrong|Sorry|'
    r'Shop this series|Buy for others|How it works|'
    r'(?:Why|How|Can|Where|What)\b.+question|'
    r'Get the next installment)',
    re.IGNORECASE
)

_AUTHOR_BYLINE_RE = re.compile(
    r'^\s*(?:by|von|par|por|di|de|door)\s+(.+?)\s*\((?:Authors?|Autors?)\b',
    re.IGNORECASE | re.MULTILINE
)

_AUTHOR_LINK_BYLINE_RE = re.compile(
    r'^\s*(?:by|von|par|por|di|de|door)\s+\[([^\]]+)\]\([^)]*\)(?:\s*[,&]?\s*\[([^\]]+)\]\([^)]*\))*',
    re.IGNORECASE | re.MULTILINE
)

_RATINGS_RE = re.compile(
    r'([0-9.,]+)\s*(?:out of|von|sur|de)\s*([0-9.,]+)\s*(?:stars|Sternen|étoiles|estrellas|sterren)',
    re.IGNORECASE
)

_COVER_IMG_RE = re.compile(
    r'!\[[^\]]*\]\((https?://[^)]*media-amazon\.com/images/I/[^)]+)\)'
)

_MD_HEADING_RE = re.compile(r'^#{1,6}\s+(.+)$', re.MULTILINE)
_MD_BOLD_RE = re.compile(r'\*\*(.+?)\*\*')
_MD_ITALIC_RE = re.compile(r'(?<!\*)\*([^*]+)\*(?!\*)')
_MD_LINK_RE = re.compile(r'\[([^\]]+)\]\([^)]+\)')


def _clean_title(title):
    title = title.strip()
    title = _TITLE_SUFFIXES.sub('', title)
    title = re.sub(r'\s+', ' ', title).strip()
    return title


def _text_to_html(text):
    text = text.strip()
    if not text:
        return ''
    text = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    paragraphs = re.split(r'\n\s*\n', text)
    parts = []
    for p in paragraphs:
        p = p.strip()
        if p:
            parts.append('<p>' + p.replace('\n', '<br>') + '</p>')
    return '\n'.join(parts)


def _strip_md(text):
    text = _MD_BOLD_RE.sub(r'\1', text)
    text = _MD_ITALIC_RE.sub(r'\1', text)
    text = _MD_LINK_RE.sub(r'\1', text)
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text)
    return text


def _delocalize_date(date_str, domain='com'):
    from calibre.utils.localization import _
    months_map = {
        'de': {
            1: ['jän', 'januar'], 2: ['februar'], 3: ['märz'],
            5: ['mai'], 6: ['juni'], 7: ['juli'],
            10: ['okt', 'oktober'], 12: ['dez', 'dezember'],
        },
        'fr': {
            1: ['janv'], 2: ['févr'], 3: ['mars'], 4: ['avril'],
            5: ['mai'], 6: ['juin'], 7: ['juil'], 8: ['août'],
            9: ['sept'], 10: ['oct', 'octobre'], 11: ['nov', 'novembre'], 12: ['déc', 'décembre'],
        },
        'es': {
            1: ['enero'], 2: ['febrero'], 3: ['marzo'], 4: ['abril'],
            5: ['mayo'], 6: ['junio'], 7: ['julio'], 8: ['agosto'],
            9: ['septiembre', 'setiembre'], 10: ['octubre'],
            11: ['noviembre'], 12: ['diciembre'],
        },
        'it': {
            1: ['gennaio'], 2: ['febbraio'], 3: ['marzo'], 4: ['aprile'],
            5: ['maggio'], 6: ['giugno'], 7: ['luglio'], 8: ['agosto'],
            9: ['settembre'], 10: ['ottobre'], 11: ['novembre'], 12: ['dicembre'],
        },
        'br': {
            1: ['janeiro'], 2: ['fevereiro'], 3: ['março'], 4: ['abril'],
            5: ['maio'], 6: ['junho'], 7: ['julho'], 8: ['agosto'],
            9: ['setembro'], 10: ['outubro'], 11: ['novembro'], 12: ['dezembro'],
        },
    }
    eng = {i: m for i, m in zip(range(1, 13),
           ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
            'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'])}
    mm = months_map.get(domain, {})
    ans = date_str.lower()
    for i, vals in mm.items():
        for v in vals:
            ans = ans.replace(v, eng[i])
    ans = ans.replace(' de ', ' ')
    return ans


def _parse_date_fuzzy(raw_date, domain='com'):
    deloc = _delocalize_date(raw_date, domain)
    from calibre.utils.date import parse_only_date
    try:
        return parse_only_date(deloc, assume_utc=True)
    except Exception:
        pass
    m = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日', deloc)
    if m:
        try:
            return parse_only_date('{}-{}-{}'.format(*m.groups()), assume_utc=True)
        except Exception:
            pass
    m = re.search(r'(\w+)\s+(\d{4})', deloc)
    if m:
        try:
            return parse_only_date('{} 1 {}'.format(m.group(1), m.group(2)), assume_utc=True)
        except Exception:
            pass
    return None


_DESC_HEADING_RE = re.compile(
    r'^#{1,3}\s+Purchase options and add-ons\b', re.IGNORECASE | re.MULTILINE
)

_DESC_NOISE_RE = re.compile(
    r'^(?:'
    r'Sorry, there was a problem[^\n]*|'
    r'See all formats and editions|'
    r'Format:\s*\w+[^\n]*|'
    r'\(\d[\d,]*\)\s*$'
    r')',
    re.IGNORECASE
)

_IMAGE_LINE_RE = re.compile(r'^\s*!\[[^\]]*\]\([^)]*\)\s*$')


def _clean_description_block(block):
    '''Strip the Amazon buy-box noise out of a description block, leaving just
    the book blurb text: the buy-box JSON blob, promo tables, images, heading
    lines and assorted UI noise.'''
    idx = block.find('Report an issue with this product or seller')
    if idx != -1:
        block = block[:idx]
    lines = []
    for ln in block.splitlines():
        s = ln.strip()
        if not s:
            continue
        # Buy-box JSON blob: a single huge line wrapped in braces
        if len(s) > 100 and s.startswith('{') and s.endswith('}'):
            continue
        # Promo/attribute table rows and image-only lines
        if s.startswith('|') or _IMAGE_LINE_RE.match(s):
            continue
        # Heading lines (any level) and UI noise
        if re.match(r'^#{1,6}\s+\S', s) or _DESC_NOISE_RE.match(s):
            continue
        lines.append(s)
    block = '\n'.join(lines)
    block = _strip_md(block)
    block = re.sub(r'\[.*?\]\(.*?\)', '', block)
    block = re.sub(r'[ \t]+\n', '\n', block)
    block = re.sub(r'\n{3,}', '\n\n', block)
    return block.strip()


def _is_good_description(text):
    if len(text) < 60:
        return False
    if '{"' in text[:200]:
        return False
    sentences = len(re.findall(r'[.!?]\s+', text))
    if sentences < 2:
        return False
    # Refuse blocks that are mostly noise/lists with little prose
    return True


def _extract_description(markdown):
    '''Return the book's description blurb (the text near the top of the
    product page, before the section headings) or '' if none is usable.
    Print pages carry it after the "Purchase options and add-ons" heading;
    Kindle-style pages after the buy-box <hr> divider.'''
    m = _DESC_HEADING_RE.search(markdown)
    if m:
        after = markdown[m.end():]
        endm = re.search(r'\n#{1,3}\s+\S', after)
        block = after[:endm.start()] if endm else after
        desc = _clean_description_block(block)
        if _is_good_description(desc):
            return desc

    hr = re.search(r'^\s*[-*_]{3,}\s*$', markdown, re.MULTILINE)
    if hr:
        after = markdown[hr.end():]
        endm = re.search(r'\n#{1,4}\s+\S', after)
        block = after[:endm.start()] if endm else after
        desc = _clean_description_block(block)
        if _is_good_description(desc):
            return desc
    return ''


def parse_markdown_book(markdown, asin, domain, log=None):
    """Parse Kagi extract markdown for an Amazon product page into a Metadata object."""
    from calibre.ebooks.metadata import check_isbn
    from calibre.ebooks.metadata.book.base import Metadata
    from calibre.utils.localization import canonicalize_lang
    if not markdown:
        if log:
            log('No markdown content to parse')
        return None

    markdown = _RTL_STRIP_RE.sub('', markdown)

    title = None
    authors = []
    isbn = None
    publisher = None
    pubdate = None
    language = None
    series = None
    series_index = None
    rating = None
    comments = ''
    cover_url = None

    # --- Product details bullets (primary source for ASIN/ISBN/publisher/date/lang) ---
    details = {}
    for m in _DETAIL_BULLET_RE.finditer(markdown):
        label = m.group(1).strip().lower()
        value = _strip_md(m.group(2)).strip()
        key = _BULLET_LABELS.get(label)
        if key and value:
            details.setdefault(key, value)
    bullet_asin = details.get('asin')
    if not asin and bullet_asin:
        cand = bullet_asin.strip().upper()
        if is_valid_asin(cand, markdown):
            asin = cand
        else:
            digits = re.sub(r'\D', '', cand)
            if digits and is_valid_asin(digits, markdown):
                asin = digits

    # --- Title ---
    pd_pos = re.search(
        r'^#{1,2}\s+Product (?:Detail|Info|Description)\b', markdown,
        re.MULTILINE | re.IGNORECASE
    )
    window = markdown[:pd_pos.start()] if pd_pos else markdown
    bm = _AUTHOR_BYLINE_RE.search(markdown)
    bpos = bm.start() if bm else len(markdown)
    h1s = []
    for mm in re.finditer(r'^#\s+(.+)$', window, re.MULTILINE):
        cand = mm.group(1).strip()
        if cand and not _TITLE_NOISE_RE.match(cand):
            h1s.append((mm.start(), cand))
    before_byline = [(s, c) for s, c in h1s if s < bpos]
    if before_byline:
        title = _clean_title(before_byline[-1][1])
    elif h1s:
        title = _clean_title(h1s[0][1])
    if not title or len(title) < 2:
        m = re.search(r'^#\s+(.+)', window, re.MULTILINE)
        if m:
            title = _clean_title(m.group(1))

    # --- Authors ---
    m = _AUTHOR_BYLINE_RE.search(markdown)
    if m:
        byline = m.group(1)
        links = re.findall(r'\[([^\]]+)\]\([^)]*\)', byline)
        if links:
            authors = [re.sub(r'\s+', ' ', l).strip() for l in links if l.strip()]
        else:
            byline = _strip_md(byline)
            byline = re.split(r',|\sand\s|&', byline)
            authors = [a.strip() for a in byline if a.strip()]
    if not authors:
        m = _AUTHOR_LINK_BYLINE_RE.search(markdown)
        if m:
            authors = [g for g in m.groups() if g and g.strip()]
    if not authors:
        for pat in _AUTHOR_PATTERNS:
            m = pat.search(markdown)
            if not m:
                continue
            byline = m.group(1).strip()
            first_word = re.split(r'\s', byline, 1)[0]
            if not first_word[:1].isupper():
                continue
            author_str = _strip_md(byline)
            author_str = re.split(r'\(Authors?\)|\(Autor', author_str, flags=re.IGNORECASE)[0]
            author_str = re.sub(r'\s*,?\s*(?:and|&)\s+', ', ', author_str)
            author_str = re.split(r'\n', author_str)[0]
            authors = [a.strip() for a in author_str.split(',') if a.strip()]
            if authors:
                break

    # --- Rating ---
    m = _RATINGS_RE.search(markdown)
    if m:
        try:
            num = float(m.group(1).replace(',', '.'))
            den = float(m.group(2).replace(',', '.'))
            rating = num / den * 5
            rating = max(0, min(5, round(rating, 1)))
        except Exception:
            pass

    # --- ISBN ---
    if 'isbn' in details:
        candidate = check_isbn(details['isbn'].replace(' ', ''))
        if candidate:
            isbn = candidate
    if not isbn:
        for m in _ISBN_RE.finditer(markdown):
            candidate = check_isbn(m.group(1).strip())
            if candidate:
                isbn = candidate
                break

    # --- Publisher ---
    if 'publisher' in details:
        publisher = details['publisher'].rstrip(':')
    if not publisher:
        m = _PUBLISHER_RE.search(markdown)
        if m:
            pub = m.group(1).strip()
            pub = _strip_md(pub)
            pub = re.split(r'[;(]', pub)[0].strip().rstrip(':')
            if pub:
                publisher = pub

    # --- Publication date ---
    if 'pubdate' in details:
        pubdate = _parse_date_fuzzy(details['pubdate'], domain)
    if not pubdate:
        m = _PUBDATE_RE.search(markdown)
        if m:
            raw_date = m.group(1).strip()
            raw_date = _strip_md(raw_date)
            raw_date = re.split(r'\s*\|', raw_date)[0].strip()
            pubdate = _parse_date_fuzzy(raw_date, domain)
    if not pubdate:
        m = _PUBDATE_RE2.search(markdown)
        if m:
            raw_date = m.group(1).strip()
            pubdate = _parse_date_fuzzy(raw_date, domain)

    # --- Language ---
    if 'language' in details:
        lang = canonicalize_lang(details['language'])
        if lang:
            language = lang
    if not language:
        m = _LANG_RE.search(markdown)
        if m:
            lang_raw = m.group(1).strip()
            lang_raw = re.split(r'\s*\|', lang_raw)[0].strip()
            lang = canonicalize_lang(lang_raw)
            if lang:
                language = lang

    # --- Series ---
    pd_start = pd_pos.start() if pd_pos else len(markdown)
    pd_region = markdown[pd_start:]
    if 'series' in details:
        series = details['series']
    if not series:
        m = _SERIES_RE.search(pd_region)
        if m:
            series = _strip_md(m.group(1)).strip()
            series = re.split(r'\s*\|', series)[0].strip()
    # Also try "Book N" pattern within the product details region
    m = _SERIES_BOOK_RE.search(pd_region)
    if m:
        try:
            series_index = float(m.group(1))
        except Exception:
            pass
        if not series:
            ctx = pd_region[max(0, m.start()-200):m.start()]
            sm = re.search(r'(?:Series|Collection|Reihe)\s*:\s*(.+)$', ctx, re.IGNORECASE)
            if sm:
                series = _strip_md(sm.group(1)).strip()

    # --- Cover image: prefer the deterministic ASIN-based URL, since the
    #     product cover is generally not present in the Kagi markdown ---
    if asin:
        cover_url = 'https://m.media-amazon.com/images/P/%s.01._AC_UF1000,1000_QL80_.jpg' % asin
    else:
        m = _COVER_IMG_RE.search(markdown)
        if m:
            url = m.group(1).strip()
            url = re.sub(r'\s+.*$', '', url)
            if url.startswith('http'):
                cover_url = url

    # --- Comments / description: prefer the book's own blurb at the top of
    #     the page; fall back to the Editorial Reviews section. ---
    desc = _extract_description(markdown)
    comments = _text_to_html(desc) if desc else ''

    if not comments:
        cm = re.search(
            r'^#{1,2}\s+(?:Editorial Reviews|Book Description|Product Description)\b',
            markdown, re.MULTILINE | re.IGNORECASE
        )
        if cm:
            after = markdown[cm.end():]
            endm = re.search(r'\n#{1,2}\s+\S', after)
            block = after[:endm.start()] if endm else after
            block = re.sub(r'^#{1,3}\s+.*$', '', block, flags=re.MULTILINE)
            block = _strip_md(block)
            block = re.sub(r'\[.*?\]\(.*?\)', '', block)
            desc = block.strip()
            comments = _text_to_html(desc) if desc else ''

    if not comments:
        m = re.search(
            r'(?:Book Description|Beschreibung|Description|Book description|'
            r'Vom Verlag|Du même auteur)\s*:\s*\n*\n*(.+?)(?:\n#{1,3}\s|\nProduct |\nASIN |\Z)',
            markdown, re.DOTALL | re.IGNORECASE
        )
        if m:
            desc = _strip_md(m.group(1)).strip()
            desc = re.sub(r'\[.*?\]\(.*?\)', '', desc)
            comments = _text_to_html(desc) if desc else ''

    if asin and not is_valid_asin(asin, markdown):
        asin = None

    if not title and not asin:
        if log:
            log('Cannot parse book: no title or ASIN found')
        return None

    if not title:
        title = asin or 'Unknown Title'
    if not authors:
        authors = ['Unknown Author']

    idtype = 'amazon' if domain == 'com' else 'amazon_' + domain
    mi = Metadata(title, authors)
    if asin:
        mi.set_identifier(idtype, asin)
    mi.has_cover = bool(cover_url)

    if isbn:
        mi.isbn = isbn
    if publisher:
        mi.publisher = publisher
    if pubdate:
        mi.pubdate = pubdate
    if language:
        mi.language = language
    if series:
        mi.series = series
        if series_index:
            mi.series_index = series_index
    if rating is not None:
        mi.rating = rating
    if comments:
        mi.comments = comments

    if log:
        log('Parsed metadata from markdown: title=%r, authors=%r, asin=%s, isbn=%s, cover=%s' % (
            title, authors, asin, isbn, bool(cover_url)))

    return mi, cover_url
