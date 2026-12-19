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
float grain3(vec3 cell) {
    vec3 q=fract(cell*vec3(.1031,.1030,.0973));
    q+=dot(q,q.yzx+33.33);
    return fract((q.x+q.y)*q.z);
}
float ribbon(float d,float halfSize,float blur) {
    return 1.0-smoothstep(max(.0,halfSize-blur),halfSize+blur,abs(d));
}
// Studio Small 03, reflected from a finite room. The eight pre-integrated
// GGX lobes keep the broad base coat separate from the polished clearcoat.
vec3 radiance(vec3 r,vec3 p,float rough,IBL_ARG) {
    vec3 d=normalize(r+(p-vec3(0.0,.46,0.0))*vec3(.116,.133,.151));
    float az=atan(d.z,d.x)*.159154943+.502;
    vec2 st=vec2(az,acos(clamp(d.y,-1.0,1.0))*.318309886);
    float lod=rough<.15?rough*13.33333:2.0+3.0*log2(1.0+2.59*(rough-.15));
    vec3 raw=PROBE(st,clamp(lod,0.0,7.0));
    return (exp2(raw*12.0)-1.0)*.0625;
}
// Project the specular ray onto the real, finite area lights in photography.py.
// Softening an edge also reduces its peak so a small strip cannot turn into
// a broad white streak on rough paint. Coordinates here are +Y up, -X nose.
float softbox(vec3 r,vec3 p,float spread,vec3 origin,vec3 focus,vec3 axis,vec2 size) {
    vec3 z=normalize(origin-focus);
    vec3 y=normalize(cross(z,axis));
    vec3 x=cross(y,z);
    vec3 offset=origin-p;
    float cosine=dot(z,r);
    float t=dot(z,offset)/max(.015,cosine);
    vec3 q=r*t-offset;
    vec2 d=abs(vec2(dot(q,x),dot(q,y)));
    vec2 radius=.5*size;
    float w=spread*abs(t)+.0001;
    vec2 edge=1.0-smoothstep(abs(radius-w),radius+w,d);
    edge*=radius/max(radius,vec2(w));
    return edge.x*edge.y*smoothstep(.04,.39,cosine);
}
vec3 studio(vec3 r,vec3 p,float a,float front,float overhead,float angular,IBL_ARG) {
    vec3 env=radiance(r,p,a,IBL_PASS);
    // Thin strips can be smaller than a pixel on a steering wheel or a
    // spoke. Broaden their reflected edge over the pixel's normal cone.
    float b=sqrt(sq(.013+2.43*a*a)+sq(angular));
    vec3 target=vec3(-.35,.41,0.0),X=vec3(1.0,.0,.0),Z=vec3(.0,.0,1.0);
    float silk=softbox(r,p,b,vec3(-.5,4.33,2.55),target,X,vec2(5.5,1.48));
    float fill=softbox(r,p,b,vec3(1.85,3.66,-3.05),target,X,vec2(4.15,1.45));
    float top=softbox(r,p,b,vec3(-.52,4.7,mix(-.58,.14,overhead)),vec3(-.62,.29,.0),X,vec2(5.7,.112));
    float cool=softbox(r,p,b,vec3(.86,1.66,2.95),vec3(.29,.47,0.),X,vec2(5.52,.114));
    float warm=softbox(r,p,b,vec3(-.63,1.26,-2.66),vec3(-.85,.43,0.),X,vec2(4.95,.104));
    float catchLight=softbox(r,p,b,vec3(-3.35,2.69,.62),vec3(-1.93,.354,0.0),Z,vec2(1.81,.139));
    float rear=softbox(r,p,b,vec3(3.46,2.75,-1.39),vec3(1.2,.447,0.0),Z,vec2(3.7,.35));
    float bank=softbox(r,p,b,vec3(-3.67,2.31,-1.71),vec3(-1.56,.34,0.0),Z,vec2(2.73,.77));
    float s=sign(p.z+r.z*2.0+.00001);
    float rim=softbox(r,p,b,vec3(2.72,1.52,s*2.46),vec3(-1.26,.45,0.0),Z,vec2(.183,2.64));
    float shoulder=softbox(r,p,b,vec3(.57,1.02,s*1.41),vec3(-1.6,.41,.76*s),Z,vec2(.103,1.26));
    float portrait=1.0-sat(front+overhead);
    float bounceCard=softbox(r,p,b,vec3(-1.09,1.58,-2.23),vec3(-.26,.67,.0),X,vec2(1.38,.145));
    vec3 panel=vec3(1.,.946,.881)*(silk*mix(4.32,2.31,front)+top*(9.2-5.31*overhead-1.82*front)
                                 +catchLight*11.1+bounceCard*10.2*overhead);
    panel+=vec3(.817,.895,1.)*(fill*mix(3.53,1.98,front)+cool*12.4+bank*3.8*portrait);
    panel+=vec3(1.,.83,.665)*(warm*15.15+rear*9.94*portrait+(rim*15.4+shoulder*16.7)*front);
    if(front>.0){
        // A pair of tall diffusers outside the rear wheels shapes the
        // far edge of the monocoque when viewed down the car's centreline.
        float wings=softbox(r,p,b+.007,vec3(3.11,1.89,s*1.78),vec3(-2.08,.4,0.),Z,vec2(.174,2.14));
        panel+=vec3(1.,.896,.772)*(wings*front*5.15);
    }
    // A dim perimeter curtain, bounced light from the floor and skylight.
    float sky=sat(r.y);
    float floorLight=smoothstep(.17,.72,-r.y);
    float fog=smoothstep(.69,.98,r.x)*ribbon(r.y-.18,.238,.114+b);
    vec3 bounce=vec3(.026,.027,.030)+vec3(.124,.116,.115)*floorLight;
    bounce+=vec3(.265,.262,.261)*sky+vec3(.214,.19,.173)*fog*(1.0-.12*front);
    // Approximate spill from the two lamps in the scattering volume. A
    // reflection sample follows the ray to the fog, not the screen pixel.
    if(front>0.0 && r.x>.58){
        vec3 lightPoint=p+r*((4.46-p.x)/r.x);
        vec2 field=vec2(abs(lightPoint.z)-.127,lightPoint.y-1.483);
        float halo=exp2(-dot(field,field)/(1.5+b*19.));
        bounce+=front*fog*halo*vec3(.105,.019,.007);
    }
    return panel+bounce+env*mix(.118,.053,front);
}
float twill(vec3 p,vec3 n) {
    vec2 q=vec2(p.x+.44*p.z,p.y-p.z)*151.0;
    vec2 cell=vec2(q.x+q.y,q.x-q.y);
    float over=step(1.0,2.0*fract((floor(cell.x)-floor(cell.y))*.25));
    float yarn=mix(cell.x,cell.y,over);
    return .43*sin(fract(yarn)*3.14159265)+.43*over-.491+.086*sin(yarn*18.85);
}
vec3 microfacet(vec3 f0,float nv,float a) {
    // DFG fit for the integrated microfacet response at N.V.
    vec4 k=vec4(-1.0,-.0275,-.572,.022)*a+vec4(1.0,.0425,1.04,-.04);
    float ab=min(k.x*k.x,exp2(-9.28*nv))*k.x+k.y;
    vec2 fit=vec2(-1.04,1.04)*ab+k.zw;
    return max(vec3(0.0),f0*fit.x+fit.y);
}
vec3 tonemap(vec3 c) {
    // Continuous shoulder for stops above middle grey. Keep shadow contrast
    // when converting from linear radiance into the two unorm render targets.
    vec3 v=max(vec3(.0),c);
    vec3 hot=max(v-.38,vec3(0.0));
    v=min(v,vec3(.38))+.62*hot/(.62+hot);
    vec3 srgb=1.055*pow(v,vec3(.416666667))-.055;
    return mix(v*12.92,srgb,step(vec3(.0031308),v));
}
// Three-wavelength thin-film approximation. The optical path shortens
// towards grazing views. Use the RGB substrate reflectance to estimate a
// real effective refractive index, not a measured complex metal spectrum.
vec3 interference(vec3 substrate,float nv,float index,float nanometres) {
    vec3 root=sqrt(clamp(substrate,vec3(.0001),vec3(.997)));
    vec3 baseIndex=(1.0+root)/(1.0-root);
    float r01=(1.0-index)/(1.0+index);
    vec3 r12=(index-baseIndex)/(index+baseIndex);
    float pathLength=2.0*nanometres*sqrt(index*index-1.0+nv*nv);
    vec3 both=2.0*r01*r12*cos(6.2831853*pathLength/vec3(638.,537.,456.));
    return (r01*r01+r12*r12+both)/(1.0+r01*r01*r12*r12+both);
}
vec3 finishPaint(vec3 p,vec3 n,vec3 v,vec3 pigment,vec3 primary,float occ,float mat,float gloss,
                 float recipe,float footprint,float angular,float baseRough,float conductor,IBL_ARG) {
    bool body=mat==1.0 || mat==2.0 || mat==3.0 || mat==4.0 || mat==9.0 || mat==10.0 ||
        mat==11.0 || mat==13.0 || mat==15.0 || mat==17.0 || mat==18.0 || mat==19.0;
    bool rubber=mat==5.0;
    bool carbon=mat==0.0;
    bool polished=mat==6.0 || mat==7.0 || mat==23.0 || mat==24.0 || mat==25.0 || mat==28.0;
    float nv=max(.001,sat(dot(n,v)));
    float grazing=1.0-nv;
    float luma=dot(pigment,vec3(.26,.62,.12));
    float dark=1.0-smoothstep(.119,.27,luma);
    float rough=baseRough;
    float metal=conductor;
    float clear=.099+.26*sq(1.0-gloss);
    float coat=0.0;
    float flecks=0.0;
    float optical=0.0;
    vec3 dye=pigment;
    vec3 r=reflect(-v,n);
    float detail=1.0-smoothstep(.0009,.0048,footprint);
    float noise1=grain3(floor(p*1180.0));
    float noise2=grain3(floor(p*574.0));
    if(body) {
        coat=.54+.44*gloss;
        rough=.176+.29*sq(1.0-gloss);
        metal=.21;
        if(recipe==1.0){rough=.32+.25*(1.0-gloss);metal=.31;coat=.25;clear=rough*.72;}
        if(recipe==2.0){rough=.255+.185*(1.0-gloss);metal=.82;flecks=.53;}
        if(recipe==3.0){rough=.187+.22*(1.0-gloss);metal=.65;flecks=.44;optical=.43;}
        if(recipe==4.0){metal=.77;flecks=.56;optical=.89;}
        if(recipe==5.0){metal=.979;rough=.043+.26*sq(1.0-gloss);coat=.53;}
        // Lacquered black and vinyl lettering keep their own absorption.
        if(recipe!=5.0){
            metal*=1.0-.74*dark;
            rough=mix(rough,.168+.18*sq(1.0-gloss),dark);
            flecks*=1.0-.88*dark;
        }
        float print=smoothstep(.885,.96,min(pigment.r,min(pigment.g,pigment.b)));
        if(optical>0.0)print*=smoothstep(.009,.018,distance(pigment,primary));
        optical*=(1.0-dark)*(1.0-print);
        metal*=1.0-.81*print;
        clear+=.013*(noise2-.5)*detail;
    }
    if(carbon) {
        float weave=twill(p,n)*(1.0-smoothstep(.0019,.0058,footprint));
        dye=vec3(.084,.084,.087)+vec3(weave*.246);
        metal=.34;
        rough=.218+weave*.217;
        clear=.112+weave*.092;
        coat=.51+weave*.43;
    }
    if(rubber){
        // Moulding line, rubber marbling and torn grains are in object space.
        float j=sin(724.0*p.z+7.3*sin(p.z*91.0)+13.0*noise1);
        float wear=grain3(floor(p*181.0));
        float groove=sin(462.0*p.z+1.5*sin(p.z*697.0)+sin(p.y*21.0));
        rough=.632+.073*(wear-.5)+.031*groove;
        dye*=.846+.19*noise1+.136*noise2+.064*j+.079*groove;
        metal=.0;
    }
    vec3 key=normalize(vec3(-.58,1.0,.89));
    vec3 bounce=normalize(vec3(.91,.89,-.78));
    float illum=.105+.62*sat(dot(n,key))+.365*sat(dot(n,bounce))+.32*sat(n.y)
              +.18*sat(-n.y)+.27*sat(-n.y)*sat(-v.y);
    float ao=occ*(.21+.79*occ);
    vec3 base=pow(max(vec3(0.0),(dye+.055)/1.055),vec3(2.4));
    vec3 diffuse=base*illum*(1.0-metal)*ao;
    float front=smoothstep(.895,.989,-v.x);
    float overhead=smoothstep(.885,.994,v.y);
    vec3 incident=studio(r,p,rough,front,overhead,angular,IBL_PASS);
    float f0=body?.009:(carbon?.013:(polished?.049:.018));
    vec3 tint=mix(vec3(f0),base,metal);
    if(optical>.0){
        bool pearl=recipe==3.0;
        float thickness=(pearl?276.:380.)+(noise1-.5)*16.0*detail;
        tint=mix(tint,interference(tint,nv,pearl?1.38:1.34,thickness),optical);
    }
    vec3 brdf=microfacet(tint,nv,rough);
    vec3 spec=incident*brdf;
    vec3 film=vec3(0.0);
    if(body || carbon){
        vec3 fresnel=microfacet(vec3(.038),nv,clear);
        // A coating attenuates the lobes below it on entry and exit.
        vec3 transmit=1.0-coat*fresnel;
        diffuse*=transmit*transmit;
        spec*=transmit*transmit;
        // Subtle surface slope from the clear layer, separate from the
        // buried particles. Fade both with the projected pixel footprint.
        float slope=1.0-smoothstep(.0015,.006,footprint);
        vec3 peel=vec3(noise2,grain3(floor(p*352.0)),noise1)-.5;
        vec3 coatRay=normalize(r+(peel-n*dot(peel,n))*(.009*slope));
        film=studio(coatRay,p,clear,front,overhead,angular,IBL_PASS)*fresnel*coat;
        if(flecks>.0){
            // Individual, object-fixed flakes catch different light as the
            // camera moves. Their variance tends to zero at a distance.
            float area=min(1.,.00127/max(footprint,.00001));
            vec3 oriented=normalize(n+peel*.68);
            vec3 reflected=reflect(-v,oriented);
            float alignment=max(sat(dot(reflected,key)),sat(dot(reflected,bounce)));
            float scatter=pow(alignment,56.0)*pow(noise1,3.0)*detail;
            spec*=1.0+(noise1+noise2-1.0)*flecks*.33*area;
            spec+=vec3(.97,.927,.88)*flecks*scatter*(.075+.235*luma);
        }
    }
    if(rubber){
        float haze=grain3(floor(p*1438.0));
        spec=incident*(.0057+.053*pow(grazing,3.4))*(.98+.20*(haze-.4)*detail);
        float rim=pow(grazing,3.3)*smoothstep(.08,.22,p.y);
        spec+=vec3(.116,.099,.081)*rim*(.89+.13*noise1);
    }
    if(mat==8.0 || mat==26.0 || mat==21.0)spec*=.16;
    if(mat==8.0)diffuse+=vec3(.012,.010,.009)*sqrt(occ)*sat(n.y);
    if(mat==26.0)diffuse+=vec3(.039,.035,.033)*(.83+.12*sin(2194.0*p.x)+.095*sin(2162.0*p.z))*sqrt(occ);
    if(mat==5.0 && abs(p.z)<.35)diffuse+=vec3(.015,.013,.012)*sqrt(occ);
    float visibility=sat(pow(nv+occ,exp2(-16.0*rough-1.0))-1.0+occ);
    visibility*=mix(.38,1.0,ao);
    if(mat==1.0 && p.x<-.67 && n.y>.42){
        // Thin black vinyl on the bright nose has a softer top surface.
        float decal=dark*smoothstep(.31,.69,dot(primary,vec3(.26,.62,.12)));
        visibility*=1.0-.68*decal;
    }
    if((mat==9.0 || mat==17.0 || mat==0.0) && nv<.76){
        float edge=mix(.355,1.0,smoothstep(.34,.76,nv));
        visibility*=edge;
    }
    vec3 result=diffuse+(spec+film)*visibility;
    return tonemap(result);
}
