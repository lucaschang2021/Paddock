// Circuit paint schedule. The same rows feed glTF, Metal, WebGL and the
// independent Cycles laboratory. Columns are coverage, roughness and metal.
vec3 circuitStack(float finishIndex) {
    if(finishIndex==0.)return vec3(0.730,0.285,0.210); // enamel
    if(finishIndex==1.)return vec3(0.310,0.382,0.290); // satin
    if(finishIndex==2.)return vec3(0.710,0.308,0.830); // metal
    if(finishIndex==3.)return vec3(0.740,0.258,0.610); // pearl
    if(finishIndex==4.)return vec3(0.820,0.226,0.780); // flip
    if(finishIndex==5.)return vec3(0.810,0.114,0.975); // chrome
    if(finishIndex==6.)return vec3(0.910,0.237,0.052); // resin
    if(finishIndex==7.)return vec3(0.172,0.363,0.021); // print
    if(finishIndex==8.)return vec3(0.570,0.287,0.096); // composite
    if(finishIndex==9.)return vec3(0.057,0.415,0.018); // satin ink
    if(finishIndex==10.)return vec3(0.637,0.319,0.954); // aluminium
    if(finishIndex==11.)return vec3(0.786,0.272,0.497); // red pearl
    if(finishIndex==12.)return vec3(0.810,0.269,0.747); // green pearl
    if(finishIndex==13.)return vec3(0.872,0.244,0.684); // cobalt
    if(finishIndex==14.)return vec3(0.710,0.294,0.633); // azure
    if(finishIndex==15.)return vec3(0.441,0.276,0.707); // rim
    if(finishIndex==16.)return vec3(0.760,0.243,0.853); // metal accent
    if(finishIndex==17.)return vec3(0.259,0.361,0.068); // satin composite
    if(finishIndex==18.)return vec3(0.352,0.312,0.084); // pigment
    if(finishIndex==19.)return vec3(0.483,0.332,0.686); // silver applique
    return vec3(.71,.308,.83);
}

// X coordinates of the loaded survival-cell tips, including each
// chassis' fore/aft extension. The wing and chassis use separate datums.
float tipOffset(float x,float team) {
    float reach=team==0.?2.889:team==1.?2.85835:team==2.?2.826:
                team==3.?2.8478:team==4.?2.918:team==5.?2.9205:
                team==6.?2.8519:team==7.?2.847:team==8.?2.943:
                team==9.?2.9064:2.8989;
    return x+reach;
}

float circuitFinish(vec3 p,vec3 dye,vec3 primary,float mat,float recipe,float team,float race) {
    float high=max(max(dye.r,dye.g),dye.b);
    float low=min(min(dye.r,dye.g),dye.b);
    if(mat==4.){
        if(high<.13)return 17.;
        if(low>.795)return 7.;
        return 15.;
    }
    if(mat==29.||mat==30.)return 18.;
    bool laminate=mat==9.||mat==10.||mat==15.||mat==17.||mat==19.;
    // A526. Three small annuli along the cheek are visible in
    // the side photograph. The bore depth is unknown. Keep them on
    // the skin and use the metal response only on the exposed rim.
    if(race>.5&&team==5.&&mat==1.&&p.x< -2.484&&abs(p.z)>.066){
        if(low>.381&&high-low<.081)return 10.;
        if(high<.157)return 17.;
    }
    if(high<.149){
        // Unpainted mirror skins below the top wordmark on these cars.
        if(race>.5&&mat==18.&&(team==3.||team==5.||team==7.))return 8.;
        if(race>.5&&mat==1.&&tipOffset(p.x,team)<.091&&
           (team==2.||team==5.||team==7.||team==8.))return 17.;
        // Printed black vinyl on a light nose has a different binder to
        // the laminate underneath the wings and the black engine cover.
        if(race>.5&&team==0.&&mat==1.&&p.x<-.92&&p.x> -2.91&&
           abs(p.z)<.107&&p.y>.185)return 9.;
        // Satin vinyl on the R26's fluted inlet. The wordmark spans
        // two normal directions above the reflective floor.
        if(race>.5&&team==9.&&mat==2.&&p.x>-.206&&p.x<.436&&
           p.y>.387&&p.y<.565&&abs(p.z)>.47)return 9.;
        // Mask the laminate by part and by the rolled underside. A dark
        // blue ink and an exposed carbon tow can be equally dark in a photo.
        if(race>.5&&team==3.){
            if(laminate)return mat==10.?17.:8.;
            if(mat==2.||mat==3.||mat==1.)return p.y<.293?17.:8.;
        }
        if(race>.5&&team==10.&&mat==2.&&p.y<.37)return 17.;
        if(race>.5&&mat==1.&&tipOffset(p.x,team)<.088&&
           (team==1.||team==4.||team==10.))return 8.;
        if(recipe==1.)return 17.;
        if(mat==10.)return 17.;
        return laminate?8.:6.;
    }
    if(low>.901&&distance(dye,primary)>.043)return 7.;
    if(race>.5){
        if(team==0.&&low>.585&&high-low<.054&&distance(dye,primary)>.065)return 19.;
        if(team==0.&&dye.g>.57&&dye.r<.19)return 16.;
        bool redInk=dye.r>.374&&dye.r>1.62*max(dye.g,dye.b);
        bool yellowInk=dye.r>.592&&dye.g>.367&&dye.b<.254;
        bool blueInk=dye.b>1.17*dye.r&&dye.b>1.112*dye.g;
        // RB22. The sun and the bull sit over the blue lacquer. Follow
        // the dark waist below the Oracle transfer and the rear return,
        // leaving the white type and the pattern on the upper shelf intact.
        if(team==3.&&recipe==2.){
            if(redInk)return 18.;
            if(yellowInk)return mat==1.||mat==3.?0.:18.;
            if(blueInk){
                if(laminate)return mat==10.?17.:8.;
                float waist=.174+.067*smoothstep(-.19,.64,p.x)
                          +.124*smoothstep(.81,1.33,p.x);
                if(mat==2.&&p.y<waist&&high<.462)return 17.;
                if(mat==1.&&p.y<.28&&p.x> -1.97&&high<.34)return 8.;
                if(mat==3.&&p.y>.918&&p.x>.67&&high<.227)return 8.;
                return 6.;
            }
            return high-low<.078?7.:18.;
        }
        if(laminate&&high-low>.19&&distance(dye,primary)>.248)return 18.;
        // Only the neutral silver fields share the aluminium response.
        // Separate Audi's painted red return from its smaller printed ring
        // and the Revolut film on the fluted, silver sidepod.
        if(team==9.&&recipe==2.){
            if(redInk){
                if((mat==2.||mat==3.)&&p.x>.393&&p.x<1.16&&p.y>.15&&p.y<.696)
                    return 11.;
                return 18.;
            }
            if(high-low>.142)return 18.;
            return 10.;
        }
        if(team==1.&&recipe==2.){
            if(yellowInk||blueInk)return 18.;
            if(high-low<.117)return low>.55?0.:9.;
            return 11.;
        }
        if(team==2.&&recipe==1.&&blueInk)return 18.;
        if(team==4.&&recipe==2.){
            if(dye.r>.32&&dye.g>.55&&dye.b<.27)return 18.;
            if(high-low<.099)return 7.;
            return 12.;
        }
        if(team==5.&&recipe==2.){
            if(dye.r>.44&&dye.b>.347&&dye.r>dye.g*1.225)return 0.;
            if(!blueInk)return 18.;
            return 14.;
        }
        if(team==6.&&recipe==2.){
            if(redInk||yellowInk)return 18.;
            if(high-low<.088)return 7.;
            return dye.g>.574&&dye.b>.608?14.:13.;
        }
        if(team==7.&&recipe==3.){
            if(redInk||yellowInk)return 18.;
            if(blueInk)return 6.;
        }
        if(team==8.&&recipe==3.){
            if(redInk)return 0.;
            if(high-low>.18)return 18.;
        }
        if(team==10.&&recipe==3.){
            if(high<.255)return 6.;
            if(high<.82&&high-low<.122)return 19.;
        }
        if(team==0.&&recipe==2.)return 10.;
    }
    return recipe;
}

