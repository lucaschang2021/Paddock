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
    return vec3(uv,vignette.x*vignette.y*facing*smoothstep(.02,.17,eye.y)*(wet?1.:smoothstep(.924,.999,dot(forward,look))));
}

// The studio plate covers the hero composition. A long lens looking
// back towards the stage can see beyond that photograph. Integrate the
// same area emitters on the matte slab there, in the car's world frame.
vec3 floorDisplay(vec3 rgb,LOOK_ARG){
    vec3 logLight=clamp(log2(1.+256.*rgb)/14.,vec3(.0),vec3(1.));
    return DISPLAY((logLight*31.+.5)/32.);
}
vec4 beyondPlate(vec2 ndc,vec4 eye,vec4 focus,vec3 right,float overhead,vec4 arch,vec4 plate,IBL_ARG,FIELD_ARG,LOOK_ARG){
    vec3 forward=normalize(focus.xyz-eye.xyz);
    vec3 offset=right*ndc.x/eye.w+cross(right,forward)*ndc.y/focus.w;
    vec3 ray=normalize(forward+offset*(1.-overhead));
    vec3 origin=eye.xyz+offset*length(focus.xyz-eye.xyz)*overhead;
    float t=(origin.y-.0025)/max(.0001,-ray.y);
    vec3 q=origin+t*ray;
    float coverage=smoothstep(.02,.19,eye.y);
    if(coverage==.0||ray.y>=.0||t>58.)return plate+vec4(floorDisplay(vec3(.004),LOOK_PASS),1.)*(coverage*(1.-plate.a));
    vec3 v=-ray;
    float mottling=.65*floorPattern(q.xz*3.1)+.35*floorPattern(q.xz*6.2);
    float rough=mix(.401,.573,mottling);
    float alpha2=sq(rough*rough);
    vec3 diffuse=vec3(.053,.0483,.0431)*(.665+.67*mottling);
    vec3 reflected=vec3(.0);
    vec4 lobes;
    // CONCRETE_PANELS
    // Glossy and diffuse light from the world dome. The GGX atlas
    // stores radiance divided by its luminance scale. Restore the
    // environment exposure used by the studio before the AgX transform.
    float nv=clamp(v.y,.0,1.);
    vec3 lobe=radiance(vec3(-v.x,nv,-v.z),rough,IBL_PASS);
    vec4 coeff=vec4(1.,.0425,1.04,-.04)+rough*vec4(-1.,-.0275,-.572,.022);
    float dg=min(coeff.x*coeff.x,exp2(-9.28*nv))*coeff.x+coeff.y;
    float response=max(.0,.9984*dg+.04*coeff.z+coeff.w);
    reflected+=.028875*(diffuse+lobe*response);
    vec3 rgb=mix(reflected,vec3(.004),smoothstep(30.,55.,t));
    vec3 current=floorDisplay(rgb,LOOK_PASS);
    vec4 background=plate+vec4(current,1.)*(coverage*(1.-plate.a));
    if(arch.w>.5){
        // Apply the change from the moving emitter without replacing the
        // stationary texture or changing the exposure when it switches on.
        vec4 extra=archFloor(q,v,alpha2,arch.x,false,FIELD_PASS);
        vec3 brighter=rgb+inspectionColour()*(extra.x*diffuse+extra.y);
        background.rgb+=max(vec3(.0),floorDisplay(brighter,LOOK_PASS)-current)*coverage;
    }
    return min(background,vec4(1.));
}
