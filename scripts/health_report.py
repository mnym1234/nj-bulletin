"""Validate the published data and create a bounded public health report."""
import argparse
import datetime as dt
import gzip
import json
import pathlib
from urllib.parse import urlsplit

UTC = dt.timezone.utc
MAX_FEED_BYTES = 1_000_000
MAX_FEED_GZIP_BYTES = 200_000
MAX_APP_BYTES = 75_000
MAX_SNAPSHOT_AGE = dt.timedelta(hours=48)

def load(path):
    try:
        if path.stat().st_size > 2_000_000:
            return {}
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}

def date(value):
    try:
        result = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        return result.astimezone(UTC) if result.tzinfo else None
    except (AttributeError, ValueError):
        return None

def valid_link(value):
    try:
        url = urlsplit(value)
        return url.scheme == 'https' and bool(url.hostname) and not (url.username or url.password)
    except (TypeError, ValueError):
        return False

def feed_integrity(news):
    items = news.get('items')
    if not isinstance(items, list) or not items or date(news.get('updated')) is None:
        return False
    ids = set()
    for x in items:
        if not isinstance(x, dict) or not isinstance(x.get('id'), str) or not x['id'] or x['id'] in ids:
            return False
        try:
            dt.date.fromisoformat(x.get('date', ''))
        except (TypeError, ValueError):
            return False
        if not valid_link(x.get('url')) or not isinstance(x.get('title'), str) or not x['title'].strip():
            return False
        if not isinstance(x.get('source'), str) or type(x.get('c')) is not int or x['c'] not in range(5):
            return False
        ids.add(x['id'])
    return True

def normalized_results(attempt, news):
    # Raw exception messages can contain internal paths or request details.
    raw = attempt.get('publishers')
    if not isinstance(raw, dict) or not raw:
        raw = attempt.get('sources')
    historical = False
    if not isinstance(raw, dict) or not raw:
        historical = True
        raw = news.get('publishers') or news.get('sources') or {}
    if not isinstance(raw, dict):
        raw = {}
    result = {}
    for name, row in list(raw.items())[:100]:
        if not isinstance(name, str) or not name or not isinstance(row, dict):
            continue
        count = row.get('count')
        errors = row.get('errors')
        result[name[:100]] = {
            'ok': row.get('ok') if not historical and type(row.get('ok')) is bool else None,
            'count': count if type(count) is int and 0 <= count <= 100_000 else 0,
        }
        if historical:
            result[name[:100]]['reason'] = 'Bu kontrolde kaynak sonucu alınamadı.'
        elif row.get('ok') is False:
            result[name[:100]]['reason'] = 'Son kontrolde kaynağa erişilemedi veya veri geçersiz.'
        elif type(errors) is int and errors > 0:
            result[name[:100]]['reason'] = 'Kaynak yanıt verdi ancak bazı sorgular başarısız.'
    return result

def payload(news_path, attempt_path, index_path, now, collector_ok, outcome=None):
    news = load(news_path)
    attempt = load(attempt_path)
    last = date(news.get('updated'))
    integrity = feed_integrity(news)
    fresh = bool(last and -dt.timedelta(minutes=5) <= now - last < MAX_SNAPSHOT_AGE)
    try:
        data = news_path.read_bytes() if news_path.stat().st_size <= MAX_FEED_BYTES else b''
    except OSError:
        data = b''
    try:
        index_size = index_path.stat().st_size
    except OSError:
        index_size = 0
    budget = bool(data and len(gzip.compress(data)) <= MAX_FEED_GZIP_BYTES and 0 < index_size <= MAX_APP_BYTES)
    sources = normalized_results(attempt, news)
    active = sum(r['ok'] is True for r in sources.values())
    partial = any(r.get('reason') for r in sources.values())
    status = ('unavailable' if not integrity else
              'healthy' if fresh and budget and collector_ok and active and not partial and outcome is not False else 'degraded')
    return {
        'checked_at': now.isoformat(),
        'last_successful_update': last.isoformat() if last and integrity else None,
        'status': status,
        'active_sources': active,
        'sources': sources,
        'checks': {
            'data_integrity': {'ok': integrity, 'label': 'Duyuru verisi biçimi ve HTTPS bağlantıları'},
            'freshness': {'ok': fresh, 'label': 'Son geçerli veri 48 saatten yeni'},
            'payload_budget': {'ok': budget, 'label': 'Dosya boyutu eşikleri'},
            'collection': {'ok': collector_ok, 'label': 'Son haber toplama girişimi'},
            'public_site': {'ok': outcome, 'label': 'Canlı sayfaya erişim'},
            'github_quota': {'ok': None, 'label': 'GitHub kota ölçümü bu panelde yok'},
            'netlify_quota': {'ok': None, 'label': 'Netlify kota ölçümü giriş gerektirir'},
        },
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--news', type=pathlib.Path, default=pathlib.Path('news.json'))
    parser.add_argument('--attempt', type=pathlib.Path, required=True)
    parser.add_argument('--index', type=pathlib.Path, default=pathlib.Path('index.html'))
    parser.add_argument('--output', type=pathlib.Path, default=pathlib.Path('health.json'))
    parser.add_argument('--collector-status', choices=['pass', 'fail'], required=True)
    args = parser.parse_args()
    report = payload(args.news, args.attempt, args.index, dt.datetime.now(UTC), args.collector_status == 'pass')
    temp = args.output.with_suffix(args.output.suffix + '.tmp')
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(args.output)
    print(f'Health: {report["status"]}; {report["active_sources"]} active publishers')

if __name__ == '__main__':
    main()
