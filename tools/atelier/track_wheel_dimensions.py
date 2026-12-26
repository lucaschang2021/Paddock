"""Recover measured rim sections and camber from the actual track assemblies.

Inputs are the common assembly and the individual constructor parts in the
car datum. The web and external-disc shape are reconstructed visually. This
script checks the cited dimensional subset, not eligibility under Article C10.
"""
from argparse import ArgumentParser
import json
import math
from pathlib import Path
import numpy as np

from assembly import shared, specific
from edition import TRACK
from geometry import periodic, sample, turn_hub
from grid import GRID
from track_wheels import WHEEL_DETAIL


SOURCE='https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf#page=111'
TYRE_SOURCE='https://www.motorsport-magazin.com/formel1/news-296864-formel-1-saison-2026-so-kontert-pirelli-auf-deformierte-regenreifen-und-intermediates/'


def section(assembly,group):
    rear=group>=10
    side=1 if group%2 else -1
    sleeve=next(p for p in assembly if p.group==group and p.name=='Rim barrel')
    slick=next(p for p in assembly if p.group==group and p.name=='Slick')
    assert slick.kind=='tyre'
    x,y,z,sign,profile,n,smooth=sleeve.data
    assert side==sign and smooth
    # Use the B-spline itself. The polygon connecting its controls is not
    # an accurate representation of a rolled flange or the well.
    meridian=periodic(len(profile),128)[0]@profile
    lip_diameter=2*meridian[:,0].max()
    assert abs(lip_diameter-496.)<.05
    overall=np.ptp(meridian[:,1])
    assert abs(overall-(420.3 if rear else 334.))<.1
    # Recover the two flat tyre seat diameters. The vertical steps start
    # a few millimetres before the fillets of the rolled flange.
    for k in (10,20):
        seat=meridian[k*128:(k+1)*128:8,0]*2
        assert all((seat>462.5)&(seat<463.))
    seat_diameter=2*meridian[10*128,0]
    # Axial face datums are identified at their tangent poles.
    inside,outside=sorted(profile[profile[:,0]==246.,1])
    thickness=[inside-meridian[:,1].min(),meridian[:,1].max()-outside]
    assert np.allclose(thickness,[10.5,8.5],atol=.05)
    mount=outside-inside
    assert abs(mount-(401.3 if rear else 315.))<.02
    tyre=sample(slick)[0]
    q=turn_hub(tyre,y,z,-sleeve.camber)
    crown=np.hypot(q[...,0]-x,q[...,1]-y)
    diameter=2*crown[:,crown.shape[1]//4].max()
    assert abs(diameter-(710. if rear else 705.))<.07,diameter
    contact=tyre[tyre[:,:,1]<.1]
    assert len(contact)>=5 and tyre[...,1].min()>=-1.e-6
    assert np.ptp(contact[:,0])>45 and np.ptp(contact[:,2])>80,contact.shape
    extents=np.ptp(contact,axis=0)
    return {'group':group,'axle':'rear' if rear else 'front','outboardSign':side,
            'seatDiameter':round(float(seat_diameter),4),
            'lipDiameter':round(float(lip_diameter),4),
            'rimWidth':round(float(overall),4),'seatWidth':round(float(mount),4),
            'flangeStations':[round(float(i),3) for i in thickness],
            'camberDegrees':round(math.degrees(sleeve.camber)*side,3),
            'tyreFreeDiameter':round(float(diameter),4),
            'groundPatchBounds':[round(float(extents[i]),2) for i in (0,2)]}


def inspect():
    assert TRACK,'Use ATELIER_SERIES=track'
    common=shared()
    rolling=[section(common,g) for g in range(8,12)]
    profiles=[]
    for car in GRID:
        parts=specific(car)
        rib_count=WHEEL_DETAIL[car.id][4]
        for group in range(8,12):
            group_parts=[p.name for p in parts if p.group==group]
            assert group_parts.count('Drive lobe')==12
            assert group_parts.count('Lock witness')==1
            assert group_parts.count('Forged web rib')==rib_count
        # The load-bearing web beneath the ribs is a single solid of
        # revolution with a continuous back face across the central well.
        sleeve=next(p for p in common if p.name=='Rim barrel')
        contour=periodic(len(sleeve.data[4]),128)[0]@sleeve.data[4]
        p=np.roll(contour,1,axis=0)
        clearance=[]
        for r in range(54,210):
            q=(contour[:,0]>r)!=(p[:,0]>r)
            a,b=contour[q],p[q]
            z=a[:,1]+(r-a[:,0])*(b[:,1]-a[:,1])/(b[:,0]-a[:,0])
            assert len(z)>=2 and np.ptp(z)>2.5
            clearance.append(np.ptp(z))
        covers=[p for p in parts if p.name=='Outboard disc']
        assert {p.group for p in covers}==set(range(8,12)) and len(covers)==4
        for disc in covers:
            assert disc.kind=='lathe' and disc.material==4
            path=periodic(len(disc.data[4]),64)[0]@disc.data[4]
            assert 133.<path[:,0].min()<154. and path[:,0].max()>215
            # Sample in the local wheel plane. The web and disc have a
            # small intentional overlap where the outer lip is secured.
            x,y,z,_,_,_,_=disc.data
            pt=turn_hub(sample(disc)[0],y,z,-disc.camber)
            angle=np.unwrap(np.arctan2(pt[:,:,1]-y,pt[:,:,0]-x),axis=1)
            assert (np.ptp(angle,axis=1)>6.17).all()
        profiles.append(dict(model=car.code,discs=len(covers),forgedRibsPerWheel=rib_count,
             discThroatRadius=round(float(path[:,0].min()),3),driveLobes=48,
             minWebDepth=round(float(min(clearance)),3),fasteners=sum(
             p.name=='Disc fastener' for p in parts)))
    return dict(units='mm',regulations=SOURCE,clauses=['C10.7.2','C10.7.5'],
                tyreDimensions=TYRE_SOURCE,wheels=rolling,assemblies=profiles)


if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('path',type=Path)
    args=parser.parse_args()
    results=inspect()
    args.path.write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(len(results['assemblies']),'cars and',sum(p['discs'] for p in results['assemblies']),'annular discs')
