"""Register apertures in original image pixels, keeping camera drift visible.

Only alternating rows of the first image were used as width guides. Other
angles, including the Bahrain and Suzuka frames, provide a separate check.
A contour under the halo may be hidden. Use explicitly identified rows only.
"""
from pathlib import Path
import numpy as np
from geometry import sample
from track_projection import project
from forebody_vf_survey import limits
from forebody_wall_fit import read, digest

HERE=Path(__file__).resolve().parent

# Native file, crop width, aperture crown, (height, left and right edge).
TRACKS={
    'MAC-26': (
        ('gp-cadillac-6.webp', 570, (1463, 379), (
            (385, 1421, 1505),
            (390, 1412, 1516),
            (400, 1401, 1527),
            (410, 1394, 1534),
            (420, 1389, 1538),
            (430, 1385, 1540),
            (440, 1382, 1542),
            (450, 1380, 1544),
            (460, 1378, 1545),
            (470, 1376, 1546),
            (480, 1376, 1546),
            (490, 1377, 1546),
            (495, 1378, 1545),
            (500, 1380, 1544),
        )),
        ('gp-cadillac-8.webp', 360, (1020, 225), (
            (230, 991, 1040),
            (235, 985, 1048),
            (240, 980, 1054),
            (245, 978, 1058),
            (250, 975, 1060),
            (255, 974, 1061),
            (260, 972, 1063),
            (265, 971, 1064),
            (270, 971, 1066),
            (275, 970, 1066),
            (280, 970, 1067),
            (285, 970, 1067),
        )),
        ('bahrain-04-cadillac.webp', 315, (1391, 500), (
            (505, 1365, 1412),
            (510, 1359, 1417),
            (515, 1356, 1421),
            (520, 1354, 1424),
            (525, 1353, 1426),
            (530, 1352, 1428),
            (535, 1351, 1430),
            (540, 1350, 1432),
            (545, 1350, 1433),
            (550, 1350, 1433),
            (555, 1350, 1433),
            (560, 1351, 1432),
            (565, 1355, 1430),
        )),
    ),
    'VCARB-03': (
        ('gp-rb-9.webp', 810, (1192, 705), (
            (710, 1061, 1325),
            (715, 1057, 1330),
            (720, 1055, 1332),
            (725, 1054, 1334),
            (730, 1053, 1335),
            (735, 1052, 1335),
            (740, 1052.5, 1335),
            (745, 1053, 1335),
            (750, 1053, 1335),
            (755, 1054, 1334),
            (760, 1055, 1333),
            (765, 1057, 1332),
            (770, 1058, 1331),
            (775, 1059, 1329),
            (780, 1061, 1328),
            (785, 1064, 1326),
        )),
        ('gp-rb-6.webp', 780, (1605, 764), (
            (770, 1491, 1727),
            (775, 1485, 1731),
            (780, 1481, 1734),
            (785, 1479, 1735),
            (790, 1478, 1736),
            (795, 1477, 1736),
            (800, 1477, 1735),
            (805, 1477, 1734),
            (810, 1477, 1733),
            (815, 1478, 1732),
            (820, 1478, 1730),
            (825, 1479, 1729),
            (830, 1479, 1727),
            (835, 1480, 1726),
            (840, 1482, 1723),
            (845, 1483, 1721),
        )),
        ('bahrain-08-rb.webp', 411, (1493, 561), (
            (565, 1426, 1562),
            (570, 1423, 1568),
            (575, 1423, 1570),
            (580, 1425, 1571),
            (585, 1426, 1572),
            (590, 1428, 1572),
            (595, 1430, 1572),
            (600, 1433, 1571),
            (605, 1436, 1570),
            (610, 1440, 1568),
            (615, 1445, 1566),
            (620, 1451, 1562),
            (625, 1459, 1557),
            (630, 1470, 1549),
        )),
    ),
    'FW48': (
        ('gp-williams-7.webp', 630, (1496, 311), (
            (325, 1411, 1567),
            (330, 1407, 1581),
            (340, 1402, 1593),
            (350, 1399, 1602),
            (360, 1397, 1607),
            (370, 1396, 1609),
            (380, 1394, 1608),
            (390, 1393, 1607),
            (400, 1393, 1604),
            (410, 1393, 1602),
            (420, 1393, 1599),
            (430, 1396, 1596),
            (440, 1406, 1593),
            (450, 1429, 1587),
        )),
        ('bahrain-13-williams.webp', 267, (1557, 131), (
            (135, 1528, 1591),
            (138, 1522, 1596),
            (141, 1518, 1600),
            (144, 1514, 1601),
            (147, 1513, 1602),
            (150, 1512, 1603),
            (153, 1511, 1604),
            (156, 1511, 1604),
            (160, 1511, 1605),
            (165, 1511, 1605),
            (170, 1511, 1605),
            (175, 1512, 1605),
            (180, 1512, 1604),
        )),
    ),
    'MCL40': (
        ('gp-mclaren-4.webp', 366, (1964, 614), (
            (619, 1938, 1997),
            (624, 1926, 2004),
            (629, 1923, 2009),
            (634, 1921, 2012),
            (639, 1921, 2014),
            (644, 1921, 2015),
            (649, 1923, 2015),
            (654, 1925, 2014),
            (659, 1927, 2011),
            (664, 1931, 2008),
            (669, 1935, 2004),
            (674, 1943, 1999),
            (679, 1956, 1990),
        )),
        ('MoreViews/japanR-4.webp', 597, (1604, 242), (
            (250, 1555, 1664),
            (260, 1541, 1691),
            (270, 1536, 1709),
            (280, 1533, 1718),
            (290, 1532, 1721),
            (300, 1532, 1721),
            (310, 1533, 1720),
            (320, 1535, 1719),
            (330, 1541, 1715),
            (340, 1551, 1704),
            (350, 1564, 1693),
            (360, 1585, 1677),
            (365, 1597, 1665),
        )),
    ),
}


