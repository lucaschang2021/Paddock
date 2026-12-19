// Authored season and circuit studies. Coordinates stay attached to their
// body panels even while inspecting the separated assemblies.
float bullSun(vec2 b) {
    return 1.0-smoothstep(.127,.132,length(b));
}
vec3 livery(vec3 p,vec3 n,float mat,float team,bool race,vec3 base,vec3 second,vec3 trim,
            float shift,TEX_ARG) {
    float x=p.x;
    float y=p.y;
    float z=abs(p.z);
    float side=sign(p.z);
    bool nose=mat==1.0 && x<-.63;
    bool pod=mat==2.0;
    bool engine=mat==3.0 || mat==13.0;
    float a=x-shift;
    float row=team*80.0;
    vec3 pearl=vec3(.972,.972,.948);
    vec3 dark=vec3(.042,.046,.057);
    vec3 gold=vec3(1.0,.734,.202);
    vec3 blue=vec3(.42,.799,.952);
    vec3 hue=base;
    vec3 label=pearl;
    vec3 engineLabel=pearl;
    vec2 uv=vec2(0.0);
    float crown=smoothstep(.0,.42,n.y);
    float belt=y+.12*x-.44;
    float diagonal=x-.91*y+.47*z;
    float pin=.057+.038*smoothstep(-2.22,-.71,a);
    if(team==1.0) {
        // Maranello. A cream engine crown or twin Monza gold ribbons.
        float cap=y+.13*x-.82;
        if(engine && !race) {hue=mix(base,second,smoothstep(-.006,.006,cap));engineLabel=dark;}
        if(mat==13.0) hue=race?base:second;
        if(pod) hue=mix(dark,base,smoothstep(-.204,-.192,belt));
        if(nose) hue=mix(base,dark,.90*(1.0-smoothstep(.035,.105,y)));
        if(race){
            float d=nose?z-.034:diagonal-.24;
            hue=mix(hue,gold,stripe(d,.0,nose?.015:.082));
            if(!nose) hue=mix(hue,gold,stripe(d,.116,.009));
            if(engine) hue=mix(hue,gold,stripe(y+.09*x,.912,.021));
        }else if(pod) hue=mix(hue,second,stripe(belt,-.169,.012));
        if(nose && a<-2.275 && n.y>.22){
            vec2 shield=vec2(p.z/.077,(-a-2.293)/.171);
            if(shield.y>0.0 && shield.y<1.0 && abs(shield.x)<.72-.4*shield.y*shield.y){
                hue=shield.y<.12?(shield.x<-.24?vec3(.021,.59,.32):(shield.x>.24?base:pearl)):gold;
                hue=mix(hue,dark,mask(vec2(1820.0,row+4.0),vec2(202.0,71.0),vec2(.5+shield.x,1.83*(shield.y-.24))));
            }
        }
    }else if(team==2.0){
        // Papaya with a dark scallop. The circuit edition carries powder blue.
        float swoop=.415-.25*smoothstep(.2,1.57,x)+.33*sq(max(.0,-x));
        vec3 field=race?vec3(.48,.777,.886):base;
        if(pod) {
            hue=mix(second,field,smoothstep(-.006,.006,y-swoop));
            hue=mix(hue,base,stripe(y,swoop+.049,race?.036:.017));
            if(race)hue=mix(hue,second,stripe(y,swoop+.097,.008));
        }
        if(engine) hue=mix(second,field,smoothstep(.4,.42,y-.067*x));
        if(nose){
            hue=mix(second,field,smoothstep(.13,.27,n.y));
            hue=mix(hue,base,stripe(z,.0,.043));
            if(race)hue=mix(hue,second,stripe(z,.052,.006));
        }
        engineLabel=second;
        label=pearl;
    }else if(team==3.0){
        // Cobalt, a yellow disc, and the running silhouette.
        hue=mix(second,base,.33+.67*smoothstep(.25,.73,y));
        if(nose){
            hue=mix(hue,gold,1.0-smoothstep(-2.36,-2.34,a+.255*z));
            hue=mix(hue,trim,stripe(z,pin+.018,.012)*crown);
        }
        if(pod) {
            float path=.515-.086*x+.074*cos(x*4.2);
            hue=mix(hue,trim,stripe(y,path,.031));
            hue=mix(hue,gold,stripe(y,path+.037,.006));
        }
        if(engine) {
            vec2 b=vec2(x-.765,(y-.703)*1.15);
            if(race) {
                float ray=sin(atan(b.y,b.x)*23.0+length(b)*7.1);
                hue=mix(hue,trim,smoothstep(.03,.1,ray)*sat(1.8-2.2*length(b)));
            }
            hue=mix(hue,gold,bullSun(b));
        }
    }else if(team==4.0){
        // Deep green. Double pinstripe and wing feathers.
        hue=mix(second,base,.42+.58*smoothstep(.13,.64,y));
        if(nose) {
            hue=mix(hue,race?gold:trim,stripe(z,race?.039:pin,.009)*crown);
            if(race) hue=mix(hue,pearl,stripe(z,.068,.004)*crown);
        }
        if(pod){
            float path=.294+.14*sq(x-.43);
            hue=mix(hue,race?gold:trim,stripe(y,path,.018));
            if(race) hue=mix(hue,gold,stripe(y,path-.037,.004));
        }
        if(engine && race){
            float wing=x-1.8*y;
            float feather=fract(wing*7.0);
            hue=mix(hue,gold,stripe(feather,.4,.048)*smoothstep(.79,1.35,x));
        }
    }else if(team==5.0){
        // Miami sunset over a mountain contour.
        float slope=y+.105*x+.059*sin(4.5*x-2.9*z);
        if(nose) slope+=.35;
        hue=mix(second,base,smoothstep(.52,.54,slope));
        if(nose) hue=mix(base,second,smoothstep(pin,pin+.005,z));
        if(race){
            if(!nose){
                hue=mix(hue,vec3(1.0,.314,.243),stripe(slope,.522,.056));
                hue=mix(hue,vec3(1.0,.68,.26),stripe(slope,.60,.023));
                hue=mix(hue,pearl,stripe(slope,.642,.006));
            }else hue=mix(hue,vec3(1.0,.59,.21),stripe(z,pin,.018));
        }else if(engine) hue=mix(base,second,smoothstep(.93,.95,diagonal+.46));
        label=vec3(.038,.129,.38);
    }else if(team==6.0){
        // Grove. Tiered ice facets follow the sidepod ramp.
        float plane=x+.85*y-.45*z;
        hue=mix(second,base,smoothstep(-.3,.16,y+.22*x-.41));
        hue=mix(hue,trim,stripe(belt,-.127,.012));
        if(nose)hue=mix(base,second,smoothstep(pin,pin+.007,z));
        if(race && !nose){
            float cut=fract(3.77*plane+.44*floor(y*12.0));
            float window=smoothstep(.04,.78,x)*smoothstep(.194,.61,y);
            hue=mix(hue,mix(blue,pearl,step(.74,cut)),window*step(.29,cut));
            hue=mix(hue,blue,stripe(plane,.397,.014));
            engineLabel=second;
        }
    }else if(team==7.0){
        // Porcelain and cobalt with a vermilion sun for Suzuka.
        hue=mix(second,base,smoothstep(-.189,-.175,belt));
        if(nose) hue=mix(second,base,smoothstep(.12,.53,n.y));
        if(engine) hue=base;
        if(race) {
            float wave=y+.174*x+.035*sin(x*8.0-z*12.0);
            if(pod) {
                hue=mix(hue,second,stripe(wave,.331,.069));
                hue=mix(hue,second,stripe(wave,.452,.011));
                hue=mix(hue,second,stripe(wave,.493,.004));
            }
            if(engine) hue=mix(hue,trim,bullSun(vec2(x-.78,y-.716)));
            if(nose)hue=mix(hue,trim,bullSun(vec2((a+2.343)*1.86,p.z*1.82))*crown);
        }else if(pod) hue=mix(hue,trim,stripe(diagonal,.38,.034));
        label=second;
        engineLabel=second;
    }else if(team==8.0){
        // Broad red and anthracite thrust lines.
        float blade=diagonal+.48;
        hue=mix(second,base,smoothstep(.465,.48,y+.28*x));
        if(nose)hue=mix(base,trim,smoothstep(pin,pin+.007,z));
        if(pod || engine) {
            hue=mix(hue,trim,stripe(blade,.413,.113));
            hue=mix(hue,base,stripe(blade,.599,.027));
            if(race) {
                float comb=fract(blade*5.3);
                hue=mix(hue,trim,step(.55,comb)*smoothstep(.68,1.22,blade));
            }
        }
        engineLabel=second;
    }else if(team==9.0){
        // Brushed titanium with a signal-red, sharply truncated tail.
        float boundary=x+.70*y-.48*z;
        hue=mix(base,second,smoothstep(.51,.526,boundary));
        hue=mix(hue,trim,smoothstep(1.18,1.20,boundary));
        if(nose)hue=mix(hue,trim,stripe(z,.0,race?.031:.012));
        if(pod || engine){
            hue=mix(hue,trim,stripe(boundary,.525,race?.094:.017));
            if(race)hue=mix(hue,trim,stripe(boundary,.377,.011));
        }
        label=dark;
        if(nose && n.y>.34) {
            float rr=abs(p.z)-.025;
            float four=length(vec2(abs(rr)-.0125,a+2.38));
            hue=mix(hue,dark,stripe(four,.018,.0028));
        }
    }else{
        // Two-tone Cadillac, different on each side of the centreline.
        hue=p.z>0.0?base:second;
        if(nose) hue=mix(hue,trim,stripe(z,.009,.005));
        if(pod || engine){
            float tick=y+.101*x+.052*cos(3.74*x);
            hue=mix(hue,p.z>0.0?second:base,smoothstep(.008,.025,.365-tick));
            hue=mix(hue,trim,stripe(tick,.363,.013));
            if(race){
                float angle=abs(x-.33)+.57*y;
                hue=mix(hue,trim,stripe(angle,.63,.039)+stripe(angle,.711,.008));
                hue=mix(hue,trim,stripe(tick,.321,.004));
            }
        }
        label=p.z>0.0?dark:pearl;
        engineLabel=label;
    }
    // Pad-printed graphics. Use the local orientation of each side and keep
    // lettering off the underside, inlets and return surfaces.
    if(pod && z>.352 && side*n.z>.19) {
        float height=.469-.094*x;
        if(team==4.0) height+=.037;
        if(team==2.0) height-=.099;
        if(team==6.0) height-=.047;
        if(team==10.0) height+=.061;
        float width=(team==5.0||team==7.0||team==8.0||team==9.0)?.514:.764;
        uv=vec2(.5+(x-.203)*side/width,(height+.056-y)/.113);
        float cover=mask(vec2(7.0,row+8.0),vec2(740.0,64.0),uv);
        if(team==8.0){
            float field=sat(min(.30-abs(x-.203),.067-abs(y-height))/.013);
            hue=mix(hue,base,field);
            label=dark;
        }
        if(team==9.0){
            hue=mix(hue,second,sat(min(.31-abs(x-.203),.078-abs(y-height))/.015));
            label=pearl;
        }
        if(team==7.0)label=vec3(.07,.13,.35);
        hue=mix(hue,label,cover);
    }
    if(engine) {
        if(team==3.0 || team==7.0){
            uv=vec2(.5+(x-.765)/.77,(.838-y-.044*(x-.765))/.258);
            hue=mix(hue,team==7.0?second:trim,mask(vec2(1228.0,1110.0),vec2(244.0,145.0),uv));
        }else{
            uv=vec2(.5+side*(x-.655)/.59,(.851-y-.119*(x-.655))/.090);
            float val=mask(vec2(780.0,row+12.0),vec2(515.0,56.0),uv);
            if(team==1.0 && !race) engineLabel=dark;
            hue=mix(hue,engineLabel,val);
        }
        uv=vec2(.5+side*(x-.409)/.235,(.935-y-.034*(x-.409))/.044);
        hue=mix(hue,dot(hue,vec3(.25,.64,.11))>.5?dark:pearl,
            mask(vec2(751.0,893.0+team*34.0),vec2(211.0,25.0),uv));
    }
    if(nose && n.y>.30) {
        uv=vec2(.5+p.z/.161,(-a-1.878)/.079);
        hue=mix(hue,dot(hue,vec3(.25,.64,.11))>.56?dark:pearl,
            mask(vec2(751.0,893.0+team*34.0),vec2(211.0,25.0),uv));
        uv=vec2(.5+p.z/.144,(-a-2.087)/.066);
        hue=mix(hue,dot(hue,vec3(.25,.64,.11))>.56?dark:pearl,
            mask(vec2(983.0,893.0+team*34.0),vec2(211.0,25.0),uv));
    }
    return hue;
}
