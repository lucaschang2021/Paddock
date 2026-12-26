// Exact two-sided intersections on the assembled, quantised triangles.
// The stream is preordered. Descend on a hit, or jump to the next sibling
// on a miss. Units up to the final return are eighths of a millimetre.
vec4 traceVehicle(vec3 origin,vec3 ray,float reach,RAY_ARG){
    int head=0,axle=int(tracing.x),limit=int(tracing.y);
    vec3 shifted=origin*8000.,wheel=shifted-vec3(tracing.z*8000.,0.,0.);
    vec3 inverseRay=(2.*step(vec3(0.),ray)-1.)/max(abs(ray),vec3(.0000001));
    float nearT=reach*8000.;
    float address=-1.;
    vec2 bary=vec2(.0);
    for(int visit=0;visit<768;visit++){
        if(head>=limit)break;
        vec3 point=head<axle?wheel:shifted;
        RayNode a=RAY_READ(head);
        RayNode b=RAY_READ(head+1);
        vec3 first=(vec3(a.xyz)-point)*inverseRay;
        vec3 last=(vec3(b.xyz)-point)*inverseRay;
        vec3 lo=min(first,last),hi=max(first,last);
        float enter=max(max(lo.x,lo.y),max(lo.z,6.));
        float leave=min(min(hi.x,hi.y),min(hi.z,nearT));
        if(b.w<0){
            head+=enter>leave?a.w+(-1-b.w)*32768:2;
            continue;
        }
        head+=2;
        if(enter>leave){
            head+=b.w*3;
            continue;
        }
        for(int j=0;j<7;j++){
            if(j>=b.w)break;
            RayNode va=RAY_READ(head);
            RayNode vb=RAY_READ(head+1);
            RayNode vc=RAY_READ(head+2);
            head+=3;
            vec3 p=vec3(va.xyz);
            vec3 e1=vec3(vb.xyz)-p,e2=vec3(vc.xyz)-p;
            vec3 d=point-p,h=cross(ray,e2),q=cross(d,e1);
            float det=dot(e1,h);
            if(abs(det)<.000001)continue;
            vec3 uvT=vec3(dot(d,h),dot(ray,q),dot(e2,q))/det;
            if(min(uvT.x,uvT.y)>=0.&&uvT.x+uvT.y<=1.&&uvT.z>6.&&uvT.z<nearT){
                nearT=uvT.z;
                address=float(head-3);
                bary=uvT.xy;
            }
        }
    }
    if(head<limit)return vec4(-1.,-2.,0.,0.);
    return vec4(nearT/8000.,address,bary);
}

// Store the column and row separately. Half floats represent every
// integer here exactly. A negative row denotes a wheel shared between
// differing wheelbases. The other two components are barycentric weights.
vec4 pathKeyForHit(vec4 hit,float axle){
    int address=int(hit.y);
    int row=address>>11;
    if(hit.y<axle)row=-1-row;
    return vec4(float(address&2047),float(row),hit.zw);
}

struct PathSample {
    vec4 cone;
    vec4 triangle;
};

PathSample traceCone(vec3 p,vec3 m,vec3 viewRay,float depth,RAY_ARG){
    if(dot(viewRay,m)>0.)m=-m;
    vec3 r=reflect(viewRay,m);
    vec3 origin=p+m*.00115;
    vec4 path=traceVehicle(origin,r,1.65,RAY_PASS);
    // Use the distance field where traversal was inconclusive.
    PathSample result;
    result.cone=vec4(.0);
    result.triangle=vec4(.0);
    if(path.y< -1.)return result;
    float blocking=.0;
    if(path.y>=.0){
        int address=int(path.y);
        result.triangle=pathKeyForHit(path,tracing.x);
        blocking=smoothstep(.0008,.004,path.x);
        // The top of the carbon tray is also integrated in floorBounce.
        float height=origin.y+path.x*r.y;
        if(RAY_READ(address).w==224&&height>.078&&height<.099&&p.y>.118)blocking*=.17;
    }
    result.cone=vec4(blocking,blocking*path.x,depth,1.);
    return result;
}
