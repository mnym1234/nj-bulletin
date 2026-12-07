"""Stage each collection in isolation and only promote a validated snapshot."""
import argparse
import datetime as dt
import pathlib
import subprocess
import sys
import tempfile
import json
import urllib.request

if __package__:
    from .health_report import payload
else:
    from health_report import payload

def atomic_copy(src, dst):
    with tempfile.NamedTemporaryFile(dir=dst.parent, prefix='.' + dst.name + '.', delete=False) as fp:
        tmp = pathlib.Path(fp.name)
        try:
            fp.write(src.read_bytes())
            fp.flush()
            tmp.replace(dst)
        finally:
            tmp.unlink(missing_ok=True)

def probe_production():
    url = 'https://njbulletin.netlify.app/'
    try:
        for _ in range(2):
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'NJ Bulletin health/1.0'})
                with urllib.request.urlopen(req, timeout=5) as response:
                    if response.geturl() == url and response.status == 200 and b'NJ Bulletin' in response.read(50_000):
                        return True
            except OSError:
                continue
    except ValueError:
        return False
    return False

def run(root, timeout=240, probe=probe_production):
    root = pathlib.Path(root).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        candidate, backup, attempt = [tmp/name for name in ('news.json','news.backup.json','attempt.json')]
        try:
            process = subprocess.run(
                [sys.executable, str(root/'collect.py'), '--previous', str(root/'news.json'),
                 '--output', str(candidate), '--backup', str(backup), '--health', str(attempt)],
                cwd=root, timeout=timeout, check=False)
            successful = process.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            successful = False
        now = dt.datetime.now(dt.timezone.utc)
        if successful:
            preflight = payload(candidate, attempt, root/'index.html', now, True)
            successful = all(preflight['checks'][key]['ok'] is True for key in ('data_integrity','payload_budget','freshness'))
        if successful:
            if backup.is_file():
                atomic_copy(backup, root/'news.backup.json')
            atomic_copy(candidate, root/'news.json')
        report = payload(root/'news.json', attempt, root/'index.html', now, successful, outcome=probe())
        file = tmp/'public-health.json'
        file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        atomic_copy(file, root/'health.json')
        print(f'Health: {report["status"]}; {report["active_sources"]} active publishers')
        return 0 if successful else 1

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=pathlib.Path, default=pathlib.Path('.'))
    raise SystemExit(run(parser.parse_args().root))
