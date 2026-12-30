float ribbon(float d,float halfSize,float blur) {
    return 1.0-smoothstep(max(.0,halfSize-blur),halfSize+blur,abs(d));
}
// Studio Small 03, the distant world dome. The eight pre-integrated
// GGX lobes keep the broad base coat separate from the polished clearcoat.
vec3 radiance(vec3 d,float rough,IBL_ARG) {
    float az=atan(d.z,d.x)*.159154943+.5;
    vec2 st=vec2(az,acos(clamp(d.y,-1.0,1.0))*.318309886);
    float lod=rough<.15?rough*13.33333:2.0+3.0*log2(1.0+2.59*(rough-.15));
    vec3 raw=PROBE(st,clamp(lod,0.0,7.0));
    return (exp2(raw*12.0)-1.0)*.0625;
}
// Project the specular ray onto the real, finite area lights in photography.py.
// Softening an edge also reduces its peak so a small strip cannot turn into
// a broad white streak on rough paint. Coordinates here are +Y up, -X nose.
float orientedBox(vec3 r,vec3 p,float spread,vec3 n,vec3 origin,vec3 x,vec3 y,vec3 z,vec2 size) {
    vec3 offset=origin-p;
    float cosine=dot(z,r);
    float t=dot(z,offset)/max(.015,cosine);
    vec3 q=r*t-offset;
    vec2 d=abs(vec2(dot(q,x),dot(q,y)));
    vec2 radius=.5*size;
    // Project the slope distribution onto the two lamp axes. At grazing
    // incidence the reflected lobe contracts across the incidence plane.
    // For the derivative h of a lamp coordinate, h.r=0; its projected
    // variance is proportional to (n.r)^2 |h|^2 + (h.n)^2.
    vec2 w=vec2(spread*abs(t));
    if(dot(n,n)>.5){
        vec2 slope=vec2(dot(r,x),dot(r,y))/max(.32,cosine);
        vec2 tangent=vec2(dot(n,x),dot(n,y))-dot(n,z)*slope;
        vec2 variance=sq(dot(r,n))*(1.+slope*slope)+tangent*tangent;
        vec2 radii=clamp(sqrt(variance),vec2(.103),vec2(1.63));
        w*=mix(radii,vec2(1.),smoothstep(.15,.68,spread));
    }
    w+=.0001;
    // Integrate the 1-D marginals of the GGX slope distribution over
    // the rectangle. Its soft tails preserve highlights outside the lamp
    // boundary and give rough paint a wider reflection at a lower peak.
    vec2 lo=radius-d,hi=radius+d;
    vec2 edge=.5*(lo/sqrt(lo*lo+w*w)+hi/sqrt(hi*hi+w*w));
    return edge.x*edge.y*smoothstep(.04,.39,cosine);
}
float projectedBox(vec3 r,vec3 p,float spread,vec3 n,vec3 origin,vec3 focus,vec3 axis,vec2 size) {
    vec3 z=normalize(origin-focus);
    vec3 y=normalize(cross(z,axis));
    return orientedBox(r,p,spread,n,origin,cross(y,z),y,z,size);
}
float softbox(vec3 r,vec3 p,float spread,vec3 origin,vec3 focus,vec3 axis,vec2 size) {
    return projectedBox(r,p,spread,vec3(.0),origin,focus,axis,size);
}
float coneWidth(float a,float angular){
    float spread=mix(.003+2.0*a*a,.013+2.43*a*a,smoothstep(.133,.29,a));
    return sqrt(spread*spread+angular*angular);
}
#ifndef BAKE_PIGMENT
vec3 inspectionColour(){
    // INSPECTION_TINT
}
// The inspection rig moves along X with one strip above the car and
// two vertical strips along its sides. Integrate irradiance at four
// positions on each diffuser. Use its finite projected area for both
// specular lobes, retaining their separate slopes and roughness.
vec3 stripResponse(vec3 p,vec3 n,vec3 r,vec3 clearRay,vec2 widths,
                   vec3 centre,vec3 tangent,vec3 axisZ,vec2 size,float radianceScale){
    vec3 d=centre-p;
    float facing=dot(axisZ,d);
    if(facing<=0.)return vec3(0.);
    vec4 t=vec4(-.375,-.125,.125,.375)*size.y;
    vec4 dist2=max(dot(d,d)+t*(2.*dot(d,tangent)+t),vec4(.015));
    vec4 nl=max(dot(d,n)+t*dot(tangent,n),vec4(.0));
    float irradiance=dot(nl/(dist2*dist2),vec4(.25))*facing*size.x*size.y*.31830989;
    vec3 x=vec3(1.,.0,.0);
    float lower=orientedBox(r,p,widths.x,n,centre,x,tangent,axisZ,size);
    float outer=orientedBox(clearRay,p,widths.y,n,centre,x,tangent,axisZ,size);
    return radianceScale*vec3(irradiance,lower,outer);
}
vec3 archLight(vec3 p,vec3 n,vec3 r,vec3 clearRay,float rough,float clear,float angular){
    vec2 widths=vec2(coneWidth(rough,angular),coneWidth(clear,angular));
    vec3 total=vec3(0.);
    // INSPECTION_PANELS
    return total;
}
#endif
vec3 studio(vec3 r,vec3 p,vec3 n,float a,float front,float overhead,float angular,IBL_ARG) {
    vec3 env=radiance(r,a,IBL_PASS);
    // Thin strips can be smaller than a pixel on a steering wheel or a
    // spoke. Broaden their reflected edge over the pixel's normal cone.
    float b=coneWidth(a,angular);
    vec3 weights=vec3(1.-sat(front+overhead),front,overhead);
    vec3 panel=vec3(.0);
    // STUDIO_PANELS
    if(front>.0){
        // The backlight is clipped by the barn doors and by the fog.
        float s=sign(p.z+r.z*2.0+.00001);
        vec3 source=vec3(6.28,1.78,s*1.35),aim=vec3(3.,.84,1.38*s);
        float hazeLamp=softbox(r,p,b,source,aim,vec3(.0,.0,1.),vec2(.55,1.1));
        hazeLamp*=smoothstep(.887,.98,dot(normalize(source-aim),r));
        panel+=vec3(1.,.91,.69)*front*hazeLamp*16.1;
    }
    // A dim perimeter curtain, bounced light from the floor and skylight.
    float sky=sat(r.y);
    float floorLight=smoothstep(.17,.72,-r.y);
    float fog=smoothstep(.69,.98,r.x)*ribbon(r.y-.18,.238,.114+b);
    vec3 bounce=vec3(.022,.023,.026)+vec3(.094,.089,.086)*floorLight;
    bounce+=vec3(.244,.242,.241)*sky*(1.0-.58*front)+vec3(.193,.174,.155)*fog*(1.0-.69*front);
    // A mirror resolves the dark walls and the lamps separately. Keep
    // broad, indirect fill for the rough lobes that blend them together.
    float broad=smoothstep(.135,.288,a);
    bounce*=mix(.078,1.,max(broad,.64*sat(front+overhead)));
    // A rough upward-facing lobe integrates the white ceiling around
    // the strip. A sharp resin lobe resolves just the strip itself.
    bounce+=vec3(.246,.239,.229)*overhead*smoothstep(.132,.276,a)*smoothstep(.63,.982,sky);
#ifndef BAKE_PIGMENT
    // Project the reflection back into the Cycles haze, in the reference
    // camera's coordinates. A clear top layer sees a finer image than the
    // flakes underneath. The broad falloff outside the lens stays analytic.
    if(front>0.0 && r.x>.58){
        float travel=(4.46-p.x)/r.x;
        vec3 lightPoint=p+r*travel;
        vec2 field=vec2(abs(lightPoint.z)-.127,lightPoint.y-1.528);
        float halo=exp2(-dot(field,field)/(.173+b*7.));
        float volume=ribbon(lightPoint.y-1.08,1.63,.26+4.*b)*ribbon(lightPoint.z,3.2,.26+4.*b);
        float rise=smoothstep(.55,1.15,lightPoint.y);
        vec3 delta=lightPoint-vec3(-11.12,.441,0.);
        vec3 look=normalize(vec3(9.5,.027,0.));
        float depth=dot(delta,look);
        vec2 st=.5+vec2(delta.z,delta.x*look.y-delta.y*look.x)*vec2(9.5/3.,9.5/6.5625)/depth;
        float area=smoothstep(0.,.107,min(min(st.x,1.-st.x),min(st.y,1.-st.y)));
        float cone=log2(max(1.,travel*1792.*(9.5/3.)*(.005+.269*b)/depth));
        vec3 haze=pow(HAZE(st,clamp(cone,0.,8.)),vec3(2.2));
        vec3 distant=volume*(vec3(.258,.209,.168)+halo*vec3(.22,.036,.017));
        float fogValue=dot(haze,vec3(.2126,.7152,.0722));
        vec3 inFrame=.87*mix(haze,vec3(fogValue),.24)+halo*vec3(.055,.019,.012);
        bounce+=front*smoothstep(.58,.71,r.x)*rise*mix(distant,inFrame,area);
    }
#endif
    // studio.cjs divides the measured HDR by its mean level. Restore it,
    // then apply the world strength and the camera's -1.7 stop exposure.
    float world=1.87633*.307786*mix(.05,.021,front);
    return panel+bounce+env*world;
}
#ifndef BAKE_PIGMENT
// The first visible layer misses the back of a tyre, the undercut of the
// sidepod and objects outside the viewport. Follow the reflected direction
// through this car's signed distances before accepting distant studio light.
float shadowRay(vec3 p,vec3 n,vec3 r,TEX_ARG){
    float t=.037;
    float shadow=.0;
    for(int stepIndex=0;stepIndex<12;stepIndex++){
        // Offset the ray above the local tangent plane. It must not
        // immediately strike its own 25 mm cell on a nearly flat panel.
        vec3 q=p+n*(.022+.016*t)+r*t;
        vec3 uvw=(q+vec3(FIELD_HALF,.0,1.1))/vec3(2.*FIELD_HALF,1.2,2.2);
        vec3 bounds=min(uvw,1.-uvw);
        if(min(bounds.x,min(bounds.y,bounds.z))<.0)break;
        float travel=FIELD(uvw)*.255-.063;
        float cone=1.-smoothstep(-.006,.014+.026*t,travel);
        float range=smoothstep(.044,.145,t)*(1.-smoothstep(.78,1.16,t));
        shadow=max(shadow,cone*range);
        if(shadow>.985 || t>1.16)break;
        t+=max(.025,travel*.87);
    }
    return shadow;
}

