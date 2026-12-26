#ifndef BAKE_PIGMENT
// Filter the half-resolution intersections in the neighbourhood
// subtended by each glossy cone. When that neighbourhood straddles a
// silhouette, depth and coverage reject light from unrelated parts.
float coneHit(float lod,float offset,float fallback,vec4 rayPixel,CONE_ARG){
    vec4 data=CONE(rayPixel.xy,lod);
    float inverse=1./max(.0001,data.w);
    float support=smoothstep(.36,.87,data.w);
    float tolerance=.024+2.45*offset*exp2(lod);
    support*=1.-smoothstep(tolerance,tolerance*2.31,abs(rayPixel.z-data.z*inverse));
    return mix(fallback,min(1.,data.x*inverse),support);
}
vec2 filteredRays(float footprint,float angular,float metal,float coat,float fallback,vec4 rayPixel,CONE_ARG){
    vec4 data=CONE(rayPixel.xy,3.8);
    float travel=data.r>.002?data.g/data.r:.28;
    travel=clamp(travel,.023,.76);
    float rate=max(.0002,footprint*.95+(1.04*angular)*travel);
    vec2 width=vec2(.012)+vec2(metal*metal,coat*coat)*2.45;
    vec2 lod=clamp(log2(max(vec2(1.),width*(1.49*travel/rate))),vec2(.43),vec2(5.81));
    return vec2(coneHit(lod.x,footprint,fallback,rayPixel,CONE_PASS),coneHit(lod.y,footprint,fallback,rayPixel,CONE_PASS));
}
#endif
