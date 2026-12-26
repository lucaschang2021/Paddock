"""Shared controls for viewing real Cycles frames on the same subject."""
from base64 import b64encode
import json
from pathlib import Path

FINISHES = ('高光清漆','丝缎哑光','金属银粉','珍珠釉','双色变色漆','液态铬')
KEYS = ('enamel','satin','metal','pearl','flip','chrome')
ROOT = Path(__file__).resolve().parent


def insert_film(template, folder, embedded=False, track=False):
    path=folder/'W17-motion.mp4'
    if not (any(folder.glob('*-light.mp4')) if track else path.is_file()):
        return template
    css,player=(ROOT/'motion.html').read_text(encoding='utf-8').split('<!-- player -->')
    icon='<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M6 3.5v17L21 12Z"/></svg>'
    if embedded:
        # Keep the film bank out of the startup JSON. Only the selected
        # light pass is assigned to a decoder when the user asks to play.
        strips=[]
        for movie in sorted(folder.glob('*-light.mp4')):
            key=movie.stem.removesuffix('-light')
            if not key.replace('-','').isalnum():
                raise ValueError(movie)
            if track:
                # Large desktop proofs remain at their original resolution.
                # Read the selected local clip only when play is requested.
                strips.append(f'<script type="application/octet-stream" id="sweep-{key}" '
                              f'data-file="Track/Sweeps/{key}.mp4"></script>')
                continue
            strips.append(f'<script type="application/octet-stream" id="sweep-{key}">'+
                          b64encode(movie.read_bytes()).decode()+'</script>')
        template=template.replace('</head>',''.join(strips)+'</head>',1)
        src='' if track else 'data:video/mp4;base64,'+b64encode(path.read_bytes()).decode()
        button='<button class="round" id="playMotion" aria-haspopup="dialog" aria-label="光追短片" title="光追短片">'+icon+'</button>'
        marker='<button class="round" id="magnify"'
        download=''
    else:
        src='Studio/'+path.name
        button=('<div><button class="watch" id="playMotion" aria-haspopup="dialog">'+icon+
                '光追短片<span class="duration">00:08</span></button></div>')
        marker='<div class="thumbs"'
        download='<a href="'+src+'" download>下载 MP4</a>'
    assert marker in template
    if track:
        player=player.replace(' src="__FILM__"','').replace('W17 光追短片','赛道版检漆短片')
    player=player.replace('__DOWNLOAD__',download).replace('__FILM__',src)
    return (template.replace(marker,button+marker,1).replace('</head>',css+'</head>',1)
            .replace('</body>',player+'</body>',1))


def insert_comparison(template, bundle=None):
    if bundle:
        files = [bundle/f'Finish-{key}.jpg' for key in KEYS]
        if not all(f.is_file() for f in files):
            return template.replace('__COMPARISON__','')
        sources = ['data:image/jpeg;base64,'+b64encode(f.read_bytes()).decode() for f in files]
    else:
        sources = ['Finishes/'+key+'.png' for key in KEYS]
    rows = list(zip(FINISHES,sources))
    snippet = (ROOT/'comparison.html').read_text(encoding='utf-8')
    css,markup = snippet.split('<!-- markup -->')
    markup = markup.replace('__COATS__',json.dumps(rows,ensure_ascii=False,separators=(',',':')))
    return template.replace('</head>',css+'</head>',1).replace('__COMPARISON__',markup)