// Follow a second specular ray from a glossy surface to the ground and
// back up to the studio. Convolve the lamp with both surfaces' slopes.
// The contact map rejects light hidden by the tyres and floor assembly.
vec3 floorBounce(vec3 p,vec3 r,float slope,float team,float front,vec4 arch,TEX_ARG){
    float t=(p.y-.0025)/max(.001,-r.y);
    vec3 q=p+r*t;
    vec2 uv=clamp(.5+q.xz/vec2(7.04,3.52),vec2(.002),vec2(.998));
    vec4 floorTerms=CONTACT(vec3(uv,.125));
    float lost=1.-(1.-.74*mix(floorTerms.x,floorTerms.y,front))*(1.-.957*floorTerms.z);
    // The carbon tray in aero.py intercepts rays from the undercut
    // before they reach the concrete. Intersect its upper surface and
    // reflect the same finite light sources in the clear resin.
    vec3 trayHit=p+r*((p.y-.09)/max(.001,-r.y));
    float deck=smoothstep(.09,.14,p.y)*smoothstep(-1.11,-.96,trayHit.x)
              *(1.-smoothstep(1.07,1.32,trayHit.x))*(1.-smoothstep(.705,.75,abs(trayHit.z)));
    float fade=smoothstep(.012,.095,-r.y)*(1.0-smoothstep(4.5,11.,t));
    float fresnel=mix(.037,.059,deck)+.949*pow(sat(1.0+r.y),5.);
    p.y-=deck*.175;
    // Virtual images of the softboxes below the ground. Parallax follows
    // the whole broken ray, including the travel from the part to the floor.
    float blur=.012+2.1*sq(slope)+mix(mix(.177,.035,front),.097,deck);
    vec3 X=vec3(1.,0.,0.),Z=vec3(0.,0.,1.);
    float s=sign(q.z+r.z+.0001);
    float rim=softbox(r,p,blur,vec3(2.72,-1.515,s*2.46),vec3(-1.26,-.445,.0),Z,vec2(.183,2.64));
    float upright=softbox(r,p,blur,vec3(.57,-1.015,s*1.41),vec3(-1.6,-.405,.76*s),Z,vec2(.103,1.26));
    float strip=softbox(r,p,blur,vec3(.86,-1.655,2.95),vec3(.29,-.465,.0),X,vec2(5.52,.114));
    float warm=softbox(r,p,blur,vec3(-.63,-1.255,-2.66),vec3(-.85,-.425,.0),X,vec2(4.95,.104));
    float bank=softbox(r,p,blur,vec3(1.85,-3.655,-3.05),vec3(-.35,-.405,.0),X,vec2(4.15,1.45));
    vec3 returnLight=vec3(1.,.868,.715)*(front*(rim*39.+upright*32.)+warm*21.);
    returnLight+=vec3(.85,.92,1.)*(strip*21.+bank*4.95);
    // The dry concrete also returns a broad neutral component. The
    // direct integral of the fixture set against the slab's mean albedo
    // is 0.114 at the origin at -1.7 EV. Darken the virtual image where
    // the floor is in shadow, using the first ray's footprint, not the
    // shadow underneath the panel that receives it.
    vec2 radial=q.xz-vec2(.37,-.56);
    float dry=.119*exp2(-dot(radial*radial,vec2(.047,.066)));
    vec2 farStrip=q.xz-vec2(1.58,-1.61),nearStrip=q.xz-vec2(.69,2.08);
    dry+=.044*exp2(-dot(farStrip*farStrip,vec2(.157,.74)));
    dry+=.026*exp2(-dot(nearStrip*nearStrip,vec2(.163,.71)));
    float slabGloss=mix(.041,.112,pow(sat(1.+r.y),3.));
    vec3 slab=vec3(1.,.938,.884)*dry*(.946+slabGloss/.062);
    if(arch.w>.5&&t<11.0){
        // A lacquer panel looking down sees the moving line reflected
        // by the concrete too. Evaluate the second segment at the real
        // ground hit and soften it by the independent floor roughness.
        vec3 up=vec3(.0,1.,.0),toStrip=reflect(r,up);
        vec3 lamp=archLight(q-arch.xyz,up,toStrip,toStrip,.49,.225,.0);
        slab+=inspectionColour()*(vec3(.05,.0455,.0407)*lamp.x+slabGloss*lamp.y);
    }
    slab*=mix(1.-lost,.12,deck)*(1.-front)*mix(.88,.052,smoothstep(.105,.217,slope));
    return (returnLight*fresnel*mix(1.0-lost,1.0,deck)+slab)*fade;
}
#endif
vec3 microfacet(vec3 f0,float nv,float a) {
    // DFG fit for the integrated microfacet response at N.V.
    vec4 k=vec4(-1.0,-.0275,-.572,.022)*a+vec4(1.0,.0425,1.04,-.04);
    float ab=min(k.x*k.x,exp2(-9.28*nv))*k.x+k.y;
    vec2 fit=vec2(-1.04,1.04)*ab+k.zw;
    return max(vec3(0.0),f0*fit.x+fit.y);
}
vec3 finishPaint(vec3 p,vec3 n,vec3 v,vec3 pigment,vec3 primary,float occ,float mat,float gloss,
                 float recipe,float race,float footprint,float angular,float baseRough,float conductor,float team,float rig,
                 vec4 lighting,vec4 nearbyLight,vec4 arch,TEX_ARG) {
    bool body=mat==1.0 || mat==2.0 || mat==3.0 || mat==4.0 || mat==9.0 || mat==10.0 ||
        mat==11.0 || mat==13.0 || mat==15.0 || mat==17.0 || mat==18.0 || mat==19.0 || mat==29.0 || mat==30.0;
    bool padding=mat==5. && abs(p.z)<.35;
    bool rubber=mat==5. && !padding;
    bool carbon=mat==0.0;
    bool polished=mat==6.0 || mat==7.0 || mat==23.0 || mat==24.0 || mat==25.0 || mat==28.0;
    float nv=max(.001,sat(dot(n,v)));
    float grazing=1.0-nv;
    float luma=dot(pigment,vec3(.26,.62,.12));
    float dark=1.0-smoothstep(.119,.27,luma);
    float rough=baseRough;
    float metal=conductor;
    float clear=.085+.27*(1.0-gloss);
    float coat=0.0;
    float flecks=0.0;
    float optical=0.0;
    bool circuitMeasured=false;
#ifndef BAKE_PIGMENT
    circuitMeasured=IS_TRACK&&FILM_ROWS>500.;
#endif
    float pixelArea=length(cross(dFdx(p),dFdy(p)));
    float dyeIndex=recipe;
    vec3 nominal=vec3(.0);
    float topReflectance=.0;
    vec3 dye=pigment;
    vec3 r=reflect(-v,n);
    float detail=1.0-smoothstep(.0009,.0048,footprint);
    float noise1=grain3(floor(p*1180.0));
    float noise2=grain3(floor(p*574.0));
    vec3 baseRay=r,coatRay=r;
    float abrasion=0.;
    float weave=.0;
    if(padding){dye=vec3(.086,.085,.093);rough=.62;metal=.0;}
    if(mat==6.0){
        rough=.255;
        // R26. The five vanes use a cut, satin aluminium edge. This
        // piece lies inside the physical recess, separate from the paint.
        if(circuitMeasured&&team==9.&&p.x> -2.9065&&p.x< -2.895&&
           p.y>.211&&p.y<.230&&abs(p.z)<.016){
            rough=.294;
            metal=.73;
            coat=.146;
            clear=.176;
            dye=vec3(.467,.471,.486);
        }
    }
    if(mat==8.0)rough=.78;
    if(mat==20.0)rough=.24;
    if(mat==21.0)rough=.55;
    if(mat==23.0)rough=.034;
    if(mat==26.0)rough=.67;
    if(mat==7.0)rough=.19;
    if(body) {
        coat=.86;
        rough=.235+.25*sq(1.0-gloss);
        metal=.39;
        if(recipe==0.0)rough=.265;
        if(recipe==1.0){rough=.39;metal=.36;coat=.24;}
        if(recipe==2.0){rough=.278;metal=.86;flecks=.53;}
        if(recipe==3.0){rough=.232;metal=.65;flecks=.44;optical=1.;}
        if(recipe==4.0){rough=.218;metal=.77;flecks=.56;optical=1.;}
        if(recipe==5.0){metal=.967;rough=.126;}
        // The GLB atlas identifies black resin by its brightest channel.
        // A saturated blue pigment still contains conducting particles at
        // low perceived brightness. Smooth the mask by a few code values
        // at the edge of printed graphics to avoid temporal aliasing.
        float resinMask=1.-smoothstep(.144,.176,max(pigment.r,max(pigment.g,pigment.b)));
        if(resinMask>.5)dyeIndex=recipe==1.?8.:6.;
        metal=mix(metal,.2,resinMask);
        rough=mix(rough,.173,resinMask);
        coat=mix(coat,.86,resinMask);
        flecks*=1.-resinMask;
        float print=smoothstep(.885,.96,min(pigment.r,min(pigment.g,pigment.b)));
        if(optical>0.0)print*=smoothstep(.009,.018,distance(pigment,primary));
        flecks*=1.-print;
        if(print>.5)dyeIndex=recipe==1.?9.:7.;
        metal=mix(metal,.09,print);
        rough=mix(rough,.281,print);
        vec3 backing=vec3(0.);
        if(IS_TRACK){
            float id=circuitFinish(p,pigment,primary,mat,recipe,team,race);
            vec3 stack=circuitStack(id);
            if(circuitMeasured)dyeIndex=id;
            if(race>.5&&team>=0.){
                vec3 specific=localFilm(p,pigment,mat,team,id,stack);
                if(specific.x!=stack.x||specific.z!=stack.z)nominal=stack;
                stack=specific;
                // Relative pigments are authored in linear colour. The
                // working dye is still in display space at this point.
                if(mat==11.&&!cockpitReturn(p)&&!onBow(railDatum(p,team),team)){
                    if(team==3.)dye*=id==7.?vec3(.24,.26,.30):vec3(.64,.68,.75);
                    if(team==4.)dye*=id==7.?vec3(.83,.85,.86):vec3(.87,1.04,.95);
                    if(team==5.&&pigment.r>pigment.g+.04)dye*=vec3(.96,.88,.94);
                    if(team==7.&&id==17.)dye*=vec3(.77,.85,.95);
                    if(team==0.&&id==6.)dye*=vec3(.749,.786,.797);
                }
                if(mat==1.&&p.x<-.681){
                    if(team==0.&&id==10.){
                        float fall=.412+.282*(p.x+2.40)-p.y;
                        float satin=(1.-smoothstep(.088,.134,abs(p.z)))*(1.-smoothstep(.026,.078,fall));
                        // Only the upper transfer changes alloy. The small
                        // pressed disk has its own registered substrate.
                        float band=smoothstep(-2.62,-2.565,p.x)*(1.-smoothstep(-1.091,-1.027,p.x));
                        dye*=mix(vec3(1.),mix(vec3(.85,.879,.911),vec3(.95455,.97487,.995),band),satin);
                    }
                    if(team==1.&&id==11.)dye*=vec3(.902,.85,.802);
                    if(team==3.&&(id==17.||id==8.))dye*=vec3(.751,.792,.855);
                    if(team==4.&&id==12.){
                        float a=p.x+2.4;
                        float drop=.45+a*(.298-.121*a)-p.y;
                        float mica=smoothstep(-2.811,-2.747,p.x)*(1.-smoothstep(-1.861,-1.797,p.x));
                        mica*=1.-smoothstep(.014,.054,drop);
                        dye*=vec3(.933,1.06,.967)*mix(vec3(1.),vec3(.92,1.09,1.31),mica);
                    }
                    if(team==5.&&id==0.)dye*=vec3(1.017,.789,.986);
                    if(team==10.&&id==3.&&p.x< -1.06&&abs(p.z)<.118)
                        dye*=vec3(1.01266,1.02118,1.02146);
                    if(team==9.&&id==10.)dye*=mix(vec3(1.05056,1.05587,1.06044),vec3(.986),
                                                    smoothstep(-1.8,-1.472,p.x));
                }
                dye=clamp(dye,vec3(0.),vec3(1.));
            }
            coat=stack.r;
            rough=stack.g;
            metal=stack.b;
            clear=rough*(.318+.417*(1.-gloss));
            // Count metallic particles only at the coloured base layer.
            // Black laminate has its own yarn profile beneath the lacquer.
            if(id==10.||id==19.)flecks=.67;
            if(id==16.)flecks=.38;
            if(id==11.)flecks=.31;
            // A team-wide metallic preset must not leak through a
            // dielectric mask. Keep the weave under a separate flat coat.
            if(metal<.36)flecks=.0;
            if(id==8.||id==17.){
                vec4 fibre=twill(p,n,true);
                weave=fibre.w;
                float strength=id==8.?.86:.59;
                float tow=weave-.52692;
                backing=fibre.xyz*strength;
                dye*=1.+.97*strength*tow*detail;
                rough-=.066*strength*tow;
            }
        }
        if(IS_TRACK&&race>.5&&mat==3.&&(team==4.||team==6.)&&p.x<.729&&p.y>.65&&p.y<1.023&&abs(p.z)<.253){
            vec2 film=collarFilms(p,team);
            float zone=max(film.x,film.y);
            flecks*=1.-zone;
            rough=mix(rough,mix(team==4.?.366:.384,.314,film.y),zone);
            metal=mix(metal,mix(team==4.?.145:.127,.076,film.y),zone);
            coat=mix(coat,mix(team==4.?.189:.166,.245,film.y),zone);
            clear=mix(clear,.201,zone);
            if(team==4.){
                float band=amrDeck(p);
                flecks*=1.-band;
                metal=mix(metal,.128,band);
                coat=mix(coat,.289,band);
                rough=mix(rough,.328,band);
            }
        }
        clear+=.013*(noise2-.5)*detail;
        vec3 peel=peelSlope(p)*(1.-smoothstep(.0018,.0054,footprint));
        if(IS_TRACK&&race>.5&&team==0.&&mat==1.&&dyeIndex==19.&&n.y>.35&&
           abs(p.x+2.727)<.094&&abs(p.z)<.067)
            peel+=foilRelief(p,footprint);
        peel-=n*dot(peel,n);
        coatRay=reflect(-v,normalize(n+peel));
        baseRay=IS_TRACK?reflect(-v,normalize(n+peel+backing)):coatRay;
        if(flecks>.0){
            // Scale the variance by the number of facets subtended by
            // this pixel, using the area of its two world-space axes.
            float fraction=min(1.,flecks*1.94);
            float response=1./sqrt(max(1.,pixelArea*(2440.*2440.)));
            float visible=smoothstep(.22,.72,response);
            vec4 grain=vec4(flakeNoise(floor(p*1438.))-.5,.49);
            if(visible>.0)grain=mix(grain,pigmentCell(p*2440.),visible);
            vec3 layer=n+peel+grain.xyz*(.178*fraction*response);
            baseRay=reflect(-v,normalize(layer));
            float width=mix(-.051,.022,smoothstep(.14,.82,grain.w));
            rough+=width*visible*fraction;
            // Integrate the loss of resolved slope variance into the
            // width of the pigment reflection. Keep the top layer sharp.
            // coneWidth already includes the broad metallic lobe. Only
            // add the residual variance for the narrower effect coatings.
            float covariance=.00115*sq(fraction)*(1.-sq(response))*(1.-smoothstep(.218,.278,rough));
            rough=sqrt(sqrt(sq(sq(rough))+covariance));
            dye*=1.+(noise1-.5)*.156*response;
        }
    }
    if(carbon) {
        vec4 fibre=twill(p,n,IS_TRACK);
        weave=fibre.w;
        baseRay=reflect(-v,normalize(n+fibre.xyz));
        metal=.58;
        rough=.27-.128*weave;
        clear=.121;
        coat=.36;
        if(IS_TRACK){
            metal=.48;
            rough=.298-.106*weave;
            clear=.073;
            coat=.39;
            if(race>.5&&mat==0.&&(team==4.||team==10.)){
                float resin=team==10.?satinCheek(p):.0;
                float printLayer=team==4.&&p.y>.938&&p.y<1.020&&p.x>.15&&p.x<.305?onIntakePlate(p,n)*smoothstep(.33,.89,luma):.0;
                float area=max(resin,printLayer);
                metal=mix(metal,mix(.084,.067,printLayer),area);
                rough=mix(rough,mix(.452,.324,printLayer),area);
                coat=mix(coat,mix(.075,.21,printLayer),area);
                clear=mix(clear,.21,area);
                baseRay=reflect(-v,normalize(n+fibre.xyz*(1.-.63*area)));
            }
        }
    }
    if(rubber){
        // Moulding line, rubber marbling and torn grains are in object space.
        float j=sin(724.0*p.z+7.3*sin(p.z*91.0)+13.0*noise1);
        float wear=grain3(floor(p*181.0));
        float groove=sin(462.0*p.z+1.5*sin(p.z*697.0)+sin(p.y*21.0));
        float tread=1.-smoothstep(.2,.85,abs(n.z));
        float worn=grain3(floor(p*vec3(61.,61.,515.)));
        float grain=grain3(floor(p*361.));
        float torn=smoothstep(.90,.995,grain)*noise1;
        abrasion=tread*(.175*(wear-.5)+.21*(worn-.5)+.28*(grain-.5)+.7*torn)*
                 (1.-smoothstep(.0024,.0072,footprint));
        rough=.572+.032*(wear-.5)+.025*groove+.081*abrasion;
        dye*=max(.42,.846+.19*noise1+.136*noise2+.064*j+.079*groove+.56*abrasion);
        metal=.0;
    }
    vec3 key=normalize(vec3(-.58,1.0,.89));
    vec3 bounce=normalize(vec3(.91,.89,-.78));
    float ao=occ*(.21+.79*occ);
    vec3 base=pigmentLinear(dye);
    float front=sat(rig);
    float overhead=sat(-rig);
    // The three visibility integrals already include cast shadows from
    // this car's own wheels, suspension, cockpit and body panels. Apply
    // ambient occlusion only to the residual light from the room.
    float direct=mix(mix(lighting.x,lighting.y,front),lighting.z,overhead);
    float lifted=smoothstep(.12,.59,-v.y);
    vec3 wall=vec3(1.,.952,.894)*(.050+.19*sat(-n.y))*ao;
    vec3 mainLight=vec3(1.036,.994,.958)*direct*mix(.989,.74,front);
    vec3 colour=pigmentLinear(primary);
    float reflectance=recipe<1.5?.768:(recipe>4.5?.17:.324);
    vec3 leak=colour*(lighting.w*reflectance);
    if(team<.0){
        // No use of assembled-car shadows between separated parts.
        mainLight=vec3(.104+.71*sat(dot(n,key))+.396*sat(dot(n,bounce))+.33*sat(n.y));
        mainLight*=mix(.48,1.,occ);
        leak=vec3(.0);
        lifted=1.;
    }
    wall+=vec3(.58,.624,.682)*sat(-n.y)*lifted*occ;
    vec3 added=vec3(0.),lampColour=vec3(0.);
#ifndef BAKE_PIGMENT
    if(arch.w>.5){
        lampColour=inspectionColour();
        // Adjust the projected slopes for the clear layer's extra micro-
        // roughness and for buried flakes smaller than the pixel footprint.
        // The packed Cycles scenes carry both normal distributions.
        float hidden=flecks*(1.-detail);
        float baseSlope=sqrt(rough*rough+mix(.015,.034,smoothstep(.218,.263,rough))*hidden
                             +.007*smoothstep(.91,.967,metal));
        float topSlope=clear+((body||carbon)?.021:.0);
        added=archLight(p-arch.xyz,n,baseRay,coatRay,baseSlope,topSlope,angular);
        // Wide-angle secondary scatter from the illuminated floor and
        // neighbouring panels. Limit it by cavity and substrate response.
        float spread=added.x*mix(.21,1.,ao);
        float secondary=body?mix(.028,.011,dark):(carbon?.009:.0);
        added.yz=added.yz*vec2(1.073,1.102)+spread*vec2(secondary,secondary*.54);
        // The fixed-light bake cannot contain a moving source. Approximate
        // its diffuse visibility locally. Directional specular occlusion
        // is evaluated on the actual reflection ray further below.
        mainLight+=lampColour*added.x*mix(.20,1.,sqrt(ao))*1.15;
    }
#endif
    vec3 diffuse=base*(mainLight+wall+leak)*(1.0-metal);
    vec3 addedScatter=vec3(.0);
    float groundDiffuse=.0;
    // Approximate the moving strip's indirect return on the resin.
    // The combined energy is bounded by the lit hemisphere and is dim
    // compared to a resolved image of one of the emitters.
    if(body || carbon){
        float scatter=added.x*mix(.18,1.,ao)*(body?mix(.007,.0016,dark):.00094);
        addedScatter=lampColour*scatter*(vec3(.73)+.37*colour);
        diffuse+=addedScatter;
    }
    // Diffuse transfer from the ground is broad. Give coloured enamel
    // and pearl a return proportional to how much of the floor they see.
    if(body && team>=.0){
        float ground=.047+.148*sat(.5-.5*n.y);
        groundDiffuse=ground*ao*(1.-.61*front);
        diffuse+=base*(1.-metal)*groundDiffuse;
    }
    if(rubber){
        // The outer sidewall picks up the floor beneath the tyre. This
        // also lights the printed compound markings at low sun angles.
        diffuse+=base*(.23*sat(abs(n.z))+.11*sat(n.y))*occ;
    }
    vec3 incident=studio(baseRay,p,n,rough,front,overhead,angular,IBL_PASS)+added.y*lampColour;
    vec3 floorSpec=vec3(.0);
#ifndef BAKE_PIGMENT
    if((body || carbon || polished) && r.y<-.012 && team>=.0){
        float slope=coat>.35?min(rough,clear):rough;
        floorSpec=floorBounce(p,r,slope,team,front,arch,TEX_PASS);
        incident+=floorSpec*mix(1.,.19,smoothstep(.11,.34,rough));
    }
#endif
    // With very little pigment in a black panel the dielectric interface
    // under the clear resin still reflects the studio.
    float f0=carbon?.021:(polished?.049:.018);
    vec3 tint=mix(vec3(f0),base,metal);
    vec3 brdf=microfacet(tint,nv,rough);
#ifndef BAKE_PIGMENT
    // Unit-dome Cycles response. Per-channel samples preserve film hue.
    // RGB contains the lower specular response, A the diffuse component.
    // Row 240 stores the two independent clear coat integrals.
    float u=(.5+63.*sat((nv-.01)/.99))/64.;
    float rowsCount=FILM_ROWS;
    float bareRow=rowsCount-15.5;
    if(body){
        float g=(.5+4.*gloss)/5.;
        vec3 rows=(.5+dyeIndex*24.+23.*sqrt(clamp(base,vec3(0.),vec3(1.))))/rowsCount;
        vec4 red=FILM_TABLE(vec3(u,rows.x,g));
        vec4 green=FILM_TABLE(vec3(u,rows.y,g));
        vec4 blue=FILM_TABLE(vec3(u,rows.z,g));
        float controlRow=circuitMeasured?480.5+dyeIndex:240.5;
        vec2 top=FILM_TABLE(vec3(u,controlRow/rowsCount,g)).xy;
        topReflectance=(!circuitMeasured&&recipe==1.)?top.y:top.x;
        brdf=vec3(red.x,green.y,blue.z);
        vec3 under=vec3(red.w,green.w,blue.w);
        if(circuitMeasured&&nominal.x>.0){
            // Start from the calibrated dye and apply only the change in
            // coverage and metal. The microfacet difference fades naturally
            // at grazing. Keep the reflected and transmitted changes paired.
            float fitted=clamp(topReflectance*coat/nominal.x,.0,.997);
            float transmitted=clamp((1.-fitted)/max(.003,1.-topReflectance),.0,1.18);
            vec3 change=microfacet(mix(vec3(f0),base,metal),nv,rough)
                      -microfacet(mix(vec3(f0),base,nominal.z),nv,rough);
            brdf=clamp(brdf*transmitted+(1.-fitted)*change,vec3(0.),vec3(1.-fitted));
            under=clamp(under*transmitted+(1.-fitted)*base*(nominal.z-metal),
                        vec3(.0),max(vec3(.0),vec3(1.-fitted)-brdf));
            topReflectance=fitted;
        }
        diffuse=under*(mainLight+wall+leak+groundDiffuse)+addedScatter;
    }else if(carbon){
        // Store the angular response of each yarn height separately from
        // the clear resin. A pixel covering several cells uses their mean.
        vec3 layer=FILM_TABLE(vec3(u,(bareRow+15.*sat(IS_TRACK?weave:weave/1.08))/rowsCount,.1)).xyz;
        brdf=vec3(layer.x);
        topReflectance=layer.y;
        diffuse=layer.z*(mainLight+wall+leak)+addedScatter;
    }else if(rubber){
        // The rubber bench uses a neutral ten percent reflectance. The
        // ink and worn rubber have their own albedo on the car.
        float t=sat((rough-.28)/.58);
        vec2 tread=FILM_TABLE(vec3(u,(bareRow+15.*t)/rowsCount,.3)).xy;
        brdf=vec3(tread.x);
        diffuse*=10.*tread.y;
    }else if(mat==24.){
        float t=sat((.421-rough)/.218);
        float track=(bareRow+15.*t)/rowsCount;
        brdf=FILM_TABLE(vec3(u,track,.5)).rgb;
        diffuse=FILM_TABLE(vec3(u,track,.7)).rgb*(mainLight+wall+leak);
    }else{
        // Bare alloys, liner, wheel lock, skid plank, mirror, caliper
        // and the seat webbing occupy paired rows in the last slice.
        float index=mat==6.?.0:mat==7.?1.:mat==8.?2.:mat==20.?3.:
                    mat==21.?4.:mat==23.?5.:mat==25.?6.:mat==26.?7.:-1.;
        if(index>=.0){
            brdf=FILM_TABLE(vec3(u,(bareRow+index)/rowsCount,.9)).rgb;
            diffuse=FILM_TABLE(vec3(u,(bareRow+8.+index)/rowsCount,.9)).rgb*(mainLight+wall+leak);
            if(mat==21.)diffuse*=base/vec3(.20,.107,.057);
        }
    }
#endif
    // A nearby wheel or wing replaces the portion of the room hidden by
    // it. A sharp coat resolves that silhouette better than buried metal.
    float solid=.0;
    float flap=.0;
#ifndef BAKE_PIGMENT
    if((body||carbon||polished) && team>=.0 && nearbyLight.w!=-1.){
        solid=shadowRay(p,n,r,TEX_PASS);
        if(mat==1. || mat==2.){
            float board=wakeShadow(p,r,coneWidth(min(rough,clear),angular),team,IS_TRACK);
            solid=max(solid,.942*board);
        }
        if(mat==9.||mat==10.){
            flap=slotShadow(p,n,r,team,mat==10.);
            solid=max(solid,flap);
        }
    }
#endif
    // The sharp outer reflection can be almost entirely eclipsed. The
    // wider pigment lobe also collects light around the same obstruction.
    float glaze=solid;
#ifndef BAKE_PIGMENT
    if(rayPixel.w>.5&&(body||carbon||polished)){
        vec2 width=filteredRays(footprint,angular,rough,clear,solid,rayPixel,CONE_PASS);
        solid=mix(solid,width.x,.9);
        glaze=mix(glaze,width.y,.92);
    }
#endif
    float clearAvailable=1.-.953*glaze-.045*flap;
    float available=1.-.953*solid-.045*flap;
    float penumbra=(body?.272:.061)*smoothstep(.084,.34,rough)*(1.-.94*flap);
    incident*=available+penumbra*solid;
    // Outside the screen-space buffer, an occluder still returns some
    // indirect radiance. Use local diffuse transfer as the estimate.
    bool resolved=false;
#ifndef BAKE_PIGMENT
    resolved=rayPixel.w>.5;
#endif
    float missing=resolved?1.-nearbyLight.w:1.;
    incident+=missing*solid*(.036*mainLight+.11*leak+.015*ao);
    if(polished){
        // The anodised rim and its machined lip both see the floor and
        // bright panels through the open spokes. Keep shadowed hubs dark.
        incident+=vec3(.032,.031,.030)*sqrt(occ)*(.23+.77*available);
    }
    // At rest the half-resolution pass carries the radiance of the
    // actual surface struck by the ray. The cone has already removed the
    // hidden light, so the return is additive over its covered fraction.
    // During orbit the visible-layer fallback estimates a cross-fade.
    float hit=max(.0,nearbyLight.w)*mix(.63,1.,solid);
    if(resolved)hit*=carbon?mix(.54,.28,front):mix(.83,.54,front);
    float cover=hit*(1.-smoothstep(.084,.37,rough));
    vec3 spec=resolved?incident+nearbyLight.rgb*(hit*solid*(1.-penumbra)):
                       mix(incident,nearbyLight.rgb,.77*cover);
    spec*=brdf;
    vec3 film=vec3(0.0);
    if(body || carbon){
        // Both calibrated stacks already include entry and exit losses.
        vec3 fresnel=vec3(topReflectance);
        // Subtle surface slope from the clear layer, separate from the
        // buried particles. Fade both with the projected pixel footprint.
        vec3 outer=studio(coatRay,p,n,clear,front,overhead,angular,IBL_PASS)+floorSpec+added.z*lampColour;
        film=resolved?outer*clearAvailable+nearbyLight.rgb*(hit*glaze):
             mix(outer*clearAvailable,nearbyLight.rgb,.81*hit*(1.-smoothstep(.15,.37,clear)));
        film*=fresnel;
    }
    if(rubber){
        float haze=grain3(floor(p*1438.0));
        // Rough rubber scatters the back lights over the curved shoulder.
        // The central tread remains diffuse, even in the wet studio.
        float shoulder=smoothstep(.06,.71,abs(n.z));
        float tread=smoothstep(.04,.47,p.y)*(1.-shoulder);
        float stray=front*sat(.39+.61*n.y)*tread;
        diffuse+=vec3(.0032,.0031,.003)*stray*ao*(.91+.21*noise2+.53*abrasion);
#ifndef BAKE_PIGMENT
        vec4 soft=broadLights(p,v,n,vec3(1.-sat(front+overhead),front,overhead),rough,.02136);
        float through=team<.0?1.:sat(direct/max(.0001,soft.w));
        vec3 room=wall+leak+vec3(.095+.18*sat(n.y))*ao;
        // Account for the distribution of partially shadowed directions
        // in the broad return. The tyre is also visible in the ground.
        vec3 returnValue=soft.rgb*through*mix(.931,.80,front)+brdf*(.75*room+lampColour*added.y);
        spec=returnValue*(.98+.165*(haze-.4)*detail-.14*abrasion);
#endif
        float rim=pow(grazing,3.1)*smoothstep(.08,.22,p.y);
        vec3 light=vec3(.139,.122,.103)+vec3(.239,.224,.20)*front*shoulder;
        spec+=light*rim*(.89+.13*noise1-.24*abrasion)*.26;
    }
    if(mat==8.0||mat==26.0)spec*=.19;
    if(mat==8.0){
        float cushion=step(-.625,p.x)*step(p.x,.255)*step(abs(p.z),.218)*step(.305,p.y);
        float fibres=1.+detail*(noise1-.5)*.15;
        float sheen=(.013+.032*sq(grazing))*(.33+.67*sat(n.y));
        diffuse+=vec3(.012,.010,.009)*sqrt(occ)*sat(n.y);
        diffuse+=vec3(.954,.97,1.)*cushion*sheen*fibres*sqrt(occ);
    }
    if(mat==26.0){
        float warp=-p.z*5324.73,along=(p.x+.29*p.y)*4027.68;
        float rib=.31*sin(along+.43*cos(warp))+.19*sin(.5*(warp-along));
        float resolvedYarn=1.-smoothstep(.00035,.00155,footprint);
        float strap=1.+(rib+.31*(noise1-.5))*resolvedYarn;
        diffuse=(diffuse+vec3(.048,.045,.044)*sqrt(occ))*strap;
    }
    // The cockpit uses moulded elastomer on the grips, bolsters and
    // headrest. No tread, sidewall rim light or contact-patch wear.
    if(padding){
        float cloth=1.+.087*detail*(noise1+noise2-1.);
        diffuse+=vec3(.017,.015,.015)*sqrt(occ)*cloth;
        spec=incident*(.031+.023*sq(grazing))*.93;
    }
    float visibility=sat(pow(nv+occ,exp2(-16.0*rough-1.0))-1.0+occ);
    visibility*=mix(.38,1.0,ao);
    // High-frequency specular visibility and the tyre's diffuse cavity
    // term are not interchangeable, especially along the rolled rim edge.
    if(polished || mat==11.)visibility=mix(visibility,sqrt(occ),.69);
    if(body && mat!=9. && mat!=10.){
        // Preserve directional reflection in the dark resin around the
        // undercut. The ray already knows if another panel casts a shadow.
        float resin=dark*(1.-front)*(recipe==5.?0.:1.);
        visibility=mix(visibility,max(visibility,sqrt(occ)),.49*resin);
    }
    if(rubber)visibility=mix(visibility,sqrt(occ),.52*(1.-front));
    if((mat==9.0 || mat==17.0 || mat==0.0) && nv<.76){
        float edge=mix(.616,1.0,smoothstep(.34,.76,nv));
        visibility*=edge;
    }
    // A small, bright lamp occupies little of the ambient hemisphere.
    // Use directional visibility for its glint instead of suppressing it
    // twice with the diffuse cavity term.
    float peak=max(incident.r,max(incident.g,incident.b));
    float glint=smoothstep(.35,3.2,peak)*smoothstep(.07,.58,occ);
    if(carbon){
        // A long wishbone can have little diffuse exposure and still see
        // a strip light at grazing angles. Preserve that narrow reflection.
        // Do not restore thin sources if the ray terminates on the car.
        visibility=max(visibility,.65*sqrt(occ)*smoothstep(.34,.83,grazing)*(1.-.79*solid));
        glint=max(glint,smoothstep(.28,2.65,peak)*smoothstep(.05,.35,occ))*(1.-.78*solid);
    }
    if(!rubber && !padding && mat!=8.0 && mat!=26.0 && mat!=21.0)
        visibility=mix(visibility,max(visibility,.91),glint*.87);
#ifndef BAKE_PIGMENT
    if(mat==11.&&!resolved&&nearbyLight.w>=.0){
        // Retain a broad return while dragging. At rest the hit shader
        // resolves the actual colour reflected around the halo's inner lip.
        spec+=brdf*(.185*mainLight+.143*leak+.037*ao)*(1.-.67*overhead);
    }
#endif
    if(team==0.&&mat==1.0&&p.x<-.67&&n.y>.42){
        // A dark transfer on a bright nose has its own specular response.
        // Preserve ink coverage even on a direct reflection of a strip.
        float substrate=dot(primary,vec3(.26,.62,.12));
        float decal=(1.-smoothstep(.15,.83*max(.2,substrate),luma))*smoothstep(.31,.69,substrate);
        visibility*=1.0-.90*decal;
    }
    // Painted neighbours also contribute through the broad microfacet
    // lobe. Their hue follows the selected pigment as the car is resprayed.
    spec+=leak*brdf*(rubber?.20:.62);
    vec3 result=diffuse+(spec+film)*visibility;
    if(nearbyLight.w<.0)return clamp(result,vec3(.0),vec3(16.));
#ifdef BAKE_PIGMENT
    return result;
#else
    // The studio and live view share Blender's AgX display transform.
    // Only the final surface is encoded. Secondary rays carry linear RGB.
    vec3 logLight=clamp(log2(1.+256.*max(result,vec3(0.)))/14.,vec3(.0),vec3(1.));
    return DISPLAY((logLight*31.+.5)/32.);
#endif
}
