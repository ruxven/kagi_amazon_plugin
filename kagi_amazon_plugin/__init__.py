#!/usr/bin/env python
# vim:fileencoding=UTF-8:ts=4:sw=4:sta:et:sts=4:ai
# License: GPLv3
from __future__ import absolute_import, division, print_function, unicode_literals

import time
from functools import partial

from calibre.ebooks.metadata import check_isbn
from calibre.ebooks.metadata.sources.amazon import (
    Amazon,
    SearchFailed,
    Worker,
    parse_details_page,
    sort_matches_preferring_kindle_editions,
)
from calibre.ebooks.metadata.sources.base import Option
from calibre.utils.localization import _

from . import kagi

try:
    from urllib.parse import urlparse
except ImportError:
    from urlparse import urlparse  # type: ignore


class HybridWorker(Worker):
    """
    Worker thread that fetches Amazon book details, trying the direct Amazon
    page first (for rich DOM parsing) and falling back to the Kagi extract API
    (markdown) when Amazon blocks us.
    """

    def __init__(self, *args, **kwargs):
        Worker.__init__(self, *args, **kwargs)

    def get_details(self):
        if self.plugin.prefs['direct_details_first']:
            if self._try_direct_details():
                return
        self._get_details_via_kagi()

    def _try_direct_details(self):
        try:
            raw, root, selector = parse_details_page(self.url, self.log, self.timeout, self.browser, self.domain)
        except Exception as e:
            self.log('Direct Amazon fetch failed (%s), using Kagi extract for: %r' % (e, self.url))
            return False
        if root.xpath('//form[@action="/errors/validateCaptcha"]'):
            self.log('Direct Amazon fetch returned a CAPTCHA page, using Kagi extract for: %r' % self.url)
            return False
        self.preparsed_root = (raw, root, selector)
        try:
            self.parse_details(raw, root)
        except Exception:
            self.log.exception('Direct Amazon page parse failed for: %r, using Kagi extract' % self.url)
            return False
        if self.amazon_id is None:
            self.log('Direct Amazon page parse produced no usable metadata for: %r, using Kagi extract' % self.url)
            return False
        return True

    def _get_details_via_kagi(self):
        api_key = self.plugin.prefs['kagi_api_key']
        if not api_key:
            self.log.error('No Kagi API key configured, cannot fetch details for: %r' % self.url)
            return
        raw_asin = kagi.asin_from_url(self.url)
        url_isbn = kagi.isbn_from_url(self.url)
        if raw_asin and url_isbn and len(url_isbn) == 13 and raw_asin == url_isbn[:10]:
            # The URL is an ISBN-13 product link (/dp/<isbn>); the 10 character
            # asin is just the leading substring. Let the parser pick up the
            # real ASIN from the page's product details instead.
            raw_asin = None
        asin = raw_asin
        self.log('Kagi extract: POST %s url=%r' % (kagi.KAGI_API_BASE + '/extract', self.url))
        try:
            markdown = kagi.kagi_extract_one(api_key, self.url, log=self.log, timeout=self.timeout)
        except Exception:
            self.log.exception('Kagi extract failed for: %r' % self.url)
            return
        if self.testing:
            import tempfile

            with tempfile.NamedTemporaryFile(prefix=(asin or 'kagi_') + '_', suffix='.md', delete=False) as f:
                f.write(markdown.encode('utf-8'))
            print('Downloaded markdown for', asin, 'saved in', f.name)
        res = kagi.parse_markdown_book(markdown, asin, self.domain, log=self.log)
        if res is None:
            self.log.error('Failed to parse Kagi extract for: %r' % self.url)
            return
        mi, cover_url = res
        idtype = 'amazon' if self.domain == 'com' else 'amazon_' + self.domain
        asin = mi.identifiers.get(idtype) or asin
        if cover_url:
            self.cover_url = cover_url
        self.amazon_id = asin
        if mi.isbn and asin:
            self.plugin.cache_isbn_to_identifier(mi.isbn, asin)
        if cover_url and asin:
            self.plugin.cache_identifier_to_cover_url(asin, cover_url)
        mi.source_relevance = self.relevance
        self.plugin.clean_downloaded_metadata(mi)
        if self.filter_result(mi, self.log):
            self.result_queue.put(mi)


