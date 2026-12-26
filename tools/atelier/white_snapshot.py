"""Verify the frozen Atelier edition or recover one approved original.

By default this command is strictly read-only. No user scene is ever
restored implicitly. --restore must name a file in the manifest and
--replace-sha must match the *current* file. Run with closed projects.
"""
from pathlib import Path
from hashlib import sha256
from argparse import ArgumentParser
import os
import json


def digest(p):
    h=sha256()
    with p.open('rb') as f:
        for part in iter(lambda:f.read(1024*1024),b''):h.update(part)
    return h.hexdigest().lower()


def safe(folder,part):
    path=folder/part
    if path.resolve().is_relative_to(folder.resolve()) and path.resolve()==path.absolute():
        if path.is_file() and not path.is_symlink():return path
    raise ValueError(path)


def run(options):
    frozen=options.baseline.resolve(strict=True)
    data=json.loads((frozen/'manifest.json').read_text(encoding='utf-8-sig'))
    grid=Path(data['root']).resolve(strict=True)
    files={}
    for r in data['blends']:
        part=r['file'].replace(chr(92),'/')
        path=safe(frozen if r['frozen'] else grid,part)
        if digest(path)!=r['sha256'].lower():raise ValueError('Changed original '+part)
        if r['frozen']:
            if not part.startswith('Track/') or not part.endswith('.blend'):raise ValueError(part)
            files[part]=path
    original_count=len(files)
    white=frozen/'White'
    # Independently editable clay scenes were introduced after the survey.
    # Only allow the registered chassis stems. Transient handovers do not
    # become restoration targets by virtue of being in the same directory.
    if (white/'registry.json').is_file():
        import re
        pairs=json.loads(safe(frozen,'White/registry.json').read_text(encoding='utf-8-sig'))
        if len(pairs)!=11:raise ValueError('Incomplete white registry')
        for stem,record in pairs.items():
            if not re.fullmatch('[A-Z0-9-]{2,16}',stem):raise ValueError(stem)
            item='White/'+stem
            project=safe(frozen,item+'.blend')
            registered=safe(frozen,item+'.sha256').read_text('ascii').strip().lower()
            if registered!=record.lower() or digest(project)!=registered:
                raise ValueError('White snapshot digest mismatch: '+stem)
            files['Track/'+item+'.blend']=project
    for r in data['source']:
        if digest(safe(frozen/'Source',r['name']))!=r['sha256'].lower():raise ValueError(r['name'])
    print('Verified',len(data['blends']),'originals,',original_count,'protected scenes,',len(files)-original_count,'white baselines,',
          len(data['source']),'source hashes')
    if not options.restore:return
    key=options.restore.replace(chr(92),'/')
    if key not in files:raise ValueError('Not a registered Track project')
    previous=files[key]
    target=safe(grid,key)
    if previous.samefile(target):return
    if not options.replace_sha or digest(target)!=options.replace_sha.lower():
        raise ValueError('Refusing to replace a different revision')
    recovery=target.with_suffix('.restore.blend')
    os.link(previous,recovery)
    try:os.replace(recovery,target)
    finally:
        if recovery.is_file() and recovery.samefile(previous):recovery.unlink()
    print('Restored',target,digest(target))


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('baseline',type=Path)
    cli.add_argument('--restore')
    cli.add_argument('--replace-sha')
    run(cli.parse_args())
