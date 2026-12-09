"""Build the public NJ Bulletin feed from the official source registry."""
import argparse
import concurrent.futures
import datetime as dt
import email.utils
import html
import http.client
import json
import pathlib
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

REGISTRY = pathlib.Path(__file__).with_name('sources.json')
COUNTIES = {'Bergen', 'Essex', 'Hudson', 'Morris', 'Passaic', 'Sussex', 'Union', 'Warren'}
PATTERNS = {
    1: r'housing assistance|rental assistance|housing voucher|affordable housing|energy assistance|food assistance|nutrition assistance|medicaid|child care assistance|snap benefits|head start',
    2: r'small business (?:grant|loan|assistance|development|program)|business grants?|entrepreneur|microloan|economic development|tax credit|funding opportunity',
    3: r'apprenticeship|workforce development|vocational training|job training|career training|training grants?',
    4: r'minimum wage|overtime pay|paid leave|employment authorization|adjustment of status|immigration benefit|visa bulletin|income tax|tax deduction|tax filing|tax return|taxpayer|work permit',
}
EXCLUDE = r'sunshine act meetings?|restricted area|military exercise|airworthiness|airspace|antidumping|countervailing duty|disaster declaration|major disaster|wildfires|fishery|fisheries'
LOCAL = r'new jersey|(?:bergen|essex|hudson|morris|passaic|sussex|union|warren) county'
TERMS = ['housing assistance', 'small business grants', 'apprenticeship', 'employment authorization', 'adjustment of status', 'income tax', 'minimum wage', 'New Jersey', 'workforce development', 'child care assistance', 'energy assistance']
MAX_BODY = 2 * 1024 * 1024
MAX_PER_PUBLISHER = 25
REQUEST_TIMEOUT = 12
MAX_ATTEMPTS = 3
MAX_BACKOFF = 5
TRANSIENT_HTTP = {408, 425, 429, 500, 502, 503, 504}
TRACKING_KEYS = {'fbclid', 'gclid', 'dclid', 'msclkid', 'mc_cid', 'mc_eid'}

def classify(item, default=None):
    title = item.get('title', '').lower()
    combined = title + ' ' + item.get('desc', '').lower()
    if item['source'] == 'Federal Register':
        if re.search(EXCLUDE, title):
            return None
        if item.get('type') == 'Notice' and not re.search(LOCAL, combined) and not re.search(
            r'funding opportunity|grant program|application|benefits|taxpayer|employment authorization|visa bulletin', title
        ):
            return None
    for text in (title, combined if item.get('scope') == 'county' or re.search(LOCAL, combined) else ''):
        for category, pattern in PATTERNS.items():
            if re.search(pattern, text):
                return category
    return 0 if default is None and item.get('scope') == 'county' else default

def retry_wait(headers, attempt):
    """Honor a short Retry-After, without occupying a worker indefinitely."""
    value = headers.get('Retry-After') if headers else None
    if value:
        try:
            if value.isdecimal():
                return min(MAX_BACKOFF, int(value))
            target = email.utils.parsedate_to_datetime(value)
            return min(MAX_BACKOFF, max(0, (target - dt.datetime.now(dt.timezone.utc)).total_seconds()))
        except (ValueError, TypeError, OverflowError):
            pass
    return min(MAX_BACKOFF, 2 ** attempt)


def get(url, *, opener=urllib.request.urlopen, sleeper=time.sleep):
    request = urllib.request.Request(url, headers={'User-Agent': 'NJ Bulletin public news reader/3.1'})
    for attempt in range(MAX_ATTEMPTS):
        headers = None
        try:
            with opener(request, timeout=REQUEST_TIMEOUT) as response:
                raw = response.read(MAX_BODY + 1)
            if len(raw) > MAX_BODY:
                raise ValueError('Source exceeds size limit')
            return raw
        except urllib.error.HTTPError as exc:
            headers = exc.headers
            exc.close()
            if exc.code not in TRANSIENT_HTTP or attempt == MAX_ATTEMPTS - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError,
                http.client.IncompleteRead, http.client.RemoteDisconnected):
            if attempt == MAX_ATTEMPTS - 1:
                raise
        sleeper(retry_wait(headers, attempt))


