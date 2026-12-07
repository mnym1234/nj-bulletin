"""Offline, fail-closed gate before a single Netlify production deployment."""
import argparse
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PRODUCTION_CREDITS = 15
RESERVE_CREDITS = 45
MAX_AGE = timedelta(hours=24)
FUTURE_TOLERANCE = timedelta(minutes=5)


def issues(*, plan, remaining, observed_at, verified_production_git_link, backup, now=None):
    if now is None:
        now = datetime.now(timezone.utc)
    reasons = []
    if not isinstance(plan, str) or plan.strip().casefold() != 'free':
        reasons.append('Netlify Free planı doğrulanmadı.')
    if type(remaining) is str and re.fullmatch(r'[0-9]{1,12}', remaining):
        remaining = int(remaining)
    if type(remaining) is not int or remaining < 0:
        reasons.append('Kalan kredi, negatif olmayan bir tam sayı olarak doğrulanmalı.')
    elif remaining < PRODUCTION_CREDITS + RESERVE_CREDITS:
        reasons.append('En az 60 kredi gerekli: tek yayın için 15, rezerv için 45.')
    try:
        seen = datetime.fromisoformat(observed_at)
        if seen.utcoffset() is None:
            raise ValueError('Timezone required')
        if seen - now > FUTURE_TOLERANCE:
            reasons.append('Kredi gözlem zamanı 5 dakikadan fazla ileride.')
        elif now - seen > MAX_AGE:
            reasons.append('Kredi gözlemi 24 saatten eski; yeni bir kontrol gerekli.')
    except (TypeError, ValueError, OverflowError):
        reasons.append('Kredi gözlem zamanı saat dilimi içeren ISO biçiminde gerekli.')
    if verified_production_git_link is not True:
        reasons.append('Netlify üretim Git deposu ve dal bağlantısı doğrulanmadı.')
    has_backup = False
    if backup is not None:
        try:
            path = Path(backup)
            if path.is_file() and not path.is_symlink():
                with path.open('rb') as handle:
                    has_backup = bool(handle.read(1))
        except (OSError, TypeError, ValueError):
            pass
    if not has_backup:
        reasons.append('Okunabilir, boş olmayan yerel yedek dosyası gerekli.')
    return reasons


def main(argv=None):
    parser = argparse.ArgumentParser(description='Tek bir Netlify üretim yayını için yerel ön kontrol. Yayın yapmaz.')
    parser.add_argument('--plan', help='Netlify panelinde görülen plan: Free')
    parser.add_argument('--remaining', help='Netlify panelinde görülen kalan kredi')
    parser.add_argument('--observed-at', help='Kredi gözlem zamanı; saat dilimi içeren ISO 8601')
    parser.add_argument('--verified-production-git-link', action='store_true',
                        help='Doğru üretim deposu/dalı Netlify üzerinden bağımsız doğrulandıysa ver')
    parser.add_argument('--backup', type=Path, help='Okunabilir, boş olmayan yerel yedek dosyası')
    args = parser.parse_args(argv)
    reasons = issues(**vars(args))
    if reasons:
        for reason in reasons:
            print(f'YAYIN DURDURULDU: {reason}', file=sys.stderr)
        return 1
    print('ÖN KONTROL GEÇTİ: Tek yayın için kota ve yerel yedek eşiği uygun; otomatik yayın yapılmadı.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
