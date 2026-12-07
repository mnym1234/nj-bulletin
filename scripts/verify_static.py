"""Offline integrity and performance guardrails for the static PWA."""
import gzip
import json
import pathlib
import re
import sys
from urllib.parse import urlsplit

ROOT = pathlib.Path(__file__).resolve().parents[1]

def verify(root=ROOT):
    index = root/'index.html'
    manifest = json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    resources = [root/'index.html', root/'sw.js', root/'manifest.json']
    for icon in manifest['icons']:
        src = pathlib.PurePosixPath(icon['src'])
        assert not src.is_absolute() and '..' not in src.parts
        path = root/src
        assert path.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'), 'PWA icon format'
        resources.append(path)
    assert manifest['display'] == 'standalone'
    assert all(p.is_file() for p in resources)
    size = sum(len(gzip.compress(p.read_bytes())) for p in resources)
    assert size <= 75_000, f'Compressed PWA exceeds budget: {size} bytes'
    combined = index.read_text(encoding='utf-8') + (root/'sw.js').read_text(encoding='utf-8')
    assert not re.search(r'<script\b[^>]*\bsrc\s*=', combined, re.I), 'Unexpected remote JS dependency'
    assert not re.search(r'\b(?:eval|Function)\s*\(', combined), 'Dynamic execution is not expected'
    assert 'njbulletin-fav' in combined and 'serviceWorker' in combined, 'Regression in PWA or favorites'
    if (root/'health.html').exists():
        health = (root/'health.html').read_text(encoding='utf-8')
        assert 'health.json' in health and not re.search(r'\.innerHTML\s*=', health), 'Health rendering expects safe DOM construction'
        assert len(gzip.compress((root/'health.html').read_bytes())) <= 25_000
    for source in json.loads((root/'sources.json').read_text(encoding='utf-8')):
        uri = urlsplit(source['url'])
        assert uri.scheme == 'https' and uri.hostname and not (uri.username or uri.password)
    print(f'PASS: PWA assets, HTTPS feed URLs, no external JS, {size} compressed bytes')

if __name__ == '__main__':
    try:
        verify()
    except (AssertionError, ValueError, OSError) as exc:
        sys.exit(f'Static checks failed: {exc}')
