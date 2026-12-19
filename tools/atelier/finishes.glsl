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
// A studio with long white diffusion frames, dark flags, warm kicker and
// two narrow edge strips. Parallax along the body comes from the hit point.
vec3 studio(vec3 r,vec3 p,float rough) {
    vec3 h=normalize(r+p*vec3(.116,.082,.144));
    float y=h.y;
    float side=abs(h.z);
    float roll=rough*.45+.008;
    float ceiling=smoothstep(.06,.88,y);
    float floorLight=1.0-smoothstep(-.41,-.04,y);
    float skylight=.045+.41*ceiling+.094*floorLight;
    float bank=side-.44+.225*h.x+.068*p.x;
    float shade=ribbon(bank,.199,.075+roll)*smoothstep(.3,.78,y);
    skylight*=1.0-.71*shade;
    float broad=card(h,normalize(vec3(-.16,1.0,-.54)),.86,.231,.28+roll);
    broad+=.71*card(h,normalize(vec3(.41,.93,.65)),.88,.155,.18+roll);
    broad+=.49*ribbon(y-.27+.22*h.x,.19,.22+roll)*side;
    float stripLights=ribbon(y-.48+.16*h.x,.049,roll)*smoothstep(.14,.47,side);
    stripLights+=.52*ribbon(bank+.15,.025,roll)*smoothstep(.4,.62,y);
    stripLights+=.65*ribbon(y-.077,.024,.007+roll)*smoothstep(.09,.53,side);
    stripLights+=.63*card(h,normalize(vec3(-.995,.21,.08)),.77,.044,roll);
    stripLights+=.92*card(h,normalize(vec3(.93,.31,-.1)),.078,.63,roll);
    float edgeLight=ribbon(side-.75+.15*h.x,.043,.008+roll)*smoothstep(.06,.34,y);
    float blast=pow(sat(dot(h,normalize(vec3(-.41,1.0,.4)))),62.0/(.058+rough));
    float strength=1.0/(1.0+rough*5.6);
    vec3 light=vec3(.99,.989,1.0)*skylight+vec3(1.0,.957,.915)*broad*.61;
    light+=strength*vec3(1.0,.975,.946)*(4.6*stripLights+8.0*edgeLight+15.0*blast);
    // Amber fill on the upper surfaces and cool return from the floor.
    light+=vec3(.34,.16,.067)*ribbon(y-.12,.08,.08+roll)*sat(h.x);
    light+=vec3(.18,.193,.213)*ribbon(y+.30,.049,.14+roll);
    return light;
}
float twill(vec3 p,vec3 n) {
    // Twill with alternating fibre direction, filtered below a screen pixel.
    vec3 weights=n*n;
    vec2 q=(vec2(p.x,p.z)*weights.y+vec2(p.y,p.z)*weights.x+vec2(p.x,p.y)*weights.z)*155.0;
    vec2 w=vec2(q.x+q.y,q.x-q.y);
    float crossThread=step(1.0,2.0*fract((floor(w.x)-floor(w.y))*.25));
    float u=mix(w.x,w.y,crossThread);
    float line=sin(fract(u)*3.14159265);
    return (.55*line+.28*crossThread-.47+.12*sin(u*18.85));
}
vec3 finishPaint(vec3 p,vec3 n,vec3 v,vec3 pigment,float occ,float mat,float gloss,
                 float recipe,float footprint,float baseRough,float conductor) {
    bool body=mat==1.0 || mat==2.0 || mat==3.0 || mat==4.0 || mat==9.0 || mat==10.0 ||
        mat==11.0 || mat==13.0 || mat==15.0 || mat==17.0 || mat==18.0 || mat==19.0;
    bool rubber=mat==5.0;
    bool carbon=mat==0.0;
    bool polished=mat==6.0 || mat==7.0 || mat==23.0 || mat==24.0 || mat==25.0;
    float facing=sat(dot(n,v));
    float grazing=1.0-facing;
    float luma=dot(pigment,vec3(.26,.62,.12));
    float rough=baseRough;
    float metal=conductor;
    float coat=0.0;
    float flecks=0.0;
    vec3 dye=pigment;
    vec3 r=reflect(-v,n);
    if(body) {
        // Separate optical clearcoat from the flake-bearing colour coat.
        rough=.042+.35*sq(1.0-gloss);
        coat=.55+.45*gloss;
        metal=.20;
        if(recipe==1.0) {rough=.235+.30*(1.0-gloss);metal=.41;coat=.21;}
        if(recipe==2.0) {metal=.66;rough+=.106;flecks=.44;}
        if(recipe==3.0) {
            metal=.62;rough+=.035;flecks=.47;
            vec3 pearlTint=mix(vec3(.925,1.0,1.11),vec3(1.14,1.009,.858),smoothstep(.18,.82,facing));
            dye=mix(dye,dye*pearlTint+vec3(.185,.191,.224)*grazing,.81);
        }
        if(recipe==4.0) {
            metal=.74;flecks=.66;
            vec3 shift=.54+.46*cos(vec3(.41,2.51,4.62)+6.55*facing+.55*r.y);
            dye=mix(dye,shift*max(.57,luma),.15+.76*smoothstep(.05,.84,grazing));
        }
        if(recipe==5.0) {metal=.965;rough=.025+.27*sq(1.0-gloss);coat=.72;}
        // Preserve black lacquer next to aluminium panels. Metal flakes do
        // not turn a dark carbon surface into grey diffuse plastic.
        if(luma<.145 && recipe!=5.0) { metal*=.32; rough*=.54; coat*=.68;flecks*=.18; }
    }
    if(carbon) {
        float weave=twill(p,n)*(1.0-smoothstep(.0025,.0064,footprint));
        dye+=vec3(weave*.245);
        rough=.152+weave*.135;
        coat=.25+weave*.34;
        metal=.18;
    }
    float grain=grain3(floor(p*1180.0));
    if(rubber) {
        rough=.58;
        metal=.0;
        dye*=.96+grain*.098;
    }
    vec3 key=normalize(vec3(-.74,1.0,.63));
    vec3 fill=normalize(vec3(.89,.96,-.81));
    float illum=.215+.55*sat(dot(n,key))+.35*sat(dot(n,fill))+.31*sat(n.y)
               +.21*sat(-n.y)+.34*sat(-n.y)*sat(-v.y);
    float ao=.072+.928*occ;
    vec3 reflectance=studio(r,p,rough);
    if(body && luma>.25 && recipe==2.0){
        // Brushed control of the broad light on metallic pigments.
        float band=abs(r.z+.072*p.x);
        float gate=smoothstep(.18,.47,n.y);
        vec3 silverLight=vec3(1.0,.947,.878)*(.39+.42*sat(r.y)+.37*sat(r.x));
        silverLight+=vec3(1.64,1.51,1.39)*ribbon(band-.76,.082,.126);
        reflectance=mix(reflectance,silverLight,gate*.81);
        coat*=.69;
    }
    float flake=pow(grain,12.0)*(1.0-smoothstep(.0007,.005,footprint));
    float fresnel=pow(grazing,4.5);
    vec3 base=dye*dye;
    vec3 diffuse=base*illum*(1.0-.81*metal);
    float f0=body?.015:(polished?.082:(carbon?.021:.018));
    vec3 tint=mix(vec3(f0),base*.83,metal);
    vec3 spec=tint*reflectance*(1.0-.65*rough);
    // The surface film has its own specular lobe, independent of pigment.
    vec3 film=(.022+.43*fresnel)*studio(r,p,.012+.12*sq(1.0-gloss))*coat;
    if(!body && !carbon) film=vec3(0.0);
    if(rubber) spec=vec3(.008+.075*fresnel)*reflectance;
    if(mat==8.0 || mat==26.0 || mat==21.0) spec*=.21;
    if(polished) spec+=.31*fresnel*reflectance;
    vec3 result=diffuse*ao+(spec+film)*ao*ao;
    result+=vec3(1.0,.986,.951)*flecks*flake*(.052+.24*luma)*(.52+sat(r.y))*ao;
    // Soft shoulder for hot strip reflections, retaining the dark body of the paint.
    vec3 knee=max(result-.59,vec3(0.0));
    result=min(result,vec3(.59))+.41*knee/(knee+.41);
    return sqrt(max(result,vec3(0.0)));
}
