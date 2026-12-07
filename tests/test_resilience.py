import datetime as dt
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError

from collect import MAX_BODY, MAX_ATTEMPTS, collect, get, read_snapshot, run
from recover import recover


NOW = dt.datetime(2026, 12, 7, 18, tzinfo=dt.timezone.utc)
SOURCE = {'name': 'County A', 'url': 'https://example.gov/rss', 'scope': 'county', 'counties': ['Essex']}
OTHER = {'name': 'County B', 'url': 'https://example.org/rss', 'scope': 'county', 'counties': ['Union']}
LEGACY = {'id': 'old-favorite-id', 'title': 'Old title', 'source': 'County A',
          'url': 'https://example.gov/story?code=1&utm_source=old',
          'date': '2026-12-06', 'c': 0, 'scope': 'county', 'counties': ['Essex']}


def rss(*entries, day='2026-12-07'):
    from html import escape
    return ('<rss><channel>' + ''.join(f'<item><title>{escape(title)}</title><link>{escape(url)}</link>'
                                      f'<pubDate>{day}T15:00:00Z</pubDate></item>' for title, url in entries)
            + '</channel></rss>').encode()


class RetryTests(unittest.TestCase):
    def test_rate_limit_and_timeout_retry_then_success(self):
        failures = [HTTPError(SOURCE['url'], 429, 'try later', {'Retry-After': '100'}, None),
                    TimeoutError('transient timeout'), io.BytesIO(b'valid')]
        waits = []
        def opener(request, timeout):
            response = failures.pop(0)
            if isinstance(response, Exception):
                raise response
            return response
        self.assertEqual(get(SOURCE['url'], opener=opener, sleeper=waits.append), b'valid')
        self.assertEqual(waits, [5, 2])

    def test_timeout_budget_is_bounded(self):
        attempts, waits = [], []
        def opener(request, timeout):
            attempts.append(timeout)
            raise TimeoutError('timed out')
        with self.assertRaises(TimeoutError):
            get(SOURCE['url'], opener=opener, sleeper=waits.append)
        self.assertEqual(len(attempts), MAX_ATTEMPTS)
        self.assertEqual(waits, [1, 2])

    def test_permanent_error_and_oversized_response_not_retried(self):
        def opener(request, timeout):
            raise HTTPError(SOURCE['url'], 404, 'not found', None, None)
        with self.assertRaises(HTTPError):
            get(SOURCE['url'], opener=opener, sleeper=lambda _: self.fail('permanent error retried'))
        with self.assertRaisesRegex(ValueError, 'size limit'):
            get(SOURCE['url'], opener=lambda *_a, **_k: io.BytesIO(b'x' * (MAX_BODY + 1)),
                sleeper=lambda _: self.fail('oversize retried'))


class DataTests(unittest.TestCase):
    def test_tracking_dedup_retains_favorite_id_and_semantic_parameters(self):
        def fetch(url):
            if url == SOURCE['url']:
                return rss(('Updated original', 'https://EXAMPLE.GOV:443/story?code=1&fbclid=123'),
                           ('Other program', 'https://example.gov/story?code=2'))
            return rss(('Same cross-post', 'https://example.gov/story?code=1&utm_medium=rss'),
                       ('Separate anchor', 'https://example.gov/story?code=1#separate'))
        result = collect({'items': [LEGACY]}, [SOURCE, OTHER], NOW, fetch, terms=[])
        self.assertEqual(len(result['items']), 3)
        merged = [i for i in result['items'] if i['id'] == LEGACY['id']][0]
        self.assertEqual(merged['counties'], ['Essex', 'Union'])
        self.assertIn('code=1', merged['url'])

    def test_outage_preserves_old_notices_only_for_affected_publishers(self):
        old_date = '2026-08-01'
        kept = {**LEGACY, 'date': old_date}
        discarded = {**LEGACY, 'id': 'different', 'url': 'https://example.org/older',
                     'date': old_date, 'source': OTHER['name']}
        def fetch(url):
            if url == SOURCE['url']:
                raise TimeoutError('outage')
            return rss(('Other program', 'https://example.org/new'))
        result = collect({'items': [kept, discarded]}, [SOURCE, OTHER], NOW, fetch, terms=[])
        self.assertIn(kept, result['items'])
        self.assertNotIn(discarded, result['items'])
        self.assertFalse(result['publishers'][SOURCE['name']]['ok'])


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        d = Path(self.temp.name)
        self.feed, self.backup, self.health, self.restore = (d / f'{n}.json' for n in ('news','backup','health','restored'))
        stamp = dt.datetime.now(dt.timezone.utc)
        self.old = {'updated': stamp.isoformat(), 'sources': {},
                    'items': [{**LEGACY, 'date': (stamp.date() - dt.timedelta(days=1)).isoformat()}]}
        self.feed.write_text(json.dumps(self.old))
        self.args = SimpleNamespace(previous=self.feed, output=self.feed, backup=self.backup, health=self.health)

    def test_total_outage_reports_without_touching_feed_or_backup(self):
        self.backup.write_text('sentinel bytes')
        original = self.feed.read_bytes()
        def fetch(_):
            raise TimeoutError('source down')
        with patch('collect.registry', return_value=[SOURCE]), self.assertRaisesRegex(ValueError, 'preserved'):
            run(self.args, fetch)
        self.assertEqual(self.feed.read_bytes(), original)
        self.assertEqual(self.backup.read_text(), 'sentinel bytes')
        status = json.loads(self.health.read_text())
        self.assertFalse(status['ok'])
        self.assertEqual(status['publishers'][SOURCE['name']]['errors'], 1)
        self.assertIn('checked_at', status)

    def test_success_rotates_valid_snapshot_and_recovers_without_overwrite(self):
        def fetch(url):
            if url != SOURCE['url']:
                return b'{"results":[]}'
            return rss(('New notice', 'https://example.gov/new'), day=dt.datetime.now(dt.timezone.utc).date().isoformat())
        with patch('collect.registry', return_value=[SOURCE]):
            run(self.args, fetch)
        self.assertEqual(read_snapshot(self.backup), self.old)
        self.assertEqual(len(read_snapshot(self.feed)['items']), 2)
        self.assertTrue(json.loads(self.health.read_text())['ok'])
        recover(self.backup, self.restore)
        self.assertEqual(read_snapshot(self.restore), self.old)
        self.restore.write_text('keep me')
        with self.assertRaises(FileExistsError):
            recover(self.backup, self.restore)
        self.assertEqual(self.restore.read_text(), 'keep me')
        recover(self.backup, self.restore, replace=True)
        self.assertEqual(read_snapshot(self.restore), self.old)

    def test_invalid_snapshot_and_path_collisions_never_overwrite(self):
        self.backup.write_text('{"updated":"bad","items":[{}]}')
        original = self.feed.read_bytes()
        with self.assertRaisesRegex(ValueError, 'snapshot'):
            recover(self.backup, self.feed, replace=True)
        self.assertEqual(self.feed.read_bytes(), original)
        with self.assertRaisesRegex(ValueError, 'different'):
            recover(self.feed, self.feed, replace=True)
        self.args.health = self.feed
        with self.assertRaisesRegex(ValueError, 'distinct'):
            run(self.args)
        self.assertEqual(self.feed.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
