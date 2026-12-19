// A short reflected ray, in the same car coordinates as the paint. The
// frontmost scene stores un-tonemapped RGB and axial distance *relative*
// to the focus plane. This retains millimetre detail in a half float even
// when the camera sits nine metres away. Empty texels have zero alpha.
float axialDepth(vec3 p,vec4 eye,vec4 focus){
    float z=dot(p-focus.xyz,normalize(focus.xyz-eye.xyz));
    return z<.0 ? min(-.0001,z) : max(.0001,z);
}
vec2 projected(vec3 q,vec2 lens,float distanceToPlane,float perspective){
    return .5+q.xy*lens/max(.1,distanceToPlane+q.z*perspective);
}
vec4 nearby(vec3 p,vec3 n,vec4 eye,vec4 focus,vec4 axis,vec4 geometry,vec4 stage,float mat,LOCAL_ARG){
    if(stage.z==.25)return vec4(.0,.0,.0,-1.);
    if(stage.z!=-.25 || mat==5. || mat==8. || mat==16. || mat==21. || mat==26. || mat==27.)
        return vec4(.0);
    vec3 forward=normalize(focus.xyz-eye.xyz);
    vec3 up=cross(axis.xyz,forward);
    vec3 incident=mix(normalize(p-eye.xyz),forward,geometry.w);
    if(dot(incident,n)>.0)n=-n;
    vec3 ray=reflect(incident,n);
    float distanceToPlane=length(focus.xyz-eye.xyz);
    float perspective=1.-geometry.w;
    vec2 lens=.5*vec2(eye.w,focus.w);
    float pixel=2.*stage.x*distanceToPlane/lens.x;
    vec3 q=p-focus.xyz+n*(.0016+.51*pixel);
    vec3 origin=vec3(dot(q,axis.xyz),dot(q,up),dot(q,forward));
    vec3 slope=vec3(dot(ray,axis.xyz),dot(ray,up),dot(ray,forward));
    float start=max(1.8*pixel,.008);
    float lo=.0;
    float t=start;
    bool clearRay=false;
    for(int i=0;i<17;i++){
        vec3 samplePoint=origin+t*slope;
        vec2 uv=projected(samplePoint,lens,distanceToPlane,perspective);
        vec2 bounds=min(uv,1.-uv);
        if(min(bounds.x,bounds.y)<.001 || t>.93)break;
        float z=VISIBLE(uv).w;
        float gap=samplePoint.z-z;
        if(clearRay && z!=.0 && gap>=.0){
            // Refine the crossing and reject silhouettes with a depth jump.
            float hi=t;
            for(int j=0;j<4;j++){
                float mid=.5*(lo+hi);
                vec3 testPoint=origin+mid*slope;
                vec2 hit=projected(testPoint,lens,distanceToPlane,perspective);
                float depth=VISIBLE(hit).w;
                if(depth==.0 || depth>testPoint.z)lo=mid;
                else hi=mid;
            }
            vec3 crossPoint=origin+hi*slope;
            uv=projected(crossPoint,lens,distanceToPlane,perspective);
            vec4 other=VISIBLE(uv);
            float error=abs(crossPoint.z-other.w);
            float tolerance=.006+1.65*pixel+.013*hi;
            float trust=(1.-smoothstep(.24*tolerance,tolerance,error))*
                smoothstep(start,2.3*start,hi)*(1.-smoothstep(.52,.93,hi));
            float edge=min(min(uv.x,1.-uv.x),min(uv.y,1.-uv.y));
            trust*=smoothstep(.003,.064,edge);
            if(other.w==.0 || trust<.001)break;
            // Convolve a finite cone about the accepted intersection. Near
            // the rim of a part, retain its colour over the empty backdrop.
            float lod=clamp(log2(max(1.,.029*hi/pixel)),.0,3.);
            vec4 support=GATHER(uv,1.);
            float jump=abs(support.w-other.w);
            trust*=1.-.92*smoothstep(.004+.65*pixel,.019+4.*pixel,jump);
            vec3 broad=GATHER(uv,lod).rgb;
            return vec4(min(mix(other.rgb,broad,.91),vec3(3.)),trust);
        }
        clearRay=z==.0 || gap<-.0008;
        lo=t;
        t=t*1.262+.0034;
    }
    return vec4(.0);
}
