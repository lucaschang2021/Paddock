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
// Large diffusers and reflector cards at the sides of the real room. The
// width, position and angular blur of each source determine its reflection.
vec3 studio(vec3 r,vec3 p,float a,IBL_ARG) {
    vec3 h=normalize(r+p*vec3(.082,.136,.129));
    vec3 env=radiance(r,p,a,IBL_PASS);
    float y=h.y;
    float blur=.003+1.81*a*a;
    float side=abs(h.z);
    float lateral=ribbon(y-.245+.12*h.x,.044,blur+.008)*smoothstep(.54,.77,side);
    float upper=ribbon(y-.664-.22*h.x,.028,blur+.012)*smoothstep(.26,.57,side);
    float returnStrip=ribbon(y+.175-.09*h.x,.019,blur+.006)*smoothstep(.56,.78,side);
    float back=ribbon(y-.267+.031*h.z,.032,blur+.016)*smoothstep(.76,.95,h.x);
    float upright=ribbon(side-.46+.081*h.y,.045,blur+.027)*smoothstep(.71,.92,h.x);
    float light=card(h,normalize(vec3(-.08,.93,-.42)),.60,.14,.157+blur);
    float flag=1.0-.82*ribbon(h.z-.23*h.x,.061,.067+blur)*smoothstep(.36,.97,y);
    float ceiling=.061+.39*sat(y)+.105*sat(-y);
    vec3 panel=vec3(.99,.93,.835)*(ceiling+light*1.16)*flag;
    panel+=vec3(.24,.195,.141)*sat(h.x)+vec3(.134,.147,.179)*sat(-h.x);
    panel+=vec3(1.0,.928,.862)*(.9*back+2.1*upright+1.5*lateral+.77*upper+.32*returnStrip)*
            (6.5/(1.0+sq(a*7.5)));
    // A tinted reflector panel close to the floor. Keep the underside legible.
    panel+=vec3(.22,.243,.287)*smoothstep(.32,.78,-y);
    return panel+env*.163;
}
float twill(vec3 p,vec3 n) {
    vec3 w=n*n;
    vec2 q=(p.xz*w.y+p.yz*w.x+p.xy*w.z)*166.0;
    vec2 cell=vec2(q.x+q.y,q.x-q.y);
    float over=step(1.0,2.0*fract((floor(cell.x)-floor(cell.y))*.25));
    float yarn=mix(cell.x,cell.y,over);
    return .43*sin(fract(yarn)*3.14159265)+.36*over-.449+.086*sin(yarn*18.85);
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
vec3 finishPaint(vec3 p,vec3 n,vec3 v,vec3 pigment,float occ,float mat,float gloss,
                 float recipe,float footprint,float baseRough,float conductor,IBL_ARG) {
    bool body=mat==1.0 || mat==2.0 || mat==3.0 || mat==4.0 || mat==9.0 || mat==10.0 ||
        mat==11.0 || mat==13.0 || mat==15.0 || mat==17.0 || mat==18.0 || mat==19.0;
    bool rubber=mat==5.0;
    bool carbon=mat==0.0;
    bool polished=mat==6.0 || mat==7.0 || mat==23.0 || mat==24.0 || mat==25.0;
    float nv=max(.001,sat(dot(n,v)));
    float grazing=1.0-nv;
    float luma=dot(pigment,vec3(.26,.62,.12));
    float dark=1.0-smoothstep(.119,.27,luma);
    float rough=baseRough;
    float metal=conductor;
    float clear=.047+.26*sq(1.0-gloss);
    float coat=0.0;
    float flecks=0.0;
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
        if(recipe==2.0){rough=.267+.185*(1.0-gloss);metal=.82;flecks=.53;}
        if(recipe==3.0){
            rough=.187+.22*(1.0-gloss);metal=.59;flecks=.44;
            vec3 pearl=mix(vec3(.856,.989,1.12),vec3(1.095,1.0,.86),smoothstep(.18,.82,nv));
            dye=dye*pearl+vec3(.131,.124,.19)*grazing*(1.0-dark);
        }
        if(recipe==4.0){
            metal=.81;flecks=.56;
            vec3 shift=.54+.46*cos(vec3(.41,2.51,4.62)+6.55*nv+.55*r.y);
            dye=mix(dye,shift*max(.57,luma),(.105+.75*smoothstep(.05,.84,grazing))*(1.0-dark));
        }
        if(recipe==5.0){metal=.979;rough=.043+.26*sq(1.0-gloss);coat=.53;}
        // Lacquered black and vinyl lettering keep their own absorption.
        if(recipe!=5.0){
            metal*=1.0-.74*dark;
            rough=mix(rough,.125+.18*sq(1.0-gloss),dark);
            flecks*=1.0-.88*dark;
        }
        float print=smoothstep(.885,.96,min(pigment.r,min(pigment.g,pigment.b)));
        metal*=1.0-.81*print;
        clear+=.013*(noise2-.5)*detail;
    }
    if(carbon) {
        float weave=twill(p,n)*(1.0-smoothstep(.0025,.0063,footprint));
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
    float illum=.14+.53*sat(dot(n,key))+.32*sat(dot(n,bounce))+.23*sat(n.y)
              +.18*sat(-n.y)+.27*sat(-n.y)*sat(-v.y);
    float ao=occ*(.47+.53*occ);
    vec3 base=pow(max(vec3(0.0),(dye+.055)/1.055),vec3(2.4));
    vec3 diffuse=base*illum*(1.0-metal)*ao;
    vec3 incident=studio(r,p,rough,IBL_PASS);
    float f0=body?.009:(carbon?.013:(polished?.049:.018));
    vec3 tint=mix(vec3(f0),base,metal);
    vec3 brdf=microfacet(tint,nv,rough);
    vec3 spec=incident*brdf;
    vec3 film=vec3(0.0);
    if(body || carbon){
        vec3 fresnel=microfacet(vec3(.038),nv,clear);
        // A coating attenuates the lobes below it on entry and exit.
        vec3 transmit=1.0-coat*fresnel;
        diffuse*=transmit*transmit;
        spec*=transmit*transmit;
        film=studio(r,p,clear,IBL_PASS)*fresnel*coat;
        float scatter=pow(noise1,14.0)*detail;
        spec+=vec3(.97,.927,.88)*flecks*scatter*(.045+.118*luma)*sat(r.y);
    }
    if(rubber){
        float haze=grain3(floor(p*1438.0));
        spec=incident*(.0057+.053*pow(grazing,3.4))*(.63+.64*haze);
        float rim=pow(grazing,2.8)*smoothstep(.08,.22,p.y);
        spec+=vec3(.116,.099,.081)*rim*(.74+.4*noise1);
    }
    if(mat==8.0 || mat==26.0 || mat==21.0)spec*=.16;
    if(mat==26.0)diffuse+=vec3(.039,.035,.033)*(.83+.12*sin(2194.0*p.x)+.095*sin(2162.0*p.z))*sqrt(occ);
    if(mat==5.0 && abs(p.z)<.35)diffuse+=vec3(.015,.013,.012)*sqrt(occ);
    float visibility=sat(pow(nv+occ,exp2(-16.0*rough-1.0))-1.0+occ);
    visibility*=mix(.38,1.0,ao);
    if((mat==9.0 || mat==17.0 || mat==0.0) && nv<.76){
        float edge=mix(.26,1.0,smoothstep(.34,.76,nv));
        visibility*=edge;
    }
    vec3 result=diffuse+(spec+film)*visibility;
    return tonemap(result);
}
