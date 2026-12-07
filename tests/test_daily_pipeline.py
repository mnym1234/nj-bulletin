import datetime as dt
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import run_daily

class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=pathlib.Path(tmp.name)
        self.updated=dt.datetime.now(dt.timezone.utc).isoformat()
        self.old={'updated':self.updated,'items':[self.item('old')]}
        self.news=self.root/'news.json'
        self.backup=self.root/'news.backup.json'
        self.news.write_text(json.dumps(self.old))
        self.backup.write_text('older valid file in fixture')
        (self.root/'index.html').write_text('<p>test fixture</p>')

    def item(self, ident):
        return {'id':ident,'title':ident,'source':'Example','c':1,'url':'https://example.gov/'+ident,'date':'2026-12-07'}

    def simulate(self, code, candidate=None):
        def launch(args, **kwargs):
            pathlib.Path(args[args.index('--output')+1]).write_text(json.dumps(candidate))
            pathlib.Path(args[args.index('--backup')+1]).write_text(json.dumps(self.old))
            pathlib.Path(args[args.index('--health')+1]).write_text(json.dumps({'publishers':{'Example':{'ok':not code,'count':1}}}))
            return subprocess.CompletedProcess(args,code)
        with patch.object(run_daily.subprocess,'run',side_effect=launch):
            return run_daily.run(self.root, probe=lambda: True)

    def test_all_sources_failed(self):
        self.assertEqual(self.simulate(1),1)
        self.assertEqual(json.loads(self.news.read_text()),self.old)
        self.assertEqual(self.backup.read_text(),'older valid file in fixture')
        self.assertEqual(json.loads((self.root/'health.json').read_text())['status'],'degraded')

    def test_successful_exit_with_bad_data_never_promotes(self):
        self.assertEqual(self.simulate(0,{'updated':self.updated,'items':[]}),1)
        self.assertEqual(json.loads(self.news.read_text()),self.old)
        self.assertEqual(self.backup.read_text(),'older valid file in fixture')

    def test_valid_update_promotes_and_retains_previous(self):
        new={'updated':self.updated,'items':[self.item('new')]}
        self.assertEqual(self.simulate(0,new),0)
        self.assertEqual(json.loads(self.news.read_text()),new)
        self.assertEqual(json.loads(self.backup.read_text()),self.old)

if __name__ == '__main__':
    unittest.main()
