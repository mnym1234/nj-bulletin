"""Validate and restore a backup to a separate file unless explicitly replaced."""
import argparse
from pathlib import Path

from collect import read_snapshot, write_json_atomic


def recover(backup, output, *, replace=False):
    if backup.resolve() == output.resolve():
        raise ValueError('Backup and recovery output must be different files')
    snapshot = read_snapshot(backup)
    write_json_atomic(output, snapshot, replace=replace)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup', type=Path, default=Path('news.backup.json'))
    parser.add_argument('--output', type=Path, default=Path('recovered-news.json'))
    parser.add_argument('--replace', action='store_true', help='Explicitly allow atomic replacement of an existing output')
    args = parser.parse_args()
    try:
        recover(args.backup, args.output, replace=args.replace)
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == '__main__':
    main()
