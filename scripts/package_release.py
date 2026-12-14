import hashlib
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = (
    '.dockerignore', '.env.example', '.gitattributes', '.gitignore', 'README.md', 'VERSION',
    'compose.yaml', 'compose.debug.yaml', 'compose.test.yaml',
)
DIRS = ('backend', 'frontend', 'infra', 'scripts')
EXCLUDED_DIRS = {
    '.git', '.agents', '.codex', '.aws', '.venv', 'venv', '.cache', '.pytest_cache', '.ruff_cache',
    '__pycache__', 'node_modules', 'dist', 'test-results', 'playwright-report', 'coverage',
    'backups', 'dumps', 'research', 'data', 'artifacts', 'tmp', 'secrets',
}
EXCLUDED_SUFFIXES = {
    '.zip', '.gz', '.tar', '.7z', '.pdf', '.docx', '.vpp', '.pt', '.pth', '.npz', '.npy', '.pkl', '.onnx',
    '.ckpt', '.safetensors', '.joblib', '.pickle', '.parquet', '.dump', '.sqlite', '.sqlite3',
    '.pem', '.key', '.pfx', '.p12', '.pyc', '.tsbuildinfo', '.log',
}
SIGNATURES = re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b')


def source(path: Path):
    relative = path.relative_to(ROOT)
    return (
        path.is_file() and not path.is_symlink() and not path.is_junction()
        and (
            relative.as_posix() in ROOT_FILES
            or (relative.parts[0] in DIRS and path.suffix.lower() != '.md')
        )
        and relative.as_posix() != 'scripts/generate_thesis_indexes.py'
        and not any(part in EXCLUDED_DIRS for part in relative.parts)
        and not any(parent.is_symlink() or parent.is_junction() for parent in path.parents if parent != ROOT)
        and (not path.name.startswith('.env') or path.name == '.env.example')
        and path.suffix.lower() not in EXCLUDED_SUFFIXES
        and not path.name.endswith(('.dump.sql', '.backup.sql', '.partial'))
        and path.name not in {'credentials.json', 'secrets.json', 'Thumbs.db', '.DS_Store'}
    )


def sha(raw: bytes):
    return hashlib.sha256(raw).hexdigest()


def package():
    paths = [ROOT / name for name in ROOT_FILES]
    paths += [p for directory in DIRS for p in (ROOT / directory).rglob('*') if source(p)]
    inputs = sorted(paths, key=lambda file: file.relative_to(ROOT).as_posix())
    active = ROOT / '.env'
    protected = [line.partition('=')[2].encode() for line in active.read_text().splitlines()
                 if re.match(r'^(MYSQL_ROOT_PASSWORD|MYSQL_MIGRATION_PASSWORD|DB_PASSWORD|SESSION_HMAC_KEY)=', line)] if active.is_file() else []
    output = ROOT / 'release'
    output.mkdir(exist_ok=True)
    version = (ROOT / 'VERSION').read_text().strip()
    stem = f'RetroRank-v{version}-source'
    manifest = {'software_version': version, 'research_release': '0.1.0', 'format': 'source-only',
                'distribution_status': 'owner approval required', 'files': {}}
    destination = output / (stem + '.zip')
    staging = output / (stem + '.zip.partial')
    with ZipFile(staging, 'w', compression=ZIP_DEFLATED, compresslevel=6) as archive:
        def add(name, value):
            entry = ZipInfo(name, date_time=(2026, 12, 2, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            archive.writestr(entry, value)

        for path in inputs:
            name = path.relative_to(ROOT).as_posix()
            if not source(path):
                raise ValueError(f'Unsafe package entry: {name}')
            raw = path.read_bytes()
            if SIGNATURES.search(raw) or any(len(key) > 15 and key in raw for key in protected):
                raise ValueError(f'Credential signature in {name}')
            manifest['files'][name] = {'bytes':len(raw), 'sha256':sha(raw)}
            add(name, raw)
        add('RELEASE_MANIFEST.json', json.dumps(manifest, indent=2).encode())
    with ZipFile(staging) as archive:
        assert archive.testzip() is None
        for name, entry in manifest['files'].items():
            assert sha(archive.read(name)) == entry['sha256']
    staging.replace(destination)
    with destination.open('rb') as file:
        digest = hashlib.file_digest(file, 'sha256').hexdigest()
    destination.with_suffix('.zip.sha256').write_text(f'{digest}  {destination.name}\n', encoding='ascii')
    detached = {**manifest, 'archive':destination.name, 'archive_sha256':digest,
                'archive_bytes':destination.stat().st_size}
    (output / 'RELEASE_MANIFEST.json').write_text(json.dumps(detached, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'archive':destination.name, 'sha256':digest, 'files':len(inputs) + 1,
                      'bytes':destination.stat().st_size}))


if __name__ == '__main__':
    package()
