"""Shared controls for viewing real Cycles frames on the same subject."""
from base64 import b64encode
import json
from pathlib import Path

FINISHES = ('高光清漆','丝缎哑光','金属银粉','珍珠釉','双色变色漆','液态铬')
KEYS = ('enamel','satin','metal','pearl','flip','chrome')
ROOT = Path(__file__).resolve().parent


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
