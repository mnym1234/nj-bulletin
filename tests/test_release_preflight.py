import contextlib
import io
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.release_preflight import issues, main


class ReleasePreflightTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.backup = Path(area.name) / 'backup.json'
        self.backup.write_text('valid-looking local backup', encoding='utf-8')
        self.now = datetime(2026, 12, 7, 18, 30, tzinfo=timezone.utc)
        self.good = dict(plan='Free', remaining='60', observed_at=self.now.isoformat(),
                         verified_production_git_link=True, backup=self.backup, now=self.now)

    def check(self, **overrides):
        return issues(**{**self.good, **overrides})

    def test_go_at_exact_credit_and_time_limits(self):
        self.assertEqual(self.check(), [])
        self.assertEqual(self.check(observed_at=(self.now - timedelta(hours=24)).isoformat()), [])
        self.assertEqual(self.check(observed_at=(self.now + timedelta(minutes=5)).isoformat()), [])
        self.assertEqual(self.check(observed_at='2026-12-07T13:30:00-05:00'), [])

    def test_unknown_or_not_free_fails_closed(self):
        for plan in (None, '', 'unknown', 'Personal'):
            with self.subTest(plan=plan):
                self.assertTrue(any('Free' in x for x in self.check(plan=plan)))
        for value in (None, '', True, '-12', '60.1', 'unknown'):
            with self.subTest(value=value):
                self.assertTrue(any('tam sayı' in x for x in self.check(remaining=value)))

    def test_stale_and_future_fail_closed(self):
        self.assertTrue(any('24 saatten eski' in x for x in self.check(
            observed_at=(self.now - timedelta(hours=24, seconds=1)).isoformat())))
        self.assertTrue(any('ileride' in x for x in self.check(
            observed_at=(self.now + timedelta(minutes=5, seconds=1)).isoformat())))
        for bad in ('2026-12-07', '2026-12-07T18:30:00', 'unverified', None):
            self.assertTrue(any('ISO' in x for x in self.check(observed_at=bad)))

    def test_low_credits_unverified_link_and_invalid_backup_fail_closed(self):
        self.assertTrue(any('En az 60' in x for x in self.check(remaining='59')))
        self.assertTrue(any('Git' in x for x in self.check(verified_production_git_link=False)))
        self.assertTrue(any('yedek' in x for x in self.check(backup=None)))
        self.assertTrue(any('yedek' in x for x in self.check(backup=self.backup.parent)))
        self.backup.write_bytes(b'')
        self.assertTrue(any('yedek' in x for x in self.check()))

    def test_cli_reports_go_and_no_go_without_writes(self):
        values = ['--plan', 'Free', '--remaining', '60',
                  '--observed-at', datetime.now(timezone.utc).isoformat(),
                  '--verified-production-git-link', '--backup', str(self.backup)]
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(main(values), 0)
        self.assertIn('ÖN KONTROL GEÇTİ', stdout.getvalue())
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(main([]), 1)
        self.assertIn('YAYIN DURDURULDU', stderr.getvalue())
        self.assertEqual(self.backup.read_text(encoding='utf-8'), 'valid-looking local backup')


if __name__ == '__main__':
    unittest.main()
