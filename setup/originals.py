#!/usr/bin/env python3
"""The data needed to rebuild UHAI from scratch: layout, SHA-256 manifest, copy and verification.

Layout of the data directory (default data/originals, never tracked by Git):

    meteo/meteohub/   MeteoHub JSON Lines exports (SIR Toscana), one per month
    meteo/itis/       ITIS G. Galileo CSV export (comma separated)
    meteo/airqino/    AirQino instantaneous readings (CSV)
    meteo/skytel/     SkyTel Weather Underground exports, one per station (CSV)
    satellite/        SIGEO deliveries: Landsat, Sentinel-3 and Sentinel-2 catalogs and CSV/gzip files
    qgis/Arezzo/      QGIS project of the study area with its rasters and vectors
    reports/          model runs and thesis packs of the reference tag (copied into data/reports)

Commands (standard library only, any Python >= 3.9):

    verify    check that every file of setup/originals.sha256 exists with the same SHA-256
    assemble  copy the maintainer's sources into that layout and verify the copy
    manifest  write setup/originals.sha256 from the maintainer's sources (reference tag runs)
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'setup' / 'originals.sha256'
REFERENCE_TAG = '20261213'
IGNORED = {'.DS_Store', 'Thumbs.db', 'desktop.ini'}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def files_under(directory: Path, target: str):
    """(source, target-relative path) for every regular file of a directory tree."""
    if not directory.is_dir():
        raise SystemExit(f'missing directory: {directory}')
    for path in sorted(directory.rglob('*')):
        if path.is_file() and path.name not in IGNORED:
            yield path, f'{target}/{path.relative_to(directory).as_posix()}'


def plan(meteohub: Path, itis: Path, airqino: Path, skytel: Path, satellite: Path, project: Path, reports: Path):
    """Source file -> layout path. Only the files the importers and models read are selected."""
    monthly = sorted(p for p in meteohub.glob('data-??????-*.json') if p.name[5:11].isdigit())
    if len(monthly) != 10:
        raise SystemExit(f'expected 10 monthly MeteoHub exports in {meteohub}, found {len(monthly)}')
    items = [(p, f'meteo/meteohub/{p.name}') for p in monthly]
    items.append((itis, f'meteo/itis/{itis.name}'))
    items.append((airqino, f'meteo/airqino/{airqino.name}'))
    stations = sorted(skytel.glob('*_all_observations.csv'))
    if len(stations) != 2:
        raise SystemExit(f'expected 2 SkyTel exports in {skytel}, found {len(stations)}')
    items += [(p, f'meteo/skytel/{p.name}') for p in stations]
    items += list(files_under(satellite, 'satellite'))
    items += list(files_under(project, 'qgis/Arezzo'))
    runs = sorted(p for p in reports.iterdir() if p.is_dir() and p.name.endswith(f'-{REFERENCE_TAG}'))
    if not runs:
        raise SystemExit(f'no runs with tag {REFERENCE_TAG} in {reports}')
    for run in runs:
        items += list(files_under(run, f'reports/{run.name}'))
    for source, _ in items:
        if not source.is_file():
            raise SystemExit(f'missing file: {source}')
    return items


def read_manifest(path: Path) -> dict[str, str]:
    entries = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip() and not line.startswith('#'):
            sha, rel = line.split('  ', 1)
            entries[rel] = sha
    return entries


def verify(root: Path, manifest: Path) -> int:
    expected = read_manifest(manifest)
    problems = 0
    total = len(expected)
    for i, (rel, sha) in enumerate(sorted(expected.items()), 1):
        path = root / rel
        if not path.is_file():
            print(f'MISSING  {rel}', file=sys.stderr)
            problems += 1
        elif digest(path) != sha:
            print(f'CHANGED  {rel}', file=sys.stderr)
            problems += 1
        if i % 50 == 0 or i == total:
            print(f'verified {i}/{total} files', file=sys.stderr, flush=True)
    listed = set(expected)
    extra = [p for p in root.rglob('*') if p.is_file() and p.name not in IGNORED and not p.name.endswith('.partial')
             and p.relative_to(root).as_posix() not in listed]
    for p in extra[:20]:
        print(f'EXTRA    {p.relative_to(root).as_posix()} (not used)', file=sys.stderr)
    if problems:
        print(f'{problems} of {total} files are missing or different from {manifest.name}', file=sys.stderr)
        return 1
    print(f'all {total} files match {manifest.name}')
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    v = sub.add_parser('verify', help='check a data directory against the manifest')
    v.add_argument('--root', type=Path, default=ROOT / 'data' / 'originals')
    v.add_argument('--manifest', type=Path, default=MANIFEST)
    for name in ('assemble', 'manifest'):
        s = sub.add_parser(name, help=f'{name} from the maintainer sources')
        s.add_argument('--meteohub', type=Path, required=True, help='folder with the MeteoHub exports')
        s.add_argument('--itis', type=Path, required=True, help='ITIS CSV export (comma separated)')
        s.add_argument('--airqino', type=Path, required=True, help='AirQino instantaneous CSV')
        s.add_argument('--skytel', type=Path, required=True, help='folder with the two SkyTel exports')
        s.add_argument('--satellite', type=Path, required=True, help='folder of the SIGEO deliveries')
        s.add_argument('--project', type=Path, required=True, help='QGIS project folder of Arezzo')
        s.add_argument('--reports', type=Path, default=ROOT / 'data' / 'reports')
        if name == 'assemble':
            s.add_argument('--dest', type=Path, required=True, help='new data directory, e.g. on the USB stick')
            s.add_argument('--link', action='store_true',
                           help='symbolic links to the sources instead of copies (local data/originals)')
        else:
            s.add_argument('--output', type=Path, default=MANIFEST)
    args = parser.parse_args(argv)

    if args.command == 'verify':
        return verify(args.root, args.manifest)

    items = plan(args.meteohub, args.itis, args.airqino, args.skytel, args.satellite, args.project, args.reports)
    if args.command == 'manifest':
        lines = [f'# SHA-256 of the UHAI data directory (setup/originals.py); reference tag {REFERENCE_TAG}']
        for i, (source, rel) in enumerate(items, 1):
            lines.append(f'{digest(source)}  {rel}')
            if i % 50 == 0 or i == len(items):
                print(f'hashed {i}/{len(items)} files', file=sys.stderr, flush=True)
        args.output.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        print(f'{len(items)} files written to {args.output}')
        return 0

    for i, (source, rel) in enumerate(items, 1):
        target = args.dest / rel
        if target.exists():
            continue  # resumable; the verification below catches a different file
        target.parent.mkdir(parents=True, exist_ok=True)
        if args.link:
            target.symlink_to(source.resolve())
            continue
        partial = target.with_name(target.name + '.partial')
        shutil.copy2(source, partial)
        partial.replace(target)  # a file appears only once completely copied
        if i % 50 == 0 or i == len(items):
            print(f'copied {i}/{len(items)} files', file=sys.stderr, flush=True)
    return verify(args.dest, MANIFEST)


if __name__ == '__main__':
    sys.exit(main())
