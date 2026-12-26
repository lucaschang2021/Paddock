"""Spectral response of the grouped return lights in the side-camera rig."""
import json
import math
from pathlib import Path

FAMILIES={
    'wall':('Pit wall','Blue wall','Grandstand'),
    'sky':('Sunlit sky','Cloud line','Sky strip'),
    'apron':('Apron return','Pit apron','Distant shed'),
}

# Intensity multipliers in RETURN_NAMES order and three RGB reflectances.
# Neither paint textures nor surface normals depend on this table.
RETURNS={
    'W17':([1.47262,0.5825,1.10372,3.65295,0.5292,2.936,0.57172,2.42583,0.26328,2.0394,2.06865,0.59182,0.74649],
        {'wall':[1.2647,1.02356,1.32909],'sky':[0.7842,0.98336,1.43825],'apron':[1.02203,1.00193,1.00581]}),
    'SF-26':([1.58586,0.68299,1.42717,0.26378,0.32675,0.10932,0.36841,0.15691,1.56156,0.18996,0.21004,0.46337,0.42144],
        {'wall':[0.60261,0.963,1.6669],'sky':[0.97968,0.99808,0.98519],'apron':[0.68454,0.97333,1.62946]}),
    'MCL40':([1.50629,1.21408,0.99278,0.74366,0.32466,0.95402,1.15404,0.90687,1.47335,0.27394,0.77191,1.27632,0.61344],
        {'wall':[1.22927,1.02356,1.65382],'sky':[0.94143,0.99485,1.00041],'apron':[1.38665,1.02413,0.6881]}),
    'RB22':([1.08249,2.26101,0.52195,1.59843,0.85638,1.17763,0.92834,0.66615,0.41858,0.68752,1.72768,0.71405,0.61883],
        {'wall':[1.33686,1.02356,0.86733],'sky':[1.25173,1.02073,1.12176],'apron':[0.67007,0.97324,1.90461]}),
    'AMR26':([0.34959,2.17782,1.03051,3.00004,2.25471,0.24288,0.7928,0.6179,0.60486,0.13589,1.39089,0.48273,1.56249],
        {'wall':[0.98518,1.00115,1.2437],'sky':[0.85362,0.98712,1.05466],'apron':[0.97083,0.99714,0.97143]}),
    'A526':([1.27452,0.35945,3.83706,0.79973,1.33106,2.1011,0.99308,2.08151,0.93583,0.7459,0.64984,0.76613,0.86058],
        {'wall':[1.12809,1.01583,1.62062],'sky':[1.18284,1.01391,0.94995],'apron':[0.66971,0.97319,1.90514]}),
    'FW48':([0.67939,0.82145,2.77786,3.72828,2.35251,0.34619,1,0.35884,0.89851,0.40903,1.04511,0.36398,0.41939],
        {'wall':[1.30569,1.02356,1.03989],'sky':[1.21204,1.01447,0.82716],'apron':[0.74582,0.98161,1.80338]}),
    'VCARB-03':([0.72106,3.98,0.89516,1.64736,3.98,0.44366,0.1967,0.92856,0.64079,0.55062,3.97989,0.15466,0.89248],
        {'wall':[0.58869,0.96501,2.40715],'sky':[1.32896,1.02073,0.70776],'apron':[0.66975,0.9732,1.90472]}),
    'VF-26':([1.12604,0.88903,0.5081,1.22349,0.4755,2.64866,0.42425,0.94177,0.45684,0.68177,0.38059,0.87837,0.61653],
        {'wall':[0.59026,0.963,1.95586],'sky':[0.7802,0.98296,1.44199],'apron':[0.97498,0.99626,0.86811]}),
    'R26':([0.48075,1.02576,1.13043,0.2142,2.0078,0.7493,1.59266,1.56953,0.96636,0.86982,1.64426,2.77546,0.47897],
        {'wall':[1.32181,1.02356,0.94626],'sky':[1.20236,1.0157,0.98107],'apron':[0.81063,0.98818,1.72834]}),
    'MAC-26':([0.8561,3.83706,0.45886,1.64541,1.07856,2.70387,0.71024,1.35187,0.26425,0.88987,0.97016,1.11029,0.61363],
        {'wall':[0.84915,0.98764,1.15195],'sky':[1.12208,1.01036,1.04021],'apron':[0.98943,0.99863,0.95992]}),
}


def recipe(code,source,trial,names):
    if trial is not None:
        data=json.loads((Path(trial)/(code+'-returns.json')).read_bytes())
        if data['code']!=code or data['model']!=source:raise ValueError('Unmatched light measurement '+code)
        strength=[data['fixtureAdjustments'].get(k,1.) for k in names]
        spectra=data['tints']
    elif code in RETURNS:
        strength,spectra=RETURNS[code]
    else:
        return None
    values=[*strength,*(v for band in spectra.values() for v in band)]
    if len(strength)!=len(names) or set(spectra)!=set(FAMILIES) or any(
            len(band)!=3 for band in spectra.values()) or any(not math.isfinite(t) or t<=0. or t>4. for t in values):
        raise ValueError(('light schedule',code))
    return dict(power=list(strength),tint={k:list(v) for k,v in spectra.items()})


def spectrum(light,name,schedule):
    if not schedule:return
    for key,family in FAMILIES.items():
        if name in family:
            rgb=[a*b for a,b in zip(light.color,schedule['tint'][key])]
            peak=max(rgb)
            # Cycles multiplies power by the emitter's linear colour.
            light.energy*=peak
            light.color=tuple(v/peak for v in rgb)
            break
