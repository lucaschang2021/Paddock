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
#define sampleMark(origin,size,coord) READ((origin)+(size)*(coord))
#define mask(origin,size,coord) (sampleMark(origin,size,coord).a*rect(coord))
#define ink(color,origin,size,coord) mix(color,sampleMark(origin,size,coord).rgb,mask(origin,size,coord))
vec4 paint(vec3 p,vec3 n,vec3 eye,float mat,float occ,vec4 settings,vec3 base,vec3 second,vec3 trim,TEX_ARG) {
    vec3 v=normalize(eye-p);
    if(dot(n,v)<0.0)n=-n;
    float x=p.x;
    float y=p.y;
    float z=abs(p.z);
    float special=settings.y;
    float row=0.0;
    float side=sign(p.z);
    float gloss=settings.z;
    float rough=.055+(1.0-gloss)*.48;
    float metalness=.56;
    vec3 albedo=base;
    vec3 pearl=vec3(.94,.96,.99);
    vec3 rubber=vec3(.052,.054,.061);
    vec3 carbon=vec3(.069,.077,.087);
    if(mat==16.0) {
        if(eye.y<=0.0) discard;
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
    vec2 uv=vec2(0.0);
    bool race=special>.5;
    vec3 black=vec3(.033,.041,.049);
    float weave=sin((x+y+z)*995.0)*sin((x-y-z)*815.0);
    carbon+=vec3(.014*weave);
    if(mat==1.0 || mat==2.0 || mat==3.0 || mat==13.0){
        float edge=.457+.158*(1.0-smoothstep(-.48,-.153,x))+.024*smoothstep(.64,1.4,x);
        float podLine=x-.66*z-.55*(.62-y);
        float cap=.09+.033*(x+2.5)+.067*smoothstep(-1.67,-.83,x);
        float margin=cap-z;
        bool nose=mat==1.0 && x<-.63;
        bool engine=mat==3.0 || mat==13.0;
        {
            albedo=second;
            if(nose){
                albedo=mix(second,base,smoothstep(.0,.003,margin)*smoothstep(.14,.42,n.y));
                albedo=mix(albedo,trim,stripe(margin,-.006,.006)*smoothstep(-2.32,-2.24,x)*step(.04,n.y));
                if(n.y>.3){
                    uv=vec2(.5+p.z/.135,(-x-2.37)/.144);
                    albedo=ink(albedo,vec2(1648.0,900.0),vec2(156.0),uv);
                    uv=vec2(.5+p.z/.15,(-x-2.227)/.077);
                    albedo=ink(albedo,vec2(1490.0,921.0),vec2(134.0,86.0),uv);
                    float band=(-x-1.822)/.098;
                    uv=vec2(.5+p.z/.167,fract(band)*1.92);
                    if(band>=0.0 && band<4.0){
                        albedo=mix(albedo,black,mask(vec2(8.0,893.0+60.0*floor(band)),vec2(288.0,46.0),uv));
                    }
                    uv=vec2(.5+p.z/.127,(-x-1.707)/.11);
                    albedo=mix(albedo,black,mask(vec2(1507.0,1102.0),vec2(304.0,116.0),uv));
                    uv=vec2(.5+p.z/.145,(-x-1.362)/.162);
                    albedo=ink(albedo,vec2(1829.0,894.0),vec2(187.0,172.0),uv);
                }
                if(z>.13 && n.y<.42){
                    uv=vec2(.5+side*(x+.917)/.299,(.593-y+.094*(x+.917))/.044);
                    if(y>.507 && z>.143)albedo=mix(base,black,mask(vec2(8.0,1193.0),vec2(288.0,46.0),uv));
                }
            }
            if(mat==2.0){
                float t=podLine+.464;
                float panel=fract(t*4.0+.44*t*t);
                float silver=1.0-smoothstep(.69,.73,panel+.31*max(t,0.0));
                if(t<.0)silver=1.0;
                albedo=mix(second,base,silver*step(edge+.018,y)*smoothstep(.26,.31,z));
                albedo=mix(albedo,trim,stripe(y,edge,.016-.011*smoothstep(.17,1.28,x))*smoothstep(.31,.41,z));
                if(x<-.38)albedo=mix(albedo,trim,stripe(podLine,-.79,.043)*step(.535,y));
            }
            if(engine){
                if(x<.176 && y>.785)albedo=trim;
                if(mat==3.0 && x>.692 && y>.506){
                    vec2 cell=vec2((x+.43*y)*8.6,y*12.0);
                    cell.x+=.5*2.0*fract(floor(cell.y)*.5);
                    vec2 star=fract(cell)-.5;
                    float radius=length(star);
                    float arm=abs(sin(1.5*atan(star.y,star.x)-2.356));
                    float badge=1.0-smoothstep(.116,.15,radius*(arm+.359));
                    albedo=mix(albedo,pearl,badge*.86);
                }
                uv=vec2(.5+side*(x-.425)/.404,(.935-y-.067*(x-.425))/.067);
                albedo=ink(albedo,vec2(315.0,1073.0),vec2(412.0,46.0),uv);
                uv=vec2(.5+side*(x-.56)/.288,(.797-y)/.039);
                albedo=mix(albedo,pearl,mask(vec2(315.0,1133.0),vec2(412.0,46.0),uv));
                uv=vec2(.5+side*(x-.395)/.429,(.693-y)/.057);
                albedo=mix(albedo,pearl,mask(vec2(315.0,893.0),vec2(412.0,46.0),uv));
            }
        }
        if(mat==2.0 && z>.398){
            uv=vec2(.5+(x-.295)*side/.798, (.466-y-.023*x)/.102);
            float label=mask(vec2(7.0,row+8.0),vec2(740.0,64.0),uv);
            albedo=mix(albedo,pearl,label);
        }
        if((nose && n.y>.3) || mat==13.0){
            uv=nose?vec2(.5+p.z/.226,(-x-1.018)/.136):vec2(.5+side*(x-1.361)/.183,(.808-y)/.117);
            float num=mask(vec2(1820.0,row+4.0),vec2(202.0,71.0),uv);
            vec3 digit=nose?black:trim;
            albedo=mix(albedo,digit,num);
        }
    }else if (mat==4.0){albedo=trim;}
    else if(mat==5.0||mat==14.0){
        float ax=x<0.0?-1.645:1.745;
        vec2 off=vec2((x-ax)*side,.36-y);
        albedo=rubber;
        rough=.419;
        metalness=.02;
        if(mat==14.0) {
            vec2 uv=off/.727+.5;
            vec4 tire=READ(uv*768.0+vec2(0.0,1280.0));
            albedo=mix(vec3(.127,.126,.131),tire.rgb,tire.a);
            rough=.39;
        }else{
            albedo+=vec3(.003)*sin(z*3300.0);
        }
    }else if(mat==6.0){albedo=vec3(.092,.098,.111);rough=.24;metalness=.92;}
    else if(mat==7.0){albedo=vec3(.70,.72,.755);rough=.17;metalness=.98;}
    else if(mat==9.0 && n.y>0.0){
        float q=z/.693;
        float t=(x+2.66-.264*(sqrt(q*q+.058)-.241))/(.46-.091*q*q);
        albedo=carbon;
        {
            if(race){
                uv=vec2(q,1.0-t);
                albedo=READ(vec2(801.0,1281.0)+clamp(uv,0.0,1.0)*vec2(1245.0,765.0)).rgb;
                albedo=mix(albedo,black,smoothstep(.26,.294,z)*(1.0-smoothstep(.472,.57,z))*smoothstep(.647,.72,t));
                rough=.244;
                metalness=.19;
                uv=vec2(.5+side*(z-.397)/.4,(.173-t)/.121);
                albedo=mix(albedo,pearl,mask(vec2(315.0,893.0),vec2(412.0,46.0),uv));
            }
            uv=vec2(.5+side*(z-.401)/.228,(.94-t)/.075);
            albedo=mix(albedo,pearl,mask(vec2(315.0,1013.0),vec2(412.0,46.0),uv));
            uv=vec2(.5+side*(z-.401)/.231,(.847-t)/.109);
            albedo=mix(albedo,pearl,mask(vec2(315.0,953.0),vec2(412.0,46.0),uv));
            if(t>.516)albedo=mix(albedo,trim,stripe(z,.566,.016));
        }
    }else if(mat==9.0){albedo=carbon;}
    else if(mat==10.0){
        albedo=second;
        uv=vec2(.5+(v.x<0.0?p.z:-p.z)/.851,(.903-y+.022*z)/.088);
        float lettering=mask(vec2(1330.0,row+11.0),vec2(446.0,58.0),uv);
        vec3 tint=pearl;
        {
            if(z>.43 && z<.454)albedo=trim;
            if(v.x>0.0)lettering=mask(vec2(8.0,893.0),vec2(288.0,46.0),uv);
        }
        if(eye.y>0.0)albedo=mix(albedo,tint,lettering);
    }else if(mat==15.0 || mat==17.0 || mat==18.0 || mat==19.0){
        albedo=carbon;
        {
            if(mat==17.0 && side*n.z>.0){
                uv=vec2(.5+side*(x+2.337)/.393,(.232-y)/.072);
                albedo=ink(albedo,vec2(315.0,1073.0),vec2(412.0,46.0),uv);
                uv=vec2(.5+side*(x+2.154)/.201,(.343-y)/.073);
                albedo=mix(albedo,pearl,mask(vec2(1234.0,893.0),vec2(234.0,89.0),uv));
            }else if(mat==15.0 && side*n.z>.0){
                uv=vec2(.5+side*(x-2.26)/.334,(.861-y)/.054);
                albedo=mix(albedo,pearl,mask(vec2(315.0,1193.0),vec2(412.0,46.0),uv));
                uv=vec2(.5+side*(x-2.26)/.302,(.725-y)/.042);
                albedo=mix(albedo,pearl,mask(vec2(8.0,893.0),vec2(288.0,46.0),uv));
            }else if(mat==18.0){
                uv=vec2(.5+side*(z-.553)/.131,(.73-y)/.019);
                albedo=mix(albedo,pearl,mask(vec2(315.0,1013.0),vec2(412.0,46.0),uv));
            }else if(mat==19.0 && side*n.z>.0){
                uv=vec2(.5+side*(x+.682)/.377,(.305-y)/.071);
                albedo=mix(albedo,pearl,mask(vec2(1234.0,1005.0),vec2(235.0,61.0),uv));
            }
        }
    }else if(mat==20.0){albedo=vec3(.71,.94,.033);}
    else if(mat==21.0){
        float grain=sin(z*1671.0+.7*sin(x*39.0))+sin(z*583.0+x*5.0);
        albedo=vec3(.49,.366,.239)+.026*vec3(grain);
        rough=.53;
        metalness=.02;
    }
    else if(mat==11.0){
        albedo=second;
        uv=vec2(.5+side*(x+.271)/.246,(.846-y-.164*(x+.271))/.027);
        if(z>.154)albedo=mix(albedo,pearl,mask(vec2(8.0,893.0),vec2(288.0,46.0),uv));
        if(x<-.467 && y>.827 && z<.102)albedo=trim;
        if(y>.845 && x<-.432)albedo=ink(albedo,vec2(1648.0,900.0),vec2(156.0),vec2(.5+p.z/.047,(-x-.444)/.047));
    }
    else if(mat==12.0){return vec4(.96,.038,.014,1.0);}
    else if(mat==0.0 || mat==8.0){
        albedo=mat==8.0?vec3(.009):carbon;
        rough=mat==8.0?.76:.29;
        metalness=.19;
    }
    vec3 r=reflect(-v,n);
    float facing=sat(dot(n,v));
    vec3 key=normalize(vec3(-.8,1.5,.9));
    vec3 fill=normalize(vec3(1.2,.9,-.9));
    float light=.34+.31*sat(-n.y)*sat(-v.y)+.66*sat(dot(n,key))+.56*sat(dot(n,fill))+.31*sat(n.y);
    float ao=.16+.84*occ;
    float fr=.016+metalness*.045+.46*pow(1.0-facing,4.0);
    float blaze=card(r,normalize(vec3(0.13,1.0,-.84)),.82,.083,rough);
    blaze+=.89*card(r,normalize(vec3(-.28,.92,.69)),.89,.124,rough);
    blaze+=.75*card(r,normalize(vec3(-1.0,.31,.02)),.35,.078,rough);
    blaze+=.76*card(r,normalize(vec3(.97,.12,.32)),.12,.55,rough);
    blaze+=.69*card(r,normalize(vec3(-.5,.25,.96)),.92,.026,rough*.44);
    float env=.032+.48*smoothstep(-.02,.98,r.y)+.18*stripe(r.y,-.22,.12);
    float sun=pow(sat(dot(r,key)),19.0/(rough+.015));
    vec3 spec=(vec3(.95,.967,1.0)*(env+blaze*(2.7-3.9*min(rough,.63)))+vec3(1.0,.946,.83)*sun*5.5)*fr;
    spec*=mix(vec3(1.0),albedo,.46*metalness);
    vec3 linear=albedo*albedo*light*ao+spec*ao;
    vec3 rgb=sqrt(max(linear,vec3(.0)))/(1.0+.19*linear);
    return vec4(clamp(rgb*1.08,0.0,1.0),1.0);
}