vec3 circuitLayers(vec3 p,vec3 dye,vec3 primary,float mat,float recipe,float team,float race) {
    if(mat==5.)return vec3(0.,.685,0.);
    if(mat==27.)return vec3(.33,.123,.05);
    if(mat==28.)return vec3(.83,.257,.94);
    return circuitStack(circuitFinish(p,dye,primary,mat,recipe,team,race));
}

// The independent race print is measured in millimetres. The two side
// elevations are distinct (the Cadillac is black on just one flank).
// Keep the network-free texture frame identical in Metal, GLSL and glTF.
#define PRINT_AT(pos) READ((pos)*vec2(.5,.666666666667))
#define PLATE(tile,span,uv) PRINT_AT((tile)+clamp((span)*(uv),vec2(1.5),(span)-vec2(1.5))).rgb

vec4 circuitStations(float team) {
    // Wing sweep, front halo X and Y, mirror height, in metres.
    if(team==0.)return vec4(.248,-.555,.841,.724);
    if(team==1.)return vec4(.222,-.557,.842,.724);
    if(team==2.)return vec4(.276,-.565,.846,.722);
    if(team==3.)return vec4(.274,-.624,.851,.724);
    if(team==4.)return vec4(.217,-.674,.865,.724);
    if(team==5.)return vec4(.255,-.583,.836,.708);
    if(team==6.)return vec4(.212,-.618,.849,.724);
    if(team==7.)return vec4(.259,-.591,.854,.724);
    if(team==8.)return vec4(.234,-.585,.844,.716);
    if(team==9.)return vec4(.267,-.636,.862,.724);
    return vec4(.236,-.521,.853,.724);
}

// Rear plane height, bow, sweep and mirror centre. These values follow
// track_aero.tailplane and track_mirrors.datums, including the camera-facing side.
vec4 circuitFoil(float team) {
    if(team==0.)return vec4(.91076,.051,-.022,.575);
    if(team==1.)return vec4(.91620,.066,.028,.575);
    if(team==2.)return vec4(.92844,.034,-.062,.575);
    if(team==3.)return vec4(.92232,.084,-.020,.575);
    if(team==4.)return vec4(.93932,.051,.010,.575);
    if(team==5.)return vec4(.90124,.055,-.005,.575);
    if(team==6.)return vec4(.93252,.045,-.035,.575);
    if(team==7.)return vec4(.92572,.074,.022,.575);
    if(team==8.)return vec4(.90600,.040,.003,.575);
    if(team==9.)return vec4(.92096,.091,-.056,.575);
    return vec4(.92028,.046,-.025,.575);
}

// Invert loaded wheel camber before applying markings. The hub remains
// circular in its own plane even when viewed on the negative-camber car.
vec2 wheelPoint(vec3 p,float dx){
    bool front=p.x<0.;
    float y=p.y-(front?.353:.355);
    float z=abs(p.z)-(front?.784:.744);
    float h=front?.998763*y-.049721*z:.999722*y-.02356*z;
    return vec2((p.x-(front?-1.645+dx:1.745))*sign(p.z),h);
}

vec3 circuitRim(float team,vec3 p,float dx,vec3 trim,TEX_ARG) {
    vec2 o=wheelPoint(p,dx);
    float r=length(o);
    float a=atan(o.y,o.x);
    if(abs(p.z)<.846)return trim;
    vec3 black=vec3(.038,.042,.049);
    vec3 silver=vec3(.57,.581,.599);
    vec3 safety=vec3(.83,.995,.046);
    vec3 nut=vec3(.413,.038,.044);
    if(r<.012)return team==0.||team==1.?vec3(.338,.921,.098):black;
    if(r<.039){
        if(team==9.)return r<.032?vec3(.361,.427,.079):black;
        if(team==4.)return mix(black,safety,stripe(r,.014,.0021));
        if(team==6.)return vec3(.096,.082,.049);
        return nut;
    }
    if(r<.085){
        if(team==2.)return mix(black,safety,stripe(r,.064,.0088));
        if(team==4.)return mix(black,vec3(.25,.228,.116),stripe(r,.054,.002));
        if(team==3.)return mix(black,safety,stripe(r,.051,.0043));
        if(team==1.)return mix(black,vec3(.992,.84,.055),stripe(r,.053,.0029));
        if(team==6.)return mix(black,vec3(1.,.285,.004),stripe(r,.064,.0088));
        if(team==7.)return mix(black,vec3(.083,.18,.49),stripe(r,.066,.005));
        return black;
    }
    if(r>.225){
        if(team==3.)return vec3(.046,.126,.465);
        if(team==7.)return vec3(.071,.121,.375);
        return vec3(.172,.178,.18);
    }
    float cap=length(o-vec2(-.158*sign(p.z),.112));
    float mask=smoothstep(.013,.019,cap);
    if(team==2.){
        // Printed spectrum on the insert. The green, blue and red lobes
        // are at different azimuths. The graphics are fixed to the wheel.
        float red=.652*pow(sat(-cos(a)),2.7)+.177*sat(sin(a))+.036;
        float green=.126+.58*pow(sat(-cos(a-.603)),1.76)+.28*sat(-sin(a));
        float blue=.671+.213*cos(a)-.474*sat(-cos(a));
        vec3 colour=vec3(red,green,blue);
        return mix(black,colour,mask*smoothstep(.156,.163,r)*(1.-smoothstep(.201,.207,r)));
    }
    if(team==7.)return mix(black,vec3(.891,.897,.943),mask*stripe(r,.162,.033));
    if(team==10.)return mix(black,vec3(.947,.947,.94),mask*stripe(r,.185,.031));
    if(team==6.){
        float s=fract(.5+a*.31830988618);
        vec2 uv=vec2((s-.5)*2.96+.5,.5-(r-.183)/.068);
        vec3 ink=PLATE(vec2(2920.,2656.),vec2(472.,408.),uv);
        return mix(black,ink,mask*rect(uv));
    }
    if(team==4.){
        vec3 rim=mix(black,vec3(.405,.134,.148),stripe(r,.183,.032)*.608);
        return mix(rim,vec3(.442,.154,.232),stripe(r,.214,.0017));
    }
    if(team==0.){
        vec3 rim=black+vec3(.018,.025,.037)*smoothstep(.176,.217,r);
        return mix(rim,vec3(.245,.293,.339),stripe(r,.206,.0017));
    }
    if(team==9.)return mix(black,vec3(.24),stripe(r,.209,.0015));
    if(team==3.)return mix(black,vec3(.054,.112,.307),mask*stripe(r,.214,.0031));
    if(team==1.)return mix(black,vec3(.179,.176,.192),stripe(r,.202,.003));
    return mix(black,vec3(.274,.287,.304),stripe(r,.209,.0011));
}