def https_url(value):
    try:
        url = urllib.parse.urlsplit(value)
        return url.scheme == 'https' and bool(url.hostname) and not (url.username or url.password)
    except (TypeError, ValueError):
        return False

def plain(markup):
    result = re.sub(r'<[^>]*>', ' ', markup or '')
    return ' '.join(html.unescape(result).split())

def publication_day(value):
    if not value:
        return None
    try:
        return email.utils.parsedate_to_datetime(value).date().isoformat()
    except (ValueError, TypeError, OverflowError):
        try:
            return dt.date.fromisoformat(value[:10]).isoformat()
        except (ValueError, TypeError):
            return None

def federal(term, cutoff, fetch=get):
    params = [('conditions[term]', term), ('conditions[publication_date][gte]', cutoff), ('per_page', '50'), ('order', 'newest')]
    params += [('fields[]', f) for f in ('document_number', 'title', 'abstract', 'html_url', 'publication_date', 'type', 'effective_on', 'comments_close_on')]
    response = json.loads(fetch('https://www.federalregister.gov/api/v1/documents.json?' + urllib.parse.urlencode(params)))
    return [
        dict(id=x['document_number'], title=x['title'], desc=x.get('abstract') or '', url=x['html_url'],
             date=x['publication_date'], type=x.get('type'), effective=x.get('effective_on'),
             deadline=x.get('comments_close_on'), source='Federal Register', scope='federal', counties=[])
        for x in response['results'] if https_url(x.get('html_url'))
    ]

def rss(spec, cutoff, today, fetch=get):
    raw = fetch(spec['url'])
    if re.search(br'<!DOCTYPE|<!ENTITY', raw, re.I):
        raise ValueError('Unexpected XML declaration')
    root = ET.fromstring(raw)
    if root.tag.lower() != 'rss' or root.find('channel') is None:
        raise ValueError('Expected an RSS channel')
    result = []
    parseable = 0
    for node in root.findall('./channel/item'):
        title = plain(node.findtext('title'))
        url = urllib.parse.urljoin(spec['url'], node.findtext('link') or '')
        # Some official RSS feeds still emit HTTP links for pages on their HTTPS host.
        try:
            parts = urllib.parse.urlsplit(url)
            if parts.scheme == 'http' and parts.netloc == urllib.parse.urlsplit(spec['url']).netloc:
                url = parts._replace(scheme='https').geturl()
        except ValueError:
            continue
        date = publication_day(node.findtext('pubDate'))
        if not title or not (node.findtext('link') or '').strip() or not https_url(url) or not date:
            continue
        parseable += 1
        if cutoff <= date <= today:
            description = plain(node.findtext('description'))[:320].strip()
            result.append(dict(id=url, title=title, desc=description, url=url, date=date, type='Duyuru',
                               source=spec['name'], scope=spec['scope'], counties=spec.get('counties', [])))
    if root.findall('./channel/item') and not parseable:
        raise ValueError('No entries with a valid title, link and date')
    return sorted(result, key=lambda item: item['date'], reverse=True)[:MAX_PER_PUBLISHER]

def rss_with_fallback(spec, cutoff, today, fetch=get):
    try:
        return rss(spec, cutoff, today, fetch), None
    except urllib.error.HTTPError as exc:
        fallback = spec.get('fallback_url')
        # Do not switch endpoints on permission, quota, or transient errors.
        if exc.code not in {404, 410} or not fallback:
            raise
        return rss({**spec, 'url': fallback}, cutoff, today, fetch), exc.code


def registry():
    sources = json.loads(REGISTRY.read_text(encoding='utf-8'))
    names = set()
    for src in sources:
        if src['name'] in names or not https_url(src['url']) or src['scope'] not in {'county', 'state', 'federal'}:
            raise ValueError(f'Invalid source: {src["name"]}')
        if 'fallback_url' in src and not https_url(src['fallback_url']):
            raise ValueError(f'Invalid fallback URL: {src["name"]}')
        counties = set(src.get('counties', []))
        if counties - COUNTIES or bool(counties) != (src['scope'] == 'county'):
            raise ValueError(f'Invalid county assignment: {src["name"]}')
        names.add(src['name'])
    return sources