def williams():
    from alternate_views import solve
    from grid import GRID
    case=dict(seed=(3.82,1.16,-2.18,165),tyres=[
    ['-',1184/3,299/3,1350/3,614/3], ['+',1872/3,263/3,2051/3,580/3],
    ['-',1111/3,276/3,1318/3,589/3], ['+',None,241/3,None,553/3]],
    hubs=[None,None],blur=1.)
    fit,e,h=solve(GRID[6],case)
    assert e<2. and h is None
    fit[4:]*=3.
    return fit,e

def poses(work,c):
    k=c.code.replace(' ','-')
    frames=TRACKS[k]
    old=read(work/'checks'/(k+'-RoofStudy.json'))
    views=[]
    for key,row in zip(('Primary','Alternate')[:len(frames)-1],frames):
        p=old['shots'][key]['setup']
        assert p['file']==row[0]
        views.append(np.asarray(p['lens'],float))
    if k=='FW48':
        q,_=williams()
    else:
        shot,=[p for p in read(HERE/'support_views.json') if p['id']==c.id]
        assert shot['file']==frames[-1][0]
        q=np.asarray(shot['lens'],float)
        q[4:]*={'VCARB-03':2701,'MAC-26':2699,'MCL40':3200}[k]/shot['frame'][0]
    return [*views,q]


def inspect(net,pose,frame,ring):
    _,_,crown,marks=frame
    target=np.array(marks)
    outline=project(pose,net[ring])
    drift=outline[18]-crown
    uv=outline-drift
    # The two inner stations may terminate a pixel or two short of a guide.
    # A missed row contributes the entire photographed half width as error.
    visible=(target[:,0]>uv[:,1].min()) & (target[:,0]<uv[:,1].max())
    if ring==17:
        assert visible.all()
    edge=np.array([limits(uv,y) if hit else [crown[0]]*2
                   for y,hit in zip(target[:,0],visible,strict=True)])
    error=np.diff(edge-target[:,1:],axis=1)[:,0]*.5
    return dict(drift=drift.tolist(),height=float(uv[:,1].max()-crown[1]),
                missed=target[~visible,0].tolist(),edges=edge.tolist(),uncentredX=(edge+drift[0]).tolist(),
                errors=error.tolist(),mean=float(abs(error).mean()),
                holdout=float(abs(error[1::2]).mean()),peak=float(abs(error).max()))


def assess(car,old,new,work):
    from PIL import Image
    key=car.code.replace(' ','-')
    nets=[sample(p)[0] for p in (old,new)]
    assert all(n.shape==(46,72,3) and int(n[:,:,0].mean(1).argmin())==17 for n in nets)
    result=[]
    for j,(pose,frame) in enumerate(zip(poses(work,car),TRACKS[key],strict=True)):
        name,width,crown,marks=frame
        source=work.parent/'shared/reference'/name
        with Image.open(source) as im:
            w,h=im.size
        # Include both locations. The framing is identical across all three panels.
        x=crown[0]-width//2+round((project(pose,nets[0][17])[18,0]-crown[0])/2)
        y=crown[1]-round(width*.22)
        box=(x,y,x+width,y+width*2//3)
        assert width%3==0 and min(x,y)>=0 and box[2]<=w and box[3]<=h
        doc=dict(file=name,sha256=digest(source),lens=pose.tolist(),crown=crown,picks=marks,box=box,
                 guide=(j==0))
        for r in (17,16,15):
            a,b=[inspect(n,pose,frame,r) for n in nets]
            assert max(abs(np.array(a['drift'])-b['drift']))<.3
            if r==17:
                for score in ('mean','holdout'):
                    assert b[score]<a[score]*.5,(key,j,score,a[score],b[score])
            doc[str(r)]=dict(before=a,after=b)
        result.append(doc)
    return result
