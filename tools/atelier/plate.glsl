// Project empty Cycles sets onto the floor and the fog volume's centre plane.
// Only the empty set is sampled. Shadow and mirror coverage come from
// the live geometry and are composited over this backdrop.
vec3 stageProjection(vec2 ndc,vec4 eye,vec4 focus,vec3 right,float front) {
    vec3 forward=normalize(focus.xyz-eye.xyz);
    vec3 up=cross(right,forward);
    vec3 ray=forward+right*ndc.x/eye.w+up*ndc.y/focus.w;
    bool wet=front>.5;
    vec3 original=wet ? vec3(-11.12,.441,0.0) : vec3(-.268,.408,0.0);
    vec3 axis=wet ? vec3(.0,.0,1.) : vec3(cos(.733),.0,sin(.733));
    vec3 look=wet ? normalize(vec3(9.5,.027,.0)) :
        vec3(sin(.733)*cos(.318),-sin(.318),-cos(.733)*cos(.318));
    vec3 rise=cross(axis,look);
    if(!wet) original-=9.0*look;
    // Ground intersection or rear of the cyclorama, whichever is closer.
    float floorT=(eye.y-.0025)/max(.00001,-ray.y);
    float wallT=wet ? (4.46-eye.x)/max(.001,ray.x) : 29.0;
    vec3 local=eye.xyz+ray*min(floorT,wallT)-original;
    float depth=dot(local,look);
    vec2 lens=wet ? vec2(9.5/3.0,9.5/6.5625) : vec2(9.0/7.84,9.0/4.9);
    vec2 uv=.5+vec2(dot(local,axis),-dot(local,rise))*lens/max(.01,depth);
    vec2 margin=min(uv,1.0-uv);
    vec2 vignette=smoothstep(vec2(.003),wet ? vec2(.092,.079) : vec2(.116,.151),margin);
    float facing=wet ? smoothstep(.929,.997,dot(forward,look)) :
        smoothstep(.08,.205,-forward.y)*(1.0-smoothstep(.745,.91,-forward.y));
    return vec3(uv,vignette.x*vignette.y*facing*smoothstep(.02,.17,eye.y));
}

// The studio plate covers the hero composition. A long lens looking
// back towards the stage can see beyond that photograph. Integrate the
// same area emitters on the matte slab there, in the car's world frame.
// Use four points across the longer axis of each source. Each sample
// carries a Lambert term and a height-correlated Smith GGX reflection.
vec2 concreteLamp(vec3 q,vec3 v,float alpha2,vec3 origin,vec3 x,vec3 y,vec2 span){
    vec3 d=origin-q;
    float face=dot(d,cross(x,y));
    if(face<=.0)return vec2(.0);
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
    return vec2(dot(power,vec4(1.)),dot(power,dist*g*fresnel));
}
float floorPattern(vec2 q){
    vec2 u=fract(q);
    u*=u*(3.-2.*u);
    vec3 cell=vec3(floor(q),.0);
    return mix(mix(grain3(cell),grain3(cell+vec3(1.,.0,.0)),u.x),
               mix(grain3(cell+vec3(.0,1.,.0)),grain3(cell+vec3(1.,1.,.0)),u.x),u.y);
}
vec4 beyondPlate(vec2 ndc,vec4 eye,vec4 focus,vec3 right){
    vec3 forward=normalize(focus.xyz-eye.xyz);
    vec3 ray=normalize(forward+right*ndc.x/eye.w+cross(right,forward)*ndc.y/focus.w);
    float t=(eye.y-.0025)/max(.0001,-ray.y);
    vec3 q=eye.xyz+t*ray;
    float coverage=smoothstep(.02,.19,eye.y);
    if(coverage==.0||ray.y>=.0||t>58.)return vec4(vec3(.004),coverage);
    vec3 v=-ray;
    float mottling=.65*floorPattern(q.xz*3.1)+.35*floorPattern(q.xz*6.2);
    float rough=mix(.401,.573,mottling);
    float alpha2=sq(rough*rough);
    vec3 diffuse=vec3(.053,.0483,.0431)*(.665+.67*mottling);
    vec3 reflected=vec3(.0);
    vec2 lobes;
    // CONCRETE_PANELS
    reflected+=vec3(.004,.00381,.0037);
    vec3 rgb=mix(reflected,vec3(.004),smoothstep(30.,55.,t));
    return vec4(rgb,coverage);
}
