#ifndef BAKE_PIGMENT
// One source, four quadrature points along its long axis. zw are diffuse
// and specular losses from ray-occluded subapertures of the same fixture.
vec4 concreteLamp(vec3 q,vec3 v,float alpha2,vec3 origin,vec3 x,vec3 y,vec2 span,vec4 shadow){
    vec3 d=origin-q;
    float face=dot(d,cross(x,y));
    if(face<=.0)return vec4(.0);
    vec3 along=span.x>span.y?x:y;
    vec4 t=vec4(-.375,-.125,.125,.375)*max(span.x,span.y);
    vec4 invD=1./sqrt(max(dot(d,d)+t*(2.*dot(d,along)+t),vec4(.025)));
    vec4 nl=clamp((d.y+t*along.y)*invD,vec4(0.),vec4(1.));
    float nv=max(.0001,v.y);
    vec4 a=max(vec4(.0001),1.+(dot(d,v)+t*dot(along,v))*invD);
    vec4 vH=sqrt(.5*a);
    vec4 nH=min(vec4(1.),.5*(nl+nv)/vH);
    vec4 denom=1.-nH*nH*(1.-alpha2);
    vec4 dist=alpha2/(denom*denom);
    vec4 fresnel=.04+.96*pow(clamp(1.-vH,vec4(0.),vec4(1.)),vec4(5.));
    vec4 g=.5/max(nl*sqrt(alpha2+nv*nv*(1.-alpha2))+nv*sqrt(alpha2+nl*nl*(1.-alpha2)),vec4(.001));
    vec4 power=(face*span.x*span.y*.07957747)*nl*invD*invD*invD;
    vec4 specular=power*dist*g*fresnel;
    return vec4(dot(power,vec4(1.)),dot(specular,vec4(1.)),dot(power,shadow),dot(specular,shadow));
}
float floorPattern(vec2 q){
    vec2 u=fract(q);
    u*=u*(3.-2.*u);
    vec3 cell=vec3(floor(q),.0);
    return mix(mix(grain3(cell),grain3(cell+vec3(1.,.0,.0)),u.x),
               mix(grain3(cell+vec3(.0,1.,.0)),grain3(cell+vec3(1.,1.,.0)),u.x),u.y);
}

// The first layer is full-resolution diffuse visibility and local horizon
// occlusion. Layers 1 to 3 each contain 2 x 2 rectangular emitters.
vec4 floorField(vec2 uv,TEX_ARG){
    return CONTACT(vec3(uv,.125));
}
// Trace the short path to each moving diffuser. The field is clamped
// outside the assembly, so clip the actual segment to its 3D extent first.
float floorOccluder(vec3 p,vec3 end,FIELD_ARG){
    vec3 delta=end-p;
    float span=length(delta);
    vec3 d=delta/max(.0001,span);
    vec3 inv=mix(vec3(-1.),vec3(1.),step(vec3(.0),d))/max(abs(d),vec3(.00001));
    vec3 a=(vec3(-FIELD_HALF,0.,-1.1)-p)*inv,b=(vec3(FIELD_HALF,1.2,1.1)-p)*inv;
    vec3 nearT=min(a,b),farT=max(a,b);
    float t=max(.016,max(nearT.x,max(nearT.y,nearT.z)));
    float limit=min(span-.01,min(farT.x,min(farT.y,farT.z)));
    float lost=.0;
    for(int j=0;j<19;j++){
        if(t>=limit)break;
        vec3 uvw=(p+d*t+vec3(FIELD_HALF,.0,1.1))/vec3(2.*FIELD_HALF,1.2,2.2);
        float distanceToCar=FIELD(uvw)*.255-.063;
        lost=max(lost,1.-smoothstep(-.005,.015+.019*t,distanceToCar));
        if(lost>.998)break;
        t+=max(.019,.94*distanceToCar);
    }
    return lost;
}
vec4 archFloor(vec3 p,vec3 v,float alpha2,float x,bool testCar,FIELD_ARG){
    vec4 energy=vec4(.0);
    for(int i=0;i<3;i++){
        float side=i==1?1.:-1.;
        vec3 source=i==0?vec3(x,2.34,.0):vec3(x,1.17,2.34*side);
        vec3 along=i==0?vec3(.0,.0,-1.):vec3(.0,side,.0);
        vec2 size=vec2(.084,i==0?4.6:2.22);
        float power=.307786*(i==0?138.:68.)/(3.14159265*size.x*size.y);
        vec4 masked=vec4(.0);
        if(testCar){
            for(int j=0;j<4;j++){
                masked[j]=floorOccluder(p,source+along*(size.y*(.25*float(j)-.375)),FIELD_PASS);
            }
        }
        energy+=power*concreteLamp(p,v,alpha2,source,vec3(1.,.0,.0),along,size,masked);
    }
    return energy;
}
float concreteLoss(vec3 p,vec3 v,vec2 uv,float overhead,vec4 field,vec4 arch,TEX_ARG){
    if(field.x+field.y+field.z<.0001)return .0;
    float mottling=.65*floorPattern(p.xz*3.1)+.35*floorPattern(p.xz*6.2);
    float rough=mix(.417,.569,mottling);
    float alpha2=sq(rough*rough);
    float diffuse=.049*(.665+.67*mottling);
    vec4 sum=vec4(.0);
    for(int i=0;i<panelCount;i++){
        int k=i*5;
        float wattage=mix(panelBank[k+3].x,panelBank[k+3].z,overhead);
        if(wattage>.0){
            vec4 src=panelBank[k],dx=panelBank[k+1],dy=panelBank[k+2];
            float slot=dy.w;
            vec2 tile=vec2(fract(slot*.5),fract(floor(slot*.5)*.5));
            vec4 loss=CONTACT(vec3(tile+.5*uv,.375+.25*floor(slot*.25)));
            vec4 lobes=concreteLamp(p,v,alpha2,src.xyz,dx.xyz,dy.xyz,vec2(src.w,dx.w),loss);
            float light=wattage*dot(panelBank[k+4].xyz,vec3(.2126,.7152,.0722));
            sum+=light*lobes;
        }
    }
    // Retain the full-resolution patch as the diffuse penumbra narrows.
    float diffuseLoss=mix(sum.z,field.x*sum.x,.63*(1.-overhead));
    if(arch.w>.5){
        vec4 extra=archFloor(p,v,alpha2,arch.x,true,FIELD_PASS)*.952;
        sum+=extra;
        diffuseLoss+=extra.z;
    }
    float loss=sat((diffuse*diffuseLoss+sum.w)/max(.00001,diffuse*sum.x+sum.y));
    // The background has already passed through the display transform.
    // Approximate the transmittance in that space, respecting open sky.
    float blocked=1.-pow(max(.0,1.-.990*loss),.566)*(1.-.24*field.z)*(1.-.86*field.w);
    return sat(blocked);
}
#endif
