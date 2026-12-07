import datetime as dt
import json
import unittest
from collections import Counter

from collect import COUNTIES, collect, registry

NOW = dt.datetime(2026, 12, 7, 18, tzinfo=dt.timezone.utc)
URL = 'https://example.gov/feed/'
SOURCE = {'name': 'Example municipality', 'scope': 'county', 'counties': ['Essex', 'Union'], 'url': URL}
RSS = b'''<rss version="2.0"><channel>
 <item><title>Road work &amp; public notices</title><link>/news/roads</link><pubDate>Mon, 07 Dec 2026 10:00:00 -0500</pubDate><description><![CDATA[<p>Useful information</p>]]></description></item>
 <item><title>Affordable housing assistance</title><link>https://example.gov/news/homes</link><pubDate>Sun, 06 Dec 2026 09:00:00 -0500</pubDate></item>
 <item><title>Old</title><link>https://example.gov/old</link><pubDate>Mon, 07 Sep 2026 10:00:00 -0500</pubDate></item>
 <item><title>Invalid</title><link>javascript:test</link><pubDate>Mon, 07 Dec 2026 10:00:00 -0500</pubDate></item>
 <item><title>Future</title><link>https://example.gov/future</link><pubDate>Fri, 25 Dec 2026 12:00:00 -0500</pubDate></item>
 <item><title>Broken date</title><link>https://example.gov/undated</link><pubDate>never</pubDate></item>
 </channel></rss>'''
LEGACY = {'id': 'old-entry', 'title': 'Existing record', 'source': 'NJEDA', 'url': 'https://www.njeda.gov/',
          'date': '2026-12-01', 'c': 2}
FED = {'title':'Housing assistance application', 'document_number':'D-123', 'html_url':'https://www.federalregister.gov/x',
       'publication_date':'2026-12-05', 'abstract': 'Example', 'type':'Notice'}

class CollectorTests(unittest.TestCase):
    def test_registry_distinct_and_all_counties(self):
        sources = registry()
        self.assertGreaterEqual(len(sources) + 1, 20)
        self.assertEqual(len({s['url'] for s in sources}), len(sources))
        self.assertEqual({c for s in sources for c in s.get('counties', [])}, COUNTIES)

    def test_county_filter_metadata_and_legacy_compatibility(self):
        result = collect({'items':[LEGACY]}, [SOURCE], NOW, lambda _: RSS, terms=[])
        self.assertEqual(result['publishers'][SOURCE['name']]['count'], 2)
        self.assertEqual(Counter(x['c'] for x in result['items']), {0:1, 1:1, 2:1})
        road = result['items'][0]
        self.assertEqual(road['url'], 'https://example.gov/news/roads')
        self.assertEqual(road['desc'], 'Useful information')
        self.assertEqual(road['counties'], ['Essex', 'Union'])
        self.assertEqual(road['scope'], 'county')
        self.assertEqual(result['items'][-1], LEGACY)

    def test_federal_kept_separate_and_deduplicated_count(self):
        result = collect({}, [], NOW, lambda _: json.dumps({'results':[FED]}).encode(), terms=['one','two'])
        self.assertEqual(result['publishers']['Federal Register']['count'],1)
        self.assertEqual(result['items'][0]['scope'],'federal')
        self.assertEqual(result['items'][0]['counties'],[])

    def test_partial_failure_preserves_existing_data(self):
        second = {**SOURCE, 'name':'Other', 'url':'https://other.gov/feed'}
        def fetch(url):
            if url == URL:
                raise TimeoutError('fixture outage')
            return RSS
        result = collect({'items':[LEGACY]}, [SOURCE, second], NOW, fetch, terms=[])
        self.assertFalse(result['sources'][SOURCE['name']]['ok'])
        self.assertTrue(result['sources'][second['name']]['ok'])
        self.assertIn(LEGACY, result['items'])

    def test_total_failure_does_not_yield_replacement(self):
        for bad in (b'<html>not a feed</html>', b'<rss><channel></channel></rss>',
                    b'<!DOCTYPE rss><rss><channel></channel></rss>'):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'preserved'):
                collect({}, [SOURCE], NOW, lambda _: bad, terms=[])

if __name__ == '__main__':
    unittest.main()
