# Amazon.com (Kagi) — calibre metadata source plugin

A drop-in [calibre](https://calibre-ebook.com) metadata downloader that replaces
the stock Amazon.com source for books whose downloads keep failing with
**HTTP 503** errors.

It keeps the familiar Amazon metadata layout but routes every request through
the [Kagi v1 API](https://kagi.com/api) instead of scraping Amazon's website.

## Why

The stock calibre Amazon plugin downloads metadata/search directly from
`www.amazon.com`. Amazon increasingly returns HTTP 503 / CAPTCHA pages to that
traffic, which makes the built-in source unusable. This plugin performs the
same fetches through Kagi's hosted search + extract APIs, which are not
bot-blocked, so metadata downloads keep working.

## Features

- **Search via Kagi** — book queries are run through `POST /search` against
  `www.amazon.<website>`, filtered to `/dp/` product URLs.
- **Hybrid details fetch** — for each product page it first tries to download
  and parse Amazon's HTML directly (rich, accurate DOM parsing). If Amazon
  blocks it (503, CAPTCHA, timeout, unusable page), it transparently falls back
  to the **Kagi extract API** (markdown) and parses the book from that.
- **Locales handled** — duplicate results that differ only by Amazon's
  display-locale prefix (`/-/es/`, `/-/en/`, `/-/fr/`, …) are deduplicated by
  ASIN; the site's default-locale URL is preferred, while locale-specific
  editions are kept as fallbacks so non-English users still get results.
- **Covers** — since the Kagi extract does not include the product cover
  image, covers are fetched from the deterministic ASIN-based Amazon image URL
  (`https://m.media-amazon.com/images/P/<ASIN>.01....jpg`), which is not
  bot-blocked.
- **Same options as Amazon.com** — `domain`, `use_mobi_asin`,
  `prefer_kindle_edition`, plus `kagi_api_key` and `direct_details_first`.

## Requirements

- calibre ≥ 6.0
- A [Kagi API key](https://kagi.com/api)

## Install

1. Download the latest `kagi_amazon_plugin.zip` from the
   [Releases](https://github.com/YOUR_USER/YOUR_REPO/releases) page (or build
   it yourself, see below).
2. In calibre: **Preferences → Plugins → Load plugin from file** and select the
   zip. Restart calibre if prompted.
3. **Preferences → Plugins** → find **Amazon.com (Kagi)** → **Customize
   plugin** and paste your Kagi API key.
4. In the metadata download dialog, tick **Amazon.com (Kagi)** alongside your
   other sources.

### Configuration

| Option | Default | Description |
| --- | --- | --- |
| `kagi_api_key` | *(empty)* | Your Kagi API key (masked in the UI). |
| `direct_details_first` | `True` | Try to download/parse Amazon's page directly before using the Kagi extract API. Disable to always use Kagi. |
| `domain` | `com` | Amazon site (`com`, `uk`, `jp`, `br`, `au`, `de`, `fr`, …). |
| `use_mobi_asin` | per Amazon.com | See the stock Amazon plugin. |
| `prefer_kindle_edition` | per Amazon.com | Prefer Kindle editions among search matches. |

## Building the zip

```bash
./build_plugin.sh        # -> kagi_amazon_plugin.zip
```

## Running the tests

The test scripts exercise the real Kagi API, so they need a key:

```bash
cp kagi_api_key.env.example kagi_api_key.env   # paste your key
calibre-debug test_plugin.py                   # API + parser + plugin checks
calibre-debug test_identify.py                 # end-to-end identify() run
```

`test_identify.py` loads the built `kagi_amazon_plugin.zip`, so build it first.

## License

GPLv3. See [LICENSE](LICENSE).
