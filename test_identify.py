# identify()-level integration test for the Kagi Amazon plugin.
# Run with:  calibre-debug test_identify.py
import os
import sys
import io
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
    # Calibre may have loaded the installed copy of the plugin at startup.
    # Drop those modules so loader.load() picks up the freshly built zip
    # instead of reloading stale bytecode.
    for name in [n for n in list(sys.modules)
                 if n.startswith('calibre_plugins.kagi_amazon')]:
        del sys.modules[name]
    K = loader.load(os.path.join(BASE, 'kagi_amazon_plugin.zip'))
    p = K(os.path.join(BASE, 'kagi_amazon_plugin.zip'))
    p.prefs['kagi_api_key'] = api_key
    p.prefs['direct_details_first'] = True

    from calibre.utils.logging import Log, FileStream

    log = Log()
    log_buf = io.StringIO()
    log.outputs.append(FileStream(log_buf))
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

    print()
    print('=== TEST 3: ISBN-only (direct /dp/<isbn> fast path) ===')
    result_queue = queue.Queue()
    abort = threading.Event()
    p.identify(
        log, result_queue, abort,
        identifiers={'isbn': '9780743273565'}, timeout=20,
    )
    mi = None
    while not result_queue.empty():
        cand = result_queue.get()
        if mi is None or cand.source_relevance < mi.source_relevance:
            mi = cand
    if mi is not None:
        print('RESULT: title=%r authors=%s identifiers=%s has_cover=%s' % (
            mi.title, mi.authors, mi.get_identifiers(), mi.has_cover))
        print('        isbn=%r publisher=%r' % (mi.isbn, mi.publisher))
    else:
        print('RESULT: NO METADATA FOUND')
    print('LOG (paths taken by the plugin):')
    for line in log_buf.getvalue().splitlines():
        if 'Kagi search:' in line or 'Identifiers contain only an ISBN' in line or \
                'Kagi extract:' in line or 'skipping search' in line or \
                'falling back' in line:
            print('  ' + line)

    print()
    print('=== TEST 4: ISBN-only description (blurb, not Editorial Reviews) ===')
    result_queue = queue.Queue()
    abort = threading.Event()
    p.identify(
        log, result_queue, abort,
        identifiers={'isbn': '9781638355731'}, timeout=25,
    )
    mi = None
    while not result_queue.empty():
        cand = result_queue.get()
        if mi is None or cand.source_relevance < mi.source_relevance:
            mi = cand
    if mi is not None:
        comments = mi.comments or ''
        print('RESULT: title=%r' % mi.title)
        print('        comments starts: %r' % comments[:120])
        print('        comments_len=%d' % len(comments))
        print('        description OK: %s' % (
            'How to implement LLM attention mechanisms' in comments))
        print('        no UI bleed-through: %s' % (
            'ISBN-10' not in comments and 'Report an issue' not in comments))
    else:
        print('RESULT: NO METADATA FOUND')


if __name__ == '__main__':
    main()
