"""Match the yellow-ID driver held in the gallery on both sides of the comparison.

The MCL40 test-day version wears a black identification strip.
Use the installed gallery's front studio, the actual alternative livery
and the same section replacement. Never recolour either photograph.
"""
from pathlib import Path
import os
import sys

import track_studio as studio
from forebody_installation import replace
import forebody_optic_bind as fit

CODES = ('MCL40',)


def exposure(root, work, code, packet, plate, device, width, spp, side):
    assert code in CODES
    args = sys.argv
    hdr = Path(os.environ['ATELIER_HDR']).resolve()
    assert hdr.is_file()
    try:
        sys.argv = ['study','--',str(root),str(work/'profile'),'--hdri',str(hdr),
                    '--cars',code,'--views','front','--width',str(width),
                    '--samples',str(spp),'--device',device,'--threads','5']
        opts = studio.arguments()
    finally:
        sys.argv = args
    scene = studio.setup(opts, code, 'front')
    digest = scene['Source model SHA-256']
    assert digest == studio.digest(root/(code+'.glb'))
    if side:
        assert plate['gallery'] == digest
        fit.attach(scene,packet,replace,{})
        measured = fit.inspect(scene,packet)
        for k in ('print','carbon','panel','sides','width','ends'):
            assert measured[k] == plate['section'][k], (code,k)
    else:
        plate['gallery'] = digest
    return scene
