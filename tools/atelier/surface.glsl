// Shared between the offline preview and Metal. Coordinates in vehicle space.
float sat(float x) {return clamp(x,0.0,1.0);}
float sq(float x){return x*x;}
float stripe(float a,float b,float w) {return 1.0-smoothstep(w*.84,w,abs(a-b));}
float rect(vec2 p){return step(0.0,min(p.x,p.y))*step(max(p.x,p.y),1.0);}
float card(vec3 r, vec3 axis,float w, float h,float blur) {
    vec3 up=normalize(cross(axis,vec3(.07,0.0,1.0)));
    vec3 along=normalize(cross(up,axis));
    return smoothstep(.0,.3,dot(r,axis))*(1.0-smoothstep(w,w+blur,abs(dot(r,along))))*(1.0-smoothstep(h,h+blur,abs(dot(r,up))));
}
#define sampleMark(origin,size,coord) READ((origin)+(size)*(coord))
#define mask(origin,size,coord) (sampleMark(origin,size,coord).a*rect(coord))
#define ink(color,origin,size,coord) mix(color,sampleMark(origin,size,coord).rgb,mask(origin,size,coord))
#include "wings.glsl"
#include "cone.glsl"
// Geometry and lighting run unchanged in Metal and WebGL. Work in metres.
vec3 assemble(vec3 p,float g,float separation) {
    vec3 shift=vec3(0.0);
    if(g==1.0) shift=vec3(-.69,.11,0.0);
    if(g==2.0) shift=vec3(.57,.375,0.0);
    if(g==3.0 || g==4.0) shift=vec3(0.0,.20,g==3.0?-.87:.87);
    if(g==5.0) shift=vec3(.17,.87,0.0);
    if(g==6.0) shift=vec3(-.10,.55,0.0);
    if(g==7.0) shift=vec3(0.0,-.38,0.0);
    if(g>=8.0) shift=vec3(0.0,0.0,sign(p.z)*.93);
    return p+shift*separation;
}
#include "microsurface.glsl"
#include "track.glsl"
// REGISTERED_NOSE_PRINT
#include "finishes.glsl"
#include "floor.glsl"
#include "liveries.glsl"
// Analytic version of the 156 texel nose mark. The spoke edges stay
// sharp at maximum zoom and taper toward the same ring as in Cycles.
vec3 nosePrint(vec3 colour,vec2 uv,float footprint) {
#ifdef BAKE_PIGMENT
    return ink(colour,vec2(1648.0,900.0),vec2(156.0),uv);
#else
    vec2 q=uv-.5;
    float radius=length(q);
    if(radius>.539)return colour;
    float aa=clamp(.38*footprint/.129,.0007,.026);
    float sector=fract(atan(q.x,.000001-q.y)*.47746483+.5);
    float delta=(sector-.5)*2.0943951;
    float across=radius*sin(delta);
    float width=9./156.-(9./74.)*radius*cos(delta);
    float arm=1.-smoothstep(-aa,aa,abs(across)-width);
    float ring=1.-smoothstep(-aa,aa,abs(radius-72./156.)-4./156.);
    float foil=1.-smoothstep(-aa,aa,abs(radius-70.5/156.)-1.22/156.);
    float shine=max(foil,arm*(1.-smoothstep(-aa,aa,across)));
    vec3 label=mix(vec3(.062,.078,.092),vec3(.898,.906,.917),shine);
    return mix(colour,label,max(ring,arm));
#endif
}
// Orthographic inspection uses parallel view and reflection rays. The
// livery stays in part space even when the assemblies are pulled apart.
vec3 viewpoint(vec3 p,vec4 eye,vec4 focus,vec4 geometry,vec4 stage) {
    if(geometry.w>.5){
        vec3 ray=eye.xyz-focus.xyz;
        if(stage.z>.5)ray.y=-ray.y;
        return p+ray;
    }
    vec3 camera=eye.xyz;
    if(stage.z>.5)camera.y=.005-camera.y;
    return camera;
}
// Choose one set of lights for the entire assembly and its reflection.
// Orbiting the standard studio must not turn the backlights on and off.
float studioRig(float preset,vec3 eye,vec3 focus) {
    if(preset==5.0)return smoothstep(.82,.96,normalize(focus-eye).x);
    return preset==2.0||preset==4.0 ? -1.0 : 0.0;
}
vec4 paint(vec3 p,vec3 n,vec3 eye,float mat,float occ,vec4 settings,vec4 geometry,
           vec3 base,vec3 second,vec3 trim,vec2 rear,float rig,vec4 lighting,vec4 nearbyLight,vec4 arch,TEX_ARG) {
    vec3 v=normalize(eye-p);
    if(dot(n,v)<0.0)n=-n;
    float x=p.x;
    float y=p.y;
    float z=abs(p.z);
    // The exact quarter-step is reserved for the R26 Bahrain assembly.
    // Resolve it before any lookup in the eleven independent artwork rows.
    bool bahrain=IS_TRACK&&settings.x==9.25;
    bool exhibition=IS_TRACK&&(settings.x==5.125||settings.x==9.125||settings.x==10.125);
    float team=bahrain?9.:settings.x;
    if(exhibition)team=floor(team);
    float row=team*80.0;
    float side=sign(p.z);
    float gloss=settings.z;
    float rough=.13;
    float metalness=.0;
    float footprint=length(fwidth(p));
    float angular=min(.245,length(fwidth(n))*.476);
    float dx=geometry.x;
    float spread=geometry.z;
    vec3 albedo=base;
    vec3 pearl=vec3(.975,.974,.964);
    vec3 carbon=vec3(.075,.079,.088);
    if(mat==16.0) {
        if(eye.y<=0.0 || spread>.03) discard;
#ifdef BAKE_PIGMENT
        return vec4(0.0);
#else
        // Only this assembly's volume is resident. Half a low-resolution
        // texel inside each edge keeps the four tiled fixtures independent.
        vec2 st=clamp(.5+p.xz/vec2(7.04,3.52),vec2(.002,.004),vec2(.998,.996));
        vec4 field=floorField(st,TEX_PASS);
        float wetLoss=1.-(1.-field.y*.74)*(1.-.957*field.z);
        float dryLoss=rig<1.?concreteLoss(p,v,st,sat(-rig),field,arch,TEX_PASS):.0;
        float shade=mix(dryLoss,wetLoss,sat(rig));
        float rise=smoothstep(.0,.025,normalize(eye).y);
        vec3 spill=vec3(.0);
        if(arch.w>.5&&rig>.0){
            vec3 up=vec3(.0,1.,.0),ref=reflect(-v,up);
            vec3 lamp=archLight(p-arch.xyz,up,ref,ref,.49,.225,.0);
            float glossFloor=mix(.031*lamp.y,.13*lamp.z,sat(rig));
            float energy=(.029*lamp.x+glossFloor)*(1.-shade);
            spill=inspectionColour()*(1.-exp2(-1.27*energy))*rise;
        }
        return vec4(spill,min(.992,shade)*rise);
#endif
    }
    vec2 uv=vec2(0.0);
    bool race=settings.y>.5;
    vec3 black=vec3(.033,.041,.049);
    bool painted=mat==1.||mat==2.||mat==3.||mat==4.||mat==9.||mat==10.||
                 mat==11.||mat==13.||mat==15.||mat==17.||mat==18.||mat==19.||mat==29.||mat==30.;
    if(IS_TRACK && painted){
        // The Bahrain mould keeps the primary print atlas. Raise the
        // transfer along the shoulder in the part frame only. All light,
        // ray, distance and paint response calculations use the real p.
        bool transfer=bahrain&&race&&mat==2.&&abs(p.z)>.415&&p.x>-.284&&p.x<.445&&p.y>.235&&p.y<.644;
        vec3 lay=p;
        if(transfer){
            float run=min(1.,min((p.x+.284)/.077,(.445-p.x)/.039));
            float shoulder=smoothstep(.235,.38,p.y)*(1.-smoothstep(.548,.644,p.y));
            lay.y-=.149*(.114-p.x)*run*shoulder;
        }
        albedo=circuitInk(lay,n,mat,team,dx,race,base,second,trim,TEX_PASS);
        if(exhibition&&race&&mat==1.&&x< -1.68&&z<.140){
            albedo=exhibitionPrint(p,n,team,albedo,TEX_PASS);
        }
        if(race&&mat==3.&&(team==4.||team==6.)&&z<.253&&y>.65&&y<1.023&&x<.729){
            vec2 layer=collarFilms(p,team);
            albedo=mix(albedo,team==4.?vec3(.0471,.0627,.0863):vec3(.0431,.0510,.0745),layer.x);
            albedo=mix(albedo,vec3(.8471,.9882,.1451),layer.y);
            if(team==4.){
                // The white graphic moved to the outside of each tip plate.
                float neutral=min(albedo.r,min(albedo.g,albedo.b));
                float word=rollEdge(x,.174,.502,.003)*(1.-smoothstep(.916,.920,y))
                           *smoothstep(.259,.782,neutral);
                albedo=mix(albedo,vec3(.0431,.0588,.0863),amrDeck(p)*(1.-word));
                if(x>.231&&x<.303&&y>.776&&y<.822&&z>.113){
                    vec2 pos=vec2(83.5,65.)+vec2((x-.267)*167./.068,(.799-y)*130./.042);
                    albedo=mix(albedo,vec3(.9098,.9059,.8863),amrFeline(pos)*smoothstep(.113,.162,z));
                }
            }
        }
        if(race&&team==5.&&mat==1.&&x< -2.50&&z>.066&&y<.32&&abs(n.z)>.50){
            vec3 radial=alpineSeat(p);
            float r=length(radial);
            if(r>.0001&&r<.011){
                // A turned recess, shallow shoulder and overhanging outer lip.
                float bevel=smoothstep(.0029,.00356,r)*(1.-smoothstep(.00365,.00454,r));
                float outer=smoothstep(.0099,.01048,r)*(1.-smoothstep(.0106,.011,r));
                float slope=(.46*bevel-.26*outer)*(1.-smoothstep(.0028,.008,footprint));
                vec3 tangent=(radial-n*dot(radial,n))/r;
                n=normalize(n-slope*tangent);
            }
        }
        if(race&&team==6.&&mat==3.&&fwCollar(p,n)&&fwDeposit(p)>.0){
            // Fall back to the integral of cos^6 when the flutes are
            // smaller than a pixel, and tilt only the optical normal.
            float resolve=1.-smoothstep(.0025,.008,footprint);
            albedo=fwCopper(p,resolve);
            float phase=p.x*433.323125;
            float ridge=.5+.5*cos(phase);
            float slope=.03208*resolve*fwDeposit(p)*ridge*ridge*sin(phase);
            n=normalize(n-slope*(vec3(1.,0.,0.)-n*n.x));
        }
        if(team==3.&&race&&mat==2.&&p.x>-.645&&p.x<.896&&abs(p.z)>.323&&p.y>.362)
            albedo=rbShoulder(p,n,albedo,footprint,TEX_PASS);
        if(transfer&&p.x>-.205&&p.x<.432&&lay.y>.373&&lay.y<.563){
            // 2.7 mm keyline, 730 print texels per metre on either hand.
            vec2 st=vec2(1901.5-lay.x*730.,815.-lay.y*730.);
            if(p.z>0.)st=vec2(4096.-st.x,832.+st.y);
            vec2 d=vec2(1.971,.0);
            float edge=min(min(PRINT_AT(st+d).g,PRINT_AT(st-d).g),
                           min(PRINT_AT(st+d.yx).g,PRINT_AT(st-d.yx).g));
            float pale=smoothstep(.143,.516,albedo.g)*(1.-smoothstep(.138,.491,edge));
            albedo=mix(albedo,vec3(.968,.982,.991),pale);
        }
    }else if(mat==1.0 || mat==2.0 || mat==3.0 || mat==13.0){
        bool nose=mat==1.0 && x<-.63;
        bool engine=mat==3.0 || mat==13.0;
        if(team==0.0) {
            float edge=.474+.129*(1.0-smoothstep(-.48,-.153,x))+.034*smoothstep(.64,1.4,x);
            float podLine=x-.66*z-.55*(.62-y);
            float cap=.086+.034*(x+2.5)+.067*smoothstep(-1.67,-.83,x);
            float margin=cap-z;
            albedo=second;
            if(nose){
                albedo=mix(second,base,smoothstep(.0,.003,margin)*smoothstep(.14,.42,n.y));
                albedo=mix(albedo,trim,stripe(margin,-.006,.006)*smoothstep(-2.32,-2.24,x)*step(.04,n.y));
                if(n.y>.3){
                    uv=vec2(.5+p.z/.129,(-x-2.36)/.162);
                    albedo=nosePrint(albedo,uv,footprint);
                    uv=vec2(.5+p.z/.15,(-x-2.227)/.077);
                    albedo=ink(albedo,vec2(1490.0,921.0),vec2(134.0,86.0),uv);
                    float band=(-x-1.822)/.098;
                    uv=vec2(.5+p.z/.167,fract(band)*1.92);
                    if(band>=0.0 && band<4.0){
                        albedo=mix(albedo,black,mask(vec2(8.0,893.0+60.0*floor(band)),vec2(288.0,46.0),uv));
                    }
                    uv=vec2(.5+p.z/.127,(-x-1.707)/.11);
                    albedo=mix(albedo,black,mask(vec2(1507.0,1102.0),vec2(304.0,116.0),uv));
                    uv=vec2(.5+p.z/.145,(-x-1.362)/.162);
                    albedo=ink(albedo,vec2(1829.0,894.0),vec2(187.0,172.0),uv);
                }
                if(z>.13 && n.y<.42){
                    uv=vec2(.5+side*(x+.917)/.299,(.593-y+.094*(x+.917))/.044);
                    if(y>.507 && z>.143)albedo=mix(base,black,mask(vec2(8.0,1193.0),vec2(288.0,46.0),uv));
                }
            }
            if(mat==2.0){
                float t=podLine+.478;
                float rate=3.17+.51*t;
                float phase=fract(t*rate+.15);
                float width=.388-.18*sat(t);
                float rim=.687-.335*smoothstep(.026,1.72,x);
                float lower=.277-.068*smoothstep(.22,1.45,x);
                float lo=lower+.064*sq(sat(t));
                float hi=rim-.023;
                // A rounded die-cut mask for each shrinking silver shoulder panel.
                vec2 distanceToEdge=vec2((abs(phase-width)-width)/rate,max(z-hi,lo-z));
                float radius=.026;
                float shape=length(max(distanceToEdge+radius,vec2(0.0)))+
                    min(max(distanceToEdge.x,distanceToEdge.y)+radius,0.0)-radius;
                float silver=1.0-smoothstep(-.0009,.0009,shape);
                if(t<.044)silver=1.0-smoothstep(hi-.003,hi+.002,z);
                float top=smoothstep(.13,.28,n.y)*smoothstep(lower-.017,lower+.013,z);
                albedo=mix(second,base,silver*top);
                albedo=mix(albedo,trim,stripe(z,rim-.007,.010)*smoothstep(.13,.35,n.y));
                albedo=mix(albedo,trim,stripe(y,edge,.014-.011*smoothstep(.17,1.28,x))*smoothstep(.34,.46,z)*step(n.y,.43));
                if(x<-.38)albedo=mix(albedo,trim,stripe(podLine,-.79,.043)*step(.535,y));
                if(n.y<.30 && x<-.40 && y<.589)albedo=second;
            }
            if(engine){
                if(x<.176 && y>.785)albedo=trim;
                if(mat==3.0 && x>.711 && y>.476 && z>.018){
                    float arc=z+.63*(.944-y);
                    vec2 cell=vec2((x-.41*arc)*9.83,arc*10.22);
                    cell.x+=.5*2.0*fract(floor(cell.y)*.5);
                    vec2 star=fract(cell)-.5;
                    float radius=length(star);
                    float arm=abs(sin(1.5*atan(star.y,star.x)-2.36));
                    float badge=1.0-smoothstep(.088,.114,radius*(arm+.312));
                    albedo=mix(albedo,pearl,badge*(.87-.46*smoothstep(.93,1.64,x)));
                }
                uv=vec2(.5+side*(x-.455)/.325,(.914-y-.057*(x-.455))/.048);
                albedo=ink(albedo,vec2(315.0,1073.0),vec2(412.0,46.0),uv);
                uv=vec2(.5+side*(x-.56)/.288,(.797-y)/.039);
                albedo=mix(albedo,pearl,mask(vec2(315.0,1133.0),vec2(412.0,46.0),uv));
                uv=vec2(.5+side*(x-.395)/.429,(.693-y)/.057);
                albedo=mix(albedo,pearl,mask(vec2(315.0,893.0),vec2(412.0,46.0),uv));
                if(mat==3.0 && x>.14 && x<.433 && z>.086 && y>.62){
                    vec2 badge=vec2(x-.277,(z-.202)+(.761-y)*.66);
                    float ring=length(badge);
                    vec3 signal=vec3(.96,.143,.049);
                    albedo=mix(albedo,pearl,stripe(ring,.032,.0017));
                    float stem=stripe(badge.x,-.011,.0024)*step(abs(badge.y),.018);
                    float strokes=(stripe(abs(badge.y),.016,.0021)+stripe(badge.y,.0,.0021))*step(abs(badge.x),.013);
                    albedo=mix(albedo,signal,sat(stem+strokes));
                }
            }
            if(mat==2.0 && z>.398 && n.z*side>.05){
                uv=vec2(.5+(x-.295)*side/.798,(.453-y-.024*x)/.084);
                albedo=mix(albedo,pearl,mask(vec2(7.0,row+8.0),vec2(740.0,64.0),uv));
            }
            if(mat==1.0 && !nose && z>.18 && n.y>.52){
                uv=vec2(.5+side*(x+.139)/.319,(z-.219)/.034);
                albedo=mix(albedo,pearl,mask(vec2(315.0,893.0),vec2(412.0,46.0),uv));
            }
            if(mat==2.0 && n.y>.23 && x>-.25 && x<.678 && z>.53){
                float border=.648-.326*smoothstep(.026,1.72,x);
                uv=vec2(.5+side*(x-.152)/.635,(z-border+.021)/.042);
                albedo=mix(albedo,second,smoothstep(border-.028,border-.023,z)*step(z,border+.022));
                albedo=mix(albedo,pearl,mask(vec2(7.0,row+8.0),vec2(740.0,64.0),uv));
            }
        }else{
            albedo=livery(p,n,mat,team,race,base,second,trim,dx,TEX_PASS);
        }
        if((nose && n.y>.3) || mat==13.0){
            float digits=team==2.0?.117:.195;
            uv=nose?vec2(.5+p.z/digits,(-x+dx-1.011)/.14):
                vec2(.5+side*(x-1.238)/digits,(.768-y)/.113);
            float num=mask(vec2(1820.0,row+4.0),vec2(202.0,71.0),uv);
            vec3 digit=team==0.0?(nose?black:trim):(dot(albedo,vec3(.26,.62,.12))>.56?black:pearl);
            albedo=mix(albedo,digit,num);
        }
    }else if(mat==4.0){albedo=trim;}
    else if(mat==5.0){
        float ax=x<0.0?-1.645+dx:1.745;
        vec2 off=vec2((x-ax)*side,(x<0.0?.353:.355)-y);
        if(IS_TRACK)off=wheelPoint(p,dx)*vec2(1.,-1.);
        float rad=length(off);
        albedo=vec3(.069,.067,.073);
        if(z>.904 && rad>.222 && rad<.349){
            uv=off/.712+.5;
            vec4 tire=IS_TRACK?PRINT_AT(uv*768.0+vec2(0.,2296.)):READ(uv*768.0+vec2(0.0,1280.0));
            vec3 compound=team==1.0||team==8.0?vec3(1.0,.156,.114):
                          (team==2.0||team==3.0||team==6.0?vec3(1.0,.814,.18):vec3(.92));
            if(IS_TRACK){
                compound=(team==2.||team==3.||team==4.)?vec3(1.,.135,.111):
                         ((team==5.||team==6.||team==9.)?vec3(.989,.789,.15):vec3(.936));
            }
            albedo=mix(vec3(.096,.092,.098),compound*tire.rgb,tire.a*.968);
            float sidewall=step(.71,fract(atan(off.y,off.x)*166.0))*
                (stripe(rad,.241,.009)+stripe(rad,.310,.004));
            albedo+=vec3(.024*sidewall);
        }else if(rad>.332){
            float seam=stripe(z,x<0.0?(IS_TRACK?.784:.79):.744,.0016);
            albedo+=vec3(.009)*sin(z*2182.0)*.54+vec3(.024)*seam;
        }
    }else if(mat==6.0){albedo=vec3(.155,.157,.166);rough=.173;metalness=.88;}
    else if(mat==7.0){albedo=vec3(.72,.716,.726);rough=.114;metalness=.94;}
    else if(mat==9.0 && n.y>0.0){
        float q=z/.693;
        float t=(x+2.66-dx-geometry.y*(sqrt(q*q+.058)-.241))/(.46-.091*q*q);
        albedo=carbon;
        if(team==0.0) {
            if(race){
                uv=vec2(q,1.0-t);
                albedo=READ(vec2(801.0,1281.0)+clamp(uv,0.0,1.0)*vec2(1245.0,765.0)).rgb;
                albedo=mix(albedo,black,smoothstep(.26,.294,z)*(1.0-smoothstep(.472,.57,z))*smoothstep(.647,.72,t));
                rough=.244;
                metalness=.19;
                uv=vec2(.5+side*(z-.397)/.4,(.173-t)/.121);
                albedo=mix(albedo,pearl,mask(vec2(315.0,893.0),vec2(412.0,46.0),uv));
            }
            uv=vec2(.5+side*(z-.401)/.228,(.94-t)/.075);
            albedo=mix(albedo,pearl,mask(vec2(315.0,1013.0),vec2(412.0,46.0),uv));
            uv=vec2(.5+side*(z-.401)/.231,(.847-t)/.109);
            albedo=mix(albedo,pearl,mask(vec2(315.0,953.0),vec2(412.0,46.0),uv));
            if(t>.516)albedo=mix(albedo,trim,stripe(z,.566,.016));
         }else{
            float tip=smoothstep(.48,.49,z);
            vec3 edge=team==1.0&&race?vec3(1.0,.734,.20):trim;
            albedo=mix(carbon,base,.89*smoothstep(.387,.42,t));
            albedo=mix(albedo,edge,stripe(t,.41,.027)+.84*tip*stripe(t,.854,.076));
            if(race){
                float cut=fract(t*3.0+q*4.0);
                albedo=mix(albedo,edge,step(.56,cut)*smoothstep(.62,.96,q)*.86);
            }
            uv=vec2(.5+side*(z-.382)/.334,(.31-t)/.17);
            albedo=mix(albedo,pearl,mask(vec2(1330.0,row+11.0),vec2(446.0,58.0),uv));
        }
    }else if(mat==9.0){albedo=carbon;}
    else if(mat==10.0){
        albedo=team==1.0?base:second;
        float span=team==0.0 && n.x<0.0?.647:.814;
        float wingTop=rear.x+.214+.5*rear.y*sq(z/.531);
        uv=vec2(.5+(n.x<0.0?p.z:-p.z)/span,(wingTop-y)/.071);
        float lettering=mask(vec2(1330.0,row+11.0),vec2(446.0,58.0),uv);
        vec3 tint=dot(albedo,vec3(.3,.59,.11))>.62?black:pearl;
        if(z>.441 && z<.464)albedo=trim;
        if(n.x>0.0 && team==0.0)lettering=mask(vec2(8.0,893.0),vec2(288.0,46.0),uv);
        albedo=mix(albedo,tint,lettering);
    }else if(mat==15.0 || mat==17.0 || mat==18.0 || mat==19.0){
        albedo=carbon;
        if(team==0.0){
            if(mat==17.0 && side*n.z>.0){
                uv=vec2(.5+side*(x+2.337)/.393,(.232-y)/.072);
                albedo=ink(albedo,vec2(315.0,1073.0),vec2(412.0,46.0),uv);
                uv=vec2(.5+side*(x+2.154)/.201,(.343-y)/.073);
                albedo=mix(albedo,pearl,mask(vec2(1234.0,893.0),vec2(234.0,89.0),uv));
            }else if(mat==15.0 && side*n.z>.0){
                uv=vec2(.5+side*(x-2.26)/.334,(.861-y)/.054);
                albedo=mix(albedo,pearl,mask(vec2(315.0,1193.0),vec2(412.0,46.0),uv));
                uv=vec2(.5+side*(x-2.26)/.302,(.725-y)/.042);
                albedo=mix(albedo,pearl,mask(vec2(8.0,893.0),vec2(288.0,46.0),uv));
            }else if(mat==18.0){
                if(n.y>.46)albedo=trim;
                if(n.y>.51 && abs(x+.507+.17*(z-.505))>.030)albedo=carbon;
                uv=vec2(.5+side*(z-.553)/.131,(.73-y)/.019);
                albedo=mix(albedo,pearl,mask(vec2(315.0,1013.0),vec2(412.0,46.0),uv));
            }else if(mat==19.0 && side*n.z>.0){
                uv=vec2(.5+side*(x+.682)/.377,(.305-y)/.071);
                albedo=mix(albedo,pearl,mask(vec2(1234.0,1005.0),vec2(235.0,61.0),uv));
            }
         }else{
            albedo=mat==18.0?trim:base;
            if(mat==19.0){
                albedo=second;
                float strake=y+.084*(x+.766);
                bool split=team==2.0 || team==3.0 || team==5.0 || team==6.0 || team==9.0;
                if(race && !split)albedo=mix(albedo,trim,stripe(strake,.184,.009));
                if(side*n.z>.32){
                    uv=vec2(.5+side*(x+.687)/.316,(.321-y-.024*(x+.617))/.053);
                    if(team==1.0)uv.x=.5+side*(x+.682)/.202;
                    vec3 printInk=dot(second,vec3(.27,.61,.12))>.53?black:pearl;
                    albedo=mix(albedo,printInk,mask(vec2(983.0,893.0+team*34.0),vec2(211.0,25.0),uv));
                }
            }
            if(mat==17.0 && y<.157)albedo=trim;
            if(mat==15.0 && y<.72)albedo=second;
            if(side*n.z>.45 && (mat==15.0||(mat==17.0&&z<.716))){
                float cx=mat==15.0?2.26:-2.29+dx;
                float cy=mat==15.0?.793:.21;
                uv=vec2(.5+side*(x-cx)/.285,(cy+.034-y)/.067);
                albedo=mix(albedo,dot(albedo,vec3(.28,.61,.11))>.6?black:pearl,
                           mask(vec2(751.0,893.0+team*34.0),vec2(211.0,25.0),uv));
            }
        }
    }else if(mat==20.0){albedo=vec3(.71,.94,.033);}
    else if(mat==21.0){
        float grain=sin(z*1671.0+.7*sin(x*39.0))+sin(z*583.0+x*5.0);
        albedo=vec3(.49,.366,.239)+.026*vec3(grain);
        rough=.53;
        metalness=.02;
    }
    else if(mat==11.0){
        albedo=team==1.0||team==4.0||team==7.0?base:second;
        uv=vec2(.5+side*(x+.271)/.246,(.846-y-.164*(x+.271))/.027);
        if(z>.154 && side*n.z>.25) {
            float logo=team==0.0?mask(vec2(8.0,893.0),vec2(288.0,46.0),uv):
                               mask(vec2(983.0,893.0+team*34.0),vec2(211.0,25.0),uv);
            albedo=mix(albedo,dot(albedo,vec3(.26,.62,.12))>.6?black:pearl,logo);
        }
        if(x<-.467 && y>.827 && z<.102)albedo=trim;
        if(team==0.0 && y>.845 && x<-.432)albedo=ink(albedo,vec2(1648.0,900.0),vec2(156.0),vec2(.5+p.z/.047,(-x-.444)/.047));
    }
    else if(mat==12.0){return vec4(.96,.038,.014,1.0);}
    else if(mat==23.0){albedo=vec3(.43,.51,.62);rough=.05;metalness=.99;}
    else if(mat==24.0){
        float axle=x<0.0?-1.645+dx:1.745;
        vec2 q=vec2(x-axle,y-(x<0.0?.353:.355));
        float rad=length(q);
        float marks=.056*sin(rad*6180.)*(1.0-smoothstep(.00044,.0018,footprint))
                    +.037*sin(rad*937.)*(1.0-smoothstep(.002,.005,footprint));
        albedo=vec3(.43,.42,.41)+marks;
        rough=.312-.60*marks;
        metalness=.63;
    }
    else if(mat==25.0){albedo=vec3(.532,.365,.275);rough=.249;metalness=.80;}
    else if(mat==26.0){albedo=vec3(.121,.117,.124)+.023*sin(p.z*2442.0);rough=.55;}
    else if(mat==27.0){
        uv=vec2((p.z+.045)/.09,(.616-y)/.033);
        float glyph=mask(vec2(1488.0,1231.0),vec2(310.0,40.0),uv);
        return vec4(mix(vec3(.016,.025,.035),vec3(.43,.97,.76),glyph),1.0);
    }
    else if(mat==28.0){
        float heat=sat((x-2.104)/.071);
        albedo=mix(vec3(.625,.422,.232),vec3(.297,.214,.328),smoothstep(.02,.52,heat));
        albedo=mix(albedo,vec3(.247,.353,.52),smoothstep(.57,.88,heat));
        albedo=mix(albedo,vec3(.716,.674,.567),smoothstep(.91,.98,heat));
        rough=.249+.028*sin(x*1467.0);
        metalness=.94;
    }
    else if(mat==0.0 || mat==8.0){
        albedo=mat==8.0?vec3(.009):carbon;
        if(IS_TRACK&&race&&team==8.&&mat==0.){
            float enamel=vfPedestal(p);
            albedo=mix(albedo,vec3(.909804,.905882,.894118),enamel);
            // Only the finish switches to the shoulder binder. Geometry,
            // visibility, the two mirror shells and inner rail stay put.
            if(enamel>.5)mat=2.;
        }
        if(IS_TRACK&&race&&team==0.&&mat==0.&&x>-.582&&x<-.480&&z<.170&&y>.817&&y<.878&&n.y>.20){
            float deck=x-circuitStations(team).y-.052*sq(z/.201);
            albedo=mix(albedo,trim,saddleStripe(deck,z));
        }
        rough=mat==8.0?.76:.29;
        metalness=.19;
        if(IS_TRACK&&race&&team==1.&&mat==0.){
            albedo=sfOuter(p,albedo);
            if(albedo.g>.15){rough=.313;metalness=.037;}
        }
        if(IS_TRACK&&race&&team==10.&&mat==0.&&x<-.12&&y>.75&&y<.94)
            albedo=mix(albedo,vec3(.0314,.0353,.0510),.934*satinCheek(p));
        if(IS_TRACK&&race&&team==4.&&mat==0.&&x>.150&&x<.305&&y>.938&&y<1.020&&z>.152&&z<.188){
            // Sample the original 135 x 62 mm print from the port-side atlas.
            // Widen the transfer to 155 x 82 mm and make both faces legible.
            vec2 uv=vec2(sign(p.z)*(x-.2275)/.155,(y-.979)/.082);
            float ink=PRINT_AT(vec2(1816.82,119.31)+uv*vec2(98.55,-45.26)).r;
            float fill=onIntakePlate(p,n)*smoothstep(.085,.923,ink);
            albedo=mix(albedo,vec3(.953,.949,.925),fill);
        }
        // Separate the single-side R26 attachment from the carbon intake.
        // The sockets are in the mesh. Only the end land and the bevel
        // receive a lighter finish. Leave the blind pocket in shadow.
        if(IS_TRACK&&race&&team==9.&&mat==0.&&x>.097&&x<.217&&y>.917&&y<.976&&p.z>.144&&p.z<.220){
            bool endPlate=p.z>.21894&&n.z>.92;
            bool sleeve=y>.954&&p.z>.177&&p.z<.215&&x>.119;
            albedo=sleeve?vec3(.123,.137,.157):vec3(.171,.188,.208);
            rough=sleeve?.218:.366;
            metalness=sleeve?.24:.115;
            float radial=min(length(p.xy-vec2(.1245,.94125)),length(p.xy-vec2(.16725,.94125)));
            if(endPlate){
                albedo=vec3(.382,.399,.421);
                metalness=.28;
                rough=.415;
            }else if(radial<.00665&&p.z>.2105){
                bool land=p.z>.21805;
                albedo=land?vec3(.326,.344,.370):vec3(.045,.050,.059);
                rough=land?.263:.69;
                metalness=land?.46:.03;
            }
        }
    }
#ifdef BAKE_PIGMENT
    return vec4(albedo,1.0);
#else
    return vec4(finishPaint(p,n,v,albedo,base,occ,mat,gloss,settings.w,settings.y,footprint,angular,rough,metalness,
                           spread>.0?-1.:team,rig,lighting,nearbyLight,arch,TEX_PASS),1.0);
#endif
}

