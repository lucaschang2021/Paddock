float grain3(vec3 cell) {
    vec3 q=fract(cell*vec3(.1031,.1030,.0973));
    q+=dot(q,q.yzx+33.33);
    return fract((q.x+q.y)*q.z);
}

#ifndef BAKE_PIGMENT
// Broad, opaque microfacets see many directions at once. Quadrature
// over the finite diffuser keeps the grazing return of the tyre shoulder
// separate from the much dimmer, nearly normal-incidence tread.
vec2 roughLobe(vec3 d,vec3 v,vec3 n,vec3 x,vec3 y,vec2 size,float alpha2,float f0){
    float facing=dot(d,cross(x,y));
    if(facing<=.0)return vec2(.0);
    float nv=max(.001,dot(v,n));
    vec3 tangent=size.x>size.y?x:y;
    vec3 across=size.x>size.y?y:x;
    vec4 t=vec4(-.375,-.125,.125,.375)*max(size.x,size.y);
    vec4 b=vec4(-.125,.375,-.375,.125)*min(size.x,size.y);
    vec4 inv=1./sqrt(max(dot(d,d)+t*(2.*dot(d,tangent)+t)+b*(2.*dot(d,across)+b),vec4(.001)));
    vec4 nl=clamp((dot(d,n)+t*dot(tangent,n)+b*dot(across,n))*inv,vec4(0.),vec4(1.));
    vec4 lv=(dot(d,v)+t*dot(tangent,v)+b*dot(across,v))*inv;
    vec4 vh=sqrt(max(vec4(.0001),.5*(1.+lv)));
    vec4 nh=min(vec4(1.),.5*(nl+nv)/vh);
    vec4 denom=1.-nh*nh*(1.-alpha2);
    vec4 distribution=alpha2/(denom*denom);
    vec4 fresnel=f0+(1.-f0)*pow(clamp(1.-vh,vec4(.0),vec4(1.)),vec4(5.));
    vec4 smith=.5/max(nl*sqrt(alpha2+nv*nv*(1.-alpha2))+nv*sqrt(alpha2+nl*nl*(1.-alpha2)),vec4(.001));
    vec4 flux=(facing*size.x*size.y*.07957747)*nl*inv*inv*inv;
    return vec2(dot(flux,vec4(1.)),dot(flux,distribution*smith*fresnel));
}
vec4 broadLights(vec3 p,vec3 v,vec3 n,vec3 weights,float a,float f0){
    vec4 light=vec4(.0);
    vec3 white=vec3(.2126,.7152,.0722);
    float alpha2=sq(a*a);
    for(int i=0;i<panelCount;i++){
        int k=i*5;
        float w=dot(weights,panelBank[k+3].xyz);
        if(w>.0){
            vec4 loc=panelBank[k],dx=panelBank[k+1];
            vec3 power=panelBank[k+4].xyz*w;
            vec2 lobe=roughLobe(loc.xyz-p,v,n,dx.xyz,panelBank[k+2].xyz,vec2(loc.w,dx.w),alpha2,f0);
            light+=vec4(lobe.y*power,lobe.x*dot(white,power));
        }
    }
    return light;
}
#endif
vec3 pigmentLinear(vec3 rgb){
    vec3 c=clamp(rgb,vec3(.0),vec3(1.));
    return mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(vec3(.04045),c));
}

