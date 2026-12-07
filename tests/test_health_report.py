import datetime as dt
import json
import pathlib
import tempfile
import unittest

from scripts.health_report import payload

class HealthTests(unittest.TestCase):
    def setUp(self):
        self.work=tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.p=pathlib.Path(self.work.name)
        self.now=dt.datetime(2026,12,7,18,tzinfo=dt.timezone.utc)
        self.news={'updated':self.now.isoformat(),'items':[{'title':'Useful notice','source':'Example','date':'2026-12-07','id':'1','c':1,'url':'https://example.gov/n'}]}
        self.attempt={'publishers':{'Example':{'ok':True,'count':1,'errors':0}}}
        (self.p/'index.html').write_text('<p>Test</p>')

    def report(self, ok=True):
        (self.p/'news.json').write_text(json.dumps(self.news))
        (self.p/'report.json').write_text(json.dumps(self.attempt))
        return payload(self.p/'news.json',self.p/'report.json',self.p/'index.html',self.now,ok)

    def test_healthy(self):
        health=self.report()
        self.assertEqual(health['status'],'healthy')
        self.assertEqual(health['active_sources'],1)

    def test_partial_error_is_sanitized(self):
        self.attempt['publishers']['Other']={'ok':False,'error':'PRIVATE:/tmp/token'}
        health=self.report()
        self.assertEqual(health['status'],'degraded')
        self.assertNotIn('PRIVATE',json.dumps(health))
        self.assertFalse(health['sources']['Other']['ok'])

    def test_total_failure_retains_latest_timestamp_and_marks_degraded(self):
        self.attempt={}
        health=self.report(False)
        self.assertEqual(health['status'],'degraded')
        self.assertEqual(health['last_successful_update'],self.news['updated'])
        self.assertEqual(health['active_sources'],0)
    
    def test_stale_or_malformed(self):
        self.news['updated']=(self.now-dt.timedelta(hours=48)).isoformat()
        self.assertEqual(self.report()['status'],'degraded')
        self.news['items']*=2
        self.assertEqual(self.report()['status'],'unavailable')

if __name__ == '__main__':
    unittest.main()