class KagiAmazon(Amazon):
    name = 'Amazon.com (Kagi)'
    version = (1, 1, 0)
    minimum_calibre_version = (6, 0, 0)
    author = 'Ruxven <ruxven@protonmail.ch>'
    description = _('Downloads metadata and covers from Amazon using the Kagi search and extract APIs')

    options = tuple(
        o for o in Amazon.options if o.name in ('domain', 'use_mobi_asin', 'prefer_kindle_edition')
    ) + (
        Option(
            'kagi_api_key',
            'string',
            '',
            _('Kagi API key:'),
            _('Your Kagi API key. Get one from https://kagi.com/api'),
        ),
        Option(
            'direct_details_first',
            'bool',
            True,
            _('Try Amazon directly before using Kagi extract'),
            _(
                'When enabled, the plugin first tries to download the Amazon'
                ' product page directly. If Amazon blocks the request (503,'
                ' CAPTCHA, timeout), it falls back to fetching the page via the'
                ' Kagi extract API. Disable this to always use Kagi extract.'
            ),
        ),
    )

    @property
    def use_search_engine(self):
        return True

    def is_configured(self):
        return bool(self.prefs['kagi_api_key'])

    def config_widget(self):
        from calibre.gui2.metadata.config import ConfigWidget
        from qt.core import QLineEdit

        class W(ConfigWidget):
            def __init__(self, plugin):
                ConfigWidget.__init__(self, plugin)
                for w in self.widgets:
                    if getattr(w, 'opt', None) is not None and w.opt.name == 'kagi_api_key':
                        w.setEchoMode(QLineEdit.EchoMode.Password)

        return W(self)

    def search_kagi(self, br, testing, log, abort, title, authors, identifiers, timeout):
        terms, domain = self.create_query(log, title=title, authors=authors, identifiers=identifiers, for_amazon=False)
        isbn = check_isbn(identifiers.get('isbn', None))
        if isbn is not None and not (title or authors):
            query = str(isbn)
        else:
            query = ' '.join(terms)
        website = self.get_website_domain(domain)
        site = 'www.amazon.' + website
        limit = 10
        log('Kagi search: POST %s query=%r limit=%s lens(sites_included)=%r' % (
            kagi.KAGI_API_BASE + '/search', query, limit, [site]))
        results = kagi.kagi_search(
            self.prefs['kagi_api_key'],
            query,
            limit=limit,
            sites_included=[site],
            log=log,
            timeout=timeout,
        )
        matches = []
        by_asin = {}
        for r in results:
            if abort.is_set():
                break
            url = r.get('url') or ''
            purl = urlparse(url)
            if '/dp/' in purl.path and ('amazon.' + website) in purl.netloc:
                key = kagi.asin_from_url(url) or purl.path
                if key in by_asin:
                    # Same book via a display-locale URL and a plain URL:
                    # keep the plain one, it is the site's default locale.
                    if kagi.has_locale_prefix(url) and not kagi.has_locale_prefix(by_asin[key]):
                        continue
                    if not kagi.has_locale_prefix(url) and kagi.has_locale_prefix(by_asin[key]):
                        by_asin[key] = url
                    continue
                by_asin[key] = url
        # Non-locale matches first; locale-variant URLs remain as a fallback
        # so that non-English / locale-specific editions are still usable.
        matches = [u for u in by_asin.values() if not kagi.has_locale_prefix(u)]
        matches += [u for u in by_asin.values() if kagi.has_locale_prefix(u)]
        # Use the canonical /dp/<asin> short form: the long-form slug URLs that
        # search returns can yield truncated Kagi extracts.
        matches = [kagi.normalize_product_url(u) for u in matches]
        matches = matches[:3]
        return matches, query, domain

    def identify(
        self,
        log,
        result_queue,
        abort,
        title=None,
        authors=None,
        identifiers={},
        timeout=60,
    ):
        testing = getattr(self, 'running_a_test', False)
        br = self.browser
        log('User-agent:', br.current_user_agent())
        if testing:
            print('User-agent:', br.current_user_agent())

        if not self.prefs['kagi_api_key']:
            log.error('Kagi API key not configured. Set it in the plugin settings.')
            return

        udata = self._get_book_url(identifiers)
        if udata is not None:
            domain, idtype, asin, durl = udata
            if durl is not None:
                w = HybridWorker(
                    durl,
                    result_queue,
                    br,
                    log,
                    0,
                    domain,
                    self,
                    testing=testing,
                    timeout=timeout,
                )
                w.start()
                while not abort.is_set() and w.is_alive():
                    w.join(0.2)
                return None

        isbn = check_isbn(identifiers.get('isbn', None))
        if isbn is not None and not (title or authors):
            durl = 'https://www.amazon.%s/dp/%s' % (self.get_website_domain(self.domain), isbn)
            log('Identifiers contain only an ISBN, fetching the canonical product URL directly: %r' % durl)
            w = HybridWorker(
                durl,
                result_queue,
                br,
                log,
                0,
                self.domain,
                self,
                testing=testing,
                timeout=timeout,
                filter_result=partial(self.filter_result, title, authors, identifiers),
            )
            w.start()
            while not abort.is_set() and w.is_alive():
                w.join(0.2)
            if abort.is_set():
                return None
            if not result_queue.empty():
                log('Direct ISBN fetch produced a result, skipping search')
                return None
            log('Direct ISBN fetch produced no result, falling back to Kagi search')

        try:
            matches, query, domain = self.search_kagi(br, testing, log, abort, title, authors, identifiers, timeout)
        except SearchFailed:
            return None
        except Exception as e:
            log.error('Kagi search failed: %s' % e)
            return None

        if abort.is_set():
            return None

        if not matches:
            if identifiers and title and authors:
                log('No matches found with identifiers, retrying using only title and authors. Query: %r' % query)
                time.sleep(1)
                return self.identify(log, result_queue, abort, title=title, authors=authors, timeout=timeout)
            log.error('No matches found with query: %r' % query)
            return None

        if self.prefs['prefer_kindle_edition']:
            matches = sort_matches_preferring_kindle_editions(matches)

        workers = [
            HybridWorker(
                url,
                result_queue,
                br,
                log,
                i,
                domain,
                self,
                testing=testing,
                timeout=timeout,
                filter_result=partial(self.filter_result, title, authors, identifiers),
            )
            for i, url in enumerate(matches)
        ]

        for w in workers:
            time.sleep(1)
            w.start()
            if abort.is_set():
                return None

        while not abort.is_set():
            a_worker_is_alive = False
            for w in workers:
                w.join(0.2)
                if abort.is_set():
                    break
                if w.is_alive():
                    a_worker_is_alive = True
            if not a_worker_is_alive:
                break

        return None
