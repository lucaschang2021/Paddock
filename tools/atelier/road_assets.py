"""Verify the ten CC0 road textures locally. Network access requires --fetch."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import re

HERE = Path(__file__).resolve().parent
INDEX = HERE/'road_assets.json'
ROAD = HERE.parents[1]/'Road'
# Pin the canonical JSON rather than the line endings of a Windows checkout.
FINGERPRINT = 'f183a26ed6242cc8bee27991e1c9e3434bd04f1315f43b65397b45997c046cee'


def digest(stream):
    h = sha256()
    for chunk in iter(lambda: stream.read(1 << 20), b''):
        h.update(chunk)
    return h.hexdigest()


def catalogue(raw=None):
    records = json.loads(INDEX.read_bytes() if raw is None else raw)
    payload = json.dumps(records, sort_keys=True, separators=(',', ':')).encode()
    if sha256(payload).hexdigest() != FINGERPRINT:
        raise ValueError('Road index differs from the ten approved Poly Haven files')
    for item in records:
        filename = item['file']
        if not (re.fullmatch(r'[a-z0-9_]+\.(jpg|hdr)', filename)
                and item['url'].startswith('https://dl.polyhaven.org/file/ph-assets/')
                and item['url'].endswith('/'+filename)):
            raise ValueError('Unexpected road asset')
    return records


def verify_asset(path, row):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != row['bytes']:
        raise ValueError(f'Missing or incomplete road asset {row["file"]}')
    with path.open('rb') as stream:
        if digest(stream) != row['sha256']:
            raise ValueError(f'Road SHA-256 mismatch for {row["file"]}')


def fetch_asset(root, row):
    from urllib.request import urlopen
    with TemporaryDirectory(dir=root) as tmp:
        output = Path(tmp)/row['file']
        with urlopen(row['url'], timeout=60) as response, output.open('xb') as out:
            if not response.geturl().startswith('https://'):
                raise ValueError('Insecure road asset redirect')
            size = 0
            for chunk in iter(lambda: response.read(1 << 20), b''):
                size += len(chunk)
                if size > row['bytes']:
                    raise ValueError(f'Oversized road asset {row["file"]}')
                out.write(chunk)
        verify_asset(output, row)
        output.replace(root/row['file'])


def verify(root, *, fetch=False):
    rows = catalogue()
    manifest = root/'surfaces.json'
    if manifest.is_symlink():
        raise ValueError('Road index cannot be a link')
    if manifest.exists():
        catalogue(manifest.read_bytes())
    elif not fetch:
        raise FileNotFoundError('Missing Road/surfaces.json')
    if fetch:
        root.mkdir(parents=True, exist_ok=True)
    for row in rows:
        file = root/row['file']
        if fetch and not file.exists() and not file.is_symlink():
            fetch_asset(root, row)
        verify_asset(file, row)
    if fetch and not manifest.exists():
        with manifest.open('xb') as out:
            out.write(INDEX.read_bytes())
    return ['surfaces.json', *(row['file'] for row in rows)]


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, nargs='?', default=ROAD)
    parser.add_argument('--fetch', action='store_true', help='Download missing files from the pinned HTTPS URLs')
    options = parser.parse_args()
    files = verify(options.folder, fetch=options.fetch)
    print(f'Verified {len(files)-1} road assets and surfaces.json')
