"""Import immutable host snapshots once, without replacing volume databases."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from database_lock import FileLock
from memory_graph import direct_query
from .bootstrap import atomic_json, canonical_agent


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def import_snapshots(seed, destination, per_agent=False):
    seed, destination = Path(seed), Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    manifest = seed/'manifest.json'
    expected = {r['database']:r for r in json.loads(manifest.read_text())['databases']} if manifest.exists() else {}
    receipts = []
    for source in sorted(seed.glob('*.rl')):
        if source.is_symlink() or not source.is_file():
            raise ValueError('Seed databases must be regular files')
        canonical_agent(source.stem)
        configured = os.environ.get('RELATE_TAP_VOLUME_AGENTS')
        if per_agent and configured and source.stem not in configured.split(','):
            raise ValueError('No destination volume configured for '+source.stem)
        target = destination / source.stem / source.name if per_agent else destination / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        # The lock lives on the destination volume, including in per-agent mode.
        with FileLock(target.parent / '.import.lock'):
            if target.exists():
                receipts.append({'database': source.name, 'state': 'existing_preserved'})
                continue
            with tempfile.TemporaryDirectory(dir=target.parent, prefix='.import-') as folder:
                staged = Path(folder) / source.name
                shutil.copyfile(source, staged)
                os.chmod(staged, 0o600)
                checksum = digest(staged)
                if checksum != digest(source) or (source.name in expected and checksum != expected[source.name]['sha256']):
                    raise ValueError('Seed checksum mismatch')
                counts = direct_query(staged, 'MATCH (n) RETURN count(n) AS nodes', {})
                with staged.open('rb') as file:
                    os.fsync(file.fileno())
                os.link(staged, target)
                # A seed is "verified" only when the manifest supplied a trusted hash
                # that matched; copy-fidelity alone cannot vouch for the source.
                verified = source.name in expected
                receipt = {'database': source.name, 'state': 'imported' if verified else 'imported_unverified',
                           'verified': verified, 'sha256': checksum, 'nodes': counts[0]['nodes']}
                atomic_json(target.parent/(source.stem+'.import.json'), receipt)
                receipts.append(receipt)
    return receipts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', default='/seed', type=Path)
    parser.add_argument('--destination', default='/agents', type=Path)
    parser.add_argument('--per-agent', action='store_true')
    args = parser.parse_args()
    print(json.dumps({'databases': import_snapshots(args.seed, args.destination, args.per_agent)}))


if __name__ == '__main__':
    main()
