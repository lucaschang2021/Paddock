"""A526 detachable shoulder foils. All control points use mm, with Y up."""
from track_rollover import turning_foil
from geometry import Assembly

LIP=266
TIPS=(324,325)
CODE='A526'
# Semi-span, height, half thickness, chord, local dihedral, X centre,
# trailing edge rise. The first stations are buried in the root allowance.
STATIONS=(
    ( 62.0,942.0,  8.0,118.5,  0.0,306.4,  6.0),
    ( 75.0,947.7, 11.9,140.5,  8.5,309.4,  8.6),
    ( 87.0,954.3, 14.7,151.5, 11.6,317.4,  5.3),
    ( 96.0,958.6, 14.1,155.5, 13.4,326.4,  2.1),
    (104.0,962.3,  9.9,153.3, 13.8,334.4,  0.1),
    (113.1,967.1,  5.5,149.1, 16.4,340.9, -0.7),
    (119.2,968.8,  4.5,136.4, 11.4,348.3, -0.6),
    (140.9,970.8,  2.7,115.7,  3.0,356.6,  2.3),
    (155.5,971.5,  2.7, 81.7,  4.0,365.0,  3.8),
    (165.1,972.7,  2.3, 58.9,  6.0,370.9,  4.8),
    (171.5,974.4,  1.6, 41.5,  8.0,377.3,  4.6),
    (174.7,975.7,  1.3, 23.5, 10.0,387.1,  3.1),
    (175.8,976.4,  1.0, 10.0, 12.0,394.1,  1.4),
)


def form(stations=STATIONS):
    a=Assembly()
    a.group=5
    for s in (-1.,1.):
        turning_foil(a,'Airbox horn',s,0.,0.,stations)
    return a.pieces
