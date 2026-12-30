"""Endplate stocks, one deployment for both reading directions.

Coordinates are in the car frame, x aft, h up. Values in millimetres
and linear BSDF controls are separate so the pigment can be registered
without altering the clearcoat or shifting the aerodynamic profile.
"""
from pathlib import Path
import hashlib
import json

HERE = Path(__file__).resolve().parent
# x, height, developed width and height, then roughness, specular
# level, clearcoat coverage, clearcoat roughness, metallic fraction.
PANELS = {
    'W17':     ((-2486, 239, 730, 426), (.311, .136, .056, .155, .042)),
    'SF-26':   ((-2434, 249, 615, 362), (.335, .122, .052, .151, .038)),
    'MCL40':   ((-2322, 252, 702, 398), (.347, .192, .078, .183, .061)),
    'RB22':    ((-2406, 251, 655, 385), (.298, .245, .146, .146, .051)),
    'AMR26':   ((-2400, 243, 646, 398), (.246, .223, .242, .130, .632)),
    'A526':    ((-2453, 227, 612, 421), (.283, .225, .190, .153, .224)),
    'FW48':    ((-2428, 247, 656, 345), (.246, .184, .092, .162, .049)),
    'VCARB-03':((-2425, 249, 603, 360), (.304, .182, .135, .185, .086)),
    'VF-26':   ((-2450, 260, 616, 342), (.289, .195, .158, .155, .074)),
    'R26':     ((-2421, 264, 633, 402), (.337, .109, .046, .157, .025)),
    'MAC-26':  ((-2310, 271, 520, 360), (.258, .187, .117, .108, .071)),
}
SECOND = {'W17': (200, (-2506, 238, 811, 417))}
# Exposed moulded tops are a little glossier than the fabric returns.
# The third value is coating weight, not the metallic reflection of bare metal.
# Narrow reflective line above the bottom return. The atlas holds the
# original two-sided footprint in mid grey, not the colour of the foil.
STRIP = ('a8a6a2', (.281, .278, .154, .188, .292))

SHELF = {
    'FW48': ('0c101b', (.212, .310, .233, .125, .097)),
    'AMR26': ('071616', (.251, .282, .236, .121, .082)),
    'A526': ('121122', (.289, .225, .125, .162, .093)),
    'VF-26': ('111219', (.229, .293, .208, .141, .091)),
    'R26': ('0b0e14', (.404, .103, .018, .274, .041)),
    'MAC-26': ('10131a', (.346, .105, .041, .214, .054)),
    'MCL40': ('111016', (.254, .229, .125, .142, .095))
}
OVERPRINT = (.374, .189, .082, .213, .027)
BARE = (.322, .152, .075, .174, .047)
# Deliberately different pigments for the eleven panels. Transfer paper
# in the mask remains neutral even on a satin carbon ground.
GROUND = {
    'W17': ('090a11', '101116'), 'SF-26': ('080911', '101116'),
    'MCL40': ('ff6102', 'ff6600'), 'RB22': ('0e1946', '101831'),
    'AMR26': ('005143', '005950'), 'A526': ('ef6eb1', 'ef7db2'),
    'FW48': ('0b0b10', '101116'), 'VCARB-03': ('e4e8f4', 'f9f9f6'),
    'VF-26': ('efebeb', 'f9f9f6'), 'R26': ('090b12', '101116'),
    'MAC-26': ('0b0d13', '101116')
}
# Band on the AMR26. The roll-over terminates on raw carbon at the
# top shoulder. A thin dark edge is also visible on the two coloured fins.
BORDER = {
    'AMR26': ((-2659,168),(-2641,211),(-2602,252),(-2554,281),(-2491,309),
              (-2417,332),(-2350,343),(-2166,343)),
    'A526': ((-2671,154),(-2642,193),(-2601,217),(-2542,245),(-2466,277),
             (-2390,300),(-2321,312),(-2129,316)),
    'MCL40': ((-2558,198),(-2466,273),(-2361,327),(-2280,351),(-2148,352),(-2063,336))
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stock(root, code):
    return root/(code+'-WingPrint.png')


def make(root):
    """Expose each die directly from the sealed mobile sheet, at 1:1."""
    from PIL import Image
    plates = HERE.parents[1]/'Paddock/Resources/Track'
    report = json.loads((root/'Checks/DrivePigments.json').read_bytes())
    for code in PANELS:
        sheet = plates/(code+'.png')
        assert digest(sheet) == report['cars'][code]['file']
        mark = stock(root, code)
        assert not mark.is_symlink() and mark.resolve() == mark
        with Image.open(sheet) as src:
            assert src.size == (4096, 3072)
            layer = Image.new('RGB', (1312, 360))
            for j, x in enumerate((2072, 2736)):
                layer.paste(src.crop((x, 2280, x+656, 2640)).convert('RGB'), (656*j, 0))
        if not mark.exists():
            with mark.open('xb') as f:
                layer.save(f, format='PNG', compress_level=9)
        with Image.open(mark) as check:
            assert check.size == layer.size and check.tobytes() == layer.tobytes()
        print(code, digest(mark), mark.stat().st_size, flush=True)


if __name__ == '__main__':
    import sys
    make(Path(sys.argv[1]))
