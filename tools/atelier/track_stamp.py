"""Small embossed size code in the tyre tool, below the painted band.

Open counters use narrow stencil bridges. Stamp backs are embedded in
the outer sidewall before static wheel camber is applied. No external fonts.
"""
import math
import numpy as np

# Single closed die per character. The two openings of the 8 are kept
# on opposite sides so that neither groove closes in the 1/8 mm asset.
DIES={
 '0':[(5.8,4.7),(5.8,7),(4.7,8),(1.1,8),(0,7),(0,1),(1.1,0),
      (4.7,0),(5.8,1),(5.8,3.65),(4.4,3.65),(4.4,1.85),
      (3.92,1.36),(1.88,1.36),(1.4,1.85),(1.4,6.15),(1.88,6.64),
      (3.91,6.64),(4.4,6.15),(4.4,4.7)],
 '1':[(.53,5.75),(2.57,8),(3.92,8),(3.92,1.32),(5.32,1.32),(5.32,0),
      (.59,0),(.59,1.32),(2.37,1.32),(2.37,5.83),(1.48,5.01)],
 '2':[(0,6.95),(1.03,8),(4.77,8),(5.8,6.95),(5.8,4.8),
      (4.68,3.8),(1.5,2.22),(1.5,1.36),(5.8,1.36),(5.8,0),
      (0,0),(0,2.93),(1.28,3.86),(4.35,5.28),(4.35,6.22),
      (3.94,6.64),(1.88,6.64),(1.45,6.22),(1.45,5.6),(0,5.6)],
 '3':[(0,8),(4.76,8),(5.8,6.96),(5.8,4.99),(5.,4.),(5.8,3.18),
      (5.8,1.),(4.78,0),(0,0),(0,1.36),(3.92,1.36),(4.35,1.79),
      (4.35,2.96),(3.95,3.34),(1.45,3.34),(1.45,4.65),(3.85,4.65),
      (4.35,5.15),(4.35,6.18),(3.93,6.64),(0,6.64)],
 '5':[(.04,8),(5.78,8),(5.78,6.64),(1.41,6.64),(1.41,4.86),
      (4.72,4.86),(5.79,3.79),(5.79,1.05),(4.74,0),(0,0),(0,1.34),
      (3.93,1.34),(4.35,1.76),(4.35,3.07),(3.95,3.47),(.04,3.47)],
 '7':[(0.,8.),(5.83,8.),(5.83,6.56),(2.57,0.),(.93,0.),(4.19,6.55),
      (1.47,6.55),(1.47,5.75),(0.,5.75)],
 '8':[(5.8,5.32),(5.8,7.02),(4.78,8),(1.03,8),(0,7.02),(0,4.84),(.78,4.),
      (0.,3.2),(0.,2.65),(1.43,2.65),(1.43,3.02),(1.85,3.42),(3.97,3.42),
      (4.41,2.96),(4.41,1.76),(3.96,1.32),(1.85,1.32),(1.43,1.74),
      (1.43,1.91),(0,1.91),(0,.96),(1.0,0),(4.78,0),(5.8,1.),
      (5.8,3.14),(5.05,4.0),(5.8,4.56),(4.4,4.56),(4.01,4.68),
      (1.86,4.68),(1.4,5.08),(1.4,6.21),(1.83,6.65),(3.94,6.65),
      (4.4,6.18),(4.4,5.32)],
 '/':[(.18,0.),(4.25,8.),(5.72,8.),(1.61,0.)],
 'R':[(0.,0.),(0.,8.),(4.76,8.),(5.8,6.91),(5.8,4.2),(4.58,3.04),
      (5.83,0.),(4.13,0.),(2.44,4.26),(3.84,4.26),(4.34,4.72),
      (4.34,6.12),(3.91,6.65),(1.48,6.65),(1.48,0.)],
}


def emboss(a,x,y,z,d,s):
    text='375/710 R18' if x>0 else '280/705 R18'
    radius=266.94
    for i,glyph in enumerate(text):
        if glyph==' ':continue
        xy=np.array(DIES[glyph],float)
        # Two neighbouring poles on either side of a die corner give the
        # small mould radius, including at the open stencil counters.
        q=np.stack((.84*xy+.16*np.roll(xy,1,axis=0),
                    .84*xy+.16*np.roll(xy,-1,axis=0)),axis=1).reshape(-1,2)
        u,v=(q-[2.9,4.]).T*1.17
        theta=(i-.5*(len(text)-1))*9.65/radius-.37
        si,co=math.sin(theta),math.cos(theta)
        path=np.column_stack((s*(u*co+v*si),v*co-u*si,s*v*(.1 if x>0 else .104)))
        # At this patch the fitted sidewall is almost planar over one
        # glyph. Base is retained below the skin, peak about 0.5 mm proud.
        pos=np.array([x+s*radius*si,y+radius*co,s*(z+d+(5.86 if x>0 else 5.885))])
        a.skin('Tyre size stamp '+glyph,5,[pos+path*scale+np.array([0.,0.,s*height])
              for height,scale in ((-.86,.98),(.04,1.005),(.61,1.),(.70,.956))],
              steps=4,around=1)
