// Four area samples in parallel. Smith masking and Fresnel are evaluated
// independently for the wet clear layer and the rougher concrete below it.
vec4 wetGGX(float nv,vec4 nl,vec4 nh2,vec4 schlick,float rough,float f0) {
    float a2=rough*rough*rough*rough;
    vec4 d=1.-(1.-a2)*nh2;
    vec4 distrib=a2/(3.14159265*d*d);
    vec4 masking=(nv+sqrt(a2+(1.-a2)*nv*nv))*(nl+sqrt(a2+(1.-a2)*nl*nl));
    return max(nl,vec4(0.))*distrib*(f0+(1.-f0)*schlick)/masking;
}

// 'delta' runs across a row of the broad source or up an upright strip.
// All locations are in world metres. Never bake the eye or the specular
// peak into the floor map. Only emitter visibility is view independent.
float wetRow(vec3 p,vec3 view,float scale,vec3 source,vec3 delta,vec3 axisZ,bool haze,vec4 visibility) {
    if(dot(visibility,vec4(1.))<.001)return 0.;
    vec4 steps=vec4(-.375,-.125,.125,.375);
    vec3 r=source-p;
    vec4 x=r.x+delta.x*steps;
    vec4 y=r.y+delta.y*steps;
    vec4 z=r.z+delta.z*steps;
    vec4 invD2=1./max(x*x+y*y+z*z,vec4(.0001));
    vec4 invD=sqrt(invD2);
    x*=invD;y*=invD;z*=invD;
    vec4 cosine=clamp(x*axisZ.x+y*axisZ.y+z*axisZ.z,vec4(0.),vec4(1.));
    vec4 flux=invD2*cosine;
    if(haze){
        // Normalised cone from the .96 rad spread of the backlights.
        float spread=.52061084;
        vec4 rel=sqrt(1.-cosine*cosine)/(spread*max(cosine,vec4(.001)));
        flux*=max(1.-rel,vec4(0.))/(1.-.48/spread);
    }
    float nv=max(.001,view.y);
    vec4 ct2=clamp(.5+.5*(x*view.x+y*view.y+z*view.z),vec4(.000001),vec4(1.));
    vec4 nh2=min((nv+y)*(nv+y)/(4.*ct2),vec4(1.));
    vec4 u=1.-sqrt(ct2);
    vec4 schlick=u*u*u*u*u;
    // Effective lobe width also includes sub-pixel ripples on the slab.
    vec4 value=.55*wetGGX(nv,y,nh2,schlick,.195*scale,.0211)
              +.48*wetGGX(nv,y,nh2,schlick,.295*scale,.04);
    return dot(visibility,flux*value);
}
