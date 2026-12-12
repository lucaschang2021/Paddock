// Shared between the offline preview and Metal. Coordinates in vehicle space.
float sat(float x) {return clamp(x,0.0,1.0);}
float sq(float x){return x*x;}
float stripe(float a,float b,float w) {return 1.0-smoothstep(w*.84,w,abs(a-b));}
float rect(vec2 p){return step(0.0,min(p.x,p.y))*step(max(p.x,p.y),1.0);}
float card(vec3 r, vec3 axis,float w, float h,float blur) {
    vec3 up=normalize(cross(axis,vec3(.07,0.0,1.0)));
    vec3 along=normalize(cross(up,axis));
    return smoothstep(.0,.3,dot(r,axis))*(1.0-smoothstep(w,w+blur,abs(dot(r,along))))*(1.0-smoothstep(h,h+blur,abs(dot(r,up))));
}
vec3 shape(vec3 pos,float mat,float team){
    float t=team;
    if (mat<4.0 || mat==13.0) {
        float nose=1.0-smoothstep(-2.5,-.88,pos.x);
        pos.z*=1.0+.126*sin(t*2.51)*nose;
        pos.y+=.037*sin(t*1.73)*nose*(1.0-nose)*3.0;
        if (mat==2.0) {
            pos.y+=.052*sin(t*1.71)*smoothstep(-.38,.38,pos.x)*(1.0-smoothstep(.48,1.35,pos.x));
            pos.z*=1.0+.073*sin(t*2.1)*smoothstep(-.31,.26,pos.x);
        }
        if (mat==13.0) pos.y-=.085*abs(sin(t))*smoothstep(.45,1.48,pos.x);
    }
    if (mat==10.0 || mat==15.0) pos.z*=1.0+.045*sin(t*1.71);
    return pos;
}
vec4 paint(vec3 p,vec3 n,vec3 eye,float mat,float occ,vec4 settings,vec3 base,vec3 second,vec3 trim,TEX_ARG) {
    vec3 v=normalize(eye-p);
    if(dot(n,v)<0.0)n=-n;
    float x=p.x;
    float y=p.y;
    float z=abs(p.z);
    float team=settings.x;
    float special=settings.y;
    float row=team*112.0;
    float side=sign(p.z);
    float gloss=settings.z;
    float rough=.055+(1.0-gloss)*.48;
    float metalness=.56;
    vec3 albedo=base;
    vec3 pearl=vec3(.94,.96,.99);
    vec3 rubber=vec3(.052,.054,.061);
    vec3 carbon=vec3(.069,.077,.087);
    if(mat>15.5) {
        float shade=0.0;
        float rise=smoothstep(.05,.48,normalize(eye).y);
        vec2 floorPoint=vec2(x,z);
        float longAxis=x<0.0?-1.645:1.745;
        vec2 patch=floorPoint-vec2(longAxis,.805);
        shade+=.62*exp(-sq(patch.x/.283)-sq(patch.y/.207));
        shade+=.49*exp(-sq(patch.x/.47)-sq(patch.y/.332));
        shade+=.72*exp(-pow(abs(x-.04)/1.84,4.0)-sq(z/.54));
        shade+=.46*exp(-sq(x/2.23)-sq(z/.87));
        shade+=.55*exp(-sq((x+2.36)/.226)-pow(z/.84,6.0));
        return vec4(0.0,0.0,0.0,min(.88,shade)*rise);
    }
    bool plain=mat==0.0||mat==8.0;
    bool shell=mat==1.0||mat==2.0||mat==3.0||mat==13.0;
    if(shell) {
        float band=.526-.218*smoothstep(-.35,1.16,x)+.07*smoothstep(1.16,1.99,x);
        if(x<-.5)band-=.35*smoothstep(.5,2.42,-x);
        float belt=y-band;
        if(team==0.0){
            albedo=mix(second,base,smoothstep(-.26,.18,belt+.055-.13*smoothstep(.28,.85,x)));
            if(mat==2.0) albedo=mix(second,base,.17*smoothstep(.24,.54,y));
            if(mat==1.0 && x<-.56) albedo=mix(second,base,smoothstep(.03,.165,z)+.06);
            if(mat==3.0||mat==13.0) albedo=mix(base,second,smoothstep(.29,1.19,x));
            if(x>.74 && y>.473) {
                vec2 grid=vec2((x+.36*y)*11.0,y*14.0);
                vec2 star=fract(grid)-.5;
                float r=length(star);
                float a=atan(star.y,star.x);
                float arms=stripe(sin(1.5*a-2.36),0.0,.19/max(r*6.0,.21));
                float badge=max(stripe(r,.223,.036),arms*step(r,.206));
                albedo=mix(albedo,pearl,badge*.66*smoothstep(.74,1.12,x));
            }
        }else{
            float cut=(mat==2.0?band-.115:band-.021)+.054*sin(team*1.3+x*2.7);
            if(team==2.0||team==5.0||team==9.0) cut+=.19*smoothstep(.17,.93,x);
            if(team==3.0)cut+=.29;
            if(team==10.0)cut=.42+.42*sin(x*1.4);
            albedo=mix(second,base,smoothstep(cut-.008,cut+.008,y));
            if(mat==1.0&&x<-.56) albedo=mix(base,second,smoothstep(.106,.112,z*.72-.06*sin(x*1.6)));
            if(team==1.0) albedo=mix(base,pearl,smoothstep(.73,.75,y));
            if(team==3.0 && mat==3.0 && length(vec2(x-.71,y-.643))<.18)albedo=vec3(1.0,.661,.014);
            if(special>.5){
                float path=x+.38*y+.82*z;
                float mask=0.0;
                if(team==1.0){
                    mask=stripe(path,1.54,.108)+stripe(path,1.369,.02)+step(.741,y);
                }else if(team==2.0){
                    mask=step(y,band-.088)+stripe(y,band-.043,.017);
                    if(mat==1.0&&x<-.8)mask=step(z,.056);
                }else if(team==3.0){
                    vec2 b=vec2(x-.69,y-.61);
                    float rays=sin(atan(b.y,b.x)*12.0+length(b)*6.0);
                    mask=step(.38,rays)*step(length(b),.404);
                    if(length(b)<.179){mask=0.0;albedo=vec3(1.0,.66,.015);}
                }else if(team==4.0){
                    mask=stripe(z+.055*sin(x*3.0),.12,.017)+stripe(z,.035,.012);
                    if(mat==2.0)mask=stripe(y,.289-.084*x,.041);
                }else if(team==5.0){
                    mask=smoothstep(.41,.425,y+.118*sin(x*4.0-z*2.0));
                }else if(team==6.0){
                    vec2 cell=floor(vec2(x+y*.45,y)*12.0);
                    mask=step(.49,fract((cell.x+cell.y)*.5))*smoothstep(.52,1.17,x);
                }else if(team==7.0){
                    float r=length(vec2(x-.72,y-.646));
                    mask=step(r,.157)+stripe(r,.221,.007)+stripe(r,.26,.007);
                }else if(team==8.0){
                    mask=stripe(fract(path*3.4),.5,.21)*smoothstep(.45,.65,x);
                }else if(team==9.0){
                    mask=step(1.06,x+y*.97)*step(x,1.43);
                }else{
                    mask=stripe(y,.396+.14*cos(3.8*x),.023)+stripe(y,.443+.14*cos(3.8*x),.009);
                }
                albedo=mix(albedo,trim,sat(mask));
                if(mat==1.0&&x<-.78)albedo=mix(albedo,trim,stripe(z,.042,.024));
            }
        }
        if(mat!=13.0&&z>.055&&x<1.69) {
            float w=team==0.0?.014:.008;
            albedo=mix(albedo,trim,stripe(belt,0.0,w));
            if(team==0.0) albedo=mix(albedo,trim,stripe(belt,-.024,.0036)*.75);
        }
        vec2 uv=vec2(((x-.114)*side+.448)/.896, (.452-y-.095*(x+.22))/.122);
        if(mat==2.0) {
            float h=READ(vec2(uv.x*740.0+7.0,row+8.0+uv.y*96.0)).a;
            albedo=mix(albedo,dot(albedo,vec3(.3,.59,.11))>.71?carbon:pearl,h*rect(uv)*smoothstep(.41,.536,z));
        }
        if(mat==3.0||mat==13.0){
            uv=vec2(.5+side*(x-.643)/.553,(.807-y-.213*(x-.43))/.10);
            float val=READ(vec2(780.0+uv.x*515.0,row+12.0+uv.y*88.0)).a;
            albedo=mix(albedo,team==0.0?carbon:pearl,val*rect(uv));
        }
        if(mat==1.0 && n.y>.35){
            uv=vec2(.5+p.z/.184,(-x-1.863)/.297);
            float num=READ(vec2(1820.0+uv.x*202.0,row+4.0+uv.y*104.0)).a;
            albedo=mix(albedo,team==0.0?trim:pearl,num*rect(uv));
            if(team==0.0){
                vec2 b=vec2((x+2.353)*.84,p.z);
                float r=length(b);
                float spoke=abs(sin(atan(b.y,b.x)*1.5))*r;
                albedo=mix(albedo,pearl,max(stripe(r,.048,.0035),step(spoke,.005)*step(r,.047)));
            }
        }
    }else if (mat==4.0){albedo=trim;}
    else if(mat==5.0||mat==14.0){
        float ax=x<0.0?-1.645:1.745;
        vec2 off=vec2((x-ax)*side,.36-y);
        albedo=rubber;
        rough=.47;
        metalness=.02;
        if(mat==14.0) {
            vec2 uv=off/.727+.5;
            vec4 tire=READ(uv*768.0+vec2(0.0,1280.0));
            albedo=mix(vec3(.083,.084,.089),tire.rgb,tire.a);
            rough=.39;
        }else{
            albedo+=vec3(.003)*sin(z*3300.0);
        }
    }else if(mat==6.0){albedo=vec3(.18,.19,.222);rough=.24;metalness=.92;}
    else if(mat==7.0){albedo=vec3(.70,.72,.755);rough=.17;metalness=.98;}
    else if(mat==9.0){
        float sweep=(z/.913)*(z/.913);
        float t=(x+2.63-.114*sweep)/(.44-.024*sweep);
        albedo=carbon;
        if(team==0.0 && special>.5) {
            vec2 uv=vec2((z-.075)/.817,1.0-t);
            vec3 ink=READ(vec2(800.0+clamp(uv.x,0.0,1.0)*1247.0,1280.0+clamp(uv.y,0.0,1.0)*767.0)).rgb;
            albedo=mix(albedo,ink,rect(uv));
        }else{
            if(t>.499)albedo=base;
            if(t>.83)albedo=second;
            if(special>.5) albedo=mix(albedo,trim,stripe(z,.736,.106)+stripe(z,.569,.031));
        }
        albedo=mix(albedo,trim,stripe(t,.026,.025));
    }else if(mat==10.0){
        albedo=team==1.0?base:second;
        vec2 uv=vec2(.5-p.z/.83,(.910-y+.026*z)/.088);
        if(v.x<0.0)uv=vec2(.5+p.z/.83,(.907-y+.026*z)/.088);
        float ink=READ(vec2(1330.0+446.0*uv.x,row+11.0+uv.y*90.0)).a;
        albedo=mix(albedo,pearl,ink*rect(uv));
        if(y>.937)albedo=trim;
    }else if(mat==15.0){
        albedo=mix(second,base,smoothstep(.445,.89,y));
        if(y<.49)albedo=trim;
        vec2 uv=vec2(.5+side*(x-2.319)/.247,(.805-y)/.184);
        float num=READ(vec2(1820.0+uv.x*202.0,row+4.0+uv.y*104.0)).a;
        albedo=mix(albedo,pearl,num*rect(uv));
    }else if(mat==11.0){albedo=team==0.0?second:base;}
    else if(mat==12.0){return vec4(.96,.038,.014,1.0);}
    if(plain){
        float weave=sin((x+y+z)*995.0)*sin((x-y-z)*815.0);
        albedo=mat==8.0?vec3(.009):carbon+vec3(.015*weave);
        rough=mat==8.0?.76:.29;
        metalness=.19;
    }
    vec3 r=reflect(-v,n);
    float facing=sat(dot(n,v));
    vec3 key=normalize(vec3(-.8,1.5,.9));
    vec3 fill=normalize(vec3(1.2,.9,-.9));
    float light=.34+.66*sat(dot(n,key))+.56*sat(dot(n,fill))+.31*sat(n.y);
    float ao=.16+.84*occ;
    float fr=.034+metalness*.055+.57*pow(1.0-facing,4.0);
    float blaze=card(r,normalize(vec3(0.13,1.0,-.84)),.82,.083,rough);
    blaze+=.89*card(r,normalize(vec3(-.28,.92,.69)),.89,.124,rough);
    blaze+=.75*card(r,normalize(vec3(-1.0,.31,.02)),.35,.078,rough);
    blaze+=.76*card(r,normalize(vec3(.97,.12,.32)),.12,.55,rough);
    float env=.032+.48*smoothstep(-.02,.98,r.y)+.18*stripe(r.y,-.22,.12);
    float sun=pow(sat(dot(r,key)),19.0/(rough+.015));
    vec3 spec=(vec3(.88,.95,1.0)*(env+blaze*(2.7-3.9*min(rough,.63)))+vec3(1.0,.946,.83)*sun*5.5)*fr;
    spec*=mix(vec3(1.0),albedo,.46*metalness);
    vec3 linear=albedo*albedo*light*ao+spec*ao;
    vec3 rgb=sqrt(max(linear,vec3(.0)))/(1.0+.19*linear);
    return vec4(clamp(rgb*1.055,0.0,1.0),1.0);
}
