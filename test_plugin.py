# End-to-end test for the Kagi Amazon metadata plugin.
# Run with:  calibre-debug test_plugin.py
import os
import sys
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, 'kagi_amazon_plugin'))

FAILED = []


def load_api_key():
    env_file = os.path.join(BASE, 'kagi_api_key.env')
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            if line.startswith('export KAGI_API_KEY='):
                return line.split('=', 1)[1].strip().strip('"').strip("'")
    raise SystemExit('No KAGI_API_KEY found in ' + env_file)


def check(name, cond, detail=''):
    status = 'OK' if cond else 'FAIL'
    print('[%s] %s %s' % (status, name, detail))
    if not cond:
        FAILED.append(name)


def main():
    api_key = load_api_key()
    print('Using API key:', api_key[:8] + '...')

    import kagi

    print('\n=== TEST: kagi_search (ISBN query, amazon.com lens) ===')
    results = kagi.kagi_search(
        api_key, '0743273567 site:www.amazon.com', limit=5,
        sites_included=['www.amazon.com'])
    check('search returns results', len(results) > 0, str(len(results)))
    dp = [r for r in results if '/dp/' in r['url']]
    check('search has /dp/ result', len(dp) > 0,
          (dp[0]['url'] if dp else 'none'))
    if not dp:
        return
    url = dp[0]['url']
    asin = kagi.asin_from_url(url)
    check('asin extracted', bool(asin), str(asin))

    print('\n=== TEST: kagi_extract_one (canonical /dp/<asin> URL) ===')
    url = kagi.normalize_product_url(url)
    check('url normalized to short form', url.endswith('/dp/' + asin), url)
    markdown = kagi.kagi_extract_one(api_key, url)
    check('extract returns markdown', bool(markdown),
          ('len=%d' % len(markdown)) if markdown else '')
    if not markdown:
        return

    print('\n=== TEST: parse_markdown_book ===')
    res = kagi.parse_markdown_book(markdown, asin, 'com')
    check('parse returns metadata', res is not None)
    if res is None:
        return
    mi, cover = res
    print('  title:    %r' % mi.title)
    print('  authors:  %r' % mi.authors)
    print('  isbn:     %r' % mi.isbn)
    print('  publisher %r' % mi.publisher)
    print('  pubdate:  %r' % mi.pubdate)
    print('  language: %r' % mi.language)
    print('  rating:   %r' % mi.rating)
    print('  cover:    %s' % cover)
    print('  comments: %r' % (mi.comments or '')[:100])
    check('title parsed', bool(mi.title), str(mi.title))
    check('authors parsed', len(mi.authors) > 0, str(mi.authors))
    check('cover url', bool(cover), str(cover))
    check('asin identifier set', 'amazon' in mi.get_identifiers(),
          str(mi.get_identifiers()))
    check('comments parsed', bool(mi.comments))

    print('\n=== TEST: URL/ASIN helpers ===')
    check('asin_from_url', kagi.asin_from_url('https://www.amazon.com/dp/B082D76DHS') == 'B082D76DHS')
    check('isbn_from_url', kagi.isbn_from_url('https://www.amazon.com/dp/9780743273565') == '9780743273565')
    check('isbn_from_url none for asin',
          kagi.isbn_from_url('https://www.amazon.com/dp/B082D76DHS') is None)
    check('is_valid_asin real', kagi.is_valid_asin('B082D76DHS'))
    check('is_valid_asin rejects isbn', not kagi.is_valid_asin('9780743273565'))
    check('is_valid_asin rejects short', not kagi.is_valid_asin('12345'))

    print('\n=== TEST: direct cover fetch (ASIN image URL) ===')
    if cover:
        import urllib.request
        try:
            req = urllib.request.Request(cover, headers={'User-Agent': 'Mozilla/5.0'})
            data = urllib.request.urlopen(req, timeout=20).read()
            check('cover downloadable', len(data) > 1000,
                  'bytes=%d' % len(data))
        except Exception as e:
            check('cover downloadable', False, 'error: %s' % e)

    print('\n=== TEST: plugin class import ===')
    import kagi_amazon_plugin
    check('KagiAmazon class', hasattr(kagi_amazon_plugin, 'KagiAmazon'))
    check('HybridWorker class', hasattr(kagi_amazon_plugin, 'HybridWorker'))
    KagiAmazon = kagi_amazon_plugin.KagiAmazon
    check('plugin version', KagiAmazon.version is not None, str(KagiAmazon.version))
    p = KagiAmazon('/tmp/dummy_plugin.kzip')
    check('use_search_engine', p.use_search_engine)
    p.prefs['kagi_api_key'] = ''
    check('is_configured without key', not p.is_configured())
    p.prefs['kagi_api_key'] = api_key
    check('is_configured with key', p.is_configured())

    print('\n%s' % ('ALL TESTS PASSED' if not FAILED else
                    'FAILED: %s' % ', '.join(FAILED)))
    sys.exit(1 if FAILED else 0)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
