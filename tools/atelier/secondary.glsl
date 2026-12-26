// Reconstruct the actual surface struck by a reflected ray. Positions,
// normals, livery, light visibility and paint all follow the car, including
// rear-facing parts or triangles outside the camera's field of view.
struct ReturnSurface {
    vec3 position;
    vec3 normal;
    vec4 energy;
    float material;
    float occlusion;
};
vec4 decodedLight(vec4 encoded){
    vec4 x=encoded/255.;
    return x*x*vec4(6.,6.,6.,4.);
}
ReturnSurface returnedSurface(vec4 key,float dx,MAP_ARG){
    int row=int(key.y);
    int start=(row<0?-1-row:row)*2048+int(key.x);
    RayNode a=RAY_READ(start);
    RayNode b=RAY_READ(start+1);
    RayNode c=RAY_READ(start+2);
    RayNode face=RAY_READ(b.w+c.w*2048);
    // RGB is stored as signed 16-bit channels. Recover all low bits before
    // adding each corner's upper five bits from W.
    int i=2*((face.x&65535)+65536*(face.w&31));
    int j=2*((face.y&65535)+65536*((face.w>>5)&31));
    int k=2*((face.z&65535)+65536*((face.w>>10)&31));
    vec3 w=vec3(max(.0,1.-key.z-key.w),key.z,key.w);
    w/=w.x+w.y+w.z;
    vec4 smoothSurface=w.x*vec4(RAY_READ(i))+w.y*vec4(RAY_READ(j))+w.z*vec4(RAY_READ(k));
    ReturnSurface result;
    result.position=(w.x*vec3(a.xyz)+w.y*vec3(b.xyz)+w.z*vec3(c.xyz))/8000.;
    if(row<0)result.position.x+=dx;
    result.normal=normalize(smoothSurface.xyz);
    result.occlusion=smoothSurface.w/32767.;
    result.material=float(a.w&31);
    result.energy=w.x*decodedLight(vec4(RAY_READ(i+1)))+w.y*decodedLight(vec4(RAY_READ(j+1)))
                  +w.z*decodedLight(vec4(RAY_READ(k+1)));
    return result;
}

// Average radiance only over contributing paths. Empty texels carry no
// colour, and the cone pass supplies the independently filtered coverage.
vec4 sampleReturn(vec4 rayPixel,float footprint,float angular,CONE_ARG,LOCAL_ARG){
    vec4 data=CONE(rayPixel.xy,3.0);
    float travel=data.r>.002?clamp(data.g/data.r,.01,1.):.25;
    float rate=max(.0002,footprint+angular*travel);
    float lod=clamp(log2(max(1.,.039*travel/rate)),.34,3.);
    vec4 transport=RETURNED(rayPixel.xy,lod);
    float trust=smoothstep(.025,.36,transport.a);
    return vec4(min(vec3(2.),transport.rgb/max(.002,transport.a)),trust);
}
