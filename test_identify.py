# identify()-level integration test for the Kagi Amazon plugin.
# Run with:  calibre-debug test_identify.py
import os
import sys
import threading
import queue

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, 'kagi_amazon_plugin'))


def load_api_key():
    with open(os.path.join(BASE, 'kagi_api_key.env')) as f:
        for line in f:
            line = line.strip()
            if line.startswith('export KAGI_API_KEY='):
                return line.split('=', 1)[1].strip().strip('"').strip("'")
    raise SystemExit('no api key')


def main():
    from calibre.utils.logging import Log
    from calibre.customize.zipplugin import loader

    api_key = load_api_key()
    K = loader.load(os.path.join(BASE, 'kagi_amazon_plugin.zip'))
    p = K(os.path.join(BASE, 'kagi_amazon_plugin.zip'))
    p.prefs['kagi_api_key'] = api_key
    p.prefs['direct_details_first'] = True

    log = Log()
    result_queue = queue.Queue()
    abort = threading.Event()

    print('=== TEST 1: identify by ISBN (search -> hybrid details) ===')
    p.identify(
        log, result_queue, abort,
        title='The Great Gatsby', authors=['F. Scott Fitzgerald'],
        identifiers={'isbn': '9780743273565'}, timeout=20,
    )
    mi = None
    while not result_queue.empty():
        cand = result_queue.get()
        if mi is None or cand.source_relevance < mi.source_relevance:
            mi = cand
    if mi is not None:
        print('RESULT: title=%r' % mi.title)
        print('        authors=%s' % mi.authors)
        print('        identifiers=%s' % mi.get_identifiers())
        print('        has_cover=%s' % mi.has_cover)
        print('        publisher=%r pubdate=%r' % (mi.publisher, mi.pubdate))
        print('        series=%r %r' % (mi.series, mi.series_index))
        print('        comments_len=%d' % len(mi.comments or ''))
    else:
        print('RESULT: NO METADATA FOUND')

    print()
    print('=== TEST 2: direct ASIN (HybridWorker direct-first) ===')
    result_queue = queue.Queue()
    abort = threading.Event()
    p.identify(
        log, result_queue, abort,
        identifiers={'amazon': 'B082D76DHS'}, timeout=20,
    )
    mi = None
    while not result_queue.empty():
        cand = result_queue.get()
        if mi is None or cand.source_relevance < mi.source_relevance:
            mi = cand
    if mi is not None:
        print('RESULT: title=%r authors=%s identifiers=%s has_cover=%s' % (
            mi.title, mi.authors, mi.get_identifiers(), mi.has_cover))
    else:
        print('RESULT: NO METADATA FOUND')


if __name__ == '__main__':
    main()