vec3 silverShoulders(vec3 p,vec3 n,vec3 pigment,vec3 base,vec3 second,vec3 trim,TEX_ARG) {
    float x=p.x,y=p.y,z=abs(p.z);
    float pod=x-.66*z-.55*(.62-y)-.075;
    // Project the eight traced rows through the curved shoulder. Black
    // intervals narrow towards the fin. The forward wash ends at the
    // first gap, and the four separate foils have rounded corners.
    // Continue the same planar mask through the roll into the flank.
    // Separate overlays formerly produced two opposing diagonals here.
    float trail=smoothstep(.072,.787,x);
    float turn=smoothstep(.396-.146*trail,.533-.207*trail,z);
    float rise=1.-smoothstep(-.348,-.055,x);
    float crease=.453-.092*x+.114*rise;
    float around=smoothstep(-.421,-.278,x)*turn;
    float depth=mix(pod+.803,y-crease,smoothstep(-.421,-.278,x));
    float t=pod+.444-(z-.518)*.067-.054*turn*(1.-smoothstep(.454,.602,y));
    float rate=3.685+1.996*t;
    float phase=fract(t*(3.685+.998*t));
    float gap=.241+.065*sat(t);
    float rim=.697-.281*smoothstep(-.053,1.185,x);
    float lo=.284-.071*smoothstep(.20,1.32,x)+.064*sq(sat(t));
    lo+=.073*smoothstep(-.27,.036,x)*(1.-smoothstep(.481,.872,x));
    float hi=mix(rim-.012,z+depth-.006,around);
    float span=.5*(1.-gap);
    vec2 border=vec2((abs(phase-span-gap)-span)/max(rate,1.),max(z-hi,lo-z));
    float radius=.026;
    float shape=length(max(border+radius,vec2(0.)))+min(max(border.x,border.y)+radius,0.)-radius;
    float silver=1.-smoothstep(-.001,.001,shape);
    if(t<.035)silver=(1.-smoothstep(hi-.003,hi+.002,z))*(1.-smoothstep(-.001,.001,t));
    if(t>.878)silver=0.;
    float top=smoothstep(.162,.446,n.y)*smoothstep(lo-.022,lo+.004,z);
    vec3 upper=mix(second,base,silver);
    // The turquoise ribbon follows the outer edge. Keep its boundary
    // sharp as the sidepod normal turns through the specular highlight.
    float spread=1.-smoothstep(.315,.568,z);
    float band=mix(.070+.079*spread,.057-.034*smoothstep(-.168,.296,x),around);
    float edgeDistance=depth+.033*spread;
    if(x<-.221&&y>.482){
        float ink=1.-smoothstep(-.465,-.394,x)*turn;
        upper=mix(upper,second,ink*stripe(edgeDistance,-band*.5,band*.5+.018));
        upper=mix(upper,trim,ink*stripe(edgeDistance,-band*.5,band*.5));
    }
    // The leading intake inner return is painted black.
    if(x<-.337&&y<.576&&n.y<.396&&(z<.531||x<-.433||depth < -band-.002))return second;
    if(n.x<-.426&&x<-.463&&n.y<.611)return second;
    if(z>.251&&x>-.34)top*=smoothstep(.429,.484,y+.021*smoothstep(.23,.86,x));
    if(z<.263&&x>-.404&&x<.063&&y>.574&&z>.156){
        float side=sign(p.z);
        if(x<-.251){
            // The two readers face each other. Reverse both axes together
            // so neither side prints Signify as a mirror image.
            vec2 st=vec2(.5+(z-.214)/.157,.5-side*(x+.322)/.046);
            float symbol=PLATE(vec2(3752.,2595.),vec2(338.,72.),st).r*rect(st);
            vec3 face=mix(base,second,smoothstep(.133,.792,symbol));
            float wrap=x+.266+.024*smoothstep(.167,.257,z);
            return mix(face,second,smoothstep(-.004,.004,wrap));
        }
        return second;
    }
    vec3 skin=mix(pigment,upper,top*smoothstep(.369,.455,y));
    if(z>.241&&x>-.471&&x<1.185&&y<.665){
        float flow=turn*smoothstep(-.469,-.416,x)*(1.-smoothstep(.981,1.18,x));
        float limit=mix(-band-.024,-.013,smoothstep(-.143,.073,x));
        vec3 water=mix(trim,vec3(.008,.561,.541),.98*smoothstep(-.288,-.072,x));
        vec3 ribbon=mix(second,water,smoothstep(-band-.001,-band+.001,depth));
        vec3 surround=mix(second,upper,smoothstep(.006,.008,depth));
        vec3 rolled=mix(ribbon,surround,smoothstep(-.001,.001,depth));
        // The lettering below this contour belongs to the side artwork.
        float protect=smoothstep(.767,.964,pigment.r)*(1.-smoothstep(.406,.433,y));
        skin=mix(skin,rolled,(1.-protect)*flow*smoothstep(limit-.006,limit,depth));
    }
    // The type is printed on the cowl, not repeated on the adjacent
    // shoulder. Keep the seam below that rail black at grazing angles.
    if(x>-.096&&x<.758&&z>.241&&z<.399&&y>.472&&n.y>.26){
        float edge=.379-.071*smoothstep(.298,.722,x)-.025*(1.-smoothstep(-.096,.066,x));
        float band=smoothstep(-.096,-.063,x)*(1.-smoothstep(.723,.758,x));
        skin=mix(skin,second,band*(1.-smoothstep(edge-.008,edge,z)));
    }
    return skin;
}

// The safety line crosses the rolled edge of the halo foot. Use the
// same developed coordinates either side of that material boundary.
float serviceLine(vec3 p) {
    float across=abs(p.z)-.067*(p.y-.655);
    float h=max(abs(across-.246),max(.224-p.x,p.x-.349));
    float v=max(abs(p.x-.224),max(.171-across,across-.246));
    return 1.-smoothstep(.00063,.00172,min(h,v));
}

// Developed coating on the rolled nose cheeks. Work back from the
// crown by arc length. The two splines have different shoulder radii.
// Heights are in metres. Polynomial coefficients fit the actual closed
// sections in track_monocoque, over X = [-2.55,-1.90] m.
vec2 circuitArc(vec3 p,bool satellite){
    float t=clamp((p.x+2.225)/.325,-1.,1.);
    float h=satellite?
        .474750+t*(.105069+t*(-.006360+t*(.000950+t*(-.013189+t*(-.000829+t*.004618))))):
        .475560+t*(.085419+t*(.007112+t*(.009472+t*(-.021448+t*(-.003784+t*.007284)))));
    float fall=max(0.,h-p.y);
    float a=min(1.675,10.*fall);
    vec3 c=satellite?
        vec3(6.868-.110*t-5.032*t*t-3.312*t*t*t,
             78.037-10.780*t+2.903*t*t,-20.390+4.948*t):
        vec3(5.575+.001*t-.795*t*t-5.263*t*t*t,
             66.014+10.161*t-1.108*t*t,-14.278-5.026*t);
    float s=abs(p.z)+.001*a*(c.x+a*(c.y+a*c.z));
    return vec2(s,fall);
}