// The exterior and the buried flakes have separate surface normals.
// Differentiate a continuous, object-space height field so a straight
// reflection bends slightly over the cured resin without breaking up.
vec3 peelSlope(vec3 p){
    vec3 q=p*372.,i=floor(q),f=fract(q),w=f*f*(3.-2.*f);
    vec3 a=vec3(1.,0.,0.),b=a.zxy,c=a.yzx;
    vec4 bottom=vec4(grain3(i),grain3(i+a),grain3(i+b),grain3(i+a+b));
    i+=c;
    vec4 top=vec4(grain3(i),grain3(i+a),grain3(i+b),grain3(i+a+b));
    vec4 plane=mix(bottom,top,w.z);
    vec4 delta=top-bottom;
    float dx=mix(plane.y-plane.x,plane.w-plane.z,w.y);
    float dy=mix(plane.z-plane.x,plane.w-plane.y,w.x);
    float dz=mix(mix(delta.x,delta.y,w.x),mix(delta.z,delta.w,w.x),w.y);
    return vec3(dx,dy,dz)*f*(1.-f)*(-6.*.000028*.29*372.);
}
vec3 flakeNoise(vec3 cell){
    vec3 q=fract(cell*vec3(.1031,.1030,.0973));
    q+=dot(q,q.yxz+33.33);
    return fract((q.xxy+q.yzz)*q.zyx);
}
vec4 pigmentCell(vec3 location){
    // At macro magnifications resolve individual 0.41 mm pigment
    // clusters with a nearest-site search. The seed encodes the facet
    // normal. A site boundary also produces a slightly wider lobe.
    vec3 origin=floor(location-.5),p=location-origin;
    vec3 index=origin;
    float best=4.;
    for(int i=0;i<8;i++){
        vec3 d=vec3(float(i&1),float((i>>1)&1),float(i>>2));
        vec3 delta=d+flakeNoise(origin+d)-p;
        float r=dot(delta,delta);
        if(r<best){index=origin+d;best=r;}
    }
    return vec4(flakeNoise(index+vec3(7.,31.,91.))-.5,sqrt(best));
}
vec4 yarnProfile(vec2 cell,float fine,bool circuit){
    float gate=1.-step(.5,fract((floor(cell.x)-floor(cell.y))*.25));
    float yarn=mix(cell.x,cell.y,gate);
    float arc=fract(yarn)*3.14159265;
    if(circuit){
        // 3.21 mm tow pitch, five finer filament groups, 0.136 mm
        // crown height. Same unwrapped directions as track_finish.layup.
        vec3 turn=mix(vec3(1.,-.48,0.),vec3(0.,.98,-1.),gate);
        float slope=.000136*.64/.00321*3.14159265*(cos(arc)+.49*fine*cos(10.*arc));
        float value=(.0216*gate+.0053*sin(arc))/.0269;
        return vec4(-slope*turn,value);
    }
    float energy=.52*sin(arc)+.47*gate+.09*fine*sin(8.*arc);
    // Analytic derivative of the two-over-two weave, in metres.
    // Cycles uses a 0.29 mm relief, 54% strength and four filaments.
    vec3 direction=mix(vec3(1.,.56,-1.),vec3(1.,-1.44,1.),gate);
    float slope=.00029*.54*151.*3.14159265*(.52*cos(arc)+.72*fine*cos(8.*arc));
    return vec4(-slope*direction,energy);
}
vec4 twill(vec3 p,vec3 n,bool circuit){
    // Transform the object coordinates of photography.twill to +Y up.
    vec2 q=vec2(p.x-.44*p.y,p.y-p.z);
    vec2 cell=vec2(q.x+q.y,q.x-q.y)*151.;
    if(circuit){
        float meander=.116*sin(42.1*p.x-11.3*p.z)*cos(21.67*p.y+17.52*p.z);
        cell=vec2(p.x-.48*p.y,.98*p.y-p.z)/.00321+vec2(meander,-.66*meander);
    }
    vec2 band=fwidth(cell);
    float rate=max(band.x,band.y);
    float bundle=1.-smoothstep(.49,1.39,rate);
    vec4 mean=vec4(.0,.0,.0,circuit?.52692:.566042);
    if(bundle<=.0)return mean;
    float fine=1.-smoothstep(.065,.27,rate);
    vec2 d=.25*band,e=vec2(d.x,-d.y);
    vec4 fibre=.25*(yarnProfile(cell+d,fine,circuit)+yarnProfile(cell-d,fine,circuit)+
                     yarnProfile(cell+e,fine,circuit)+yarnProfile(cell-e,fine,circuit));
    fibre.xyz-=n*dot(fibre.xyz,n);
    return mix(mean,fibre,bundle);
}