def canonical_key(item):
    """Remove known tracking only; keep semantic query parameters and fragments."""
    url = urllib.parse.urlsplit(item['url'])
    # Retain query parameter order and exact encoded values: some servers care.
    def tracking(pair):
        key = urllib.parse.unquote_plus(pair.partition('=')[0]).lower()
        return key.startswith('utm_') or key in TRACKING_KEYS
    query = '&'.join(pair for pair in url.query.split('&') if not tracking(pair))
    # Keeping fragments avoids merging two independently linked items on one page.
    # ID is checked separately, so updated URLs for an existing notice still merge.
    return (url.netloc.lower().removesuffix(':443'), url.path or '/', query, url.fragment)


def merge_notice(old, new):
    if old is None:
        return new
    # Keep the old ID so existing favorites remain compatible after tracking cleanup.
    if old['source'] != new['source'] or old.get('scope') != new.get('scope'):
        # Keep a known county classification instead of downgrading to a generic copy.
        if old.get('scope') == 'county' and new.get('scope') != 'county':
            new = old
        elif old.get('scope') is not None and new.get('scope') is None:
            new = old
    if old.get('scope') == new.get('scope') == 'county':
        new = {**new, 'counties': sorted(set(old.get('counties', [])) | set(new.get('counties', [])))}
    return {**new, 'id': old['id']}


class NoUsableUpdate(ValueError):
    def __init__(self, message, report):
        super().__init__(message)
        self.report = report


def collect(previous, sources, now, fetch=get, terms=TERMS):
    cutoff = (now - dt.timedelta(days=90)).date().isoformat()
    today = now.date().isoformat()
    items, by_id, by_url = {}, {}, {}
    status = {}
    successes = []
    by_publisher = {}
    def fetch_federal(term):
        return federal(term, cutoff, fetch), None

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [(term, 'Federal Register', None, pool.submit(fetch_federal, term)) for term in terms]
        jobs += [(src['name'], src['name'], src.get('category'), pool.submit(rss_with_fallback, src, cutoff, today, fetch)) for src in sources]
        for name, publisher, default, future in jobs:
            outcome = by_publisher.setdefault(publisher, {'ok': False, 'urls': set(), 'errors': 0})
            try:
                rows = []
                fetched, primary_error = future.result()
                for item in fetched:
                    c = classify(item, default)
                    if c is not None and cutoff <= item.get('date', '') <= today:
                        rows.append({**item, 'c': c})
                keys = {canonical_key(item) for item in rows}
                successes.append(rows)
                status[name] = {'ok': True, 'count': len(keys)}
                if primary_error is not None:
                    status[name].update(fallback=True, primary_status=primary_error)
                    # The fallback is narrower; preserve notices from the impaired primary feed.
                    outcome['errors'] += 1
                outcome['ok'] = True
                outcome['urls'].update(keys)
            except (ValueError, OSError, KeyError, TypeError, ET.ParseError, http.client.HTTPException) as exc:
                status[name] = {'ok': False, 'error': str(exc)[:200]}
                outcome['errors'] += 1

    def add(item):
        key = canonical_key(item)
        url_match, id_match = by_url.get(key), by_id.get(item['id'])
        match = id_match or url_match
        if id_match and url_match and id_match != url_match:
            items[id_match] = merge_notice(items[id_match], items.pop(url_match))
            # Rare collision where an updated URL joins two previously distinct entries.
            by_url.update((k, id_match) for k, v in tuple(by_url.items()) if v == url_match)
            by_id.update((k, id_match) for k, v in tuple(by_id.items()) if v == url_match)
        rid = match or item['id']
        items[rid] = merge_notice(items.get(rid), item)
        by_url[key] = rid
        by_id[item['id']] = rid

    for item in previous.get('items', []):
        publisher = by_publisher.get(item['source'])
        # An outage (including one failed query for a shared publisher) must not
        # age out its last known notices. Retired publishers keep normal retention.
        impaired = publisher is not None and publisher['errors'] > 0
        if item['date'] <= today and (item['date'] >= cutoff or impaired):
            add(item)
    for rows in successes:
        for item in rows:
            add(item)

    publishers = {name: {'ok': result['ok'], 'count': len(result['urls']), 'errors': result['errors']}
                  for name, result in sorted(by_publisher.items())}
    successful = any(s['ok'] for s in status.values()) and bool(items)
    report = {'checked_at': now.isoformat(), 'ok': successful, 'sources': status, 'publishers': publishers}
    if not successful:
        raise NoUsableUpdate('No usable update; previous file preserved', report)
    return {'updated': now.isoformat(), 'sources': status, 'publishers': publishers,
            'items': sorted(items.values(), key=lambda item: (item['date'], item['id']), reverse=True)}


