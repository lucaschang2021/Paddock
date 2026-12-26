#ifndef BAKE_PIGMENT
// The 25 mm vehicle field cannot resolve the foil slots. Trace the
// incident direction against the analytic profiles in aero.py, including
// their varying camber, thickness, bow and local spanwise sweep.
vec3 sectionProfile(float team,bool rear) {
    // TEAM_SECTIONS
}
// Intersect the reflected ray with the inner faces of the wake boards.
// Adjacent sections sweep a ruled surface across X. Blend coverage over
// the footprint of each ray so the real slot stays open in sharp chrome.
float wakePanel(vec3 p,vec3 r,float width,vec4 a,vec4 b){
    float dz=(b.w-a.w)/(b.x-a.x);
    float slope=r.z-r.x*dz;
    if(slope<.021)return .0;
    float t=(a.w+(p.x-a.x)*dz-p.z)/slope;
    if(t<.002 || t>1.63)return .0;
    vec2 q=p.xy+t*r.xy;
    float rad=clamp(.0021+width*t,.0022,.046);
    vec2 edges=mix(a.yz,b.yz,sat((q.x-a.x)/(b.x-a.x)));
    float within=min(q.y-edges.x,edges.y-q.y);
    return smoothstep(-rad,rad,within)*(smoothstep(-rad,rad,q.x-a.x)-smoothstep(-rad,rad,q.x-b.x));
}
float wakeBoard(vec3 p,vec3 r,float width,vec4 a,vec4 b,vec4 c,vec4 d){
    return wakePanel(p,r,width,a,b)+wakePanel(p,r,width,b,c)+wakePanel(p,r,width,c,d);
}
float wakeShadow(vec3 p,vec3 r,float width,float team,bool trackEdition){
    r.z*=sign(p.z);
    p.z=abs(p.z);
    if(r.z<.018 || p.z>.743 || p.y<.11 || p.x>1.1)return .0;
    float coverage=.0;
    // WAKE_PROFILES
    return sat(coverage);
}
// Return the clearance to a foil in the chord plane. The profile comes
// from a cosine-spaced section. For f=(1-cos(u))/2, |sin(u)|=2*sqrt(f-f²).
float foilClearance(vec2 q,float chord,float rise,float power,float thickness){
    float u=sat(q.x/chord);
    float envelope=2.*sqrt(max(.0,u-u*u))*(1.35-.98*u)*thickness;
    float height=rise*pow(u,power);
    return max(abs(q.y-height)-envelope,abs(q.x-.5*chord)-.5*chord);
}
vec3 slotDistance(vec3 p,vec3 profile,bool rear){
    if(rear){
        float span=abs(p.z)/.531;
        float s=span*span;
        float bow=profile.y*pow(span,2.4);
        vec2 q=p.xy-vec2(2.024+profile.z*s,profile.x+bow);
        vec2 flap=q-vec2(.231,.109-.15*bow);
        return vec3(foilClearance(q,.314*(1.-.095*s),.106,1.63,.019),
                    foilClearance(flap,.196*(1.-.065*s),.135-.40*profile.y*s,1.32,.011),1.);
    }
    float span=abs(p.z)/.693;
    float s=span*span;
    float sweep=profile.y*(sqrt(s+.058)-.241);
    float z0=.073+.5*profile.z*(1.-cos(3.14159265*span));
    float chord=.460-.091*s;
    float rise=.076+.042*s;
    vec2 q=vec2(p.x-profile.x+1.015-sweep,p.y-z0);
    // All three front elements follow one continuous camber line with
    // 13 mm of vertical separation per flap.
    float y=q.y-rise*pow(sat(q.x/chord),1.56);
    return vec3(foilClearance(vec2(q.x,y),.444*chord,.0,1.,.014),
                foilClearance(vec2(q.x-.427*chord,y-.013),.316*chord,.0,1.,.009),
                foilClearance(vec2(q.x-.719*chord,y-.026),.281*chord,.0,1.,.007));
}
float slotShadow(vec3 p,vec3 n,vec3 r,float team,bool rear){
    vec3 profile=sectionProfile(team,rear);
    vec3 d=slotDistance(p,profile,rear);
    // Ignore the emitting element, but not its neighbour across the gap.
    vec3 skip=d.x<min(d.y,d.z)?vec3(1.,.0,.0):
              (d.y<d.z?vec3(.0,1.,.0):vec3(.0,.0,1.));
    float t=.001;
    float block=.0;
    for(int i=0;i<16;i++){
        vec3 q=p+.00067*n+t*r;
        if(t>.268||abs(q.z)>(rear?.531:.695))break;
        vec3 query=slotDistance(q,profile,rear)+skip;
        float clearance=min(query.x,min(query.y,query.z));
        float cone=.00075+.055*t;
        block=max(block,1.-smoothstep(-cone,cone,clearance));
        if(block>.995)break;
        t+=max(.0014,clearance*.64);
    }
    return block;
}
#endif