vec3 circuitInk(vec3 p,vec3 n,float mat,float team,float dx,bool race,
                vec3 base,vec3 second,vec3 trim,TEX_ARG) {
    vec3 carbon=vec3(.055,.059,.067);
    float side=sign(p.z);
    float x=p.x,y=p.y,z=abs(p.z);
    vec4 stations=circuitStations(team);
    if(mat==4.)return race?circuitRim(team,p,dx,trim,TEX_PASS):trim;
    if(mat==29.){
        // Identification of the selected driver, independent of the
        // other car in the reference gallery (e.g. Norris vs Piastri).
        bool yellow=team==1.||team==2.||team==4.||team==5.||team==6.;
        // The W17 lid has a low-sheen black skin. A continuous moulding
        // covers the upper face, with the two dark ferrules left exposed.
        if(team==0.)return vec3(.127,.125,.132);
        if(z>.082&&z<.124)return carbon;
        return yellow?vec3(.913,.984,.029):carbon;
    }
    if(mat==30.){
        if(!race)return second;
        vec2 uv=vec2(.5+(z-.190)*side/.117,.5-(y-.701)/.104);
        if(n.x>-.693||y<.643||y>.754||z<.127||z>.251)uv=vec2(.0);
        if(team==0.&&uv.x<.255)uv=vec2(.0);
        return PLATE(vec2(1548.,2944.),vec2(512.,120.),uv);
    }
    if(!race){
        // The custom paint mode leaves bare composite on the aero surfaces.
        if(mat==9.||mat==10.||mat==15.||mat==17.||mat==19.)return carbon;
        if(mat==18.)return trim;
        if(mat==11.)return second;
        if(mat==2.||mat==3.){
            float line=.512-.119*smoothstep(-.34,1.42,x);
            vec3 film=mix(second,base,smoothstep(line-.103,line-.085,y));
            return mix(film,trim,stripe(y,line,.008));
        }
        if(mat==1.&&x<-.87){
            float edge=.072+.041*(x+2.53)+.064*smoothstep(-1.67,-.83,x);
            return mix(base,trim,stripe(z,edge,.007)*step(.25,n.y));
        }
        return base;
    }
    if(mat==9.){
        if(n.y<-.035)return carbon;
        float q=z/.654;
        float lead=-2.894+dx+stations.x*(sqrt(q*q+.035)-.187)*1.18;
        float t=(x-lead)/(.475+.043*q-.081*q*q);
        return PLATE(vec2(2560.,1664.),vec2(1536.,608.),vec2(.5+p.z/1.31,1.-t));
    }
    if(mat==10.){
        // Settings from track_tail.TAIL, in metres. The first station belongs
        // to the lower flap. Its printed face joins the upper flap directly.
        vec4 foil=circuitFoil(team);
        vec4 cut=vec4(2.148,.013,.0087,2.31);
        if(team==0.)cut=vec4(2.143,.013,.0087,2.18);
        if(team==1.)cut=vec4(2.148,.024,.0105,2.19);
        if(team==2.)cut=vec4(2.158,-.005,.0092,1.84);
        if(team==3.)cut=vec4(2.155,.009,.0093,1.91);
        if(team==4.)cut=vec4(2.149,.018,.0088,2.26);
        if(team==5.)cut=vec4(2.169,.008,.0091,2.03);
        if(team==6.)cut=vec4(2.148,-.007,.0084,1.89);
        if(team==7.)cut=vec4(2.142,.023,.0083,1.94);
        if(team==8.)cut=vec4(2.159,.008,.0064,1.82);
        if(team==9.)cut=vec4(2.162,-.002,.0086,2.20);
        float q=z/.557;
        float q2=q*q;
        float start=cut.x+q2*cut.y;
        float heel=foil.x-.1432+(.036+.36*foil.y)*pow(q,cut.w)+cut.z*(1.-.41*q2);
        bool aft=n.y<0.;
        bool wrapFront=!aft&&(team==5.||team==8.);
        float v=0.;
        // Fixed plane has a short lap under the flap. Keep the leading
        // strip and the unpainted undersurface separate from the lettering.
        if(x<start-.0006||(x<start+.013&&y<heel+.006)){
            if(aft)return carbon;
            float lip=1.919+q2*(.36*foil.z+.009);
            if(team==2.)lip+=.02632*q2*q2;
            if(team==10.)lip+=.015*q2*q2;
            lip=max(1.911,lip);
            if(team==0.&&x>lip+.054&&abs(z-.507)<.014)return trim;
            if(x<lip+.023)return carbon;
            if(team==2.||team==10.)return base;
            if(!wrapFront)return carbon;
            v=.226*sat((x-lip-.023)/(start-lip-.017));
        }else{
            float shoulder=team==4.?.0182:(team==6.?.0438:0.);
            float bend=.43*(.29*foil.y-.015);
            vec2 leading=vec2(start,heel+.012+.0005*q2);
            vec2 trailing=vec2(2.372+q2*(.32*foil.z-.007)-shoulder*q2*q2,
                               foil.x-.008+bend*q2-(.0042+max(0.,bend))*q2*q2*q2);
            vec2 panel=(p.xy-leading)/(trailing-leading);
            // Compensate the 8.7 mm lap and the 10 mm air gap at the seam.
            v=mix(panel.x,panel.y,.33);
            if(wrapFront)v=.226+.774*v;
        }
        // The trailing edge stays at the top for either spectator.
        // On these three cars the rear logotype uses the upper flap only.
        if(aft&&(team==2.||team==5.||team==7.)){
            if(v<.501)return carbon;
            v=(v-.501)/.499;
        }
        vec2 uv=vec2(.5+(aft?-p.z:p.z)/1.112,1.-v);
        return PLATE(vec2(784.,aft?2512.:2280.),vec2(1280.,224.),uv);
    }
    if(team==4.&&mat==15.){
        // The AMR26 arm mark is on both cheeks of the single actuator.
        // Reuse the unmirrored small print from the left side plate.
        if(z<.030){
            vec2 face=vec2(.5+side*(x-2.001)/.137,.5-(y-.983)/.040);
            if(abs(n.z)<.42||min(face.x,face.y)<0.||max(face.x,face.y)>1.)return carbon;
            float ink=PLATE(vec2(408.25,156.5),vec2(98.6,27.8),face).r;
            return mix(carbon,vec3(.968),smoothstep(.073,.948,ink));
        }
        if(x>1.910&&x<2.046&&y>.862&&y<.904&&n.z*side>=.13)return base;
    }
    if(mat==11.){
        float lead=x-stations.y;
        vec3 coat=carbon;
        if(team==4.||team==9.)coat=base;
        if(team==5.)coat=second;
        if(team==8.||team==10.)coat=base;
        if(team==10.&&side<0.)coat=second;
        if(z<.064&&y<stations.z-.038)return coat;
        if(team==0.&&lead<.092&&z<.189&&y>stations.z-.062){
            // A continuous highlight across the saddle, independent of the
            // change of skin at the post. Measure depth from the swept crown.
            float sweep=.052*sq(z/.201);
            float deck=lead-sweep;
            if(n.y>.22){
                float band=stripe(deck,.004,.0135)*(1.-smoothstep(.144,.169,z));
                if(band>0.)return mix(coat,trim,band);
                if(z<.106&&deck>.0175&&deck<.0455){
                    // Second CrowdStrike application facing the cockpit.
                    // Use the existing verified side transfer, not a new decal.
                    vec2 st=vec2(.5-p.z/.19,.5+(deck-.0315)/.028);
                    float ink=PLATE(vec2(1514.,2810.),vec2(248.,96.),st).r*rect(st);
                    return mix(coat,vec3(.95),smoothstep(.084,.686,ink));
                }
            }
            if(z<.064&&lead<.011&&n.y>.20){
                vec2 st=vec2(p.z,lead+.058);
                if(z<.043&&abs(st.y)<.043){
                    float ink=PRINT_AT(vec2(1424.,2807.)+st*vec2(655.,1214.)).r;
                    return mix(coat,vec3(.916),smoothstep(.21,.74,ink));
                }
                return coat;
            }
            if(z<.065)return coat;
        }
        float arc=.874*z+.69*max(lead,0.);
        // Local polar angle follows both bends of the halo. Vertical
        // projection on its own would repeat the sponsor on the inside.
        vec2 outside=normalize(vec2(lead-.286,p.z)+vec2(.00002));
        float ring=atan(n.y,dot(n.xz,outside));
        if(team==0.&&lead>.082){
            if(x>.171&&x<.388&&n.y>.12&&y>.612&&y<.858)
                return mix(coat,vec3(.714),serviceLine(p));
            // Separate the small decals from the arc used for the
            // forward-facing lettering. Read along the tube centre line.
            if(x>-.220&&x<-.047){
                vec2 uv=vec2(.5+side*(553.+(x+.108)*949.)/1280.,.5-(42.+(ring-1.37)*67.)/192.);
                if(ring>.46&&ring<2.13)return PLATE(vec2(784.,2744.),vec2(1280.,192.),uv);
                return coat;
            }
            if(arc>.310&&arc<.451&&ring>.963&&ring<1.995){
                vec2 st=vec2(.5-side*(arc-.394)/.083,.5+(ring-1.538)/.910);
                float logo=PLATE(vec2(3429.,2996.),vec2(176.,46.),st).r*rect(st);
                return mix(coat,vec3(.938),smoothstep(.14,.81,logo));
            }
            if(arc>.339)return coat;
        }
        if(arc<.613&&ring>-.72&&ring<1.95&&lead>-.047&&lead<.489){
            vec2 uv=vec2(.5+arc*side/1.205,.5-(ring-.61)/2.66);
            if(team==0.&&abs(uv.x-.5)<.105&&uv.y>.77)return coat;
            return PLATE(vec2(784.,2744.),vec2(1280.,192.),uv);
        }
        return coat;
    }
    if(mat==18.){
        // W17 wishbone and rocker feet. Colour turns over the crown and
        // narrows as it meets the bare outboard carbon. Use the fairing
        // normals, not camera coordinates or the logo sheet on the tub.
        if(team==0.&&x< -1.30&&z<.172){
            float crest=x< -1.5?.86:.66;
            float top=smoothstep(crest-.055,crest+.042,n.y);
            float flash=top*smoothstep(.118,.126,z)*(1.-smoothstep(.155,.159,z))*(x< -1.5?.33:.83);
            vec3 film=mix(base,trim,flash);
            float bottom=smoothstep(-.80,-.55,n.y);
            return mix(carbon,film,bottom);
        }
        if(team==9.&&((x>.06&&y>.792)||(x>.08&&y<.49)))return trim;
        // The new 208.2 mm cassette sits at |Y|=575. Only its front
        // carries the lettering except the separate top applications.
        float along=z-circuitFoil(team).w;
        float level=y-stations.w;
        float across=along*side;
        vec2 blank=vec2(.019,.087);
        vec2 tile=vec2(784.,2944.);
        vec2 span=vec2(752.,112.);
        vec3 paint=PLATE(tile,span,blank);
        if(team==10.&&side>0.)paint=vec3(1.)-paint;
        bool crown=n.y>.624;
        bool visor=n.x<-.54&&abs(n.y)<.666;
        if(team==0.&&crown){
            float width=abs(along+.006);
            float band=abs(x+.568-along*.381);
            float coverage=(1.-smoothstep(.073,.079,width))*(1.-smoothstep(.023,.029,band));
            return mix(carbon,trim,coverage);
        }
        if(crown&&(team==1.||team==3.||team==5.)){
            float axis=team==1.?-.559:team==3.?-.570:-.569;
            // Upright to the front observer when the driver is beyond.
            vec2 uv=vec2(.5+across/.218,.5-(x-axis-along*.373)/.044);
            return PLATE(tile,span,uv);
        }
        if(team==3.||team==5.)return carbon;
        if(!visor)return paint;
        // The Audi lens is inboard of the print. On the other ten the
        // opposite order leaves room for the lamp at the outer end.
        float bias=team==9.?-.043:team==2.?.023:team==10.?.014:team==1.?.010:.0175;
        vec2 uv=vec2(.5+(along+bias)*side/.217,.5-level/.061);
        vec3 shell=PLATE(tile,span,uv);
        if(team==10.&&side>0.){
            // The scan behind IFS is two code values above the board.
            // Inverting that field changes the white paint classification.
            // Confine ink to the letters and use the same shell between them.
            float coverage=clamp((shell.r-.0784314)/.8980392,0.,1.);
            return mix(paint,vec3(.024,.024,.035),coverage);
        }
        return shell;
    }
    if(mat==19.&&x>1.61){
        // Rear warning module and the side of the Williams crash structure.
        // These parts have their own print windows in the existing plate.
        if(team==6.){
            if(n.z*side<.52||abs(x-2.324)>.108||abs(y-.333)>.059)return carbon;
            vec2 uv=vec2(.5+side*(x-2.324)/.216,.5-(y-.333)/.118);
            float ink=PLATE(vec2(3400.,2280.),vec2(696.,380.),uv).r;
            return mix(carbon,vec3(.97),smoothstep(.078,.95,ink));
        }
        if(team==2.){
            if(sq(z/.022)+sq((y-.336)/.0335)>1.)return base;
            if(n.x<.48||z>.012||abs(y-.336)>.007)return carbon;
            // Existing speedmark art in the centre of the wake board.
            vec2 uv=vec2(.5-p.z/.024,.5-(y-.336)/.014);
            float ink=PLATE(vec2(2403.,2768.),vec2(178.,85.),uv).r;
            return mix(carbon,base,smoothstep(.074,.969,ink));
        }
        if(team==3.)return vec3(.987,.894,.059);
        if(team==7.)return vec3(.862,.974,.046);
        return carbon;
    }
    if(mat==19.){
        if(team==0.&&y>.66){
            vec2 loc=vec2(.5+side*(z-.319)/.115,.5-side*(x+.614)/.091);
            return n.y>.37?PLATE(vec2(1548.,2944.),vec2(126.,120.),loc):carbon;
        }
        if(n.z*side<.08)return carbon;
        float cx=team==0.?.636:team==1.?.649:team==2.?.638:team==3.?.708:
                 team==4.?(y>.299?.796:.696):team==5.?.716:team==6.?.712:
                 team==7.?.693:team==8.?.642:team==9.?.758:.782;
        float u=side*(x+cx);
        if(team==7.&&x<-.804)u=side*(x+.881)+.224;
        if(team==10.&&y<.247&&x>-.53)u=side*(x+.421)-.361;
        if(team==10.&&y<.246&&u>.20)return carbon;
        vec2 uv=vec2(.5+u/.92,.5-(y-.282)/.42);
        return PLATE(vec2(2072.,2656.),vec2(840.,320.),uv);
    }
    if(mat==17.){
        if(n.z*side<.06||z>.685){
            if(team==8.&&z<.686)return trim;
            return carbon;
        }
        float mx=-2.462+dx+(stations.x-.242)*.7;
        vec2 uv=vec2(.5+side*(x-mx)/.6,.5-(y-.25)/.34);
        return PLATE(vec2(side>0.?2736.:2072.,2280.),vec2(656.,360.),uv);
    }
    if(mat==15.&&n.z*side<.13)return carbon;
    // Opposite faces use separate, unmirrored artwork.
    vec2 pos=vec2(1901.5-x*730.,815.-y*730.);
    if(p.z>0.)pos.x=4096.-pos.x;
    vec3 coat=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),pos/vec2(4096.,832.));
    if(mat==15.)return coat;
    // The RB22 shoulder rises into the same side projection as the two
    // transfers on the inner rail. Do not print a second L, or a fragment
    // of the camera-side word, on the outer shoulder. Preserve the blue
    // hatching there and the independent ORACLE mark lower down.
    if(team==3.&&mat==2.){
        bool railPrint=x>.538&&x<1.197&&y>.439&&y<.621;
        bool upperPrint=x>-.151&&x<.093&&y>.644&&y<.715;
        if(railPrint||upperPrint){
            float mask=smoothstep(.11,.172,coat.r);
            vec3 ground=railPrint?mix(base,vec3(.0745,.1255,.3216),
                                      smoothstep(.588,.742,x)):vec3(.0745,.1255,.3216);
            coat=mix(coat,ground,mask);
        }
    }
    // R26 has a narrow warm reflection at the inlet mouth. This is
    // silver, illuminated by its surroundings, with no red airbrushed spot.
    // The sponsor on the engine cover must not reappear on the outboard pod.
    if(mat==2.&&z>.299&&y>.604&&y<.711){
        if(team==6.&&x>-.221&&x<.065&&coat.r>.368)coat=vec3(.064,.329,.754);
        if(team==7.&&x>-.149&&x<.281&&y>.614){
            vec3 paper=vec3(.959,.959,.947);
            coat=mix(coat,paper,smoothstep(.314,.374,z));
        }
    }
    // A stepped closure at the back of the eight cooling louvres
    // leaves a single transfer on the narrow power-unit cover.
    if(team==4.&&x>.861&&x<1.365&&y>.553&&y<.682){
        if(mat==3.||(mat==2.&&(z<.145||z>.436)))coat=base;
    }
    if(team==4.&&mat==2.&&x>.259&&x<.403&&y>.643&&y<.736&&z>.229&&z<.398){
        // Extinguisher decal on the deck between the first slot and the cockpit.
        vec2 q=vec2(side*(x-.332),z-.323+.18*(.698-y))/.049;
        float r=length(q);
        float bar=max(abs(q.x+.32)-.087,abs(q.y)-.647);
        float row=min(abs(abs(q.y)-.556),abs(q.y))-.081;
        float glyph=min(bar,max(row,abs(q.x+.032)-.351));
        float ink=max(stripe(r,.932,.039),1.-smoothstep(-.026,.026,glyph));
        vec3 disc=mix(vec3(.953),vec3(.843,.058,.107),ink);
        coat=mix(coat,disc,1.-smoothstep(.986,1.026,r));
    }
    // AMR26 triangular fade wrapped over the shoulder, independent of
    // the flank lettering. Bounds measured on the upper cover in X and Z.
    if(team==4.&&mat==2.&&x>-.099&&x<.747&&z>.369&&y>.341&&y<.661&&n.y>.028){
        float t=clamp((.292-x)/.304,0.,1.);
        float lo=.428+.264*t*t*(1.491-.491*t)+.018*smoothstep(.39,.641,x);
        float hi=.691-.175*pow(clamp((x+.009)/.634,0.,1.),1.28);
        float w=min(z-lo,hi-z);
        if(w>-.009&&x>-.012&&x<.644){
            vec2 printPt=vec2((x+.095*z)*35.6,(z-hi)*23.1);
            vec2 cell=fract(printPt);
            float duty=smoothstep(.041,.674,x);
            float edge=abs(cell.y-.5)+abs(cell.x-.5)-duty;
            float mask=smoothstep(-.049,.049,edge);
            vec3 ink=mix(vec3(.045,.049,.058),vec3(.916,.988,.022),mask);
            float amount=smoothstep(-.001,.001,w)*smoothstep(.03,.225,n.y);
            amount*=1.-smoothstep(.61,.644,x);
            coat=mix(coat,ink,amount);
        }
    }
    if(team==4.&&mat==2.&&x<-.245&&x>-.265&&z>.165&&z<.291&&y>.624){
        vec2 uv=vec2(.5+side*(z-.228)/.116,.5-(y-.721)/.179);
        vec3 mark=PLATE(vec2(2920.,2656.),vec2(472.,408.),uv);
        return n.x<-.49?mark:base;
    }
    if(mat==1.&&x<-.681){
        vec2 uv=vec2((2980.+1000.*x)/2560.,.5+1000.*p.z/608.);
        vec3 nose=PLATE(vec2(0.,1664.),vec2(2560.,608.),uv);
        if(team==0.&&y<.444&&n.y<.22){
            float decal=abs(y-.273-.287*(x+2.596))<.022&&abs(x+2.596)<.091?1.:0.;
            coat=mix(second,vec3(.963),decal*smoothstep(.736,.92,coat.r));
        }
        float maskTop=smoothstep(.19,.32,n.y);
        if(team==0.&&x> -1.451)maskTop=smoothstep(.681,.846,n.y);
        // The livery turns down over the curved upper corner of the tub.
        // Hold the full-width inscription until the shoulder tangent. Fade
        // to the regular nose datum ahead of the front bulkhead.
        if(team==2.||team==5.||team==6.||team==10.||team==1.||team==4.||team==7.){
            float band=smoothstep(-1.493,-1.258,x);
            float turn=team==5.?.812:team==10.?.882:.836;
            maskTop=mix(maskTop,smoothstep(turn,turn+.084,n.y),band);
        }
        if(x< -2.48+dx&&n.x<-.72)maskTop=max(maskTop,smoothstep(.12,.34,n.y));
        // The R26 shoulder is steep here. Keep the side print down to
        // the fold while the top stencil follows the flat of the tub.
        if(team==9.&&x> -1.275&&x<-.761&&y<.61)
            maskTop=smoothstep(.502,.717,n.y);
        if(team==4.&&x< -2.44)maskTop=smoothstep(.387,.671,n.y);
        if(team==2.&&x< -2.278+dx&&abs(x+2.349)>.13)coat=second;
        if((team==0.||team==2.||team==4.||team==6.||team==9.)&&x< -1.888){
            float shoulder=smoothstep(.4,.7,n.y);
            float field=smoothstep(-2.851,-2.752,x)*(1.-smoothstep(-2.043,-1.937,x));
            maskTop=mix(maskTop,shoulder,field);
        }
        if((team==3.||team==7.)&&x< -2.477){
            // The lower yellow line flattens before the red device on
            // both noses. At the rear of this field it meets the developed
            // print 201 mm from the crown, independent of the eye angle.
            float tipBase=.218+.006*smoothstep(-2.822,-2.618,x);
            float s=x+2.55;
            float edge=team==3.?.2424+.396*s:.2371+.419*s;
            float rise=edge-tipBase;
            float limit=tipBase+.5*(rise+sqrt(rise*rise+.000012));
            float sun=smoothstep(limit-.0014,limit+.0014,y);
            vec3 light=team==3.?vec3(1.,.800,.0863):vec3(1.,.745,.0706);
            coat=mix(carbon,light,sun);
            maskTop=smoothstep(.36,.734,n.y);
        }
        // The nose deck folds along different shoulder radii. Draw the
        // return in surface-normal space. Its width now follows the roll
        // through the nose instead of intersecting a second side stripe.
        if(x< -1.788&&team==6.){
            float edge=smoothstep(.374,.61,n.y);
            coat=mix(coat,vec3(.96),smoothstep(.334,.363,n.y));
            maskTop=edge;
        }
        if(x< -1.866&&x>= -2.477&&team==7.){
            float a=x+2.3;
            float fall=.4312+a*(.3201-a*(.1779+.0161*a))-y;
            maskTop=max(smoothstep(.904,.988,n.y),1.-smoothstep(.012,.016,fall));
            if(x< -2.556&&fall>.076)coat=carbon;
        }
        if(x< -1.886&&team==8.){
            coat=mix(coat,trim,smoothstep(.528,.583,n.y));
            maskTop=smoothstep(.797,.852,n.y);
        }
        if(x< -1.91&&team==10.){
            // The edge of the white upper deck is separated from the
            // lower satin band by one dark pinstripe. Fit the datum to
            // stations between the hinge and the foot of the pitot.
            float a=x+2.3;
            float fall=.4533+a*(.3242-a*(.1799+.1946*a))-y;
            float band=smoothstep(.022,.026,fall)*(1.-smoothstep(.057,.061,fall));
            float edge=smoothstep(-2.854,-2.78,x);
            coat=mix(coat,mix(base,second,.31),band*edge);
            maskTop=mix(smoothstep(.782,.915,n.y),1.-smoothstep(.011,.015,fall),edge);
        }
        coat=mix(coat,nose,maskTop);
        if((team==3.||team==7.)&&x> -2.55&&x< -1.9){
            // A single transfer on each cheek. Use the same bull for the
            // shoulder, horns and legs, including the ivory/gold keyline.
            bool satellite=team==7.;
            vec2 run=circuitArc(p,satellite);
            float s=run.x;
            vec2 tape=vec2(uv.x,.5+side*s/.608);
            vec3 pattern=PLATE(vec2(0.,1664.),vec2(2560.,608.),tape);
            float roll=smoothstep(-2.55,-2.493,x)*(1.-smoothstep(-1.992,-1.900,x));
            float fascia=1.-smoothstep(.156,.171,run.y);
            fascia*=1.-smoothstep(.243,.258,s);
            // Hold a clean dark edge underneath the white car. Avoid a
            // second white strip on the return below the red device.
            if(satellite){
                float tint=smoothstep(.42,.67,pattern.r)*(1.-smoothstep(.47,.85,pattern.b));
                float shoulder=smoothstep(.109,.126,s);
                vec3 navy=vec3(.043,.055,.124);
                pattern=mix(pattern,navy,shoulder*(1.-tint));
                coat=mix(coat,navy,roll*smoothstep(.126,.161,s)*(1.-fascia));
            }
            coat=mix(coat,pattern,roll*fascia);
        }
        // Separate the curved carbon end from the upper paint. Limiting
        // this by station as well as normal keeps the boundary continuous
        // where the nose turns down through the end of the mould.
        float fore=tipOffset(x,team);
        if(team==5.&&fore<.458){
            // Roll the blue pad clear of the front edge and back along
            // both cheeks. The local transverse radius opens towards
            // the long return on the pink deck.
            float lane=clamp(z/.086,0.,1.3);
            float lane2=lane*lane;
            float arc=.113+.036*lane2+.062*lane2*lane2*lane2;
            float frontBand=1.-smoothstep(arc-.0025,arc+.0025,fore);
            float outer=1.-smoothstep(.43,.608,n.y);
            float band=max(frontBand,outer)*(1.-smoothstep(.33,.458,fore));
            coat=mix(coat,vec3(.092,.097,.106),band);
            if(z>.066&&abs(n.z)>.50){
                float fastener=min(length(vec2(fore-.076,y-.182)),
                                min(length(vec2(fore-.173,y-.202)),
                                    length(vec2(fore-.365,y-.247))));
                float rim=smoothstep(.0027,.0042,fastener)*(1.-smoothstep(.0081,.0095,fastener));
                vec3 recess=mix(vec3(.039,.042,.049),vec3(.762,.767,.783),rim);
                coat=mix(coat,recess,1.-smoothstep(.010,.0115,fastener));
            }
        }
        if(fore<.137&&team!=5.){
            float lower=1.-smoothstep(.014,.256,n.y);
            float face=1.-smoothstep(.019,.071,fore);
            float topLip=team==1.?.051:team==2.?.054:team==4.?.031:
                         team==7.?.127-.055*z:team==10.?.035:.0;
            float rolled=topLip>.0?1.-smoothstep(topLip-.004,topLip+.004,fore-.074*z):.0;
            float stop=max(lower*face,rolled);
            if(team==9.||team==3.)stop=0.;
            if(team==0.)stop*=1.-smoothstep(.194,.211,y);
            if(team==6.)stop*=1.-smoothstep(.179,.202,y);
            if(team==4.)stop*=1.-smoothstep(.224,.24,y)*smoothstep(.218,.625,maskTop);
            // The small team crest is a second pass on the bare nose.
            // The badge is centred at atlas x=222 mm. The longer VCARB
            // nose now puts it 89 mm behind the tip. Protect the entire
            // badge before applying the dark rolled edge around it.
            if(team==7.&&z<.018&&fore>.055&&fore<.119){
                float stamp=smoothstep(.12,.42,n.y)*smoothstep(.17,.92,nose.r);
                stop*=1.-stamp;
                coat=mix(coat,nose,stamp);
            }
            coat=mix(coat,carbon,stop);
        }
    }
    if(team==0.){
        if((mat==2.||mat==3.)&&x>-.251&&x<-.132&&z>.143&&z<.28&&y>.571){
            vec2 uv=vec2(.5+(p.z-side*.218)/.157,.5-(x+.196)/.049);
            float label=PRINT_AT(vec2(3156.,2863.)+(uv-.5)*vec2(472.,109.)).r;
            return mix(second,vec3(.959),smoothstep(.124,.836,label)*rect(uv));
        }
        if(mat==2.)return silverShoulders(p,n,coat,base,second,trim,TEX_PASS);
        // The cyan band follows the halo. Keep the monocoque underneath
        // black, including the exposed return either side of the post.
        if(mat==1.&&x>-.68&&n.y>.1)coat=second;
        if(mat==1.&&x>-.854&&x<-.266&&n.x<-.43&&n.y<.37)coat=second;
        if(mat==3.){
            if(x<.097&&y>.834&&y<.867&&z>.074)coat=trim;
            // A single wrap around the rolled spine. The side uses
            // height as a guide and the crown rolls towards the fin.
            // Constant-Z projection kinks lettering on the sloped flank.
            // Developed width combines height on the upright flanks with
            // span across the rounded roof. Register each print against
            // the body, independent of viewing direction.
            float across=z-.067*(y-.655);
            // Each transfer crosses the outer tangent once. Include
            // both Y and Z so a vertical intake wall retains the same
            // lettering as the inclined roof on the next station.
            float intake=.128-.009*smoothstep(.27,.461,x)-.029*smoothstep(.436,.708,x);
            float intakeY=.938-.039*smoothstep(.364,.710,x);
            // On the opposite shoulder the squares, rather than the thin
            // tail of the wordmark, wrap onto the vertical intake wall.
            float wall=side>0.?1.-smoothstep(.321,.414,x):0.;
            float ms=.122+.888*(z-intake)+(.232+.185*wall)*(intakeY-y);
            if(x>.167&&x<.801&&y>.814&&z>.038&&z<.229&&ms>.086&&ms<.158){
                vec2 st=vec2(.5+side*(x-.49),ms/.776+(side<0.?.5:0.));
                coat=PLATE(vec2(3400.,2280.),vec2(696.,776.),st);
            }
            float solera=.175-.037*smoothstep(.59,.91,x);
            float lower=.195+.913*(z-solera)+.215*(.849-.155*(x-.51)-y);
            if(x>.434&&x<.832&&y>.739&&y<.904&&z>.094&&z<.257&&abs(lower-.195)<.019){
                // The car has a second emblem after the word, mirrored
                // relative to the same source artwork on the shared plate.
                float along=(.5+side*(x-.632)/.371)*1.185;
                if(along>0.&&along<1.185){
                    float logoU=along>1.?1.185-along:along;
                    vec2 st=vec2(.5+side*.142+(logoU-.5)*.364,lower/.776+(side<0.?.5:0.));
                    coat=PLATE(vec2(3400.,2280.),vec2(696.,776.),st);
                }
            }
            // Developed transfer on the black rail. Both coordinates come
            // from the measured shoulder, not a screen-space correction.
            if(x>-.065&&x<.618&&y>.557&&z>.257&&z<.417){
                float rail=.356+.016*smoothstep(-.023,.081,x)
                         -.009*smoothstep(.183,.344,x)-.031*smoothstep(.296,.558,x);
                float railY=.715-.042*smoothstep(-.03,.132,x)
                          -.011*smoothstep(.149,.341,x)+.020*smoothstep(.351,.541,x);
                float height=.301+.868*(z-rail)+.174*(railY-y);
                float field=smoothstep(-.065,-.030,x)*(1.-smoothstep(.513,.618,x));
                coat=mix(coat,second,field*(1.-smoothstep(.323,.331,height)));
                if(abs(height-.301)<.019&&x<.521){
                    vec2 st=vec2(.5+side*(x-.343),height/.776+(side<0.?.5:0.));
                    float printed=PLATE(vec2(3400.,2280.),vec2(696.,776.),st).r;
                    coat=mix(coat,vec3(.919),smoothstep(.176,.645,printed));
                }
            }
            if(x>.171&&x<.443&&y>.612&&y<.858&&z>.124&&z<.308&&n.y>.156){
                float row=x>.285?.246:.147;
                coat=mix(coat,vec3(.714),serviceLine(p));
                float mark=.243+(across-row)*1.053;
                if(abs(mark-.243)<.034){
                    vec2 st=vec2(.5+side*(x-.49),mark/.776+(side<0.?.5:0.));
                    vec3 sticker=PLATE(vec2(3400.,2280.),vec2(696.,776.),st);
                    coat=mix(coat,sticker,smoothstep(.19,.531,sticker.r));
                }
            }
            // Map the rolled crown, the ledge beside the cooling gill and
            // the steep outer return. At the ledge the surface rises back up
            // by a few mm. Continuing its height field would print the same
            // part of a star a second time. Keep the division in clear paint.
            if(x>.676&&y>.469&&z>.014&&!(x<.822&&abs(lower-.195)<.021)){
                float lane=x+.167*z;
                float crest=.832-.392*(lane-.845);
                bool flank=z>.236&&y<.668&&n.y<.57;
                // The third row sits on the ledge. Its local pitch is set by
                // the narrow shelf between the rolled edge and the upstand.
                float arc=.724*z+.63*(crest-y)+.009;
                // Reduce the pitch as the roof flattens toward the fin.
                arc+=.056*smoothstep(.969,1.204,lane)*smoothstep(.097,.158,z);
                float row=flank?(.629-.145*(lane-.855)-y)/.083:(arc-.089)/.095;
                float shelf=.268-.129*(lane-.846);
                bool ledge=!flank&&z>shelf-.034;
                bool alternate=!flank&&!ledge&&row>.5;
                float run=lane-.851-(alternate?.045:0.);
                vec2 star=vec2(fract(run/.092+.5)-.5,
                    flank?fract(row+.5)-.5:ledge?(z-shelf)/.068:row-(alternate?1.:0.));
                // Three tapered blades, with the upper one pointed towards
                // the engine spine when viewed from either sidepod.
                float r=length(star);
                float a=atan(star.x,-star.y);
                a=fract(a*.47746483+.5)*2.0943951-1.0471976;
                float distanceToEdge=r*(.19*cos(a)+sin(abs(a)));
                float motif=1.-smoothstep(.062,.075,distanceToEdge);
                if(flank){
                    motif*=smoothstep(.505,.54,y)*(1.-smoothstep(.652,.668,y));
                }else{
                    motif*=smoothstep(.04,.069,z)*(1.-smoothstep(.291,.318,z));
                }
                vec3 printFilm=mix(second,vec3(.798,.799,.796),motif);
                float fall=1.-smoothstep(1.182,1.332,x+.76*(z-.124));
                if(alternate)fall*=1.-smoothstep(1.176,1.225,lane);
                printFilm=mix(second,printFilm,fall);
                float startLane=ledge?.71:alternate?.837:.785;
                coat=mix(coat,printFilm,smoothstep(startLane,startLane+.02,lane));
                if(x>1.241&&x<1.604){
                    float edge=z-.129+.253*(x-1.431);
                    vec2 uv=vec2(.5+side*(x-1.431)/.266,.5+edge/.045);
                    vec3 vinyl=PLATE(vec2(3400.,2595.),vec2(352.,72.),uv);
                    coat=mix(coat,vinyl,rect(uv));
                }
            }
        }
    }
    return coat;
}