def validate_snapshot(snapshot):
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('items'), list) or not snapshot['items']:
        raise ValueError('Snapshot has no valid items')
    try:
        updated = dt.datetime.fromisoformat(snapshot['updated'])
        if updated.utcoffset() is None:
            raise ValueError('Snapshot timestamp needs a timezone')
        for item in snapshot['items']:
            if not isinstance(item, dict):
                raise ValueError('Invalid snapshot item')
            if not all(isinstance(item.get(k), str) and item[k].strip() for k in ('id', 'title', 'source', 'url', 'date')):
                raise ValueError('Missing required snapshot item data')
            if not https_url(item['url']) or type(item.get('c')) is not int or not 0 <= item['c'] <= 4:
                raise ValueError('Invalid snapshot link or category')
            if dt.date.fromisoformat(item['date']).isoformat() != item['date']:
                raise ValueError('Invalid snapshot date')
            if 'counties' in item and (not isinstance(item['counties'], list)
                                      or any(type(c) is not str or c not in COUNTIES for c in item['counties'])):
                raise ValueError('Invalid snapshot county data')
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('Invalid backup/feed snapshot; no file changed') from exc
    return snapshot


def read_snapshot(path):
    return validate_snapshot(json.loads(path.read_text(encoding='utf-8')))


def write_json_atomic(path, contents, *, replace=True):
    pending = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
            pending = pathlib.Path(handle.name)
            handle.write(json.dumps(contents, ensure_ascii=False, indent=2) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        if replace:
            pending.replace(path)
        else:
            # Link creation is atomic and never overwrites an existing target.
            os.link(pending, path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def run(args, fetch=get):
    paths = [args.output, args.backup, args.health]
    distinct = [path.resolve() for path in paths if path is not None]
    if len(distinct) != len(set(distinct)) or args.previous.resolve() in distinct[1:]:
        raise ValueError('Output, backup and health paths must be distinct; only previous may equal output')
    now = dt.datetime.now(dt.timezone.utc)
    report = {'checked_at': now.isoformat(), 'ok': False, 'sources': {}, 'publishers': {}}
    try:
        previous = read_snapshot(args.previous) if args.previous.exists() else {'items': []}
        result = validate_snapshot(collect(previous, registry(), now, fetch=fetch))
        report.update(sources=result['sources'], publishers=result['publishers'])
        if args.backup is not None and previous['items']:
            write_json_atomic(args.backup, previous)
        write_json_atomic(args.output, result)
        report['ok'] = True
    except NoUsableUpdate as exc:
        report = {**exc.report, 'error': str(exc)}
        raise
    except (ValueError, OSError) as exc:
        report['error'] = 'Local collection, validation or write failed'
        raise
    finally:
        if args.health is not None:
            write_json_atomic(args.health, report)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--previous', type=pathlib.Path, default=pathlib.Path('news.json'))
    parser.add_argument('--output', type=pathlib.Path, default=pathlib.Path('news.json'))
    parser.add_argument('--backup', type=pathlib.Path, help='Rotate one validated previous snapshot when an update succeeds')
    parser.add_argument('--health', '--report', type=pathlib.Path, help='Write independent source results, including failure')
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == '__main__':
    main()
