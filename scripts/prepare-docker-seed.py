#!/usr/bin/env python3
"""Create consistent migration snapshots. Original .rl files are never moved/deleted."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database_lock import DatabaseLock
from memory_graph import RELATE, direct_query
from relate_tap.bootstrap import atomic_json, canonical_agent
from relate_tap.volume_init import digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path.home()/'.relate-tap/databases')
    parser.add_argument('--destination', type=Path, default=Path(__file__).resolve().parents[1]/'docker/seed')
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    receipts = []
    for source in sorted(args.source.glob('*.rl')):
        if not source.is_file() or source.is_symlink():
            raise ValueError('Source must be a regular .rl file')
        canonical_agent(source.stem)
        target = args.destination/source.name
        if target.exists():
            raise ValueError('Snapshot already exists; use a fresh destination: '+str(target))
        with tempfile.TemporaryDirectory(dir=args.destination) as folder:
            staged = Path(folder)/source.name
            with DatabaseLock(source):
                subprocess.run([RELATE,'clone',str(source),str(staged)],check=True,capture_output=True,timeout=120)
                counts = direct_query(staged,'MATCH (n) RETURN count(n) AS nodes',{})
            staged.chmod(0o600)
            staged.rename(target)
        receipts.append({'database':source.name,'sha256':digest(target),'nodes':counts[0]['nodes']})
    atomic_json(args.destination/'manifest.json', {'databases':receipts})
    print(json.dumps({'snapshots':receipts,'originals':'preserved'}))


if __name__=='__main__':
    main()
