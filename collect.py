"""Build the public NJ Bulletin feed from the official source registry."""
import argparse
import concurrent.futures
import datetime as dt
import email.utils
import html
import json
import pathlib
import re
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

def get(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'NJ Bulletin public news reader/3.0'})
    with urllib.request.urlopen(request, timeout=15) as response:
        raw = response.read(MAX_BODY + 1)
    if len(raw) > MAX_BODY:
        raise ValueError('Source exceeds size limit')
    return raw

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

def registry():
    sources = json.loads(REGISTRY.read_text(encoding='utf-8'))
    names = set()
    for src in sources:
        if src['name'] in names or not https_url(src['url']) or src['scope'] not in {'county', 'state', 'federal'}:
            raise ValueError(f'Invalid source: {src["name"]}')
        counties = set(src.get('counties', []))
        if counties - COUNTIES or bool(counties) != (src['scope'] == 'county'):
            raise ValueError(f'Invalid county assignment: {src["name"]}')
        names.add(src['name'])
    return sources

def collect(previous, sources, now, fetch=get, terms=TERMS):
    cutoff = (now - dt.timedelta(days=90)).date().isoformat()
    today = now.date().isoformat()
    items = {}
    status = {}

    def add(rows, default=None):
        ids = set()
        for item in rows:
            c = item.get('c') if item.get('c') in range(5) else classify(item, default)
            if c is not None and cutoff <= item.get('date', '') <= today:
                items[item['id']] = {**item, 'c': c}
                ids.add(item['id'])
        return ids

    add(previous.get('items', []))
    by_publisher = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [(term, 'Federal Register', None, pool.submit(federal, term, cutoff, fetch)) for term in terms]
        jobs += [(src['name'], src['name'], src.get('category'), pool.submit(rss, src, cutoff, today, fetch)) for src in sources]
        for name, publisher, default, future in jobs:
            result = by_publisher.setdefault(publisher, {'ok': False, 'ids': set(), 'errors': 0})
            try:
                ids = add(future.result(), default)
                status[name] = {'ok': True, 'count': len(ids)}
                result['ok'] = True
                result['ids'].update(ids)
            except (ValueError, OSError, KeyError, ET.ParseError) as exc:
                status[name] = {'ok': False, 'error': str(exc)[:200]}
                result['errors'] += 1
    if not any(s['ok'] for s in status.values()) or not items:
        raise ValueError('No usable update; previous file preserved')
    publishers = {name: {'ok': result['ok'], 'count': len(result['ids']), 'errors': result['errors']}
                  for name, result in sorted(by_publisher.items())}
    return {'updated': now.isoformat(), 'sources': status, 'publishers': publishers,
            'items': sorted(items.values(), key=lambda item: (item['date'], item['id']), reverse=True)}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--previous', type=pathlib.Path, default=pathlib.Path('news.json'))
    parser.add_argument('--output', type=pathlib.Path, default=pathlib.Path('news.json'))
    args = parser.parse_args()
    previous = json.loads(args.previous.read_text(encoding='utf-8')) if args.previous.exists() else {'items': []}
    try:
        result = collect(previous, registry(), dt.datetime.now(dt.timezone.utc))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    pending = args.output.with_name(args.output.name + '.tmp')
    pending.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    pending.replace(args.output)

if __name__ == '__main__':
    main()