#ifndef BAKE_PIGMENT
#include "wet.glsl"
// The first pass looks up from the other side of the stage. Keep the
// reflected height in its premultiplied alpha to soften distant contours.
vec4 reflection(vec4 color,vec3 p,vec3 eye,float tag,vec2 uv,vec4 stage,MIRROR_ARG) {
    if(stage.z>.5)return color*(1.0-smoothstep(.08,1.14,p.y));
    if(tag!=16.0)return color;
    if(stage.w<.5)return vec4(color.rgb,color.a+color.b*(1.-color.a));
    vec3 view=normalize(eye-p);
    float grazing=1.0-sat(view.y);
    float wet=step(1.5,stage.w);
    float edge=(1.0-smoothstep(4.35,7.9,abs(p.x)))*(1.0-smoothstep(2.0,4.26,abs(p.z)));
    float grain=grain3(floor(p*453.0));
    float scuff=grain3(floor(p*81.0));
    vec2 ripple=vec2(grain-.5,scuff-.5)*vec2(.004,.007);
    float blur=1.77+.41*grain+.53*scuff;
    // A wet surface viewed at a grazing angle stretches the footprint
    // of a reflection along the view direction. Keep the contact patch
    // sharp and broaden the lobe out towards the camera.
    float travel=wet*smoothstep(2.03,5.6,-p.x);
    float radius=clamp(log2(.00087/stage.x),-1.1,1.46);
    blur=max(.0,blur+radius+mix(.93,.82*travel,wet));
    vec2 hit=uv+ripple*(1.0-.54*travel);
    vec4 returnLight=REFLECTED(hit,blur);
    if(wet>.5){
        vec2 stepY=vec2(.0,.043*min(2.,stage.y/stage.x)*(.021+.979*travel));
        vec4 nearPair=REFLECTED(hit-stepY,blur)+REFLECTED(hit+stepY,blur);
        vec4 farPair=REFLECTED(hit-2.*stepY,blur)+REFLECTED(hit+2.*stepY,blur);
        returnLight=.375*returnLight+.25*nearPair+.0625*farPair;
    }
    // The near-horizontal view sees a much brighter specular lobe from the
    // water film. Keep the floor's own reflections in uncovered pixels.
    float satin=.074+.364*pow(grazing,3.4);
    float water=.038+.962*pow(grazing,2.42);
    float levelOfLight=mix(satin,water,wet)*(.969+.048*grain)*edge;
    // Ground occlusion darkens concrete, while the specular lobe on the
    // water film can still return light under an overhanging front wing.
    float energy=mix(levelOfLight,sqrt(max(.0,levelOfLight)),wet)*(1.-.181*travel);
    float reflected=energy*returnLight.a;
    float contactTerm=color.a*(1.0-.13*wet*reflected);
    float coverage=mix(contactTerm,1.0,reflected*mix(.095,1.,wet));
    vec3 reflectedColour=returnLight.rgb*energy*vec3(.985,.967,.946)*mix(.73,1.,wet);
    float cone=wet*smoothstep(.85,.99,-view.x)*smoothstep(.35,1.9,-p.x)
              *(1.-smoothstep(1.09,1.4,abs(p.z)))*edge;
    if(cone>.001 && coverage>.001){
        vec2 floorUV=(p.xz+vec2(8.,1.4))/vec2(8.,2.8);
        float roughScale=.942+.089*scuff+.079*grain;
        vec3 beam=vec3(.0);
        // WET_LAMPS
        // Only the uncovered portion of the background can show through.
        // Blend the filtered mirror, direct beams and concrete return in
        // approximate display-linear space. The lamp integral uses AgX.
        vec3 logBeam=clamp(log2(1.+256.*beam)/14.,vec3(0.),vec3(1.));
        float shadow=smoothstep(.015,.66,contactTerm);
        vec3 direct=DISPLAY((logBeam*31.+.5)/32.)*coverage*(1.033-.128*shadow);
        coverage=mix(coverage,max(coverage,returnLight.a),.821*cone);
        float scatter=mix(.114,.243,travel)*(1.-.933*shadow)*(.93+.14*grain);
        vec3 floorReturn=vec3(1.,.969,.926)*scatter*coverage;
        vec3 combined=floorReturn*floorReturn+direct*direct+.463*reflectedColour*reflectedColour;
        reflectedColour=mix(reflectedColour,sqrt(combined),cone);
    }
    // The moving lamp also illuminates exposed concrete and water.
    coverage+=color.b*(1.-coverage);
    reflectedColour+=color.rgb*(1.-reflectedColour);
    return vec4(min(vec3(coverage),reflectedColour),coverage);
}
#endif
