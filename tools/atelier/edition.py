"""Resource roots for the independent design and track studies."""
from pathlib import Path
import os

RESOURCES=Path(__file__).resolve().parents[2]/'Paddock'/'Resources'
SERIES=os.environ.get('ATELIER_SERIES','studio')
if SERIES not in ('studio','track'):
    raise ValueError('ATELIER_SERIES must be studio or track')
TRACK=SERIES=='track'
ASSETS=RESOURCES/'Track' if TRACK else RESOURCES
