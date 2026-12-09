import datetime as dt
import unittest
from urllib.error import HTTPError

from collect import collect, registry, validate_snapshot

NOW = dt.datetime(2026, 12, 9, 18, tzinfo=dt.timezone.utc)
NAME = 'Federal Trade Commission'
ALT = 'https://www.ftc.gov/feeds/press-release-consumer-protection.xml'
PRIMARY = 'https://www.ftc.gov/feeds/press-release.xml'
OTHER = {'name': 'Test', 'url': 'https://example.gov/rss', 'scope': 'federal'}
OLD = {'id': 'old', 'source': NAME, 'url': 'https://www.ftc.gov/older', 'title': 'Older FTC release',
       'date': (NOW.date() - dt.timedelta(days=91)).isoformat(), 'c': 4}
RSS = (b'<rss><channel><item><title>Current FTC release</title>'
       b'<link>https://www.ftc.gov/current</link><pubDate>Wed, 09 Dec 2026 12:00:00 +0000</pubDate>'
       b'</item></channel></rss>')


class FTCFallbackTests(unittest.TestCase):
    def test_primary_fallback_and_retention(self):
        spec = next(s for s in registry() if s['name'] == NAME)
        self.assertEqual((spec['url'], spec['fallback_url']), (PRIMARY, ALT))
        for error, fallback_error in ((None, None), (404, None), (410, None), (403, None), (503, None), (404, 503)):
            with self.subTest(error=error, fallback_error=fallback_error):
                calls = []

                def fetch(url):
                    calls.append(url)
                    if url == OTHER['url']:
                        return b'<rss><channel/></rss>'
                    failure = error if url == PRIMARY else fallback_error
                    if failure:
                        raise HTTPError(url, failure, 'fixture', None, None)
                    return RSS

                result = validate_snapshot(collect({'items': [OLD]}, [spec, OTHER], NOW, fetch=fetch, terms=[]))
                fallback_attempt = error in (404, 410)
                fallback_success = fallback_attempt and fallback_error is None
                self.assertEqual([u for u in calls if u != OTHER['url']], [PRIMARY, ALT] if fallback_attempt else [PRIMARY])
                self.assertEqual(OLD in result['items'], error is not None)
                self.assertEqual(result['sources'][NAME]['ok'], error is None or fallback_success)
                self.assertEqual(result['sources'][NAME].get('fallback', False), fallback_success)
                if fallback_success:
                    self.assertEqual(result['sources'][NAME]['primary_status'], error)
                self.assertEqual(result['publishers'][NAME]['errors'], int(error is not None))
