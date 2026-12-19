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
