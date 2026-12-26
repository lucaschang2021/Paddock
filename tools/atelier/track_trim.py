"""A restrained cockpit with real dash, paddle, seat and pitot attachments."""
from geometry import sample


def fittings(a):
    a.group=0
    a.loft('Dash eyebrow',0,[(-410,622,638,64),(-397,624,651,71),
           (-385,626,651,71),(-381,637,648,67)],.41,16,steps=5)
    # Dark rear pad, returned edges of the removable head support.
    for s in (-1,1):
        a.loft('Cockpit liner',8,[(-637,533,569,17,s*178),
            (-561,514,612,21,s*179),(-444,509,628,25,s*188),
            (-163,514,625,27,s*190),(21,528,665,41,s*173),
            (94,527,689,56,s*156),(185,548,682,52,s*148)],.56,16,steps=4)
        a.pipe('Upper seat binding',5,[(-580,588,167*s),(-456,613,167*s),
            (-241,610,166*s),(-48,618,161*s),(66,670,125*s)],4.8,n=10,steps=6)
        a.rod('Rail boss',6,(-366,436,150*s),(-366,483,150*s),11,9,12)
        a.rod('Rail boss',6,(-139,395,144*s),(-139,478,144*s),10,7,12)
        a.rod('Paddle linkage',0,(-433,580,74*s),(-457,580,89*s),16,12,12,.38)
        a.rod('Paddle pin',6,(-456,570,86*s),(-456,590,86*s),4,4,10)
        for y in (560,597):
            a.rod('Grip bolt',6,(-396,y,97*s),(-388,y,97*s),3.7,n=10)
        # Scuff plate along the upper cockpit edge.
        a.loft('Cockpit lip',0,[(-599,623,636,8,s*225),(-512,628,645,19,s*236),
            (-355,622,641,19,s*250),(-208,616,638,17,s*253),
            (-67,617,650,16,s*246),(21,624,655,11,s*239)],.63,12,steps=4)
        a.rod('Headrest latch',6,(-82,642,s*244),(-82,651,s*244),8,8,14)
    # Keep the paddle linkages and dash LEDs in the same moving frame.
    move={'Steering wheel','Instrument surround','Dash panel','RPM indicator',
          'Grip','Grip bolt','Shift paddle','Thumb control','Rotary switch',
          'Switch cap','Switch pointer','Dash eyebrow','Paddle linkage','Paddle pin'}
    for piece in a.pieces:
        if piece.name=='Steering column':
            piece.data[1][0]-=70.
        if piece.name in move:
            if piece.kind=='skin':
                piece.data[0][:,:,0]-=70.
            else:
                for point in piece.data[:2]:
                    point[0]-=70.


def trim_mirror(a,shell):
    p,n,_=sample(shell)
    for i in (6,len(p)-7):
        # Cap fasteners follow the local face. Both ends of every screw
        # must straddle the skin even on a swept mirror housing.
        j=p[i,:,0].argmin()
        start=p[i,j]
        axis=n[i,j]
        if axis[0]>0:
            axis=-axis
        a.group=shell.group
        a.rod('Mirror trim screw',6,start-4*axis,start+.74*axis,2.7,2.3,n=10)
