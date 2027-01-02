// Circuit paint schedule. The same rows feed glTF, Metal, WebGL and the
// independent Cycles laboratory. Columns are coverage, roughness and metal.
vec3 circuitStack(float finishIndex) {
    if(finishIndex==0.)return vec3(0.730,0.285,0.210); // enamel
    if(finishIndex==1.)return vec3(0.310,0.382,0.290); // satin
    if(finishIndex==2.)return vec3(0.710,0.308,0.830); // metal
    if(finishIndex==3.)return vec3(0.740,0.258,0.610); // pearl
    if(finishIndex==4.)return vec3(0.820,0.226,0.780); // flip
    if(finishIndex==5.)return vec3(0.810,0.114,0.975); // chrome
    if(finishIndex==6.)return vec3(0.910,0.237,0.052); // resin
    if(finishIndex==7.)return vec3(0.172,0.363,0.021); // print
    if(finishIndex==8.)return vec3(0.570,0.287,0.096); // composite
    if(finishIndex==9.)return vec3(0.057,0.415,0.018); // satin ink
    if(finishIndex==10.)return vec3(0.637,0.319,0.954); // aluminium
    if(finishIndex==11.)return vec3(0.786,0.272,0.497); // red pearl
    if(finishIndex==12.)return vec3(0.810,0.269,0.747); // green pearl
    if(finishIndex==13.)return vec3(0.872,0.244,0.684); // cobalt
    if(finishIndex==14.)return vec3(0.710,0.294,0.633); // azure
    if(finishIndex==15.)return vec3(0.441,0.276,0.707); // rim
    if(finishIndex==16.)return vec3(0.760,0.243,0.853); // metal accent
    if(finishIndex==17.)return vec3(0.259,0.361,0.068); // satin composite
    if(finishIndex==18.)return vec3(0.352,0.312,0.084); // pigment
    if(finishIndex==19.)return vec3(0.483,0.332,0.686); // silver applique
    return vec3(.71,.308,.83);
}

// X coordinates of the loaded survival-cell tips, including each
// chassis' fore/aft extension. The wing and chassis use separate datums.
float tipOffset(float x,float team) {
    float reach=team==0.?2.889:team==1.?2.85835:team==2.?2.826:
                team==3.?2.8478:team==4.?2.918:team==5.?2.9105:
                team==6.?2.8519:team==7.?2.847:team==8.?2.943:
                team==9.?2.9064:2.8989;
    return x+reach;
}

// A526 quick-release heads. Keep the distances in the tangent plane of
// the turned part. The left and right seats share a longitudinal station.
// The mobile hull keeps its outer skin, the STEP and studio have blind bores.
vec3 alpineSeat(vec3 p) {
    vec3 centre=p.x< -2.812?vec3(-2.85990,.19520,.096827):
                p.x< -2.668?vec3(-2.76460,.22830,.103682):vec3(-2.57210,.28310,.104063);
    vec3 axis=p.x< -2.812?vec3(-.277011,-.050698,.959528):
              p.x< -2.668?vec3(-.072406,.209934,.975031):vec3(-.085923,.293393,.952123);
    centre.z*=sign(p.z);
    axis.z*=sign(p.z);
    vec3 offset=p-centre;
    return offset-axis*dot(offset,axis);
}

// The forward fairing is independent of the hoop's carbon or sponsor tape.
// Only the paired return shells occupy this volume within material 11.
bool cockpitReturn(vec3 p) {
    return p.x> -1.028&&p.x< -.742&&p.y>.634&&p.y<.702&&abs(p.z)>.026&&abs(p.z)<.209;
}

// The coloured identification cap is the flat end plane. Preserve the
// barrel right up to that plane, including the single-window MCL40.
// 60 microns is less than half of the packed 1/8 mm grid interval.
bool cameraSleeve(float team,float span) {
    if(team==5.)return span>.0924&&span<.13494;
    if(team==1.)return span>.082&&span<.13394;
    if(team==2.||team==6.)return span>.082&&span<.13294;
    if(team==4.)return span>.082&&span<.13594;
    return false;
}

// The body and its return share the same side elevation. The seat bed
// receives no lateral artwork. The inner pod walls lie 142–195 mm from
// centre at the cockpit, well inside the shoulder and outer transfer.
bool seatBed(vec3 p,float mat) {
    return mat==1.&&p.x>-.654&&p.x<.168&&abs(p.z)<.188&&p.y>.265&&p.y<.49;
}
bool podLiner(vec3 p,vec3 n,float mat,float team) {
    if(mat!=2.||p.x<-.647||p.x>.18||p.y<.21||p.y>.696)return false;
    float z=abs(p.z);
    // Retain the two separately wrapped transfers above the W17 seat.
    if(team==0.&&p.x>-.404&&p.x<.063&&p.y>.571&&z>.166)return false;
    return z<.173||(z<.208&&n.z*sign(p.z)<-.19);
}

float circuitFinish(vec3 p,vec3 dye,vec3 primary,float mat,float recipe,float team,float race) {
    if(race>.5&&seatBed(p,mat))return 17.;
    float high=max(max(dye.r,dye.g),dye.b);
    float low=min(min(dye.r,dye.g),dye.b);
    if(race>.5&&(mat==3.||mat==4.)&&p.x>.022&&p.x<.198&&abs(p.z)<.182&&p.y>.788&&p.y<1.012){
        if(team==7.&&dye.r>.98&&dye.b<.034&&dye.g>.72&&dye.g<.75)return 18.;
        if(team!=0.&&team!=4.&&team<9.&&high<.14&&low<.084)return 17.;
    }
    if(mat==4.){
        if(high<.13)return 17.;
        if(low>.795)return 7.;
        return 15.;
    }
    if(race>.5&&team==6.&&mat==3.&&p.x>.044&&p.x<.264&&p.y>.794&&p.y<1.&&abs(p.z)<.159){
        if(dye.r>.145&&dye.r>dye.g&&dye.g>dye.b)return 19.;
        if(high<.14&&low<.084)return 17.;
    }
    if(mat==29.&&cameraSleeve(team,abs(p.z)))return 17.;
    if(mat==29.||mat==30.)return 18.;
    bool laminate=mat==9.||mat==10.||mat==15.||mat==17.||mat==19.;
    if(race>.5){
        // The front bridge, sill and rim have independent substrates.
        // Preserve white lettering even where it crosses a black shoe.
        if(mat==11.){
            if(cockpitReturn(p)){
                if(team==2.||team==3.)return 17.;
                if(team==4.)return 12.;
                if(team==5.)return 0.;
                if(team==6.)return 13.;
                if(team==7.)return 3.;
                if(team==8.)return 8.;
                if(team==9.)return 2.;
                return 8.;
            }
            if(high<.149){
                if(team==3.||team==7.||team==2.)return 17.;
                if(team==8.||team==10.||team==4.)return 8.;
                return 6.;
            }
            if(low>.84)return team==8.||team==10.?3.:7.;
            if(team==3.&&high<.38&&dye.b>dye.r)return 17.;
        }
        if(mat==1.&&p.x<-.681){
            float aft=tipOffset(p.x,team);
            float z=abs(p.z);
            bool centre=z<.102&&p.y>.193;
            if(p.x> -2.04&&p.x< -1.575&&p.y>.282&&p.y<.639&&z>.094){
                // Acid-yellow inspection ink is dielectric even on silver.
                if(dye.g>.37&&dye.r>.319&&dye.b<.26&&dye.g>dye.r&&team!=4.)return 18.;
                if(team==2.&&dye.g>.29&&dye.g>1.5*dye.r&&dye.b<.32)return 18.;
                if(team==2.&&high-low<.05&&low>.331&&high<.566)return 19.;
            }
            if(team==0.){
                if(z<.081&&p.x> -2.825&&p.x< -2.617&&low>.806)return 19.;
                if(z<.016&&p.x> -2.532&&p.x< -2.498&&dye.g>.43&&dye.g>dye.b+.16)return 18.;
                if(high-low<.071&&low>.47&&low<.88)return 10.;
            }
            if(team==2.&&centre&&p.x> -2.418&&high<.124&&z<.075)return 9.;
            if(team==3.&&dye.b>dye.r&&high<.235)return 17.;
            if(team==7.){
                if(aft<.101&&high<.18)return 17.;
                if(aft<.178&&z<.059&&dye.b>.32&&dye.r<.136)return 18.;
            }
            if(team==8.){
                if(p.x> -1.23&&p.y>.596&&z<.226&&high<.18)return 8.;
                if(centre&&p.x> -2.823&&high<.18)return 9.;
                if(dye.r>.47&&dye.g<.17&&dye.b<.23)return 18.;
                if(low>.755&&high-low<.109)return 3.;
            }
            if(team==9.&&centre&&high<.167&&p.x> -2.804)return 9.;
            if(team==10.){
                if(p.x> -1.663&&p.y>.499&&z<.174&&high<.225)return 17.;
                if(centre&&high<.152&&p.x> -2.821)return 9.;
                if(high<.154)return 17.;
                if(low>.825&&high-low<.07)return 3.;
            }
        }
    }
    // A526. Three small annuli along the cheek are visible in
    // the side photograph. The bore depth is unknown. Keep them on
    // the skin and use the metal response only on the exposed rim.
    if(race>.5&&team==5.&&mat==1.&&p.x< -2.484&&abs(p.z)>.066){
        if(p.y<.32&&length(alpineSeat(p))<.01046&&low>.171&&high-low<.097)return 10.;
        if(high<.157)return 17.;
    }
    if(high<.149){
        // Unpainted mirror skins below the top wordmark on these cars.
        if(race>.5&&mat==18.&&(team==3.||team==5.||team==7.))return 8.;
        if(race>.5&&mat==1.&&tipOffset(p.x,team)<.091&&
           (team==2.||team==5.||team==7.||team==8.))return 17.;
        // Printed black vinyl on a light nose has a different binder to
        // the laminate underneath the wings and the black engine cover.
        if(race>.5&&team==0.&&mat==1.&&p.x<-.92&&p.x> -2.91&&
           abs(p.z)<.107&&p.y>.185)return 9.;
        // Satin vinyl on the R26's fluted inlet. The wordmark spans
        // two normal directions above the reflective floor.
        if(race>.5&&team==9.&&mat==2.&&p.x>-.206&&p.x<.436&&
           p.y>.387&&p.y<.565&&abs(p.z)>.47)return 9.;
        // Mask the laminate by part and by the rolled underside. A dark
        // blue ink and an exposed carbon tow can be equally dark in a photo.
        if(race>.5&&team==3.){
            if(laminate)return mat==10.?17.:8.;
            if(mat==2.||mat==3.||mat==1.)return p.y<.293?17.:8.;
        }
        if(race>.5&&team==10.&&mat==2.&&p.y<.37)return 17.;
        if(race>.5&&mat==1.&&tipOffset(p.x,team)<.088&&
           (team==1.||team==4.||team==10.))return 8.;
        if(recipe==1.)return 17.;
        if(mat==10.)return 17.;
        return laminate?8.:6.;
    }
    if(low>.901&&distance(dye,primary)>.043)return 7.;
    if(race>.5){
        if(team==0.&&low>.585&&high-low<.054&&distance(dye,primary)>.065)return 19.;
        if(team==0.&&dye.g>.57&&dye.r<.19)return 16.;
        bool redInk=dye.r>.374&&dye.r>1.62*max(dye.g,dye.b);
        bool yellowInk=dye.r>.592&&dye.g>.367&&dye.b<.254;
        bool blueInk=dye.b>1.17*dye.r&&dye.b>1.112*dye.g;
        // RB22. The sun and the bull sit over the blue lacquer. Follow
        // the dark waist below the Oracle transfer and the rear return,
        // leaving the white type and the pattern on the upper shelf intact.
        if(team==3.&&recipe==2.){
            if(redInk)return 18.;
            if(yellowInk)return mat==1.||mat==3.?0.:18.;
            if(blueInk){
                if(laminate)return mat==10.?17.:8.;
                float waist=.174+.067*smoothstep(-.19,.64,p.x)
                          +.124*smoothstep(.81,1.33,p.x);
                if(mat==2.&&p.y<waist&&high<.462)return 17.;
                if(mat==1.&&p.y<.28&&p.x> -1.97&&high<.34)return 8.;
                if(mat==3.&&p.y>.918&&p.x>.67&&high<.227)return 8.;
                return 6.;
            }
            return high-low<.078?7.:18.;
        }
        if(laminate&&high-low>.19&&distance(dye,primary)>.248)return 18.;
        // Only the neutral silver fields share the aluminium response.
        // Separate Audi's painted red return from its smaller printed ring
        // and the Revolut film on the fluted, silver sidepod.
        if(team==9.&&recipe==2.){
            if(redInk){
                if((mat==2.||mat==3.)&&p.x>.393&&p.x<1.16&&p.y>.15&&p.y<.696)
                    return 11.;
                return 18.;
            }
            if(high-low>.142)return 18.;
            return 10.;
        }
        if(team==1.&&recipe==2.){
            if(yellowInk||blueInk)return 18.;
            if(high-low<.117)return low>.55?0.:9.;
            return 11.;
        }
        if(team==2.&&recipe==1.&&blueInk)return 18.;
        if(team==4.&&recipe==2.){
            if(dye.r>.32&&dye.g>.55&&dye.b<.27)return 18.;
            if(high-low<.099)return 7.;
            return 12.;
        }
        if(team==5.&&recipe==2.){
            if(dye.r>.44&&dye.b>.347&&dye.r>dye.g*1.225)return 0.;
            if(!blueInk)return 18.;
            return 14.;
        }
        if(team==6.&&recipe==2.){
            if(redInk||yellowInk)return 18.;
            if(high-low<.088)return 7.;
            return dye.g>.574&&dye.b>.608?14.:13.;
        }
        if(team==7.&&recipe==3.){
            if(redInk||yellowInk)return 18.;
            if(blueInk)return 6.;
        }
        if(team==8.&&recipe==3.){
            if(redInk)return 0.;
            if(high-low>.18)return 18.;
        }
        if(team==10.&&recipe==3.){
            if(high<.255)return 6.;
            if(high<.82&&high-low<.122)return 19.;
        }
        if(team==0.&&recipe==2.)return 10.;
    }
    return recipe;
}

vec3 circuitLayers(vec3 p,vec3 dye,vec3 primary,float mat,float recipe,float team,float race) {
    if(mat==5.)return vec3(0.,.685,0.);
    if(mat==27.)return vec3(.33,.123,.05);
    if(mat==28.)return vec3(.83,.257,.94);
    return circuitStack(circuitFinish(p,dye,primary,mat,recipe,team,race));
}

// The interchange texture uses the 20 calibrated finish IDs above.
// In the live renderer, retain that optical reference and vary only the
// local lacquer parameters. Units match the measured three-channel stack.
// The two tables come from ARCH and FOIL in forebody_enamel.py.
vec3 bridgeFilm(float team) {
    if(team==0.)return vec3(.61,1.14,.93); // W17
    if(team==1.)return vec3(.64,1.12,.69); // SF-26
    if(team==2.)return vec3(.42,1.18,.54); // MCL40
    if(team==3.)return vec3(.13,1.375,.36); // RB22
    if(team==4.)return vec3(1.02,.93,.895); // AMR26
    if(team==5.)return vec3(.8,1.09,.79); // A526
    if(team==6.)return vec3(.78,1.06,.71); // FW48
    if(team==7.)return vec3(.75,1.08,.69); // VCARB-03
    if(team==8.)return vec3(.86,1.04,.8); // VF-26
    if(team==9.)return vec3(1.03,.96,.96); // R26
    return vec3(.52,1.09,.68); // MAC-26
}

vec3 mainplaneFilm(float team) {
    if(team==0.)return vec3(.124,.322,.127); // W17
    if(team==1.)return vec3(.093,.327,.127); // SF-26
    if(team==2.)return vec3(.081,.378,.127); // MCL40
    if(team==3.)return vec3(.047,.428,.127); // RB22
    if(team==4.)return vec3(.156,.294,.127); // AMR26
    if(team==5.)return vec3(.069,.369,.127); // A526
    if(team==6.)return vec3(.124,.328,.127); // FW48
    if(team==7.)return vec3(.062,.377,.127); // VCARB-03
    if(team==8.)return vec3(.072,.351,.127); // VF-26
    if(team==9.)return vec3(.113,.328,.127); // R26
    return vec3(.114,.329,.127); // MAC-26
}

vec3 returnTint(float team) {
    if(team==0.)return vec3(0.078431,0.086275,0.101961); // W17
    if(team==1.)return vec3(0.078431,0.082353,0.101961); // SF-26
    if(team==2.)return vec3(0.07451,0.078431,0.105882); // MCL40
    if(team==3.)return vec3(0.062745,0.101961,0.207843); // RB22
    if(team==4.)return vec3(0,0.345098,0.286275); // AMR26
    if(team==5.)return vec3(0.92549,0.533333,0.72549); // A526
    if(team==6.)return vec3(0.043137,0.207843,0.603922); // FW48
    if(team==7.)return vec3(0.956863,0.94902,0.92549); // VCARB-03
    if(team==8.)return vec3(0.098039,0.109804,0.145098); // VF-26 inboard composite
    if(team==9.)return vec3(0.219608,0.219608,0.239216); // R26
    return vec3(0.109804,0.12549,0.164706); // MAC-26
}

vec3 returnFilm(float team) {
    if(team==0.)return vec3(0.199,0.281,0.19); // W17
    if(team==1.)return vec3(0.168,0.317,0.1); // SF-26
    if(team==2.)return vec3(0.121,0.361,0.07); // MCL40
    if(team==3.)return vec3(0.126,0.344,0.08); // RB22
    if(team==4.)return vec3(0.275,0.239,0.48); // AMR26
    if(team==5.)return vec3(0.205,0.302,0.163); // A526
    if(team==6.)return vec3(0.198,0.264,0.41); // FW48
    if(team==7.)return vec3(0.17,0.306,0.12); // VCARB-03
    if(team==8.)return vec3(0.051,0.471,0.052); // VF-26 unpainted weave
    if(team==9.)return vec3(0.212,0.279,0.52); // R26
    return vec3(0.193,0.285,0.245); // MAC-26
}

// BEGIN FRONT FILMS
// Generated by forebody_brow_grid.py. The datums are in chassis metres.
vec3 bowDatum(float team){
    if(team==0.)return vec3(0.5356670,0.2090000,0.8243900); // W17
    if(team==1.)return vec3(0.5527370,0.0500000,0.8415600); // SF-26
    if(team==2.)return vec3(0.5676670,0.0700000,0.8472710); // MCL40
    if(team==3.)return vec3(0.6295970,0.4170000,0.8412190); // RB22
    if(team==4.)return vec3(0.6754370,0.2100000,0.8613130); // AMR26
    if(team==5.)return vec3(0.5829770,0.0850000,0.8019420); // A526
    if(team==6.)return vec3(0.6218770,0.1770000,0.8414140); // FW48
    if(team==7.)return vec3(0.5877970,0.1700000,0.8532030); // VCARB-03
    if(team==8.)return vec3(0.5899970,0.2100000,0.8325080); // VF-26
    if(team==9.)return vec3(0.6378570,0.1750000,0.8545690); // R26
    return vec3(0.5145770,0.2270000,0.8561530); // MAC-26
}
bool onBow(vec3 p,float team){
    vec3 d=bowDatum(team);
    return p.x+d.x<d.y+.007&&p.y>d.z-.109;
}
vec3 bowFilm(vec3 p,float team,vec3 colour){
    float high=max(colour.r,max(colour.g,colour.b));
    float low=min(colour.r,min(colour.g,colour.b));
    if(team==4.&&high<.126)return vec3(.093,.384,.047);
    if((team==0.&&colour.g>colour.r+.28)||(team==4.&&colour.g>.85&&colour.b<.35))return vec3(0.1600000,0.2500000,0.1100000);
    if(team==10.&&high<.18)return vec3(0.1020000,0.3420000,0.0520000);
    if(team==10.&&high<.61)return vec3(0.1060000,0.3960000,0.1100000);
    if((team==8.&&high<.75)||(team==9.&&high<.18))return vec3(0.0870000,0.3790000,0.0220000);
    if(team==9.&&abs(p.z)<.055&&high<.503)return vec3(0.2600000,0.2680000,0.7120000);
    if((team!=8.&&team!=10.&&low>.698)||
       (team==1.&&colour.b>.248)||(team==2.&&colour.r>.392)||
       (team==5.&&colour.g<.29))return vec3(0.0870000,0.3790000,0.0220000);
    if(team==0.)return vec3(0.2510000,0.2380000,0.1280000); // W17
    if(team==1.)return vec3(0.1760000,0.3110000,0.1150000); // SF-26
    if(team==2.)return vec3(0.1430000,0.3590000,0.0840000); // MCL40
    if(team==3.)return vec3(0.0740000,0.4200000,0.0270000); // RB22
    if(team==4.)return vec3(0.2650000,0.2210000,0.5270000); // AMR26
    if(team==5.)return vec3(0.1490000,0.3310000,0.0450000); // A526
    if(team==6.)return vec3(0.2180000,0.3080000,0.0820000); // FW48
    if(team==7.)return vec3(0.1220000,0.3870000,0.0490000); // VCARB-03
    if(team==8.)return vec3(0.1330000,0.3360000,0.0550000); // VF-26
    if(team==9.)return vec3(0.2430000,0.2540000,0.7860000); // R26
    return vec3(0.1420000,0.3270000,0.0720000); // MAC-26
}
// END FRONT FILMS

// BEGIN ENDPLATE STOCKS
// Generated by forebody_wall_grid.py. Object coordinates in metres.
vec3 wingStack(float team){
    if(team==0.)return vec3(0.0560000,0.3110000,0.0420000); // W17
    if(team==1.)return vec3(0.0520000,0.3350000,0.0380000); // SF-26
    if(team==2.)return vec3(0.0780000,0.3470000,0.0610000); // MCL40
    if(team==3.)return vec3(0.1460000,0.2980000,0.0510000); // RB22
    if(team==4.)return vec3(0.2420000,0.2460000,0.6320000); // AMR26
    if(team==5.)return vec3(0.1900000,0.2830000,0.2240000); // A526
    if(team==6.)return vec3(0.0920000,0.2460000,0.0490000); // FW48
    if(team==7.)return vec3(0.1350000,0.3040000,0.0860000); // VCARB-03
    if(team==8.)return vec3(0.1580000,0.2890000,0.0740000); // VF-26
    if(team==9.)return vec3(0.0460000,0.3370000,0.0250000); // R26
    return vec3(0.1170000,0.2580000,0.0710000); // MAC-26
}
vec3 shelfStack(float team){
    if(team==2.)return vec3(0.1250000,0.2540000,0.0950000); // MCL40
    if(team==4.)return vec3(0.2360000,0.2510000,0.0820000); // AMR26
    if(team==5.)return vec3(0.1250000,0.2890000,0.0930000); // A526
    if(team==6.)return vec3(0.2330000,0.2120000,0.0970000); // FW48
    if(team==8.)return vec3(0.2080000,0.2290000,0.0910000); // VF-26
    if(team==9.)return vec3(0.0180000,0.4040000,0.0410000); // R26
    if(team==10.)return vec3(0.0410000,0.3460000,0.0540000); // MAC-26
    return vec3(0.0750000,0.3220000,0.0470000);
}
vec2 wingPocket(vec3 p){
    float r=length(vec2(min(0.,p.x+2.155),p.y-.241));
    float patchMask=(1.-smoothstep(-2.121,-2.111,p.x))*(1.-smoothstep(.024,.028,r));
    return vec2(patchMask,patchMask*smoothstep(.014,.022,r));
}
float wingEdge(vec3 p,float team){
    if(team==4.){
        float edge=0.16800;
        edge+=0.043000*clamp((p.x-(-2.659000))/0.018000,0.,1.);
        edge+=0.041000*clamp((p.x-(-2.641000))/0.039000,0.,1.);
        edge+=0.029000*clamp((p.x-(-2.602000))/0.048000,0.,1.);
        edge+=0.028000*clamp((p.x-(-2.554000))/0.063000,0.,1.);
        edge+=0.023000*clamp((p.x-(-2.491000))/0.074000,0.,1.);
        edge+=0.011000*clamp((p.x-(-2.417000))/0.067000,0.,1.);
        edge+=0.000000*clamp((p.x-(-2.350000))/0.184000,0.,1.);
        float stripe=smoothstep(-.0012,.0012,p.y-edge);
        stripe=max(stripe,smoothstep(-.002,.002,p.x-(.17*p.y-2.177)));
        stripe=max(stripe,1.-smoothstep(-2.641,-2.631,p.x));
        stripe=max(stripe,wingPocket(p).x);
        return stripe;
    }
    if(team==5.){
        float edge=0.15400;
        edge+=0.039000*clamp((p.x-(-2.671000))/0.029000,0.,1.);
        edge+=0.024000*clamp((p.x-(-2.642000))/0.041000,0.,1.);
        edge+=0.028000*clamp((p.x-(-2.601000))/0.059000,0.,1.);
        edge+=0.032000*clamp((p.x-(-2.542000))/0.076000,0.,1.);
        edge+=0.023000*clamp((p.x-(-2.466000))/0.076000,0.,1.);
        edge+=0.012000*clamp((p.x-(-2.390000))/0.069000,0.,1.);
        edge+=0.004000*clamp((p.x-(-2.321000))/0.192000,0.,1.);
        float stripe=smoothstep(-.0012,.0012,p.y-edge);
        return stripe;
    }
    if(team==2.){
        float edge=0.19800;
        edge+=0.075000*clamp((p.x-(-2.558000))/0.092000,0.,1.);
        edge+=0.054000*clamp((p.x-(-2.466000))/0.105000,0.,1.);
        edge+=0.024000*clamp((p.x-(-2.361000))/0.081000,0.,1.);
        edge+=0.001000*clamp((p.x-(-2.280000))/0.132000,0.,1.);
        edge+=-0.016000*clamp((p.x-(-2.148000))/0.085000,0.,1.);
        float stripe=smoothstep(-.0012,.0012,p.y-edge);
        float hFit=p.x+2.208;
        float reach=hFit/.116;
        float ordinate=(p.y-.295+.076*hFit+.011*reach*reach)/.028;
        stripe=max(stripe,1.-smoothstep(.93,1.07,reach*reach+ordinate*ordinate));
        return stripe;
    }
    return 0.;
}
float wingLight(float a){
    return a<=.04045?a/12.92:pow((a+.055)/1.055,2.4);
}
vec3 wingFilm(vec3 p,vec3 pigment,float team){
    if(abs(p.z)>.685)return shelfStack(team);
    float high=wingLight(max(pigment.r,max(pigment.g,pigment.b)));
    float ink=smoothstep(.078,.334,high);
    if(team==7.||team==2.||team==8.)ink=1.-smoothstep(.21,.82,high);
    if(team==4.||team==5.||team==10.)ink=0.;
    vec3 stock=mix(wingStack(team),vec3(0.0820000,0.3740000,0.0270000),ink);
    if(team==10.)stock=mix(stock,vec3(0.1540000,0.2810000,0.2920000),smoothstep(.041,.234,high));
    return mix(stock,vec3(0.0750000,0.3220000,0.0470000),wingEdge(p,team));
}
// END ENDPLATE STOCKS
// BEGIN A526 FITTED ARCH
vec4 alpineFootFilm(){
    return vec4(0.8390000,0.7040000,0.0760000,0.0560000);
}
float alpineRailLift(vec3 p){
    float t=clamp(-p.x/.540,0.,1.);
    float w=t*(1.-t);
    float u=2.*t-1.;
    float f=.054275234+u*(.226418143+u*(-.022178470+u*(-.069275433-.125277314*u)));
    f+=(p.y-.780)*(.563332-.061435*u-.713178*u*u);
    f-=(abs(p.z)-.255)*(.136629+.410733*u);
    return clamp(.044*t*t*(3.-2.*t)+w*w*f,0.,.044);
}
// END A526 FITTED ARCH

// Ink, coating and the relative base pigment must all follow the same
// developed rail. Return shells still use their actual chassis position.
vec3 railDatum(vec3 point,float team){
    if(team==5.)return vec3(point.x,point.y-alpineRailLift(point),point.z);
    return point;
}
// VF-26 / the white return beneath the mirror cassette. Positions are
// body metres. The underplane and the glass are independent components.
float vfPedestal(vec3 p){
    float z=abs(p.z);
    return smoothstep(-.610,-.606,p.x)*(1.-smoothstep(-.459,-.455,p.x))*
           smoothstep(.492,.496,z)*(1.-smoothstep(.552,.556,z))*
           smoothstep(.5715,.5745,p.y)*(1.-smoothstep(.6595,.6625,p.y));
}
vec3 vfReturn(vec3 p,float mat,vec3 coat){
    float x=p.x,y=p.y,z=abs(p.z);
    float mask=0.;
    if(mat==1.){
        float level=y+.026*(-1.-x);
        float cove=z-.081*(x+.938);
        float corner=smoothstep(-.771,-.737,x)*(1.-smoothstep(-.429,-.395,x))*
                     smoothstep(.218,.245,z)*smoothstep(.615,.624,y);
        mask=smoothstep(-1.307,-1.281,x)*(1.-smoothstep(-.321,-.295,x))*
             max(corner,smoothstep(.631,.634,level))*smoothstep(.149,.157,cove);
    }
    if(mat==2.){
        float h=y+x*(.135+.09*x);
        float root=smoothstep(-.799,-.783,x)*(1.-smoothstep(-.256,-.240,x))*
                   smoothstep(.456,.487,h)*smoothstep(.211,.255,z)*(1.-smoothstep(.653,.665,y));
        float shelf=smoothstep(-.804,-.780,x)*(1.-smoothstep(-.377,-.353,x))*smoothstep(.594,.607,y);
        // Convert the sRGB swatch before the chroma test used in Cycles.
        vec2 ink=mix(coat.rg/12.92,pow((max(coat.rg,vec2(.0))+.055)/1.055,vec2(2.4)),step(vec2(.04045),coat.rg));
        mask=root*max(shelf,smoothstep(.024,.102,ink.x-ink.y));
    }
    return mix(coat,vec3(.909804,.905882,.894118),mask);
}
vec3 localFilm(vec3 p,vec3 colour,float mat,float team,float id,vec3 reference) {
    if(seatBed(p,mat))return vec3(.05,.462,.023);
    if(team==8.&&mat==2.&&vfPedestal(p)>.5)return vec3(.118,.361,.057);
    if(team==6.&&mat==3.&&id==19.&&p.x>.044&&p.x<.264&&p.y>.794&&p.y<1.&&abs(p.z)<.159){
        float wave=.5+.5*cos(p.x*433.323125);
        return vec3(.144,.311+.082*wave*wave*wave,.617);
    }
    float x=p.x,y=p.y,z=abs(p.z);
    float high=max(colour.r,max(colour.g,colour.b));
    float low=min(colour.r,min(colour.g,colour.b));
    if(mat==11.){
        if(cockpitReturn(p))return returnFilm(team);
        vec3 railPoint=railDatum(p,team);
        if(onBow(railPoint,team))return bowFilm(railPoint,team,colour);
        if(id==7.||id==9.)return vec3(.086,.389,.022);
        if(team==3.&&id==17.)return vec3(.054,.450,.024);
        if(team==4.&&id==12.)return vec3(.241,.25,.67);
        if(team==9.&&high<.149)return vec3(.354,.272,.067);
        if((team==8.||team==10.)&&id==8.)return vec3(.110,.340,.098);
        return min(vec3(1.),reference*bridgeFilm(team));
    }
    if(mat==17.&&x< -1.87&&z>.55)return wingFilm(p,colour,team);
    if((mat==9.||mat==10.||mat==15.||mat==17.||mat==19.)&&x< -2.09&&z<.665&&y<.254){
        float foil=(1.-smoothstep(.611,.665,z))*(1.-smoothstep(.190,.254,y));
        foil*=(1.-smoothstep(-2.29,-2.09,x))*(1.-smoothstep(.046,.169,high));
        return mix(reference,mainplaneFilm(team),foil);
    }
    if(mat!=1.||x>=-.681)return reference;
    float aft=tipOffset(x,team);
    if(id==18.&&x> -2.04&&x< -1.575&&z>.094&&colour.g>colour.r&&colour.b<.32)
        return vec3(.092,.385,.034);
    if(team==0.){
        if(id==10.)return vec3(.370,.194,.794);
        if(id==19.)return vec3(.156,.207,.68);
        if(id==16.)return vec3(.162,.271,.291);
        if(id==9.||id==18.)return vec3(.104,.375,.036);
    }
    if(team==1.){
        if(aft<.036&&high<.157)return vec3(.099,.354,.061);
        if(id==11.)return aft<.162?vec3(.222,.257,.21):vec3(.466,.236,.247);
        if(id==8.)return vec3(.175,.327,.088);
    }
    if(team==2.){
        if(id==9.)return vec3(.065,.383,.015);
        if(colour.r>.63&&colour.g>.24&&colour.b<.127)return vec3(.076,.342,.047);
    }
    if(team==3.){
        if(aft<.807&&colour.r>.68&&colour.g>.419&&colour.b<.28)
            return vec3(.074,.393,.021);
        if(aft<.827&&colour.r>.46&&colour.g<.235&&colour.b<.275)
            return vec3(.096,.371,.026);
        if(id==8.||id==17.)return vec3(.081,.379,.045);
        if(id==6.)return vec3(.152,.32,.03);
        if(id==18.)return vec3(.17,.330,.060);
        if(id==0.)return vec3(.205,.306,.045);
    }
    if(team==4.){
        if(id==12.)return mix(vec3(.355,.221,.712),vec3(.232,.255,.65),
                                1.-smoothstep(.041,.109,z));
        if(id==18.)return vec3(.171,.298,.146);
        if(high<.136)return vec3(.117,.32,.08);
    }
    if(team==5.){
        if(id==10.&&x< -2.484)return vec3(.141,.286,.777);
        if(id==14.)return vec3(.265,.298,.601);
        if(id==0.)return vec3(.288,.296,.199);
    }
    if(team==6.){
        if(id==13.&&z<.126)return vec3(.238,.309,.582);
        if(id==13.)return vec3(.422,.248,.701);
        if(id==18.&&colour.r>.485&&colour.g<.19&&z<.125)return vec3(.113,.328,.059);
        if(id==18.||id==7.)return vec3(.168,.319,.099);
    }
    if(team==7.){
        if(id==17.&&aft<.128)return vec3(.227,.31,.098);
        if((id==18.||id==7.)&&aft<.178)return vec3(.046,.376,.021);
        if(id==18.)return vec3(.147,.361,.013);
        if(id==6.)return vec3(.237,.331,.04);
    }
    if(team==8.){
        if(id==8.&&x> -1.23&&y>.596&&z<.226)return vec3(.048,.491,.042);
        if(id==9.&&z<.116)return vec3(.026,.534,.006);
        if(id==9.)return vec3(.042,.453,.016);
        if(id==3.)return aft<.114?vec3(.13,.319,.124):vec3(.144,.284,.174);
        if(id==18.)return vec3(.074,.391,.048);
    }
    if(team==9.){
        if(aft<.027&&z<.084&&y<.250)return vec3(.137,.357,.583);
        if(id==9.&&x> -2.792&&x< -2.299&&z<.102)return vec3(.056,.429,.020);
        if(id==10.)return mix(vec3(.362,.187,.775),vec3(.392,.311,.82),
                               smoothstep(-1.80,-1.472,x));
        if(id==18.&&aft<.239)return vec3(.099,.338,.035);
    }
    if(team==10.){
        if(x> -1.910&&x< -1.784&&z<.111&&y>.487)return vec3(.067,.432,.026);
        if(id==17.&&x> -1.663&&y>.499&&z<.174)return vec3(.117,.367,.305);
        if(id==17.)return vec3(.101,.341,.081);
        if(id==3.)return vec3(.267,.264,.207);
        if(id==9.)return vec3(.062,.382,.013);
    }
    return reference;
}

// In local metres. The white edge, stamping die and print share the
// 133 mm register of the 2144 mm development. Differentiate the tallest
// face in object space and soften its normal over a screen pixel.
vec3 foilRelief(vec3 point,float footprint) {
    vec2 axis=vec2(.0923,.0653);
    vec2 q=vec2(point.x+2.727,point.z)/axis;
    float radius=length(q);
    float spread=clamp(footprint/.076,.003,.056);
    vec2 radial=q/max(radius,.00025);
    float pulse=radius-.946;
    float rim=.044-abs(pulse);
    vec2 ring=-1.48*radial*clamp(pulse/spread,-1.,1.);
    vec2 arm=q.x>=-.5*q.x+.8660254*abs(q.y)?vec2(1.,0.):
             vec2(-.5,q.y>=0.?.8660254:-.8660254);
    vec2 crossArm=vec2(-arm.y,arm.x);
    float lengthwise=dot(q,arm);
    float offsetArm=dot(q,crossArm);
    float spoke=.1575*(.992-lengthwise)-abs(offsetArm);
    vec2 crest=-.79*(.1575*arm+clamp(offsetArm/spread,-1.,1.)*crossArm);
    float selectRim=smoothstep(-spread,spread,1.48*rim-.79*spoke);
    vec2 gradient=mix(crest,ring,selectRim);
    gradient*=smoothstep(-spread,spread,max(rim,spoke))*smoothstep(.006,.046,radius);
    gradient*=(1.-smoothstep(.0017,.0058,footprint));
    vec2 delta=-(.91*.00078*7.1)*gradient/axis;
    return vec3(delta.x,0.,delta.y);
}

// The independent race print is measured in millimetres. The two side
// elevations are distinct (the Cadillac is black on just one flank).
// Keep the network-free texture frame identical in Metal, GLSL and glTF.
#define PRINT_AT(pos) READ((pos)*vec2(.5,.666666666667))
#define PLATE(tile,span,uv) PRINT_AT((tile)+clamp((span)*(uv),vec2(1.5),(span)-vec2(1.5))).rgb

vec4 circuitStations(float team) {
    // Wing sweep, front halo X and Y, mirror height, in metres.
    if(team==0.)return vec4(.248,-.555,.841,.724);
    if(team==1.)return vec4(.222,-.557,.842,.724);
    if(team==2.)return vec4(.276,-.565,.846,.722);
    if(team==3.)return vec4(.274,-.624,.851,.724);
    if(team==4.)return vec4(.217,-.674,.865,.724);
    if(team==5.)return vec4(.255,-.583,.836,.708);
    if(team==6.)return vec4(.212,-.618,.849,.724);
    if(team==7.)return vec4(.259,-.591,.854,.724);
    if(team==8.)return vec4(.234,-.585,.844,.716);
    if(team==9.)return vec4(.267,-.636,.862,.724);
    return vec4(.236,-.521,.853,.724);
}

// Rear plane height, bow, sweep and mirror centre. These values follow
// track_aero.tailplane and track_mirrors.datums, including the camera-facing side.
vec4 circuitFoil(float team) {
    if(team==0.)return vec4(.91076,.051,-.022,.575);
    if(team==1.)return vec4(.91620,.066,.028,.575);
    if(team==2.)return vec4(.92844,.034,-.062,.575);
    if(team==3.)return vec4(.92232,.084,-.020,.575);
    if(team==4.)return vec4(.93932,.051,.010,.575);
    if(team==5.)return vec4(.90124,.055,-.005,.575);
    if(team==6.)return vec4(.93252,.045,-.035,.575);
    if(team==7.)return vec4(.92572,.074,.022,.575);
    if(team==8.)return vec4(.90600,.040,.003,.575);
    if(team==9.)return vec4(.92096,.091,-.056,.575);
    return vec4(.92028,.046,-.025,.575);
}

// Invert loaded wheel camber before applying markings. The hub remains
// circular in its own plane even when viewed on the negative-camber car.
vec2 wheelPoint(vec3 p,float dx){
    bool front=p.x<0.;
    float y=p.y-(front?.353:.355);
    float z=abs(p.z)-(front?.784:.744);
    float h=front?.998763*y-.049721*z:.999722*y-.02356*z;
    return vec2((p.x-(front?-1.645+dx:1.745))*sign(p.z),h);
}

vec3 circuitRim(float team,vec3 p,float dx,vec3 trim,TEX_ARG) {
    vec2 o=wheelPoint(p,dx);
    float r=length(o);
    float a=atan(o.y,o.x);
    if(abs(p.z)<.846)return trim;
    vec3 black=vec3(.038,.042,.049);
    vec3 silver=vec3(.57,.581,.599);
    vec3 safety=vec3(.83,.995,.046);
    vec3 nut=vec3(.413,.038,.044);
    if(r<.012)return team==0.||team==1.?vec3(.338,.921,.098):black;
    if(r<.039){
        if(team==9.)return r<.032?vec3(.361,.427,.079):black;
        if(team==4.)return mix(black,safety,stripe(r,.014,.0021));
        if(team==6.)return vec3(.096,.082,.049);
        return nut;
    }
    if(r<.085){
        if(team==2.)return mix(black,safety,stripe(r,.064,.0088));
        if(team==4.)return mix(black,vec3(.25,.228,.116),stripe(r,.054,.002));
        if(team==3.)return mix(black,safety,stripe(r,.051,.0043));
        if(team==1.)return mix(black,vec3(.992,.84,.055),stripe(r,.053,.0029));
        if(team==6.)return mix(black,vec3(1.,.285,.004),stripe(r,.064,.0088));
        if(team==7.)return mix(black,vec3(.083,.18,.49),stripe(r,.066,.005));
        return black;
    }
    if(r>.225){
        if(team==3.)return vec3(.046,.126,.465);
        if(team==7.)return vec3(.071,.121,.375);
        return vec3(.172,.178,.18);
    }
    float cap=length(o-vec2(-.158*sign(p.z),.112));
    float mask=smoothstep(.013,.019,cap);
    if(team==2.){
        // Printed spectrum on the insert. The green, blue and red lobes
        // are at different azimuths. The graphics are fixed to the wheel.
        float red=.652*pow(sat(-cos(a)),2.7)+.177*sat(sin(a))+.036;
        float green=.126+.58*pow(sat(-cos(a-.603)),1.76)+.28*sat(-sin(a));
        float blue=.671+.213*cos(a)-.474*sat(-cos(a));
        vec3 colour=vec3(red,green,blue);
        return mix(black,colour,mask*smoothstep(.156,.163,r)*(1.-smoothstep(.201,.207,r)));
    }
    if(team==7.)return mix(black,vec3(.891,.897,.943),mask*stripe(r,.162,.033));
    if(team==10.)return mix(black,vec3(.947,.947,.94),mask*stripe(r,.185,.031));
    if(team==6.){
        float s=fract(.5+a*.31830988618);
        vec2 uv=vec2((s-.5)*2.96+.5,.5-(r-.183)/.068);
        vec3 ink=PLATE(vec2(2920.,2656.),vec2(472.,408.),uv);
        return mix(black,ink,mask*rect(uv));
    }
    if(team==4.){
        vec3 rim=mix(black,vec3(.405,.134,.148),stripe(r,.183,.032)*.608);
        return mix(rim,vec3(.442,.154,.232),stripe(r,.214,.0017));
    }
    if(team==0.){
        vec3 rim=black+vec3(.018,.025,.037)*smoothstep(.176,.217,r);
        return mix(rim,vec3(.245,.293,.339),stripe(r,.206,.0017));
    }
    if(team==9.)return mix(black,vec3(.24),stripe(r,.209,.0015));
    if(team==3.)return mix(black,vec3(.054,.112,.307),mask*stripe(r,.214,.0031));
    if(team==1.)return mix(black,vec3(.179,.176,.192),stripe(r,.202,.003));
    return mix(black,vec3(.274,.287,.304),stripe(r,.209,.0011));
}

// Use the yaw-calibrated wrap on both walls, in the same body space.
vec3 silverRailPrint(vec3 p,vec3 ink,TEX_ARG) {
    float x=p.x,y=p.y,z=abs(p.z),side=sign(p.z);
    if(x<-.045||x>.724||y<.565||y>.731||z<.256||z>.412)return ink;
    float edge=.375-.038*smoothstep(.18,.623,x);
    float height=.84*(y-.656)+.35*(edge-z)+.018*(x-.464);
    vec2 uv=vec2(side*(x-.464)/.482,height/.052);
    if(rect(uv+.5)<.5)return ink;
    vec2 st=vec2(.5-.111*side+.526*uv.x,(.301-.036*uv.y)/.776+(side<0.?.5:0.));
    float paper=PLATE(vec2(3400.,2280.),vec2(696.,776.),st).r;
    return mix(ink,vec3(.980,.976,.969),smoothstep(.09,.961,paper));
}

float silverBand(float x,float lo,float hi,float w){
    return smoothstep(lo-w,lo+w,x)*(1.-smoothstep(hi-w,hi+w,x));
}

// Rounded silhouettes measured on the developed surface. Each foil is
// continuous over the crest. The forward one meets the silver intake.
float silverIsland(float lane,float d,float t,float rim,vec4 die,float lean,bool intake){
    float h=(d-.008)/(die.w-.008);
    float width=mix(die.y,die.z,h);
    float dx=lane-(die.x+lean*h);
    vec2 inset=vec2((intake?dx:abs(dx))-.5*width,max(rim,max(.007-t,d-die.w)))+.019;
    float dist=length(max(inset,vec2(0.)))+min(max(inset.x,inset.y),0.)-.019;
    return 1.-smoothstep(-.001,.001,dist);
}

vec3 silverSidePrint(vec3 p,vec3 skin,vec3 dark,TEX_ARG) {
    float x=p.x,y=p.y,z=abs(p.z),side=sign(p.z);
    if(x<-.473||x>1.218||y>.668||z<.194)return skin;
    float pod=silverBand(x,-.464,1.209,.009)*smoothstep(.328,.349,z)*smoothstep(.199,.254,y);
    float high=.454-.080*x+.159*(1.-smoothstep(-.259,-.010,x))-.019*smoothstep(.49,1.078,x);
    high+=.041*smoothstep(.089,.756,x)*(1.-smoothstep(.818,1.103,x));
    float belt=(.029+.050*(1.-smoothstep(-.082,.372,x)))*(1.-smoothstep(.716,1.161,x));
    belt+=.054*(1.-smoothstep(-.155,-.036,x))-.094*(1.-smoothstep(-.346,-.164,x));
    float tangent=.677+x*(-.130-.180*x);
    float d=.702*(y-.460+.065*x)+.790*(tangent-z);
    float lane=x+.91*d;
    float turn=smoothstep(.595,.629,z)*smoothstep(-.410,-.366,x);
    float handoff=max(turn,smoothstep(-.094,-.047,lane));
    float t=y-high+.164*(1.-smoothstep(.487,.623,z))*(1.-smoothstep(-.305,-.111,x));
    float heel=silverBand(x,.456,.958,.012)*silverBand(z,.213,.364,.019)*(1.-smoothstep(.587,.613,y));
    float cover=max(heel,pod*handoff*(1.-smoothstep(.638,.668,y)));
    if(cover>.0001){
        float wet=smoothstep(-.001,.001,t+belt)*(1.-smoothstep(-.001,.001,t));
        float rim=.404-.041*smoothstep(.13,.596,x)-z;
        float bright=silverIsland(lane,d,t,rim,vec4(.881,.081,.092,.167),-.035,false);
        bright=max(bright,silverIsland(lane,d,t,rim,vec4(.729,.115,.131,.211),-.050,false));
        bright=max(bright,silverIsland(lane,d,t,rim,vec4(.536,.156,.161,.262),-.061,false));
        bright=max(bright,silverIsland(lane,d,t,rim,vec4(.321,.161,.186,.290),-.059,false));
        bright=max(bright,silverIsland(lane,d,t,rim,vec4(.088,.192,.236,.322),-.046,true));
        skin=mix(skin,dark,cover);
        skin=mix(skin,vec3(.0,.533,.506),wet*cover);
        skin=mix(skin,vec3(.573,.612,.682),bright*cover);
    }
    // Keep only the white print from the old PETRONAS rectangle.
    vec2 uv=vec2(side*(x-.419)/.738,(y-.355+.024*(x-.419))/.092);
    if(pod>.0&&rect(uv+.5)>.5){
        vec2 q=uv*vec2(.738,.104);
        vec2 r=.999507*q+side*.031411*vec2(q.y,-q.x);
        vec2 centre=vec2(2048.+side*(146.5+.422*730.),815.-.362*730.);
        vec2 pos=centre+730.*vec2(r.x,-r.y);
        float paper=PLATE(vec2(0.,side>0.?832.:0.),vec2(4096.,832.),pos/vec2(4096.,832.)).r;
        skin=mix(skin,vec3(.980,.976,.969),pod*smoothstep(.729,.946,paper));
    }
    return skin;
}

vec3 silverShoulders(vec3 p,vec3 n,vec3 pigment,vec3 base,vec3 second,vec3 trim,TEX_ARG) {
    float x=p.x,y=p.y,z=abs(p.z);
    float pod=x-.66*z-.55*(.62-y)-.075;
    // Project the eight traced rows through the curved shoulder. Black
    // intervals narrow towards the fin. The forward wash ends at the
    // first gap, and the four separate foils have rounded corners.
    // Continue the same planar mask through the roll into the flank.
    // Separate overlays formerly produced two opposing diagonals here.
    float trail=smoothstep(.072,.787,x);
    float turn=smoothstep(.396-.146*trail,.533-.207*trail,z);
    float rise=1.-smoothstep(-.348,-.055,x);
    float crease=.453-.092*x+.114*rise;
    float around=smoothstep(-.421,-.278,x)*turn;
    float depth=mix(pod+.803,y-crease,smoothstep(-.421,-.278,x));
    float t=pod+.444-(z-.518)*.067-.054*turn*(1.-smoothstep(.454,.602,y));
    float rate=3.685+1.996*t;
    float phase=fract(t*(3.685+.998*t));
    float gap=.241+.065*sat(t);
    float rim=.697-.281*smoothstep(-.053,1.185,x);
    float lo=.284-.071*smoothstep(.20,1.32,x)+.064*sq(sat(t));
    lo+=.073*smoothstep(-.27,.036,x)*(1.-smoothstep(.481,.872,x));
    float hi=mix(rim-.012,z+depth-.006,around);
    float span=.5*(1.-gap);
    vec2 border=vec2((abs(phase-span-gap)-span)/max(rate,1.),max(z-hi,lo-z));
    float radius=.026;
    float shape=length(max(border+radius,vec2(0.)))+min(max(border.x,border.y)+radius,0.)-radius;
    float silver=1.-smoothstep(-.001,.001,shape);
    if(t<.035)silver=(1.-smoothstep(hi-.003,hi+.002,z))*(1.-smoothstep(-.001,.001,t));
    if(t>.878)silver=0.;
    float top=smoothstep(.162,.446,n.y)*smoothstep(lo-.022,lo+.004,z);
    vec3 upper=mix(second,base,silver);
    // The turquoise ribbon follows the outer edge. Keep its boundary
    // sharp as the sidepod normal turns through the specular highlight.
    float spread=1.-smoothstep(.315,.568,z);
    float band=mix(.070+.079*spread,.057-.034*smoothstep(-.168,.296,x),around);
    float edgeDistance=depth+.033*spread;
    if(x<-.221&&y>.482){
        float ink=1.-smoothstep(-.465,-.394,x)*turn;
        upper=mix(upper,second,ink*stripe(edgeDistance,-band*.5,band*.5+.018));
        upper=mix(upper,trim,ink*stripe(edgeDistance,-band*.5,band*.5));
    }
    // The leading intake inner return is painted black.
    if(x<-.337&&y<.576&&n.y<.396&&(z<.531||x<-.433||depth < -band-.002))return second;
    if(n.x<-.426&&x<-.463&&n.y<.611)return second;
    if(z>.251&&x>-.34)top*=smoothstep(.429,.484,y+.021*smoothstep(.23,.86,x));
    if(z<.263&&x>-.404&&x<.063&&y>.574&&z>.156){
        float side=sign(p.z);
        if(x<-.251){
            // The two readers face each other. Reverse both axes together
            // so neither side prints Signify as a mirror image.
            // The seat pad masks the inboard end at 157 mm.
            // Keep the roundel and descender on the 170–260 mm shelf.
            vec2 st=vec2(.5+(z-.216)/.107,.5-side*(x+.322)/.032);
            float symbol=PLATE(vec2(3752.,2595.),vec2(338.,72.),st).r*rect(st);
            vec3 face=mix(base,second,smoothstep(.133,.792,symbol));
            float wrap=x+.266+.024*smoothstep(.167,.257,z);
            return mix(face,second,smoothstep(-.004,.004,wrap));
        }
        return second;
    }
    vec3 skin=mix(pigment,upper,top*smoothstep(.369,.455,y));
    if(z>.241&&x>-.471&&x<1.185&&y<.665){
        float flow=turn*smoothstep(-.469,-.416,x)*(1.-smoothstep(.981,1.18,x));
        float limit=mix(-band-.024,-.013,smoothstep(-.143,.073,x));
        vec3 water=mix(trim,vec3(.008,.561,.541),.98*smoothstep(-.288,-.072,x));
        vec3 ribbon=mix(second,water,smoothstep(-band-.001,-band+.001,depth));
        vec3 surround=mix(second,upper,smoothstep(.006,.008,depth));
        vec3 rolled=mix(ribbon,surround,smoothstep(-.001,.001,depth));
        // The lettering below this contour belongs to the side artwork.
        float protect=smoothstep(.767,.964,pigment.r)*(1.-smoothstep(.406,.433,y));
        skin=mix(skin,rolled,(1.-protect)*flow*smoothstep(limit-.006,limit,depth));
    }
    // The type is printed on the cowl, not repeated on the adjacent
    // shoulder. Keep the seam below that rail black at grazing angles.
    if(x>-.096&&x<.758&&z>.241&&z<.399&&y>.472&&n.y>.26){
        float edge=.379-.071*smoothstep(.298,.722,x)-.025*(1.-smoothstep(-.096,.066,x));
        float band=smoothstep(-.096,-.063,x)*(1.-smoothstep(.723,.758,x));
        skin=mix(skin,second,band*(1.-smoothstep(edge-.008,edge,z)));
    }
    skin=silverSidePrint(p,skin,second,TEX_PASS);
    return silverRailPrint(p,skin,TEX_PASS);
}

// The safety line crosses the rolled edge of the halo foot. Use the
// same developed coordinates either side of that material boundary.
float serviceLine(vec3 p) {
    float across=abs(p.z)-.067*(p.y-.655);
    float h=max(abs(across-.246),max(.224-p.x,p.x-.349));
    float v=max(abs(p.x-.224),max(.171-across,across-.246));
    return 1.-smoothstep(.00063,.00172,min(h,v));
}

// Developed coating on the rolled nose cheeks. Work back from the
// crown by arc length. The two splines have different shoulder radii.
// Heights are in metres. Polynomial coefficients fit the actual closed
// sections in track_monocoque, over X = [-2.55,-1.90] m.
vec2 circuitArc(vec3 p,bool satellite){
    float t=clamp((p.x+2.225)/.325,-1.,1.);
    float h=satellite?
        0.476217+t*(0.104723+t*(-0.008077+t*(0.000751+t*(-0.010345+t*(-0.000640+t*(0.003504)))))):
        0.475742+t*(0.083968+t*(0.003510+t*(0.008171+t*(-0.016580+t*(-0.003116+t*(0.005565))))));
    float fall=max(0.,h-p.y);
    float a=min(1.675,10.*fall);
    float dz=abs(p.z)*10.-1.;
    float e0=satellite?
        -13.327680+t*(3.414910+t*(2.738530+t*(2.611600+t*(-0.279520))))+dz*(-22.987330+t*(0.838290+t*(-1.013200))):
        -28.896380+t*(22.279360+t*(4.698750+t*(-6.257730+t*(-1.453490))))+dz*(-42.121090+t*(21.194540+t*(-0.903880)));
    float e1=satellite?
        161.109710+t*(11.702360+t*(19.486390+t*(-5.862740+t*(-0.673480))))+dz*(-78.734370+t*(0.969600+t*(-12.454160))):
        196.540070+t*(10.950370+t*(5.152350+t*(3.555240+t*(0.080980))))+dz*(-109.820870+t*(-36.322750+t*(5.725860)));
    float e2=satellite?
        -86.775040+t*(-10.420790+t*(-13.467330+t*(4.512140)))+dz*(40.237910+t*(10.680390)):
        -109.421460+t*(-16.686840+t*(-6.265920+t*(-1.202890)))+dz*(66.424380+t*(30.596600));
    float e3=satellite?
        15.956480+t*(0.713280+t*(1.439550)):
        19.380570+t*(1.441730+t*(-0.281040));
    float s=abs(p.z)+.001*a*(e0+a*(e1+a*(e2+a*e3)));
    return vec2(s,fall);
}

// Chassis points from forebody_stencil.json. p is Y-up in metres.
// Signed transverse locations prevent mirroring a mark seen on one side.
vec3 witnessDisc(vec3 p,vec3 centre,float radius,float bore,vec3 paint,vec3 pigment) {
    float d=length(p-centre);
    float coverage=1.-smoothstep(radius-.00066,radius+.00066,d);
    float rim=smoothstep(bore-.00061,bore+.00061,d);
    return mix(pigment,mix(vec3(.07451,.07843,.10196),paint,rim),coverage);
}

vec3 witnessPrint(vec3 p,float team,vec3 pigment) {
    if(p.x< -2.04||p.x> -1.575||p.y<.282||p.y>.639)return pigment;
    if(team==0.){ // W17
        pigment=witnessDisc(p,vec3(-1.647,.57954,-.1421),.0184,.0118,vec3(.803922,.913725,.196078),pigment);
        return pigment;
    }
    if(team==1.){ // SF-26
        pigment=witnessDisc(p,vec3(-1.993,.488,-.1243),.0136,.0073,vec3(.784314,.870588,.145098),pigment);
        pigment=witnessDisc(p,vec3(-2.001,.33,-.13477),.0136,.0084,vec3(.701961,.788235,.141176),pigment);
        return pigment;
    }
    if(team==2.){ // MCL40
        pigment=witnessDisc(p,vec3(-1.65254,.35391,.16506),.0164,.01235,vec3(.070588,.384314,.215686),pigment);
        return pigment;
    }
    if(team==5.){ // A526
        pigment=witnessDisc(p,vec3(-1.76438,.54879,.14079),.0124,.0069,vec3(.835294,.929412,.223529),pigment);
        return pigment;
    }
    if(team==6.){ // FW48
        pigment=witnessDisc(p,vec3(-1.74544,.53514,-.1529),.01445,.0097,vec3(.847059,.921569,.2),pigment);
        return pigment;
    }
    if(team==9.){ // R26
        pigment=witnessDisc(p,vec3(-1.67008,.54308,-.15884),.0153,.0087,vec3(.819608,.913725,.137255),pigment);
        pigment=witnessDisc(p,vec3(-1.68194,.41667,-.16031),.01335,.0078,vec3(.784314,.901961,.219608),pigment);
        return pigment;
    }
    if(team==10.){ // MAC-26
        pigment=witnessDisc(p,vec3(-1.63703,.49754,-.16874),.0229,.0152,vec3(.615686,.737255,.090196),pigment);
        pigment=witnessDisc(p,vec3(-1.612,.31732,-.1681),.0226,.0177,vec3(.431373,.513725,.090196),pigment);
        return pigment;
    }
    return pigment;
}

// BEGIN RAIL IMPRESSIONS
// Generated from forebody_bridge.json by forebody_rail_grid.py.
float hoopCentre(float team,float u){
    vec4 line=vec4(0.);
    float last=0.;
    if(team==0.){line=vec4(0.7273405,0.2274706,-0.0970116,-0.6773596); last=1.3576891;}
    if(team==1.){line=vec4(0.7285008,0.2373054,-0.0693312,-0.2759743); last=0.5451411;}
    if(team==2.){line=vec4(0.7393513,0.2739418,-0.2970351,0.4936206); last=-0.3734787;}
    if(team==3.){line=vec4(0.7216916,0.2038896,-0.0910181,0.3841091); last=-0.4268733;}
    if(team==4.){line=vec4(0.7342650,0.2507996,-0.2524094,0.3674100); last=-0.1829733;}
    if(team==5.){line=vec4(0.7081735,0.1250649,-0.2447136,1.3011917); last=-1.3088129;}
    if(team==6.){line=vec4(0.7318066,0.2360333,-0.2810357,0.5218457); last=-0.3421847;}
    if(team==7.){line=vec4(0.7329752,0.2564072,-0.1450205,0.2824905); last=-0.2914496;}
    if(team==8.){line=vec4(0.7238946,0.2105825,-0.1288202,0.4023093); last=-0.4345855;}
    if(team==9.){line=vec4(0.7276672,0.2322384,-0.1244481,0.3698856); last=-0.3921297;}
    if(team==10.){line=vec4(0.7406716,0.2947344,-0.1445213,-0.5279744); last=1.0905815;}
    return line.x+u*(line.y+u*(line.z+u*(line.w+u*last)));
}
vec3 railLetters(vec3 p,vec3 n,float team,float rise,vec3 coat,TEX_ARG){
    float side=sign(p.z);
    float facing=n.z*side;
    float centre=-p.x;
    vec4 place=vec4(0.,0.,1.,1.);
    vec4 tile=vec4(0.,0.,1.,1.);
    vec3 dye=vec3(1.);
    float maskOffset=0.;
    float flip=1.;
    if(team==0.&&facing>.04&&centre>0.049500&&centre<0.206500){ // amd
        place=vec4(0.1280000,0.0020000,0.1570000,0.0360000);
        tile=vec4(806.0000000,2861.0000000,246.0000000,62.0000000);
        dye=vec3(0.9176471,0.9137255,0.9254902);
    }
    if(team==1.&&facing>.04&&centre>0.298000&&centre<0.492000){ // dxc
        place=vec4(0.3950000,0.0010000,0.1940000,0.0300000);
        tile=vec4(817.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.9254902,0.9137255,0.9176471);
    }
    if(team==2.&&facing>.04&&centre>-0.039500&&centre<0.057500){ // okta
        place=vec4(0.0090000,0.0230000,0.0970000,0.0330000);
        tile=vec4(817.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.9372549,0.9411765,0.9450980);
    }
    if(team==2.&&facing>.04&&centre>0.189000&&centre<0.347000){ // iron
        place=vec4(0.2680000,0.0000000,0.1580000,0.0170000);
        tile=vec4(1589.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.8980392,0.9019608,0.9098039);
    }
    if(team==3.&&facing>.04&&centre>0.233500&&centre<0.434500){ // damac
        place=vec4(0.3340000,0.0010000,0.2010000,0.0220000);
        tile=vec4(817.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.1529412,0.1607843,0.2235294);
    }
    if(team==4.&&facing>.04&&centre>0.289500&&centre<0.450500){ // cognizant
        place=vec4(0.3700000,0.0010000,0.1610000,0.0270000);
        tile=vec4(817.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.8745098,0.8745098,0.8666667);
    }
    if(team==4.&&facing>.04&&centre>0.484500&&centre<0.633500){ // breitling
        place=vec4(0.5590000,0.0000000,0.1490000,0.0210000);
        tile=vec4(1589.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.7254902,0.7843137,0.8078431);
    }
    if(team==5.&&facing>.04&&centre>0.138500&&centre<0.331500){ // businessolver
        place=vec4(0.2350000,-0.0010000,0.1930000,0.0310000);
        tile=vec4(817.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.1803922,0.0901961,0.1803922);
    }
    if(team==6.&&facing>.04&&centre>0.317500&&centre<0.436500){ // keeperGold
        place=vec4(0.3770000,0.0010000,0.1190000,0.0260000);
        tile=vec4(817.0000000,2771.0000000,442.0000000,65.0000000);
        maskOffset=73.0;
    }
    if(team==6.&&facing>.04&&centre>0.498000&&centre<0.572000){ // airia
        place=vec4(0.5350000,0.0000000,0.0740000,0.0230000);
        tile=vec4(1589.0000000,2758.0000000,442.0000000,74.0000000);
        dye=vec3(0.9176471,0.9176471,0.9254902);
    }
    if(team==6.&&facing>.04&&centre>-0.109500&&centre<-0.026500){ // sainz
        place=vec4(-0.0680000,0.7340000,0.0830000,0.0134000);
        tile=vec4(1589.0000000,2850.0000000,442.0000000,31.0000000);
        maskOffset=39.0;
        rise=p.y;
    }
    if(team==7.&&facing>.04&&centre>0.265500&&centre<0.408500){ // yugocom
        place=vec4(0.3370000,-0.0020000,0.1430000,0.0270000);
        tile=vec4(817.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.8980392,0.8941176,0.8980392);
    }
    if(team==7.&&facing>.04&&centre>0.453500&&centre<0.570500){ // xmtrading
        place=vec4(0.5120000,0.0020000,0.1170000,0.0170000);
        tile=vec4(1589.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.9215686,0.9215686,0.9254902);
    }
    if(team==8.&&facing>.04&&centre>0.155000&&centre<0.281000){ // playngo
        place=vec4(0.2180000,0.0000000,0.1260000,0.0330000);
        tile=vec4(817.0000000,2771.0000000,442.0000000,65.0000000);
        maskOffset=73.0;
    }
    if(team==8.&&facing>.04&&centre>0.397000&&centre<0.509000){ // orion180
        place=vec4(0.4530000,0.0010000,0.1120000,0.0140000);
        tile=vec4(1589.0000000,2771.0000000,442.0000000,65.0000000);
        maskOffset=73.0;
    }
    if(team==9.&&facing>.04&&centre>0.170000&&centre<0.400000){ // hyatt
        place=vec4(0.2850000,0.0015000,0.2300000,0.0190000);
        tile=vec4(817.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.0862745,0.0823529,0.0941176);
    }
    if(team==9.&&facing>.04&&centre>0.493500&&centre<0.584500){ // gillette
        place=vec4(0.5390000,0.0010000,0.0910000,0.0220000);
        tile=vec4(1589.0000000,2758.0000000,442.0000000,74.0000000);
        dye=vec3(0.0666667,0.0666667,0.0784314);
    }
    if(team==9.&&facing<-.04&&centre>0.342000&&centre<0.484000){ // revolut
        place=vec4(0.4130000,0.0000000,0.1420000,0.0310000);
        tile=vec4(1589.0000000,2848.0000000,442.0000000,74.0000000);
        dye=vec3(0.9137255,0.9058824,0.8941176);
        flip=-1.;
    }
    if(team==10.&&facing>.04&&centre>0.708000&&centre<0.764000){ // cadillac
        place=vec4(0.7360000,0.7460000,0.0560000,0.0220000);
        tile=vec4(817.0000000,2769.0000000,442.0000000,142.0000000);
        dye=vec3(0.0745098,0.0784314,0.0941176);
        rise=p.y;
    }
    if(tile.z<2.)return coat;
    vec2 st=vec2(.5+flip*side*(p.x+place.x)/place.z,.5-(rise-place.y)/place.w);
    if(rect(st)<=0.)return coat;
    vec3 ink=PLATE(tile.xy,tile.zw,st);
    float weight=smoothstep(.04,.27,facing*flip);
    if(maskOffset>.0){
        float coverage=PLATE(tile.xy+vec2(0.,maskOffset),tile.zw,st).r;
        return mix(coat,clamp(ink+coat*(1.-coverage),vec3(0.),vec3(1.)),weight);
    }
    return mix(coat,dye,weight*ink.r);
}
// END RAIL IMPRESSIONS

// BEGIN FRONT IMPRESSIONS
// Generated by forebody_brow_grid.py. arc is measured on the bent rail,
// never on the projected image. Inboard transfers are handled separately.
vec4 postDatum(float team,float side,float height,bool tile){
    if(team==0.)return tile?vec4(1561.0000000,2971.0000000,100.0000000,66.0000000):vec4(0.8040000,0.6950000,0.0880000,0.0470000); // nu
    if(team==5.)return tile?vec4(2072.0000000,2984.0000000,100.0000000,80.0000000):vec4(0.7795000,0.7030000,0.0620000,0.0520000); // oak
    if(team==4.&&height>.705)return tile?vec4(2722.0000000,2984.0000000,180.0000000,80.0000000):vec4(0.8880000,0.7400000,0.0800000,0.0390000); // nexgen
    if(team==4.&&side<0.)return tile?vec4(2072.0000000,2984.0000000,354.0000000,80.0000000):vec4(0.9160000,0.6840000,0.1140000,0.0250000); // valvoline
    if(team==4.&&side>0.)return tile?vec4(2442.0000000,2984.0000000,250.0000000,80.0000000):vec4(0.9160000,0.6840000,0.0950000,0.0260000); // aramco
    return vec4(0.);
}
vec4 bowMark(vec3 p,vec3 n,float team,TEX_ARG){
    vec3 datum=bowDatum(team);
    float lead=p.x+datum.x;
    float delta=p.y-datum.z;
    float z=abs(p.z);
    float face=sign(p.z);
    float tangential=n.z*face;
    float exposure=smoothstep(-.15,.3,-n.x+.51*n.y+.81*tangential);
    float panel=(1.-smoothstep(datum.y-.005,datum.y+.007,lead))*smoothstep(-.109,-.065,delta);
    if(panel<=0.)return vec4(0.);
    float arc=.286*atan(z+.0000001,.286-lead);
    vec4 curve=vec4(0.);
    vec3 skin=vec3(0.);
    vec4 badge=vec4(0.);
    vec4 labelBox=vec4(0.);
    vec4 tile=vec4(0.);
    vec3 ink=vec3(0.);
    float dy=0.;
    if(team==0.){ // W17
        curve=vec4(0.0192520,-0.1330730,-2.1420530,4.1989160);
        skin=mix(vec3(0.0352941,0.0392157,0.0549020),vec3(0.1137255,0.1254902,0.1450980),.44);
        badge=vec4(0.0820000,0.0320000,0.0060000,0.1230000); // benz
        labelBox=vec4(0.1930000,0.0019000,0.1840000,0.0288000); // crowdstrike
        tile=vec4(1514.0000000,2810.0000000,248.0000000,96.0000000);
        ink=vec3(0.9490196,0.9490196,0.9372549);
    }
    if(team==1.){ // SF-26
        curve=vec4(0.0334370,-0.4890740,-0.4077540,1.6884520);
        skin=mix(vec3(0.0392157,0.0431373,0.0588235),vec3(0.1568627,0.1568627,0.1647059),.44);
        badge=vec4(0.1060000,0.0400000,0.0150000,0.2210000); // hp
    }
    if(team==2.){ // MCL40
        curve=vec4(-0.0297960,0.5313820,-3.4411450,4.2844400);
        skin=mix(vec3(0.0392157,0.0392157,0.0509804),vec3(0.1411765,0.1411765,0.1490196),.44);
        badge=vec4(0.1160000,0.0430000,0.0130000,0.1730000); // mastercard
    }
    if(team==3.){ // RB22
        curve=vec4(-0.0233610,0.3894400,-2.9144490,3.6006940);
        skin=mix(vec3(0.0274510,0.0352941,0.0705882),vec3(0.1058824,0.1294118,0.1882353),.44);
        badge=vec4(0.0960000,0.0300000,0.0015000,0.3420000); // visa
        labelBox=vec4(0.1850000,0.0012000,0.1120000,0.0195000); // damac
        tile=vec4(817.0000000,2769.0000000,442.0000000,142.0000000);
        ink=vec3(0.9607843,0.9529412,0.9450980);
    }
    if(team==4.){ // AMR26
        curve=vec4(-0.0105910,0.1753900,-2.3564410,3.3093100);
        skin=vec3(0.0000000,0.4901961,0.4156863);
        badge=vec4(0.1050000,0.0145000,0.0110000,0.1430000); // wings
        labelBox=vec4(0.1860000,0.0020000,0.1580000,0.0240000); // breitling
        tile=vec4(1589.0000000,2769.0000000,442.0000000,142.0000000);
        ink=vec3(0.9137255,0.9294118,0.9176471);
    }
    if(team==5.){ // A526
        curve=vec4(-0.0527680,0.7853950,-4.5565650,5.4694020);
        skin=vec3(0.9294118,0.5568627,0.7294118);
        badge=vec4(0.0770000,0.0340000,0.0100000,0.1960000); // stripes
    }
    if(team==6.){ // FW48
        curve=vec4(-0.0173800,0.3207780,-2.7819870,3.6932470);
        skin=mix(vec3(0.0313725,0.0431373,0.0666667),vec3(0.1254902,0.1294118,0.1607843),.44);
        badge=vec4(0.0600000,0.0440000,0.0090000,0.1460000); // atlassian
        labelBox=vec4(0.1580000,0.0025000,0.0850000,0.0240000); // airia
        tile=vec4(1589.0000000,2758.0000000,442.0000000,74.0000000);
        ink=vec3(0.9333333,0.9333333,0.9333333);
    }
    if(team==7.){ // VCARB-03
        curve=vec4(-0.0323260,0.5629400,-3.7015470,4.6385860);
        skin=mix(vec3(0.0235294,0.0352941,0.0588235),vec3(0.1137255,0.1372549,0.1764706),.44);
        badge=vec4(0.0930000,0.0350000,0.0110000,0.1200000); // redpair
        labelBox=vec4(0.1920000,0.0025000,0.1320000,0.0180000); // xmtrading
        tile=vec4(1589.0000000,2769.0000000,442.0000000,142.0000000);
        ink=vec3(0.9254902,0.9215686,0.9098039);
    }
    if(team==8.){ // VF-26
        curve=vec4(-0.0117250,0.1855970,-2.0922060,2.6819850);
        skin=vec3(0.9137255,0.9098039,0.9019608);
        badge=vec4(0.0660000,0.0380000,0.0090000,0.1200000); // singha
        labelBox=vec4(0.2240000,0.0016000,0.1060000,0.0145000); // orion180
        tile=vec4(1589.0000000,2771.0000000,442.0000000,65.0000000);
        dy=73.0;
    }
    if(team==9.){ // R26
        curve=vec4(-0.0265200,0.4267260,-2.9988320,3.6381040);
        skin=vec3(0.5372549,0.5372549,0.5450980);
        badge=vec4(0.0510000,0.0560000,0.0040000,0.1600000); // revolutr
        labelBox=vec4(0.1890000,0.0010000,0.1040000,0.0220000); // gillette
        tile=vec4(1589.0000000,2758.0000000,442.0000000,74.0000000);
        ink=vec3(0.0549020,0.0549020,0.0705882);
    }
    if(team==10.){ // MAC-26
        curve=vec4(0.0230700,-0.3782270,-0.8888840,2.3099090);
        skin=vec3(0.8784314,0.8823529,0.8862745);
    }
    float rise=delta-arc*(curve.x+arc*(curve.y+arc*(curve.z+arc*curve.w)));
    panel*=smoothstep(-.092,-.050,rise);
    if(team==0.){
        panel*=1.-smoothstep(.67,.91,n.y)*smoothstep(.014,.029,lead)*(1.-smoothstep(.120,.159,z));
        float deck=lead-1.27*z*z;
        float tape=(1.-smoothstep(.111,.134,z))*smoothstep(.0068,.0092,deck)*
                   (1.-smoothstep(.0148,.0172,deck))*smoothstep(.46,.85,n.y);
        skin=mix(skin,vec3(0.0156863,0.7294118,0.6549020),tape);
    }
    if(team==2.)panel*=smoothstep(-.139,-.105,lead);
    if(team==8.)panel*=smoothstep(-.109,-.063,lead);
    if(team==9.){
        panel*=smoothstep(-.41,-.03,tangential);
        float key=(1.-smoothstep(.023,.067,z))*smoothstep(-.070,-.042,delta)*
                  (1.-smoothstep(.012,.040,delta))*exposure;
        skin=mix(skin,vec3(0.0862745,0.0980392,0.1058824),.37*key);
    }
    if(team==10.){
        panel*=smoothstep(-.079,-.045,rise);
        float lip=smoothstep(.029,.077,z)*(1.-smoothstep(-.009,-.006,rise));
        float cut=z-.179*delta;
        float seam=smoothstep(.01762,.01838,cut)*(1.-smoothstep(.01902,.01978,cut))*
                   smoothstep(-.045,-.039,delta)*(1.-smoothstep(.022,.028,delta))*exposure;
        skin=mix(skin,mix(vec3(0.0313725,0.0352941,0.0470588),vec3(0.1215686,0.1254902,0.1450980),.44),lip);
        skin=mix(skin,vec3(0.3372549,0.3411765,0.3529412),.68*seam);
    }
    // The substrate stops at the cut. The die is applied over both
    // pieces. Accumulate premultiplied colour so the lettering survives
    // even when the new substrate has zero coverage (VF-26 centre).
    skin*=panel;
    float outside=exposure*smoothstep(.064,.092,z)*(1.-smoothstep(.09,.13,abs(delta)));
    if(badge.x>0.){
        vec2 st=vec2(.5+p.z/badge.x,.5-(delta+badge.w*(lead+.062)-badge.z)/badge.y);
        float amount=exposure*(1.-smoothstep(-.009,.019,lead));
        if(team==3.){
            st=vec2(.5+face*(arc-badge.w)/badge.x,.5-(rise-badge.z)/badge.y);
            amount=outside;
        }
        if(amount>0.&&rect(st)>0.){
            vec3 pigment=PLATE(vec2(1290.0000000,2756.0000000),vec2(212.0000000,78.0000000),st);
            float coverage=PLATE(vec2(1290.0000000,2844.0000000),vec2(212.0000000,78.0000000),st).r;
            float opacity=amount*coverage;
            skin=amount*pigment+skin*(1.-opacity);
            panel+=opacity*(1.-panel);
        }
    }
    if(tile.z>0.&&outside>0.){
        vec2 st=vec2(.5+face*(arc-labelBox.x)/labelBox.z,.5-(rise-labelBox.y)/labelBox.w);
        if(rect(st)>0.){
            vec3 dye=PLATE(tile.xy,tile.zw,st);
            float mask=dye.r;
            if(dy>0.)mask=PLATE(tile.xy+vec2(0.,dy),tile.zw,st).r;
            else dye=ink*mask;
            float opacity=outside*mask;
            skin=outside*dye+skin*(1.-opacity);
            panel+=opacity*(1.-panel);
        }
    }
    if(team==4.){
        // Driver side of the bow. Develop a second strip over its top.
        float radius=length(vec2(.286-lead,z))-.286;
        float lip=.011+.004*smoothstep(.08,.172,arc)-.017*smoothstep(.192,.317,arc);
        float depth=radius-lip;
        float inward=n.x*(.286-lead)-tangential*z;
        float top=smoothstep(-.16,.31,n.y+1.75*inward);
        float envelope=(1.-smoothstep(.349,.374,arc))*smoothstep(.797,.826,p.y)*top;
        float rim=envelope*(1.-smoothstep(-.0008,.0008,depth));
        float stripe=.00435*(1.-smoothstep(.052,.245,arc));
        float band=envelope*(1.-smoothstep(.217,.241,arc))*(1.-smoothstep(-.0006,.0006,abs(depth)-stripe));
        vec3 paint=vec3(.06275,.08627,.10196);
        vec2 uv=vec2(.5-face*arc/.660,.5-(depth+.018)/.040);
        if(rim>.0&&rect(uv)>.0)paint=mix(paint,vec3(.933,.941,.933),PLATE(vec2(2072.0000000,2984.0000000),vec2(636.0000000,80.0000000),uv).g);
        skin=mix(skin,paint,rim);
        panel+=rim*(1.-panel);
        skin=mix(skin,vec3(.855,1.,.157),band);
        panel+=band*(1.-panel);
    }
    return vec4(min(vec3(1.),skin/max(.000001,panel)),panel);
}
// END FRONT IMPRESSIONS

// The signed bow plate is also used by the white-model library. For the
// painted W17 only, read its existing CrowdStrike tile at the measured arc
// station. Keep the height perpendicular to the curved unrolled centre.
// The front emblem, rear saddle, foot and cockpit-side film stay fixed.
float w17ArcHeight(float s){
    return s*(.019252+s*(-.133073+s*(-2.142053+s*4.198916)));
}
vec3 w17ArcSample(vec3 p){
    float z=abs(p.z);
    if(z<.087||p.y<.749)return p;
    float pole=-.249667;
    float axial=pole-p.x;
    float arc=.286*atan(z,axial);
    if(arc<.089||arc>.381)return p;
    float readAt=.193+(arc-.255)*(.184/.231);
    float theta=readAt/.286;
    float r=length(vec2(axial,z));
    float high=p.y+w17ArcHeight(readAt)-w17ArcHeight(arc)+.0019-.005;
    return vec3(pole-r*cos(theta),high,sign(p.z)*r*sin(theta));
}

float saddleStripe(float deck,float z){
    // Taper the turquoise film where it meets the uncovered carbon tube.
    float halfWidth=.0135-.012*smoothstep(.090,.145,z);
    return stripe(deck,.003,halfWidth)*(1.-smoothstep(.136,.150,z));
}

// BEGIN OUTBOARD IMPRESSIONS
// Generated by forebody_wall_grid.py. The film itself stays in the atlas.
vec4 wingRegister(float team){
    if(team==0.)return vec4(-2.4860000,0.2390000,0.7300000,0.4260000); // W17
    if(team==1.)return vec4(-2.4340000,0.2490000,0.6150000,0.3620000); // SF-26
    if(team==2.)return vec4(-2.3220000,0.2520000,0.7020000,0.3980000); // MCL40
    if(team==3.)return vec4(-2.4060000,0.2510000,0.6550000,0.3850000); // RB22
    if(team==4.)return vec4(-2.4000000,0.2430000,0.6460000,0.3980000); // AMR26
    if(team==5.)return vec4(-2.4530000,0.2270000,0.6120000,0.4210000); // A526
    if(team==6.)return vec4(-2.4280000,0.2470000,0.6560000,0.3450000); // FW48
    if(team==7.)return vec4(-2.4250000,0.2490000,0.6030000,0.3600000); // VCARB-03
    if(team==8.)return vec4(-2.4500000,0.2600000,0.6160000,0.3420000); // VF-26
    if(team==9.)return vec4(-2.4210000,0.2640000,0.6330000,0.4020000); // R26
    return vec4(-2.3100000,0.2710000,0.5200000,0.3600000); // MAC-26
}
vec3 wingPaper(float team){
    if(team==0.)return vec3(0.0627451,0.0666667,0.0862745); // W17
    if(team==1.)return vec3(0.0627451,0.0666667,0.0862745); // SF-26
    if(team==2.)return vec3(1.0000000,0.4000000,0.0000000); // MCL40
    if(team==3.)return vec3(0.0627451,0.0941176,0.1921569); // RB22
    if(team==4.)return vec3(0.0000000,0.3490196,0.3137255); // AMR26
    if(team==5.)return vec3(0.9372549,0.4901961,0.6980392); // A526
    if(team==6.)return vec3(0.0627451,0.0666667,0.0862745); // FW48
    if(team==7.)return vec3(0.9764706,0.9764706,0.9647059); // VCARB-03
    if(team==8.)return vec3(0.9764706,0.9764706,0.9647059); // VF-26
    if(team==9.)return vec3(0.0627451,0.0666667,0.0862745); // R26
    return vec3(0.0627451,0.0666667,0.0862745); // MAC-26
}
vec3 wingTint(float team){
    if(team==0.)return vec3(0.0352941,0.0392157,0.0666667); // W17
    if(team==1.)return vec3(0.0313725,0.0352941,0.0666667); // SF-26
    if(team==2.)return vec3(1.0000000,0.3803922,0.0078431); // MCL40
    if(team==3.)return vec3(0.0549020,0.0980392,0.2745098); // RB22
    if(team==4.)return vec3(0.0000000,0.3176471,0.2627451); // AMR26
    if(team==5.)return vec3(0.9372549,0.4313725,0.6941176); // A526
    if(team==6.)return vec3(0.0431373,0.0431373,0.0627451); // FW48
    if(team==7.)return vec3(0.8941176,0.9098039,0.9568627); // VCARB-03
    if(team==8.)return vec3(0.9372549,0.9215686,0.9215686); // VF-26
    if(team==9.)return vec3(0.0352941,0.0431373,0.0705882); // R26
    return vec3(0.0431373,0.0509804,0.0745098); // MAC-26
}
vec3 shelfTint(float team){
    if(team==2.)return vec3(0.0666667,0.0627451,0.0862745); // MCL40
    if(team==4.)return vec3(0.0274510,0.0862745,0.0862745); // AMR26
    if(team==5.)return vec3(0.0705882,0.0666667,0.1333333); // A526
    if(team==6.)return vec3(0.0470588,0.0627451,0.1058824); // FW48
    if(team==8.)return vec3(0.0666667,0.0705882,0.0980392); // VF-26
    if(team==9.)return vec3(0.0431373,0.0549020,0.0784314); // R26
    if(team==10.)return vec3(0.0627451,0.0745098,0.1019608); // MAC-26
    return vec3(0.0470588,0.0549020,0.0784314);
}
vec2 wingUV(vec3 p,float team){
    vec4 layoutMM=wingRegister(team);
    vec2 d=vec2(sign(p.z),-1.);
    vec2 uv=.5+d*(p.xy-layoutMM.xy)/layoutMM.zw;
    if(team==0.){
        vec4 tag=vec4(-2.5060000,0.2380000,0.8110000,0.4170000);
        float q=1.-smoothstep(0.1970000,0.2030000,p.y);
        uv=mix(uv,.5+d*(p.xy-tag.xy)/tag.zw,q);
    }
    if(team==8.)uv.y=max(.240,uv.y);
    if(team==7.)uv.y-=.039*smoothstep(.586,.67,1.-uv.y);
    return uv;
}
vec3 wingLinear(vec3 ink){
    return vec3(wingLight(ink.r),wingLight(ink.g),wingLight(ink.b));
}
vec3 wingPigment(vec3 p,float team,vec3 ink){
    float contrast=distance(wingLinear(ink),wingLinear(wingPaper(team)));
    vec3 base=mix(wingTint(team),ink,smoothstep(.002,.038,contrast));
    if(team==10.){
        float intensity=wingLight(max(ink.r,max(ink.g,ink.b)));
        base=mix(base,vec3(0.6588235,0.6509804,0.6352941),smoothstep(.013,.043,intensity));
    }
    base=mix(base,vec3(0.0470588,0.0549020,0.0784314),wingEdge(p,team));
    if(team==4.){
        vec2 surround=wingPocket(p);
        base=mix(base,vec3(0.1333333,0.1176471,0.1333333),surround.x);
        base=mix(base,vec3(0.4745098,0.3803922,0.3764706),surround.y);
    }
    return base;
}
// END OUTBOARD IMPRESSIONS
// W17 / finite silver foils
float printedSpoke(vec2 sheet, vec3 patchInfo) {
    vec2 v=sheet-patchInfo.xy;
    float a=abs(v.x), b=v.y;
    float leg=max(-b,.5*b+.8660254*a);
    float sideLeg=.5*a-.8660254*b;
    float crossArm=(-b>.5*b+.8660254*a)?v.x:((v.x<0.)?-sideLeg:sideLeg);
    float edge=leg+4.94*abs(crossArm);
    float shade=.418+.214*smoothstep(-.84,.84,crossArm);
    return shade*(1.-smoothstep(patchInfo.z-1.55,patchInfo.z+1.55,edge));
}
float coverFoil(vec3 p) {
    vec2 sheet=vec2(p.x, .6*abs(p.z)-.8*p.y)*1000.;
    float silver=.0;
    silver=max(silver,printedSpoke(sheet,vec3(844.,-597.,21.)));
    silver=max(silver,printedSpoke(sheet,vec3(939.,-631.,26.)));
    silver=max(silver,printedSpoke(sheet,vec3(1027.,-604.,31.)));
    silver=max(silver,printedSpoke(sheet,vec3(1118.,-555.,37.)));
    silver=max(silver,printedSpoke(sheet,vec3(1212.,-507.,36.)));
    silver=max(silver,printedSpoke(sheet,vec3(1305.,-462.,28.)));
    silver=max(silver,printedSpoke(sheet,vec3(1386.,-457.,14.)));
    silver=max(silver,printedSpoke(sheet,vec3(932.,-550.,33.)));
    silver=max(silver,printedSpoke(sheet,vec3(1024.,-504.,45.)));
    silver=max(silver,printedSpoke(sheet,vec3(1114.,-459.,42.)));
    silver=max(silver,printedSpoke(sheet,vec3(1211.,-412.,36.)));
    silver=max(silver,printedSpoke(sheet,vec3(1306.,-384.,23.)));
    silver=max(silver,printedSpoke(sheet,vec3(919.,-462.,42.)));
    silver=max(silver,printedSpoke(sheet,vec3(1016.,-411.,41.)));
    silver=max(silver,printedSpoke(sheet,vec3(1111.,-374.,40.)));
    silver=max(silver,printedSpoke(sheet,vec3(1172.,-331.,24.)));
    silver=max(silver,printedSpoke(sheet,vec3(908.,-370.,31.)));
    silver=max(silver,printedSpoke(sheet,vec3(1041.,-326.,22.)));
    silver=max(silver,printedSpoke(sheet,vec3(827.,-342.,21.)));
    silver=max(silver,printedSpoke(sheet,vec3(1462.,-473.,24.)));
    return silver;
}
// End W17 / finite silver foils
// RB22 / two interlaced indigo screens. UV follows the rolled shoulder,
// independent of wheelbase offset and opposite-side lettering direction.
float rbScreen(vec2 v,float pitch,float lo,float hi,float soft,float footprint){
    vec2 q=v/pitch;
    float index0=dot(floor(q),vec2(.381966,.618687));
    float key=fract(index0+.1736*floor(index0+1.618));
    vec2 edge=abs(fract(q)-.5);
    float d=edge.x+edge.y-mix(lo,hi,key);
    float aa=clamp(.35*footprint/pitch,soft,.21);
    float shape=1.-smoothstep(-aa,aa,d);
    float average=2.*(lo*lo+lo*hi+hi*hi)/3.;
    return mix(shape,average,smoothstep(.21,.71,footprint/pitch));
}
// Side decal projected on the installed RB22 shoulder. The original die is
// 1008 x 137 mm at 13 degrees, on the common plate. Solve the inverse map
// of the new 1008 x 132 mm transfer at 12.7 degrees, in chassis metres.
// Remap only the print's neighbourhood. Mirroring is handled by the atlas.
vec2 rbSideFilm(vec3 p){
    vec2 d=p.xy-vec2(.175,.388);
    vec2 q=vec2(dot(d,vec2(-.975534544,.219846204)),
                dot(d,vec2(.219846204,.975534544)));
    float film=(1.-smoothstep(.511,.551,abs(q.x)))*
               (1.-smoothstep(.077,.101,abs(q.y)))*smoothstep(.312,.322,abs(p.z));
    q.y*=.137/.132;
    vec2 xy=vec2(.167,.385)+vec2(dot(q,vec2(-.974370065,.224951054)),
                                  dot(q,vec2(.224951054,.974370065)));
    return mix(p.xy,xy,film);
}

vec3 rbShoulder(vec3 p,vec3 n,vec3 coat,float footprint,TEX_ARG){
    float x=p.x,h=p.y,z=abs(p.z);
    float rail=z+x*(.091+.177*x);
    float crest=.631+x*(-.179-.178*x)-.076*(1.-smoothstep(-.485,-.157,x));
    float fall=smoothstep(.55,.635,rail)*max(0.,crest-h);
    float run=z+x*(.122+.101*x)+fall;
    vec2 st=vec2(.993*x-.118*run+.119,.118*x+.993*run+.021);
    float pattern=max(rbScreen(st,.085,.115,.415,.033,footprint),
                      .764*rbScreen(st+.02125,.0425,.066,.265,.053,footprint));
    float band=smoothstep(-.645,-.559,x)*(1.-smoothstep(.810,.896,x))*
               smoothstep(.323,.373,z)*smoothstep(.362,.411,h)*
               smoothstep(.453,.535,h+x*(.188+.219*x))*smoothstep(.115,.537,n.y);
    vec2 ink=mix(coat.rb/12.92,pow((max(coat.rb,vec2(.0))+.055)/1.055,vec2(2.4)),step(vec2(.04045),coat.rb));
    float blue=(1.-smoothstep(.023,.075,ink.x))*smoothstep(.011,.033,ink.y-ink.x);
    vec3 deep=mix(vec3(25.,46.,116.),vec3(11.,22.,67.),pattern)/255.;
    vec3 result=mix(coat,deep,band*blue);
    vec2 uv=vec2(.5+sign(p.z)*(x+.419)/.246,.5+(z-.395)/.044);
    if(h>.555&&rect(uv)>0.){
        float coverage=PLATE(vec2(817.,2769.),vec2(442.,142.),uv).r;
        coverage=smoothstep(.06,.95,coverage)*smoothstep(.555,.585,h);
        result=mix(result,vec3(241.,240.,236.)/255.,coverage);
    }
    return result;
}

// Exterior coating zones measured on the assembled panels. Chassis axes
// are longitudinal, height and half span. All feather widths are in metres.
float rollEdge(float x,float a,float b,float f){
    return smoothstep(a-f,a+f,x)*(1.-smoothstep(b-f,b+f,x));
}
vec2 collarFilms(vec3 p,float team){
    float x=p.x,y=p.y,z=abs(p.z);
    if(team==6.){
        float plate=rollEdge(x,.049,.377,.022)*rollEdge(y,.671,.812,.010)*(1.-smoothstep(.145,.192,z));
        return vec2(.986*plate,0.);
    }
    if(team==4.){
        float h=y-.828;
        float run=x-(.0257+.146*h);
        float lip=rollEdge(y,.814,1.018,.004)*(1.-smoothstep(.113,.133,z));
        float mouth=lip*(1.-smoothstep(.043,.051,run));
        float seat=rollEdge(x,.023,.316,.024)*rollEdge(y,.671,.831,.018)*(1.-smoothstep(.118,.166,z));
        float endLine=1.-smoothstep(-.0018,.0018,run-(.013+.115*h));
        float film=lip*endLine*smoothstep(.002,.005,run)*smoothstep(.824,.851,y);
        return vec2(.975*max(mouth,seat),film);
    }
    return vec2(0.);
}
float satinCheek(vec3 p){
    return rollEdge(p.x,-.589,-.131,.010)*rollEdge(p.y,.771,.922,.016)*rollEdge(abs(p.z),.086,.323,.017);
}
float onIntakePlate(vec3 p,vec3 n){
    return rollEdge(abs(p.z),.153,.187,.001)*smoothstep(.72,.89,n.z*sign(p.z));
}

float amrDeck(vec3 p){
    float x=p.x,y=p.y;
    float gap=x-(.0387+.261*(y-.828));
    float edge=y-(.835+.142*(x-.33));
    float trail=x-(.560+.990*(y-.866));
    return smoothstep(-.0012,.0017,gap)*smoothstep(-.0011,.0011,edge)
           *(1.-smoothstep(-.002,.002,trail))*(1.-smoothstep(.229,.252,abs(p.z)));
}
// BEGIN AMR26 FLANK MARK
// Generated by forebody_roll_paint.py from the Circuit alpha mask.
vec2 amrStroke(vec2 p,vec2 a,vec2 b,vec2 state){
    vec2 e=b-a,q=p-a;
    vec2 d=q-e*clamp(dot(q,e)/dot(e,e),0.,1.);
    bool crossed=(a.y>p.y)!=(b.y>p.y);
    bool behind=(e.y*q.x-e.x*q.y)*e.y<0.;
    return vec2(min(state.x,dot(d,d)),crossed&&behind?-state.y:state.y);
}
float amrFeline(vec2 p){
    vec2 d=vec2(40000.,1.);
    d=amrStroke(p,vec2(142.1,129.5),vec2(137.6,129.5),d);
    d=amrStroke(p,vec2(137.6,129.5),vec2(133.3,125.5),d);
    d=amrStroke(p,vec2(133.3,125.5),vec2(131.2,109.5),d);
    d=amrStroke(p,vec2(131.2,109.5),vec2(111.3,87.5),d);
    d=amrStroke(p,vec2(111.3,87.5),vec2(100.2,66.5),d);
    d=amrStroke(p,vec2(100.2,66.5),vec2(103.5,62.9),d);
    d=amrStroke(p,vec2(103.5,62.9),vec2(66.5,58.7),d);
    d=amrStroke(p,vec2(66.5,58.7),vec2(44.5,42.2),d);
    d=amrStroke(p,vec2(44.5,42.2),vec2(36.5,47.1),d);
    d=amrStroke(p,vec2(36.5,47.1),vec2(28.5,46.8),d);
    d=amrStroke(p,vec2(28.5,46.8),vec2(11.5,40.6),d);
    d=amrStroke(p,vec2(11.5,40.6),vec2(8.5,45.7),d);
    d=amrStroke(p,vec2(8.5,45.7),vec2(2.5,43.8),d);
    d=amrStroke(p,vec2(2.5,43.8),vec2(0.8,39.5),d);
    d=amrStroke(p,vec2(0.8,39.5),vec2(3.5,34.4),d);
    d=amrStroke(p,vec2(3.5,34.4),vec2(21.9,31.5),d);
    d=amrStroke(p,vec2(21.9,31.5),vec2(20.5,26.1),d);
    d=amrStroke(p,vec2(20.5,26.1),vec2(11.5,25.9),d);
    d=amrStroke(p,vec2(11.5,25.9),vec2(3.0,18.5),d);
    d=amrStroke(p,vec2(3.0,18.5),vec2(15.5,0.8),d);
    d=amrStroke(p,vec2(15.5,0.8),vec2(19.5,4.2),d);
    d=amrStroke(p,vec2(19.5,4.2),vec2(24.5,1.1),d);
    d=amrStroke(p,vec2(24.5,1.1),vec2(27.5,6.1),d);
    d=amrStroke(p,vec2(27.5,6.1),vec2(51.5,15.1),d);
    d=amrStroke(p,vec2(51.5,15.1),vec2(93.5,46.8),d);
    d=amrStroke(p,vec2(93.5,46.8),vec2(113.5,52.2),d);
    d=amrStroke(p,vec2(113.5,52.2),vec2(121.5,49.7),d);
    d=amrStroke(p,vec2(121.5,49.7),vec2(129.9,41.5),d);
    d=amrStroke(p,vec2(129.9,41.5),vec2(148.5,8.2),d);
    d=amrStroke(p,vec2(148.5,8.2),vec2(158.5,1.1),d);
    d=amrStroke(p,vec2(158.5,1.1),vec2(165.5,1.7),d);
    d=amrStroke(p,vec2(165.5,1.7),vec2(166.8,6.5),d);
    d=amrStroke(p,vec2(166.8,6.5),vec2(164.6,11.5),d);
    d=amrStroke(p,vec2(164.6,11.5),vec2(145.3,24.5),d);
    d=amrStroke(p,vec2(145.3,24.5),vec2(132.9,48.5),d);
    d=amrStroke(p,vec2(132.9,48.5),vec2(122.8,58.5),d);
    d=amrStroke(p,vec2(122.8,58.5),vec2(127.8,70.5),d);
    d=amrStroke(p,vec2(127.8,70.5),vec2(130.2,94.5),d);
    d=amrStroke(p,vec2(130.2,94.5),vec2(139.0,104.5),d);
    d=amrStroke(p,vec2(139.0,104.5),vec2(143.1,117.5),d);
    d=amrStroke(p,vec2(143.1,117.5),vec2(142.1,129.5),d);
    return 1.-smoothstep(-1.6,1.6,sqrt(d.x)*d.y);
}
// END AMR26 FLANK MARK

// VCARB-03 ring 17. Millimetres, measured at the 72 points on the fold.
// Solve the two nearly horizontal ends as height over width. The sides
// taper independently, including the change of slope under the crown.
float foldCurve(float t,float a,float b,float c,float d){
    return mix(a,b,t)+t*(1.-t)*(c+d*t);
}
bool yellowReturn(float y,float z){
    float u=y*1000.,v=z*1000.;
    if(u<852.349){
        if(v>110.653)return false;
        if(v<89.141)return u>=foldCurve(v/89.141,846.384,848.293,-1.349,-2.379);
        return u>=foldCurve((v-89.141)/21.512,848.293,852.349,-1.958,-1.490);
    }
    if(u<861.9727)return v<=foldCurve((u-852.3493)/9.6235,110.6525,125.1265,10.9947,-5.1706);
    if(u<882.6254)return v<=foldCurve((u-861.9727)/20.6527,125.1265,133.4831,7.9785,-6.4855);
    if(u<946.7543)return v<=foldCurve((u-882.6254)/64.1288,133.4831,148.3331,2.4010,1.2791);
    if(u<971.8351)return v<=foldCurve((u-946.7543)/25.0809,148.3331,149.2649,2.4303,4.6106);
    if(u<984.9985)return v<=foldCurve((u-971.8351)/13.1634,149.2649,141.5596,4.0042,0.5505);
    if(v>141.5596)return false;
    if(v>124.6095)return u<=foldCurve((141.5596-v)/16.9501,984.9985,993.2349,9.4908,-4.0213);
    if(v>92.6459)return u<=foldCurve((124.6095-v)/31.9636,993.2349,994.4461,3.1097,-3.4146);
    return u<=foldCurve((92.6459-v)/92.6459,994.4461,995.0642,0.5310,0.0611);
}

// Only the outer band. The black rolled margin is selected first.
// Some faces of the bridge project into the same elevation. Below its
// upper tangent distinguish the underside of the sleeve by its normal.
bool fwCollar(vec3 p,vec3 n) {
    return p.x>.044&&p.x<.264&&p.y>.794&&p.y<1.&&abs(p.z)<.159&&
           (p.y>.832||abs(p.z)>.048||n.y<-.865);
}
float fwDeposit(vec3 p) {
    float run=p.x+.156*(p.y-.907);
    return smoothstep(.082,.095,run)*(1.-smoothstep(.248,.253,p.x))*smoothstep(.810,.831,p.y);
}
vec3 fwCopper(vec3 p,float detail) {
    float wave=.5+.5*cos(p.x*433.323125);
    float grain=mix(.3125,wave*wave*wave,detail);
    vec3 metal=mix(vec3(.737255,.482353,.286275),vec3(.517647,.262745,.145098),grain);
    return mix(vec3(.05098,.06667,.09804),metal,fwDeposit(p));
}
vec3 sfOuter(vec3 p,vec3 substrate) {
    if(abs(p.x-.352)>=.045||abs(p.y-.975)>=.006||abs(abs(p.z)-.1725)>=.0025)return substrate;
    if(p.x<.337)return vec3(.0,.572549,.274510);
    if(p.x<.367)return vec3(.956863,.960784,.941176);
    return vec3(.807843,.168627,.215686);
}

// BEGIN COVER REGISTRATION
// Preserve the thin fin on both banks. The caller provides elevation
// and the measured allowance at the join with the rounded cowling.
vec3 bankTransfer(vec3 p,vec3 coat,vec4 die,float rake,vec4 plate,bool colour,TEX_ARG){
    float span=abs(p.z);
    if(span<.003)return coat;
    float run=p.x-die.x;
    float s=p.y;
    vec2 uv=vec2(run,s-die.y+rake*run)/die.zw;
    if(rect(uv+.5)<.5)return coat;
    vec2 pos=vec2(1901.5,815.)-(plate.xy+uv*plate.zw)*730.;
    if(p.z>0.)pos.x=4096.-pos.x;
    vec3 stamp=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),pos/vec2(4096.,832.));
    float edge=smoothstep(.003,.007,span);
    if(colour){
        // Keep the four points. Papaya directly outside the mark also
        // passes a saturation test at the corner of the packed atlas.
        edge*=1.-smoothstep(.527,.548,abs(uv.x)+abs(uv.y));
        float vivid=max(stamp.r,max(stamp.g,stamp.b))-min(stamp.r,min(stamp.g,stamp.b));
        return mix(coat,stamp,edge*smoothstep(.024,.19,vivid));
    }
    float light=min(stamp.r,stamp.g);
    return mix(coat,vec3(.97647,.97647,.96471),edge*smoothstep(.103,.947,light));
}

vec3 bankPrint(vec3 p,float team,vec3 coat,TEX_ARG){
    float x=p.x,y=p.y;
    if(x<.148||x>1.36||y<.553||y>1.016)return coat;
    float span=abs(p.z);
    // The mobile fin and its coarser fillet share fewer rings. Limit
    // the displacement on this transition so individual strokes do
    // not bend sharply at triangle boundaries. Preserve the die centre.
    float shoulder=clamp(span,.090,.220);
    vec3 chart=vec3(x,y-.10*span,p.z);
    if(team==2.){
        float whiteInk=smoothstep(.094,.140,min(coat.g,coat.b));
        if(x>.156&&x<.485&&y>.911&&y<.996)
            coat=mix(coat,vec3(.06667,.07451,.09020),whiteInk);
        if(x>.587&&x<1.057&&y>.695&&y<.828)
            coat=mix(coat,vec3(.07451,.07451,.08627),whiteInk);
        if(x>1.078&&x<1.227&&y>.681&&y<.827){
            float edge=y-.697-.33835*(x-1.186);
            coat=mix(coat,vec3(.07451,.07451,.08627),smoothstep(-.001,.002,edge));
        }
        // The star comes first on either bank. Keep both glyph sets upright.
        float ahead=p.z>0.?1.:0.;
        chart.x-=.033*(shoulder-.155);
        chart.y+=.045*(span-.130);
        coat=bankTransfer(chart,coat,vec4(.806+.157*ahead,.750,.399,.108),-.035,
                          vec4(.822,.765,.448,.098),false,TEX_PASS); // geminiword
        coat=bankTransfer(chart,coat,vec4(1.119-.469*ahead,.746,.157,.135),-.035,
                          vec4(1.153,.755,.128,.118),true,TEX_PASS); // gemini
        // The intake uses just the type, excluding the circular device.
        vec3 intake=vec3(x,.85*y-.527*span,p.z);
        if(span>.024)coat=bankTransfer(intake,coat,vec4(.351,.751,.317,.095),-.006,
                          vec4(.27131+.09938*ahead,.954,.21362,.065),false,TEX_PASS); // allwyn
    }else if(team==5.){
        if(x>.540&&x<1.055&&y>.718&&y<.895){
            float paper=smoothstep(.070,.105,coat.r)*smoothstep(.531,.601,coat.b);
            coat=mix(coat,vec3(.04706,.25882,.60392),paper);
        }
        chart.x+=.033*(shoulder-.155);
        coat=bankTransfer(chart,coat,vec4(.767,.809,.493,.179),-.035,
                          vec4(.798,.806,.492,.151),false,TEX_PASS); // eni
    }else if(team==6.){
        if((x>.526&&x<1.345&&y>.643&&y<.742)||(x>.815&&x<1.026&&y>.739&&y<.900)||
           (x>.515&&x<.840&&y>.719&&y<.779)){
            float hi=.869-min(0.,x-.907)*.09574-max(0.,x-.907)*.31759;
            float lo=.802-min(0.,x-.848)*.05837-max(0.,x-.848)*.36383;
            float band=smoothstep(-.001,.001,hi-y)*smoothstep(-.001,.001,y-lo);
            float sill=.616+.07623*(x-.783)-y;
            vec3 blue=mix(vec3(.08627,.27059,.85098),vec3(.03529,.43529,.79216),smoothstep(-.001,.001,sill));
            vec3 stock=mix(blue,vec3(.06275,.43137,.87059),band);
            coat=mix(coat,stock,smoothstep(.098,.141,coat.r));
        }
        chart.x-=.039*(shoulder-.155);
        chart.y+=.075*smoothstep(1.025,1.203,x)*(shoulder-.090);
        coat=bankTransfer(chart,coat,vec4(.904,.674,.768,.090),-.025,
                          vec4(.937,.694,.794,.086),false,TEX_PASS); // atlword
        coat=bankTransfer(chart,coat,vec4(.891,.805,.198,.132),-.027,
                          vec4(.919,.818,.191,.145),false,TEX_PASS); // atlassian
    }
    return coat;
}
// END COVER REGISTRATION

// Begin forebody_deck.py
float podStrip(float q,float a,float b,float w){
    return smoothstep(a-w,a+w,q)*(1.-smoothstep(b-w,b+w,q));
}
vec3 returnPrint(vec3 p,float team,float mat,vec3 ink,TEX_ARG){
    if(p.x<-.7||p.x>1.56||p.y<.14||p.y>.98)return ink;
    bool pod=mat==2.;
    float x=p.x,h=p.y,y=-p.z;
    // Parts hidden by the cockpit in side elevation also carry the plate.
    // A second transfer must not flash through the gap under the halo.
    if(mat==3.&&abs(y)>.17&&abs(y)<.251&&x>-.127&&x<.205&&h>.598&&h<.703){
        if(team==1.&&h>.621&&x>-.091&&x<.087&&ink.r<.56)ink=vec3(.96,.96,.949);
        if(team==2.&&h>.607&&x>-.024&&x<.174&&ink.r<.44)ink=vec3(1.,.40,.0);
        if(team==4.&&h>.642&&ink.r>.324)ink=vec3(.0,.349,.314);
        if(team==7.&&h>.606&&ink.g>ink.r+.3)ink=vec3(.96,.96,.949);
    }
    if(team==1.&&pod){ // SF-26
        // White rail
        vec3 pod0=mix(ink,vec3(0.9607843,0.9607843,0.9490196),
            podStrip(x,(-0.095),0.446,0.003)*podStrip(h,0.615,0.719,0.002)*max((1.-smoothstep(0.206,0.217,abs(y))),podStrip(abs(y),0.4,0.707,0.005))*(1.-smoothstep(0.8322836,0.9211914,ink.r)));
        return pod0;
    }
    if(team==2.&&pod){ // MCL40
        // Cisco / intake
        vec3 pod0=mix(ink,vec3(1.0,0.4,0.0),
            podStrip(x,(-0.025),0.181,0.003)*podStrip(h,0.603,0.704,0.002)*max((1.-smoothstep(0.206,0.217,abs(y))),podStrip(abs(y),0.399,0.697,0.005))*(1.-smoothstep(0.8488706,0.9452769,ink.r)));
        // Mastercard / channel
        vec3 pod1=mix(pod0,vec3(0.0745098,0.0745098,0.0862745),
            podStrip(x,0.281,0.578,0.003)*podStrip(h,0.277,0.419,0.002)*(1.-smoothstep((-0.009),0.009,(abs(y)-(((-0.168)*x+(-0.085))*x+0.594))))*smoothstep(0.0932018,0.2503093,ink.r));
        // OKX / channel
        vec3 pod2=mix(pod1,vec3(0.0745098,0.0745098,0.0862745),
            podStrip(x,(-0.082),0.226,0.003)*podStrip(h,0.38,0.495,0.002)*(1.-smoothstep((-0.009),0.009,(abs(y)-(((-0.168)*x+(-0.085))*x+0.594))))*smoothstep(0.2624418,0.4467238,ink.b));
        // Dell / return
        vec3 pod3=mix(pod2,vec3(1.0,0.4,0.0),
            podStrip(x,1.095,1.353,0.003)*podStrip(h,0.516,0.638,0.002)*(1.-smoothstep(0.8266571,0.9162736,ink.r)));
        return pod3;
    }
    if(team==4.&&pod){
        // Aramco / green return
        vec3 pod0=mix(ink,vec3(0.0,0.3490196,0.3137255),
            podStrip(x,(-0.125),0.104,0.003)*podStrip(h,0.533,0.628,0.002)*podStrip(abs(y),0.391,0.54,0.006)*smoothstep(0.1120749,0.2320942,ink.r));
        // Aramco / spot keyline
        vec3 pod1=mix(pod0,vec3(0.0,0.3490196,0.3137255),
            podStrip(x,(-0.072),0.005,0.003)*podStrip(h,0.56,0.611,0.002)*podStrip(abs(y),0.402,0.464,0.004));
        return pod1;
    }
    if(team==4.&&(mat==3.||mat==13.)){ // AMR26
        // Spine / green
        vec3 pod0=mix(ink,vec3(0.0,0.3490196,0.3137255),
            podStrip(x,0.969,1.416,0.003)*podStrip(h,0.766,0.821,0.002));
        vec3 inked=pod0;
        vec2 q=p.xy-vec2(1.217,0.802);
        q.y-=0.0*q.x;
        q/=vec2(0.401,0.037);
        float mask=(1.-smoothstep(0.024,0.039,abs(y)));
        if(mask<.0001||max(abs(q.x),abs(q.y))>.526)return inked;
        vec2 origin=vec2(1.194,0.794)+q*vec2(0.423,0.039);
        origin.y+=0.0*q.x;
        vec2 pt=vec2(1901.5,815.)-origin*730.;
        if(p.z>0.)pt.x=4096.-pt.x;
        vec3 paper=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),pt/vec2(4096.,832.));
        // aston
        return mix(inked,vec3(.9765,.9765,.9647),mask*smoothstep(.064,.954,paper.r));
    }
    if(team==5.&&(pod||(mat==3.&&h<.482))){ // A526
        // Alpine / piping
        vec3 pod0=mix(vec3(0.0627451,0.3372549,0.7411765),vec3(0.0627451,0.0862745,0.1882353),
            smoothstep((-0.001),0.001,(h-min(max(((-0.02935)*(x-0.505)+0.469),((-0.16849)*(x-0.505)+0.469)),((-0.12167)*(x-0.698)+0.449))))*(1.-smoothstep((-0.001),0.001,(h-max(max(((-0.02935)*(x-0.505)+0.469),((-0.16849)*(x-0.505)+0.469)),((-0.12167)*(x-0.698)+0.449))))));
        // BWT / return
        vec3 pod1=mix(ink,pod0,
            podStrip(x,0.049,0.824,0.003)*podStrip(h,0.208,0.477,0.002));
        vec3 inked=pod1;
        vec2 q=p.xy-vec2(0.382,0.35);
        q.y-=0.0*q.x;
        q/=vec2(0.745,0.22);
        float mask=smoothstep((-0.007),0.007,(abs(y)-(((-0.312)*x+0.158)*x+0.565)));
        if(mask<.0001||max(abs(q.x),abs(q.y))>.526)return inked;
        vec2 origin=vec2(0.441,0.345)+q*vec2(0.751,0.239);
        origin.y+=0.0*q.x;
        vec2 pt=vec2(1901.5,815.)-origin*730.;
        if(p.z>0.)pt.x=4096.-pt.x;
        vec3 paper=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),pt/vec2(4096.,832.));
        // bwt
        float letters=smoothstep(.17,.43,paper.r)*(1.-smoothstep(.497,.500,abs(q.x)));
        float rim=(1.-smoothstep(.236,.298,paper.b))*(1.-smoothstep(.510,.514,abs(q.x)));
        inked=mix(inked,vec3(.07059,.09020,.20392),mask*rim);
        return mix(inked,vec3(.93725,.49020,.69804),mask*letters);
    }
    if(team==6.&&(pod||mat==3.)){ // FW48
        // Williams / wedge
        vec3 pod0=mix(vec3(0.9607843,0.9607843,0.9490196),vec3(0.0431373,0.0627451,0.0862745),
            smoothstep((-0.001),0.001,(h-min(((-0.43307)*(x-1.14)+0.394),((-0.95)*(x-1.14)+0.394)))));
        // Gulf / return
        vec3 pod1=mix(ink,pod0,
            (1.-smoothstep(0.0086,0.0096,((x-1.168)*(x-1.168)+(h-0.446)*(h-0.446)))));
        vec3 inked=pod1;
        vec2 q=p.xy-vec2(1.18,0.478);
        q.y-=0.0*q.x;
        q/=vec2(0.176,0.162);
        float mask=(1.-smoothstep(0.262,0.285,abs(y)));
        if(mask<.0001||max(abs(q.x),abs(q.y))>.526)return inked;
        vec2 origin=vec2(1.168,0.446)+q*vec2(0.184,0.173);
        origin.y+=0.0*q.x;
        vec2 pt=vec2(1901.5,815.)-origin*730.;
        if(p.z>0.)pt.x=4096.-pt.x;
        vec3 paper=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),pt/vec2(4096.,832.));
        // gulf
        vec2 curve=abs(q)*vec2(1.075,1.);
        float disc=1.-smoothstep(.489,.503,length(curve));
        float bar=1.-smoothstep(.128,.140,abs(q.y));
        return mix(inked,paper,mask*max(disc,bar));
    }
    if(team==7.&&(pod||mat==3.)){ // VCARB-03
        // Cash App / intake
        vec3 pod0=mix(ink,vec3(0.9607843,0.9607843,0.9490196),
            (pod?1.:0.)*podStrip(x,(-0.128),0.289,0.003)*podStrip(h,0.598,0.708,0.002)*podStrip(abs(y),0.397,0.7,0.006));
        // Ford / return
        vec3 pod1=mix(pod0,vec3(0.0313725,0.0784314,0.1764706),
            podStrip(x,0.874,1.175,0.003)*podStrip((0.06993*x+h),0.411,0.569,0.002)*smoothstep(0.0823603,0.1381699,ink.g));
        vec3 inked=pod1;
        vec2 q=p.xy-vec2(1.044,0.466);
        q.y-=(-0.06993)*q.x;
        q/=vec2(0.268,0.133);
        float mask=(1.-smoothstep(0.31,0.327,abs(y)));
        if(mask<.0001||max(abs(q.x),abs(q.y))>.526)return inked;
        vec2 origin=vec2(1.025,0.418)+q*vec2(0.278,0.138);
        origin.y+=(-0.0194405)*q.x;
        vec2 pt=vec2(1901.5,815.)-origin*730.;
        if(p.z>0.)pt.x=4096.-pt.x;
        vec3 paper=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),pt/vec2(4096.,832.));
        // fordfull
        vec2 d=(q-vec2(0.,.153))/vec2(.464,.349);
        float rr=dot(d,d);
        float field=1.-smoothstep(.981,1.028,rr);
        inked=mix(inked,vec3(.08627,.18039,.40784),field*mask);
        float white=smoothstep(.11,.96,paper.g);
        float stem=(1.-smoothstep(.76,.81,rr))*(1.-white);
        float rule=field*smoothstep(.892,.941,rr);
        float racing=white*(1.-smoothstep(-.286,-.255,q.y));
        return mix(inked,vec3(.9765,.9765,.9647),mask*(stem+rule+racing));
    }
    if(team==8.&&(pod||(mat==3.&&abs(y)<.39&&h<.56))){ // VF-26
        // HAAS / channel
        vec3 pod0=mix(ink,vec3(0.9490196,0.9490196,0.945098),
            podStrip(x,(-0.312),0.907,0.003)*podStrip((0.19982*x+h),0.321,0.594,0.002)*(1.-smoothstep((-0.009),0.009,(abs(y)-(((-0.153)*x+(-0.018))*x+0.606))))*(1.-smoothstep(0.616379,0.7445036,ink.r)));
        return pod0;
    }
    if(team==9.&&(pod||(mat==3.&&abs(y)<.39&&h<.56))){ // R26
        // Revolut / titanium
        vec3 pod0=mix(ink,vec3(0.6980392,0.7019608,0.7137255),
            podStrip(x,(-0.225),0.431,0.003)*podStrip(h,0.384,0.559,0.002)*(1.-smoothstep((-0.009),0.009,(abs(y)-(((-0.352)*x+0.187)*x+0.55))))*(1.-smoothstep(0.5137611,0.6180314,ink.r)));
        return pod0;
    }
    if(team==10.&&pod){ // MAC-26
        // Opposite titanium
        vec3 pod0=mix(vec3(0.2745098,0.2784314,0.2901961),vec3(0.6313725,0.6431373,0.6862745),
            smoothstep((-0.001),0.001,y));
        // TWG / return
        vec3 pod1=mix(ink,pod0,
            podStrip(x,(-0.169),0.673,0.003)*podStrip((0.3839*x+h),0.358,0.588,0.002)*(1.-smoothstep((-0.009),0.009,(abs(y)-(((-0.126)*x+(-0.118))*x+0.605))))*smoothstep(0.207,0.232,h)*(1.0-podStrip((h-max(min(((-0.2146119)*(x-0.023)+0.566),((-0.3137255)*(x-0.023)+0.566)),((-0.2462006)*(x-0.278)+0.486))),(-0.0026),0.0026,0.00076)));
        return pod1;
    }
    return ink;
}
vec3 letterPrint(vec3 p,float team,float mat,vec3 ink,TEX_ARG){
    float x=p.x,h=p.y,y=-p.z;
    if(h<.59||h>1.05)return ink;
    if(team==8.&&(mat==3.||mat==13.)){ // VF-26
        float clean=podStrip(x,0.562,1.568,0.003)*podStrip((0.205*x+h),0.864,1.144,0.002)*smoothstep((-0.001),0.001,(h-((-0.042)*max(0.0,(x-1.28))+0.624)))*(1.-smoothstep(0.29,0.31,abs(y)));
        if(clean<.0001)return ink;
        float level=((-0.205)*max(0.0,(x-1.251))*(1.-smoothstep(0.974,1.111,(0.205*x+h)))+(0.205*x+h));
        vec3 pigment=vec3(0.9490196,0.9490196,0.945098);
        { // R
            vec2 q=vec2((sign(y)*(x-1.089)+0.214)*1.7331023,((-0.097)*(1.-smoothstep((-0.197),0.025,(sign(y)*(x-1.089)+0.214)*1.7331023))*(1.-smoothstep((-0.438),0.035,(level-1.002)*4.6728972))+(level-1.002)*4.6728972));
            vec2 donor=vec2(0.818,0.854)+q*vec2(0.492,0.212);
            donor.y-=0.1009931*q.x;
            vec2 st=(vec2(1901.5,815.)-730.*donor)/vec2(4096.,832.);
            float green=PLATE(vec2(0.),vec2(4096.,832.),st).g;
            float gate=smoothstep(-1.044,-1.037,-donor.x)*podStrip(q.y,-.49,.49,.009);
            gate*=smoothstep(.618,.622,donor.y);
            gate*=podStrip(q.x,-.48,.48,.009);
            pigment=mix(pigment,vec3(0.8117647,0.0039216,0.1568627),gate*(1.-smoothstep(.11,.92,green)));
        }
        { // G
            vec2 q=vec2(((-0.241)*(1.-smoothstep((-0.249),0.102,(sign(y)*(x-1.089)+(-0.181))*1.5267176))*(1.-smoothstep((-0.542),0.044,(level-0.986)*4.784689))+(sign(y)*(x-1.089)+(-0.181))*1.5267176),(0.145*smoothstep((-0.493),(-0.365),(level-0.986)*4.784689)*(1.-smoothstep((-0.367),(-0.061),(level-0.986)*4.784689))+(level-0.986)*4.784689));
            vec2 donor=vec2(1.285,0.757)+q*vec2(0.512,0.212);
            donor.y-=0.1050985*q.x;
            vec2 st=(vec2(1901.5,815.)-730.*donor)/vec2(4096.,832.);
            float green=PLATE(vec2(0.),vec2(4096.,832.),st).g;
            float gate=smoothstep(1.047,1.054,donor.x)*podStrip(q.y,-.49,.49,.009);
            gate*=smoothstep(.618,.622,donor.y);
            gate*=podStrip(q.x,-.48,.48,.009);
            pigment=mix(pigment,vec3(0.0470588,0.0470588,0.0627451),gate*(1.-smoothstep(.11,.92,green)));
        }
        return mix(ink,pigment,clean);
    }
    if(team==1.&&mat==3.){ // SF-26
        float clean=(podStrip(x,0.201,0.446,0.003)*podStrip(h,0.619,0.708,0.002)+podStrip(x,(-0.096),0.142,0.003)*podStrip(h,0.625,0.696,0.002))*podStrip(abs(y),0.222,0.403,0.005);
        if(clean<.0001)return ink;
        float level=h;
        vec3 pigment=vec3(0.9607843,0.9607843,0.9490196);
        { // ibm
            vec2 q=vec2((sign(y)*(x-0.326)+0.0)*4.8543689,(level-0.662)*11.9047619);
            vec2 donor=vec2(0.333,0.678)+q*vec2(0.176,0.064);
            vec2 st=(vec2(1901.5,815.)-730.*donor)/vec2(4096.,832.);
            float green=PLATE(vec2(0.),vec2(4096.,832.),st).g;
            float gate=podStrip(q.y,-.49,.49,.009)*smoothstep(.283,.291,abs(y));
            gate*=podStrip(q.x,-.48,.48,.009);
            pigment=mix(pigment,vec3(0.0941176,0.2470588,0.5137255),gate*(1.-smoothstep(.11,.92,green)));
        }
        { // zyn
            vec2 q=vec2((sign(y)*(x-0.02)+0.0)*5.9171598,(level-0.663)*16.6666667);
            vec2 donor=vec2(0.002,0.659)+q*vec2(0.148,0.051);
            vec2 st=(vec2(1901.5,815.)-730.*donor)/vec2(4096.,832.);
            float green=PLATE(vec2(0.),vec2(4096.,832.),st).g;
            float gate=podStrip(q.y,-.49,.49,.009)*smoothstep(.283,.291,abs(y));
            gate*=podStrip(q.x,-.48,.48,.009);
            pigment=mix(pigment,vec3(0.0901961,0.0901961,0.1058824),gate*(1.-smoothstep(.11,.92,green)));
        }
        return mix(ink,pigment,clean);
    }
    return ink;
}
// End forebody_deck.py

vec3 circuitInk(vec3 p,vec3 n,float mat,float team,float dx,bool race,
                vec3 base,vec3 second,vec3 trim,TEX_ARG) {
    vec3 carbon=vec3(.055,.059,.067);
    float side=sign(p.z);
    float x=p.x,y=p.y,z=abs(p.z);
    vec4 stations=circuitStations(team);
    if(race&&seatBed(p,mat))return carbon;
    if(race&&podLiner(p,n,mat,team)){
        if(team==0.)return second;
        if(team==3.)return returnTint(team);
        if(team==10.&&p.z<0.)return second;
        return base;
    }
    // Rolled air intake. Exclude the pedestal and the driver's mirror.
    // Read the fold in chassis axes. A526 and FW48 curve away from the
    // mean plane, while the VCARB fold has two x values near its crown.
    if(race&&(mat==3.||mat==4.)&&x>.022&&x<.198&&z<.182&&y>.788&&y<1.012){
        vec3 cut=team==1.?vec3(.14668,.1741,.842):
                 team==2.?vec3(.16934,.16666,.833):
                 team==3.?vec3(.05060,.1562,.817):
                 team==5.?vec3(.126898,0.,.789):
                 team==6.?vec3(.067898,0.,.821):
                 team==8.?vec3(.10536,.1518,.807):vec3(0.);
        if(team==7.&&x<.129&&y>.807){
            if(mat==4.||yellowReturn(y,z))return vec3(1.,.737,.024);
        }
        if(team==5.||team==6.){
            float h=team==5.?(y-.87817)/.08869:(y-.90706)/.07981;
            vec3 fit=team==5.?vec3(-9.6358,.0114,-3.2478):vec3(-8.867,.0117,-4.0001);
            cut.x+=.001*h*(fit.x+h*(fit.y+h*fit.z));
        }
        // The SF-26 scoop base folds back under the lip. Its upper
        // face shares the cowling material and sits inside the same box.
        bool pedestal=team==1.&&mat==3.&&y<.865&&z<.045&&x>.141&&n.y>.2;
        if(!pedestal&&y>cut.z&&cut.x>.0&&(mat==4.||x+cut.y*(y-.895)<=cut.x)){
            if(team==5.)return vec3(.071,.090,.137);
            if(team==6.)return vec3(.055,.075,.125);
            if(team==3.)return vec3(.063,.059,.086);
            if(team==1.)return vec3(.082,.090,.106);
            return vec3(.073,.082,.104);
        }
    }
    if(mat==4.)return race?circuitRim(team,p,dx,trim,TEX_PASS):trim;
    if(race&&team==6.&&mat==3.&&fwCollar(p,n))return fwCopper(p,1.);
    if(mat==29.){
        // Identification of the selected driver, independent of the
        // other car in the reference gallery (e.g. Norris vs Piastri).
        bool yellow=team==1.||team==2.||team==4.||team==5.||team==6.;
        // The W17 lid has a low-sheen black skin. A continuous moulding
        // covers the upper face, with the two dark ferrules left exposed.
        if(team==0.)return vec3(.127,.125,.132);
        if(cameraSleeve(team,z))return carbon;
        return yellow?vec3(.913,.984,.029):carbon;
    }
    if(mat==30.){
        if(!race)return second;
        vec2 uv=vec2(.5+(z-.190)*side/.117,.5-(y-.701)/.104);
        if(n.x>-.693||y<.643||y>.754||z<.127||z>.251)uv=vec2(.0);
        if(team==0.&&uv.x<.255)uv=vec2(.0);
        return PLATE(vec2(1548.,2944.),vec2(512.,120.),uv);
    }
    if(!race){
        // The custom paint mode leaves bare composite on the aero surfaces.
        if(mat==9.||mat==10.||mat==15.||mat==17.||mat==19.)return carbon;
        if(mat==18.)return trim;
        if(mat==11.)return second;
        if(mat==2.||mat==3.){
            float line=.512-.119*smoothstep(-.34,1.42,x);
            vec3 film=mix(second,base,smoothstep(line-.103,line-.085,y));
            return mix(film,trim,stripe(y,line,.008));
        }
        if(mat==1.&&x<-.87){
            float edge=.072+.041*(x+2.53)+.064*smoothstep(-1.67,-.83,x);
            return mix(base,trim,stripe(z,edge,.007)*step(.25,n.y));
        }
        return base;
    }
    if(mat==9.){
        if(n.y<-.035)return carbon;
        float q=z/.654;
        float lead=-2.894+dx+stations.x*(sqrt(q*q+.035)-.187)*1.18;
        float t=(x-lead)/(.475+.043*q-.081*q*q);
        vec3 face=PLATE(vec2(2560.,1664.),vec2(1536.,608.),vec2(.5+p.z/1.31,1.-t));
        if(team==7.){
            float width=.123-.057*(x+2.667);
            float roll=(1.-smoothstep(-.0023,.0023,z-width))*(1.-smoothstep(-2.411,-2.327,x));
            face=mix(face,carbon,roll*(1.-smoothstep(.167,.201,y)));
        }
        return face;
    }
    if(mat==10.){
        // Settings from track_tail.TAIL, in metres. The first station belongs
        // to the lower flap. Its printed face joins the upper flap directly.
        vec4 foil=circuitFoil(team);
        vec4 cut=vec4(2.148,.013,.0087,2.31);
        if(team==0.)cut=vec4(2.143,.013,.0087,2.18);
        if(team==1.)cut=vec4(2.148,.024,.0105,2.19);
        if(team==2.)cut=vec4(2.158,-.005,.0092,1.84);
        if(team==3.)cut=vec4(2.155,.009,.0093,1.91);
        if(team==4.)cut=vec4(2.149,.018,.0088,2.26);
        if(team==5.)cut=vec4(2.169,.008,.0091,2.03);
        if(team==6.)cut=vec4(2.148,-.007,.0084,1.89);
        if(team==7.)cut=vec4(2.142,.023,.0083,1.94);
        if(team==8.)cut=vec4(2.159,.008,.0064,1.82);
        if(team==9.)cut=vec4(2.162,-.002,.0086,2.20);
        float q=z/.557;
        float q2=q*q;
        float start=cut.x+q2*cut.y;
        float heel=foil.x-.1432+(.036+.36*foil.y)*pow(q,cut.w)+cut.z*(1.-.41*q2);
        bool aft=n.y<0.;
        bool wrapFront=!aft&&(team==5.||team==8.);
        float v=0.;
        // Fixed plane has a short lap under the flap. Keep the leading
        // strip and the unpainted undersurface separate from the lettering.
        if(x<start-.0006||(x<start+.013&&y<heel+.006)){
            if(aft)return carbon;
            float lip=1.919+q2*(.36*foil.z+.009);
            if(team==2.)lip+=.02632*q2*q2;
            if(team==10.)lip+=.015*q2*q2;
            lip=max(1.911,lip);
            if(team==0.&&x>lip+.054&&abs(z-.507)<.014)return trim;
            if(x<lip+.023)return carbon;
            if(team==2.||team==10.)return base;
            if(!wrapFront)return carbon;
            v=.226*sat((x-lip-.023)/(start-lip-.017));
        }else{
            float shoulder=team==4.?.0182:(team==6.?.0438:0.);
            float bend=.43*(.29*foil.y-.015);
            vec2 leading=vec2(start,heel+.012+.0005*q2);
            vec2 trailing=vec2(2.372+q2*(.32*foil.z-.007)-shoulder*q2*q2,
                               foil.x-.008+bend*q2-(.0042+max(0.,bend))*q2*q2*q2);
            vec2 panel=(p.xy-leading)/(trailing-leading);
            // Compensate the 8.7 mm lap and the 10 mm air gap at the seam.
            v=mix(panel.x,panel.y,.33);
            if(wrapFront)v=.226+.774*v;
        }
        // The trailing edge stays at the top for either spectator.
        // On these three cars the rear logotype uses the upper flap only.
        if(aft&&(team==2.||team==5.||team==7.)){
            if(v<.501)return carbon;
            v=(v-.501)/.499;
        }
        vec2 uv=vec2(.5+(aft?-p.z:p.z)/1.112,1.-v);
        return PLATE(vec2(784.,aft?2512.:2280.),vec2(1280.,224.),uv);
    }
    if(team==4.&&mat==15.){
        // The AMR26 arm mark is on both cheeks of the single actuator.
        // Reuse the unmirrored small print from the left side plate.
        if(z<.030){
            vec2 face=vec2(.5+side*(x-2.001)/.137,.5-(y-.983)/.040);
            if(abs(n.z)<.42||min(face.x,face.y)<0.||max(face.x,face.y)>1.)return carbon;
            float ink=PLATE(vec2(408.25,156.5),vec2(98.6,27.8),face).r;
            return mix(carbon,vec3(.968),smoothstep(.073,.948,ink));
        }
        if(x>1.910&&x<2.046&&y>.862&&y<.904&&n.z*side>=.13)return base;
    }
    if(mat==11.){
        if(cockpitReturn(p))return returnTint(team);
        float lead=x-stations.y;
        vec3 coat=carbon;
        if(team==4.||team==9.)coat=base;
        if(team==5.)coat=second;
        if(team==8.||team==10.)coat=base;
        // The enamel and lettering share station heights with the
        // fitted hoops. Only the crown still uses polar coordinates.
        float u=-x;
        vec3 railPoint=railDatum(p,team);
        float rise=railPoint.y-hoopCentre(team,u);
        if(team==4.){
            coat=mix(vec3(.020,.090,.094),vec3(0.,.388,.322),smoothstep(.394,.495,u));
        }
        if(team==5.){
            float boundary=.123-1.08*rise;
            coat=mix(vec3(.043,.173,.427),vec3(.906,.525,.702),
                     smoothstep(-.004,.004,u-boundary));
        }
        if(team==8.)coat=vec3(.898,.894,.890);
        if(team==9.){
            coat=mix(vec3(.522,.525,.541),vec3(.082,.086,.102),
                     smoothstep(.04,.25,-side*n.z));
        }
        if(team==1.&&x>-.246&&z>.285){
            coat=mix(vec3(.906,.902,.894),coat,smoothstep(.727,.731,y));
        }
        if(team==7.&&x>-.239&&z>.274){
            coat=mix(vec3(.043,.075,.196),coat,smoothstep(.728,.754,y));
        }
        if(team==2.){
            float dash=smoothstep(.493,.558,u)*smoothstep(.018,.042,z)*(1.-smoothstep(.090,.114,z));
            dash*=smoothstep(.839,.851,y)*(1.-smoothstep(.867,.879,y))*smoothstep(-.14,.45,n.y);
            coat=mix(coat,vec3(.992,.314,.129),dash);
        }
        // Print on the actual crown before sampling the upright flank.
        // The body rail datum used on the underside sits 19 mm behind this
        // saddle. A mark projected with that datum lands under the brow.
        if(team==0.&&x<-.338&&x>-.614&&y>.804&&n.y>.20){
            float deck=lead-1.280*z*z;
            if(z<.151&&deck>-.010&&deck<.050){
                float band=saddleStripe(deck,z);
                if(band>0.)return mix(coat,trim,band);
                float row=deck-.032;
                vec2 st=vec2(.5-p.z/.178,.5+row/.022);
                float ink=PLATE(vec2(1514.,2810.),vec2(248.,96.),st).r*rect(st);
                return mix(coat,vec3(.95),smoothstep(.084,.686,ink));
            }
            if(z>.150&&z<.310){
                float dx=x+.396;
                float ridge=.266+dx*(.456-4.62*dx);
                float along=.910*(dx+.456*(z-.266));
                float across=.910*(ridge-z);
                vec2 st=vec2(.5-side*along/.074,.5+across/.0175);
                if(rect(st)>0.){
                    float logo=PLATE(vec2(3429.,2996.),vec2(176.,46.),st).r;
                    return mix(coat,vec3(.938),smoothstep(.14,.81,logo));
                }
                // End the original rail stripe cleanly before the first letter.
                if(z<.192&&deck>.012&&deck<.065)return coat;
            }
        }
        if(onBow(railPoint,team)){
            vec3 bowInk=team==0.?w17ArcSample(railPoint):railPoint;
            vec4 faceFilm=bowMark(bowInk,n,team,TEX_PASS);
            if(faceFilm.a>0.){
                coat=mix(coat,faceFilm.rgb,faceFilm.a);
                // On the Alpine, the pink arch blends into the top of
                // the post transfer. Let the ink run over that blend.
                if(team!=5.||y>=.737||z>=.036||x>=-.65)return coat;
            }
        }
        if(team==10.){
            // Ivory on the camera-side arch only. Return the opposite
            // face to raw laminate. The crest sits above the carbon shoe.
            float ivory=side<0.?smoothstep(-.003,.003,u-.166+.72*rise)*smoothstep(-.018,-.012,rise):0.;
            coat=mix(carbon,vec3(.894,.890,.882),ivory);
            if(z<.068&&u>.578){
                coat=mix(carbon,vec3(.886,.890,.882),smoothstep(.717,.720,y));
                return railLetters(p,n,team,rise,coat,TEX_PASS);
            }
        }
        if(team==8.&&z<.064&&u>.659){
            float edge=.784-.544*(u-.708);
            float black=(1.-smoothstep(.025,.064,z))*smoothstep(.659,.717,u);
            coat=mix(coat,carbon,black*(1.-smoothstep(-.003,.003,y-edge)));
        }
        // Removable film on the curved side faces of the front blade.
        // Keep type right-reading on both flanks. Polar hoop mapping is
        // unsuitable here because the compression near the foot is large.
        if(z<.036&&y<.800&&x<-.650){
            if(team==8.)return coat;
            if(team==4.){
                float belt=.702-.024*(x+.917);
                coat=mix(carbon,base,smoothstep(belt-.0015,belt+.0015,y));
            }
            vec2 st=vec2(0.);
            vec2 patchSize=vec2(0.);
            vec2 patchTop=vec2(2072.,2984.);
            if(team==0.||team==4.||team==5.){
                vec4 mark=team==5.?alpineFootFilm():postDatum(team,side,y,false);
                if(team==0.)mark=vec4(.802,.685,.087,.044);
                vec4 box=postDatum(team,side,y,true);
                patchTop=box.xy;
                patchSize=box.zw;
                if(mark.z>0.)st=vec2(.5+side*(x+mark.x)/mark.z,.5-(y-mark.y)/mark.w);
            }
            if(team==2.){
                st=vec2(.5+(x+.794)/.083,.5-(y-.697)/.045);
                patchSize=vec2(140.,80.);
            }
            if(team==6.){
                st=vec2(.5+side*(x+.854)/.109,.5-(y-.682)/.025);
                patchSize=vec2(332.,80.);
            }
            if(team==10.){
                st=vec2(.5+side*(x+.746)/.079,.5-(y-.746)/.031);
                patchSize=vec2(190.,80.);
            }
            if(patchSize.x>0.&&rect(st)>.0&&n.z*side>.32){
                vec3 printColour=PLATE(patchTop,patchSize,st);
                float density=team==4.?printColour.r:max(printColour.r,max(printColour.g,printColour.b));
                float ink=smoothstep(.088,.785,density);
                vec3 paper=team==5.||team==10.?carbon:vec3(.945);
                if(team==4.)paper=y>.705?vec3(.906,.914,.902):vec3(.933,.937,.929);
                return mix(coat,paper,ink);
            }
            return coat;
        }
        if(z<.064&&y<stations.z-.038)return coat;
        if(team==0.&&lead<.092&&z<.065&&y>stations.z-.062)return coat;
        // Local polar angle follows both bends of the halo. Vertical
        // projection on its own would repeat the sponsor on the inside.
        vec2 outside=normalize(vec2(lead-.286,p.z)+vec2(.00002));
        float ring=atan(n.y,dot(n.xz,outside));
        if(team==0.&&z>.10&&x>-.314&&x<.001){
            // Compression at the aft fillet creates a second upward
            // normal below the crown. Register its outer face to the
            // same station as the fairing and keep the roof ink above.
            if(rise<.0205&&z>.277&&n.z*side>-.025){
                vec3 saddle=p;
                saddle.x=(x+.126)*1.08276-.128;
                return railLetters(saddle,vec3(n.xy,side),team,rise,coat,TEX_PASS);
            }
            if(n.y<.932)return coat;
        }
        if(team!=0.){
            if(z>.081&&y>.615)return railLetters(p,n,team,rise,coat,TEX_PASS);
            return coat;
        }
        // Side sponsor on the outer arc. A polar angle across the
        // joint would shear and double the word at the front strut.
        if(team==0.&&x<-.350&&x>-.545&&z>.114&&n.z*side>.045&&n.y<.873){
            vec2 st=vec2(.5+side*(x+.448)/.151,.5-(rise-.001)/.032);
            if(rect(st)>0.){
                float logo=PLATE(vec2(1514.,2810.),vec2(248.,96.),st).r;
                return mix(coat,vec3(.944),smoothstep(.064,.736,logo));
            }
        }
        if(team==0.&&lead>.082){
            if(x>.171&&x<.388&&n.y>.12&&y>.612&&y<.858)
                return mix(coat,vec3(.714),serviceLine(p));
            // Separate the small decals from the arc used for the
            // forward-facing lettering. Read along the tube centre line.
            if(x>-.230&&x<-.047){
                // The Marriott artwork is pre-rotated on the sheet. Keep
                // the two impressions inside their own polar footprints.
                if(n.y<.932||y<.70)return coat;
                vec2 st=vec2(.5+side*(x+.128)/.131,.5-(ring-1.562)/.724);
                if(rect(st)<=0.)return coat;
                float ink=PLATE(vec2(1357.5+553.*side,2749.5),vec2(133.,97.),st).r;
                return mix(coat,vec3(.931),smoothstep(.09,.73,ink));
            }
            return coat;
        }
        return coat;
    }
    if(mat==18.){
        // W17 wishbone and rocker feet. Colour turns over the crown and
        // narrows as it meets the bare outboard carbon. Use the fairing
        // normals, not camera coordinates or the logo sheet on the tub.
        if(team==0.&&x< -1.30&&z<.172){
            float crest=x< -1.5?.86:.66;
            float top=smoothstep(crest-.055,crest+.042,n.y);
            float flash=top*smoothstep(.118,.126,z)*(1.-smoothstep(.155,.159,z))*(x< -1.5?.33:.83);
            vec3 film=mix(base,trim,flash);
            float bottom=smoothstep(-.80,-.55,n.y);
            return mix(carbon,film,bottom);
        }
        if(team==9.&&((x>.06&&y>.792)||(x>.08&&y<.49)))return trim;
        // The new 208.2 mm cassette sits at |Y|=575. Only its front
        // carries the lettering except the separate top applications.
        float along=z-circuitFoil(team).w;
        float level=y-stations.w;
        float across=along*side;
        vec2 blank=vec2(.019,.087);
        vec2 tile=vec2(784.,2944.);
        vec2 span=vec2(752.,112.);
        vec3 paint=PLATE(tile,span,blank);
        if(team==10.&&side>0.)paint=vec3(1.)-paint;
        bool crown=n.y>.624;
        bool visor=n.x<-.54&&abs(n.y)<.666;
        if(team==0.&&crown){
            float width=abs(along+.006);
            float band=abs(x+.568-along*.381);
            float coverage=(1.-smoothstep(.073,.079,width))*(1.-smoothstep(.023,.029,band));
            return mix(carbon,trim,coverage);
        }
        if(crown&&(team==1.||team==3.||team==5.)){
            float axis=team==1.?-.559:team==3.?-.570:-.569;
            // Upright to the front observer when the driver is beyond.
            vec2 uv=vec2(.5+across/.218,.5-(x-axis-along*.373)/.044);
            return PLATE(tile,span,uv);
        }
        if(team==3.||team==5.)return carbon;
        if(!visor)return paint;
        // The Audi lens is inboard of the print. On the other ten the
        // opposite order leaves room for the lamp at the outer end.
        float bias=team==9.?-.043:team==2.?.023:team==10.?.014:team==1.?.010:.0175;
        vec2 uv=vec2(.5+(along+bias)*side/.217,.5-level/.061);
        vec3 shell=PLATE(tile,span,uv);
        if(team==10.&&side>0.){
            // The scan behind IFS is two code values above the board.
            // Inverting that field changes the white paint classification.
            // Confine ink to the letters and use the same shell between them.
            float coverage=clamp((shell.r-.0784314)/.8980392,0.,1.);
            return mix(paint,vec3(.024,.024,.035),coverage);
        }
        return shell;
    }
    if(mat==19.&&x>1.61){
        // Rear warning module and the side of the Williams crash structure.
        // These parts have their own print windows in the existing plate.
        if(team==6.){
            if(n.z*side<.52||abs(x-2.324)>.108||abs(y-.333)>.059)return carbon;
            vec2 uv=vec2(.5+side*(x-2.324)/.216,.5-(y-.333)/.118);
            float ink=PLATE(vec2(3400.,2280.),vec2(696.,380.),uv).r;
            return mix(carbon,vec3(.97),smoothstep(.078,.95,ink));
        }
        if(team==2.){
            if(sq(z/.022)+sq((y-.336)/.0335)>1.)return base;
            if(n.x<.48||z>.012||abs(y-.336)>.007)return carbon;
            // Existing speedmark art in the centre of the wake board.
            vec2 uv=vec2(.5-p.z/.024,.5-(y-.336)/.014);
            float ink=PLATE(vec2(2403.,2768.),vec2(178.,85.),uv).r;
            return mix(carbon,base,smoothstep(.074,.969,ink));
        }
        if(team==3.)return vec3(.987,.894,.059);
        if(team==7.)return vec3(.862,.974,.046);
        return carbon;
    }
    if(mat==19.){
        if(team==0.&&y>.66){
            vec2 loc=vec2(.5+side*(z-.319)/.115,.5-side*(x+.614)/.091);
            return n.y>.37?PLATE(vec2(1548.,2944.),vec2(126.,120.),loc):carbon;
        }
        if(n.z*side<.08)return carbon;
        float cx=team==0.?.645:team==1.?.649:team==2.?.638:team==3.?.708:
                 team==4.?(y>.299?.796:.696):team==5.?.716:team==6.?.712:
                 team==7.?.693:team==8.?.642:team==9.?.758:.782;
        float u=side*(x+cx);
        if(team==0.){y-=.005;u*=.966;}
        if(team==4.&&y<.299){
            // The clear span between the floor stays is 314 mm. Keep
            // the symbol-free word on the outer face of the lower tab.
            u=side*(x+.752)*(.358/.286);
            y=clamp(.254+(y-.252)*(.061/.048),.207,.295);
        }
        if(team==7.&&x<-.804)u=side*(x+.881)+.224;
        if(team==10.&&y<.247&&x>-.53)u=side*(x+.421)-.361;
        if(team==10.&&y<.246&&u>.20)return carbon;
        vec2 uv=vec2(.5+u/.92,.5-(y-.282)/.42);
        return PLATE(vec2(2072.,2656.),vec2(840.,320.),uv);
    }
    if(mat==17.){
        if(z>.685)return shelfTint(team);
        if(n.z*side<.06)return carbon;
        vec3 printAt=p;
        if(team==0.){
            float low=1.-smoothstep(.207,.221,y);
            vec2 upper=vec2(-2.379,.262)+(p.xy-vec2(-2.374,.275))*vec2(.955,.963);
            vec2 lower=vec2(-2.477,.151)+(p.xy-vec2(-2.473,.153))*vec2(.963,.942);
            printAt.xy=mix(upper,lower,low);
        }
        vec2 st=wingUV(printAt,team);
        vec3 word=PLATE(vec2(side>0.?2736.:2072.,2280.),vec2(656.,360.),st);
        return wingPigment(p,team,word);
    }
    if(mat==15.&&n.z*side<.13)return carbon;
    // Opposite faces use separate, unmirrored artwork.
    vec2 sidePlatePoint=(team==3.&&mat==2.)?rbSideFilm(p):p.xy;
    if(team==0.&&mat==15.){
        // Each rear end-plate face samples its own approved rectangle.
        // The smaller return under the wheel has a changing visible chord.
        if(y>.775)sidePlatePoint=vec2(2.213,.834)+(p.xy-vec2(2.225,.842))*vec2(.987,.998);
        else if(y>.604)sidePlatePoint=vec2(2.219,.719)+(p.xy-vec2(2.234,.717))*vec2(1.044,.982);
        else if(y>.389&&y<.491)sidePlatePoint=vec2(2.256,.4095)+(p.xy-vec2(2.250,.406))*vec2(.969,1.04);
        else if(y>.307&&y<=.389)sidePlatePoint=vec2(2.255,.372)+(p.xy-vec2(2.252,.372))*vec2(.957,.970);
    }
    if(team==2.&&mat==1.&&x> -1.312&&x<-.762&&y>.426&&y<.546){
        // Keep the last D away from the front tyre. Both source sheets
        // contain a positive orbit to the left of the same wordmark.
        float centre=side>0.?1.050:1.0445;
        sidePlatePoint=vec2(-centre,.497)+(p.xy-vec2(-1.002,.507))*vec2(1.079,1.083);
    }
    vec2 pos=vec2(1901.5,815.)-sidePlatePoint*730.;
    if(p.z>0.)pos.x=4096.-pos.x;
    vec3 coat=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),pos/vec2(4096.,832.));
    if(mat==15.)return coat;
    if(race)coat=returnPrint(p,team,mat,coat,TEX_PASS);
    if(race&&(team==1.||team==8.))coat=letterPrint(p,team,mat,coat,TEX_PASS);
    if((mat==3.||mat==13.)&&(team==2.||team==5.||team==6.))coat=bankPrint(p,team,coat,TEX_PASS);
    // A grazing view sees the rear of the opposite bank. The flange at
    // 153 mm and the inner shelf at 200–340 mm carry no ORACLE foil.
    // The narrowest exposed edge of the outer die is beyond 400 mm.
    if(race&&team==3.&&(mat==2.||mat==3.||mat==13.)&&z<.390&&x>-.366&&x<.704){
        float lane=y+.231*x;
        float inner=podStrip(lane,.338,.509,.006)*(1.-smoothstep(.363,.390,z));
        float pale=smoothstep(.084,.15,min(coat.r,coat.g));
        vec3 navy=mix(vec3(.0392,.0627,.1765),vec3(.0745,.1451,.3882),smoothstep(.242,.584,y));
        coat=mix(coat,navy,inner*pale);
        // ROKT is on the 325–335 mm rail only. From overhead the
        // recessed wall and the narrow spine used to show stray strokes.
        if(mat==3.&&x>-.151&&x<.088&&y>.639&&y<.72&&z<.310)
            coat=mix(coat,vec3(.0745,.1255,.3216),pale*(1.-smoothstep(.294,.310,z)));
    }
    // The RB22 shoulder rises into the same side projection as the two
    // transfers on the inner rail. Do not print a second L, or a fragment
    // of the camera-side word, on the outer shoulder. Preserve the blue
    // hatching there and the independent ORACLE mark lower down.
    if(team==3.&&mat==2.){
        bool railPrint=x>.538&&x<1.197&&y>.439&&y<.621;
        bool upperPrint=x>-.151&&x<.093&&y>.644&&y<.715;
        if(railPrint||upperPrint){
            float mask=smoothstep(.11,.172,coat.r);
            vec3 ground=railPrint?mix(base,vec3(.0745,.1255,.3216),
                                      smoothstep(.588,.742,x)):vec3(.0745,.1255,.3216);
            coat=mix(coat,ground,mask);
        }
    }
    // R26 has a narrow warm reflection at the inlet mouth. This is
    // silver, illuminated by its surroundings, with no red airbrushed spot.
    // The sponsor on the engine cover must not reappear on the outboard pod.
    if(mat==2.&&z>.299&&y>.604&&y<.711){
        if(team==6.&&x>-.221&&x<.065&&coat.r>.368)coat=vec3(.064,.329,.754);
        if(team==7.&&x>-.149&&x<.281&&y>.614){
            vec3 paper=vec3(.959,.959,.947);
            coat=mix(coat,paper,smoothstep(.314,.374,z));
        }
    }
    if(team==7.&&mat==3.&&y>.691&&y<.789&&x>-.18&&x<.23){
        float edge=.6965+.124*x*x;
        float front=.34*(y-.700)-.176;
        float band=smoothstep(-.001,.001,y-edge)*smoothstep(-.0015,.0015,x-front);
        band*=(1.-smoothstep(.181,.227,x))*smoothstep(.269,.307,z)*(1.-smoothstep(.755,.788,y));
        vec3 ground=mix(vec3(.067,.094,.263),vec3(.043,.075,.196),smoothstep(.711,.738,y));
        coat=mix(coat,ground,band);
    }
    // A stepped closure at the back of the eight cooling louvres
    // leaves a single transfer on the narrow power-unit cover.
    if(team==4.&&x>.861&&x<1.365&&y>.553&&y<.682){
        if(mat==3.||(mat==2.&&(z<.145||z>.436)))coat=base;
    }
    if(team==4.&&mat==2.&&x>.259&&x<.403&&y>.643&&y<.736&&z>.229&&z<.398){
        // Extinguisher decal on the deck between the first slot and the cockpit.
        vec2 q=vec2(side*(x-.332),z-.323+.18*(.698-y))/.049;
        float r=length(q);
        float bar=max(abs(q.x+.32)-.087,abs(q.y)-.647);
        float row=min(abs(abs(q.y)-.556),abs(q.y))-.081;
        float glyph=min(bar,max(row,abs(q.x+.032)-.351));
        float ink=max(stripe(r,.932,.039),1.-smoothstep(-.026,.026,glyph));
        vec3 disc=mix(vec3(.953),vec3(.843,.058,.107),ink);
        coat=mix(coat,disc,1.-smoothstep(.986,1.026,r));
    }
    // AMR26 triangular fade wrapped over the shoulder, independent of
    // the flank lettering. Bounds measured on the upper cover in X and Z.
    if(team==4.&&mat==2.&&x>-.099&&x<.747&&z>.369&&y>.341&&y<.661&&n.y>.028){
        float t=clamp((.292-x)/.304,0.,1.);
        float lo=.428+.264*t*t*(1.491-.491*t)+.018*smoothstep(.39,.641,x);
        float hi=.691-.175*pow(clamp((x+.009)/.634,0.,1.),1.28);
        float w=min(z-lo,hi-z);
        if(w>-.009&&x>-.012&&x<.644){
            vec2 printPt=vec2((x+.095*z)*35.6,(z-hi)*23.1);
            vec2 cell=fract(printPt);
            float duty=smoothstep(.041,.674,x);
            float edge=abs(cell.y-.5)+abs(cell.x-.5)-duty;
            float mask=smoothstep(-.049,.049,edge);
            vec3 ink=mix(vec3(.045,.049,.058),vec3(.916,.988,.022),mask);
            float amount=smoothstep(-.001,.001,w)*smoothstep(.03,.225,n.y);
            amount*=1.-smoothstep(.61,.644,x);
            coat=mix(coat,ink,amount);
        }
    }
    if(team==4.&&mat==2.&&x<-.245&&x>-.265&&z>.165&&z<.291&&y>.624){
        vec2 uv=vec2(.5+side*(z-.228)/.116,.5-(y-.721)/.179);
        vec3 mark=PLATE(vec2(2920.,2656.),vec2(472.,408.),uv);
        return n.x<-.49?mark:base;
    }
    if(mat==1.&&x<-.681){
        vec2 uv=vec2((2980.+1000.*x)/2560.,.5+1000.*p.z/608.);
        vec3 nose=PLATE(vec2(0.,1664.),vec2(2560.,608.),uv);
        if(team==0.&&y<.444&&n.y<.22){
            float decal=abs(y-.273-.287*(x+2.596))<.022&&abs(x+2.596)<.091?1.:0.;
            coat=mix(second,vec3(.963),decal*smoothstep(.736,.92,coat.r));
        }
        float maskTop=smoothstep(.19,.32,n.y);
        if(team==0.&&x> -1.451)maskTop=smoothstep(.681,.846,n.y);
        // The livery turns down over the curved upper corner of the tub.
        // Hold the full-width inscription until the shoulder tangent. Fade
        // to the regular nose datum ahead of the front bulkhead.
        if(team==2.||team==5.||team==6.||team==10.||team==1.||team==4.||team==7.){
            float band=smoothstep(-1.493,-1.258,x);
            float turn=team==5.?.812:team==10.?.882:.836;
            maskTop=mix(maskTop,smoothstep(turn,turn+.084,n.y),band);
        }
        if(x< -2.48+dx&&n.x<-.72)maskTop=max(maskTop,smoothstep(.12,.34,n.y));
        // The R26 shoulder is steep here. Keep the side print down to
        // the fold while the top stencil follows the flat of the tub.
        if(team==9.&&x> -1.275&&x<-.761&&y<.61)
            maskTop=smoothstep(.502,.717,n.y);
        if(team==4.&&x< -2.44)maskTop=smoothstep(.387,.671,n.y);
        if(team==2.&&x< -2.278+dx&&abs(x+2.349)>.13)coat=second;
        if((team==0.||team==2.||team==4.||team==6.||team==9.)&&x< -1.888){
            float shoulder=smoothstep(.4,.7,n.y);
            float field=smoothstep(-2.851,-2.752,x)*(1.-smoothstep(-2.043,-1.937,x));
            maskTop=mix(maskTop,shoulder,field);
        }
        if((team==3.||team==7.)&&x< -2.477){
            // The lower yellow line flattens before the red device on
            // both noses. At the rear of this field it meets the developed
            // print 201 mm from the crown, independent of the eye angle.
            float tipBase=.218+.006*smoothstep(-2.822,-2.618,x);
            float s=x+2.55;
            float edge=team==3.?.2424+.396*s:.2371+.419*s;
            float rise=edge-tipBase;
            float limit=tipBase+.5*(rise+sqrt(rise*rise+.000012));
            float sun=smoothstep(limit-.0014,limit+.0014,y);
            vec3 light=team==3.?vec3(1.,.800,.0863):vec3(1.,.745,.0706);
            coat=mix(carbon,light,sun);
            maskTop=smoothstep(.36,.734,n.y);
        }
        // The nose deck folds along different shoulder radii. Draw the
        // return in surface-normal space. Its width now follows the roll
        // through the nose instead of intersecting a second side stripe.
        if(x< -1.788&&team==6.){
            float edge=smoothstep(.374,.61,n.y);
            coat=mix(coat,vec3(.96),smoothstep(.334,.363,n.y));
            maskTop=edge;
        }
        if(x< -1.866&&x>= -2.477&&team==7.){
            float a=x+2.3;
            float fall=.4312+a*(.3201-a*(.1779+.0161*a))-y;
            maskTop=max(smoothstep(.904,.988,n.y),1.-smoothstep(.012,.016,fall));
        }
        if(x< -1.886&&team==8.){
            coat=mix(coat,trim,smoothstep(.528,.583,n.y));
            maskTop=smoothstep(.797,.852,n.y);
        }
        if(x< -1.91&&team==10.){
            // The edge of the white upper deck is separated from the
            // lower satin band by one dark pinstripe. Fit the datum to
            // stations between the hinge and the foot of the pitot.
            float t=(x+2.3669)/.52;
            float crown=.44257905+t*(.17149731+t*(-.03126411+t*(-.01321567+t*(-.00867838+
                        t*(.01203439+t*(.00847291-t*.00810458))))));
            float depth=crown-y;
            float ridge=.0185+.007*smoothstep(-2.749,-2.522,x);
            float edge=smoothstep(-2.853,-2.779,x)*(1.-smoothstep(-2.131,-2.057,x));
            float reach=edge*smoothstep(.059,.078,z);
            float band=depth-ridge;
            float pin=smoothstep(-.0011,.0011,band);
            float satin=smoothstep(.0116,.0144,band);
            vec3 stripeInk=mix(vec3(.035,.047,.078),vec3(.635,.667,.725),satin);
            coat=mix(coat,stripeInk,reach*pin*(1.-smoothstep(.0356,.0384,band)));
            maskTop=mix(maskTop,1.-pin,reach);
        }
        coat=mix(coat,nose,maskTop);
        if(team==0.&&x> -2.85&&x< -1.87){
            // Keep the side bands at a measured fall from the W17 crown.
            float t=(x+2.36)/.49;
            float crown=.415083+t*(.140290+t*(-.037135+t*(.016910+t*(.021888+t*(-.005318-t*.008551)))));
            float drop=crown-y;
            float run=smoothstep(-2.836,-2.763,x)*(1.-smoothstep(-1.996,-1.876,x));
            float roll=smoothstep(-2.696,-2.229,x);
            float lettering=smoothstep(-2.774,-2.703,x)*(1.-smoothstep(-2.437,-2.366,x));
            float begin=mix(.024-.005*roll,.010,lettering);
            float end=mix(.041+.006*roll,.019,lettering);
            vec3 flank=mix(nose,carbon,smoothstep(end-.001,end+.001,drop));
            float tape=smoothstep(begin-.0012,begin+.0012,drop)*(1.-smoothstep(end-.001,end+.001,drop));
            tape*=smoothstep(-2.766,-2.692,x)*smoothstep(.052,.068,z);
            flank=mix(flank,vec3(.008,.737,.698),tape);
            float under=smoothstep(.064,.067,drop)*(1.-smoothstep(.081,.084,drop));
            flank=mix(flank,vec3(.686,.713,.72),under*smoothstep(-2.409,-2.217,x));
            // Sample only the word following the square at the left of
            // the master. Undo the plate's 16 degree rotation on both
            // banks. Leave clearance for the endplate in a true profile.
            float along=x+2.593;
            float dy=y-.298-.365*along;
            if(abs(along)<.1217&&abs(dy)<.022&&z>.069){
                float tx=along*.47498+(p.z>0.?.02279:-.02279);
                float ty=dy*.574074;
                vec2 inkPos=vec2(.961262*tx-.275637*ty,.275637*tx+.961262*ty);
                vec2 at=vec2(1901.5,815.)-(vec2(-2.596,.273)+inkPos)*730.;
                if(p.z>0.)at.x=4096.-at.x;
                vec3 mark=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),at/vec2(4096.,832.));
                flank=mix(flank,vec3(.965),smoothstep(.787,.966,mark.r));
            }
            coat=mix(coat,flank,run);
        }
        if(team==1.&&x> -2.407&&x< -1.889){
            // The scarlet cheek runs all the way through the letter strokes.
            float t=(x+2.225)/.325;
            float crown=.465932+t*(.096835+t*(-.005518+t*(.003499+t*(-.010119+t*(-.001856+t*.003607)))));
            float field=smoothstep(-2.407,-2.338,x)*(1.-smoothstep(-1.954,-1.889,x));
            float band=smoothstep(.027,.034,crown-y)*field*smoothstep(.043,.077,z);
            vec3 printSide=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),pos/vec2(4096.,832.));
            coat=mix(coat,printSide,band);
        }
        if((team==3.||team==7.)&&x> -2.55&&x< -1.9){
            // A single transfer on each cheek. Use the same bull for the
            // shoulder, horns and legs, including the ivory/gold keyline.
            bool satellite=team==7.;
            vec2 run=circuitArc(p,satellite);
            float s=run.x;
            vec2 tape=vec2(uv.x,.5+side*s/.608);
            vec3 pattern=PLATE(vec2(0.,1664.),vec2(2560.,608.),tape);
            float roll=smoothstep(-2.55,-2.493,x)*(1.-smoothstep(-1.992,-1.900,x));
            float fascia=satellite?1.-smoothstep(.156,.171,run.y):1.-smoothstep(.173,.185,run.y);
            fascia*=satellite?1.-smoothstep(.243,.258,s):1.-smoothstep(.264,.278,s);
            // Hold a clean dark edge underneath the white car. Avoid a
            // second white strip on the return below the red device.
            if(satellite){
                float tint=smoothstep(.42,.67,pattern.r)*(1.-smoothstep(.47,.85,pattern.b));
                float shoulder=smoothstep(.109,.126,s);
                vec3 navy=vec3(.043,.055,.124);
                pattern=mix(pattern,navy,shoulder*(1.-tint));
                coat=mix(coat,navy,roll*smoothstep(.126,.161,s)*(1.-fascia));
            }
            coat=mix(coat,pattern,roll*fascia);
        }
        // Separate the curved carbon end from the upper paint. Limiting
        // this by station as well as normal keeps the boundary continuous
        // where the nose turns down through the end of the mould.
        float fore=tipOffset(x,team);
        if(team==5.&&fore<.458){
            float boundary=.221+.255*fore+.018*(1.-smoothstep(.042,.095,fore));
            float above=smoothstep(boundary-.0014,boundary+.0014,y);
            float reach=1.-smoothstep(.389,.446,fore);
            float bare=(1.-smoothstep(.201,.431,coat.b))*(1.-smoothstep(.178,.346,coat.r));
            coat=mix(coat,vec3(.069,.273,.536),bare*above*reach);
            coat=mix(coat,vec3(.062,.071,.091),(1.-above)*reach);
            if(z>.066&&abs(n.z)>.50&&y<.32){
                float r=length(alpineSeat(p));
                float head=smoothstep(.00332,.00449,r)*(1.-smoothstep(.01004,.01056,r));
                float rim=smoothstep(.00889,.00957,r)*(1.-smoothstep(.01014,.01056,r));
                float groove=smoothstep(.00796,.00852,r)*(1.-smoothstep(.00877,.00942,r));
                vec3 lock=mix(vec3(.051,.056,.069),vec3(.313,.339,.370),head);
                lock+=vec3(.275*rim-.151*groove);
                coat=mix(coat,lock,1.-smoothstep(.01067,.01116,r));
            }
        }
        if(fore<.137&&team!=5.){
            float lower=1.-smoothstep(.014,.256,n.y);
            float face=1.-smoothstep(.019,.071,fore);
            float topLip=team==2.?.054:team==4.?.031:team==10.?.035:.0;
            float rolled=topLip>.0?1.-smoothstep(topLip-.004,topLip+.004,fore-.074*z):.0;
            float stop=max(lower*face,rolled);
            if(team==9.||team==3.||team==7.)stop=0.;
            if(team==0.)stop*=1.-smoothstep(.194,.211,y);
            if(team==1.)stop*=1.-smoothstep(.201,.208,y);
            if(team==6.)stop*=1.-smoothstep(.179,.202,y);
            if(team==4.)stop*=1.-smoothstep(.224,.24,y)*smoothstep(.218,.625,maskTop);
            coat=mix(coat,carbon,stop);
        }
        if(team==1.&&fore<.18){
            float a=x+2.4;
            float drop=.411+a*(.346-.169*a)-y;
            float lip=.063+.42*(x+2.826);
            float mask=smoothstep(-2.852,-2.842,x)*(1.-smoothstep(-2.701,-2.691,x));
            mask*=(1.-smoothstep(-.004,.002,drop-lip))*(1.-smoothstep(.074,.194,coat.r));
            coat=mix(coat,vec3(.682,.008,.078),mask);
            coat=mix(coat,carbon,(1.-smoothstep(.006,.012,fore))*(1.-smoothstep(.201,.208,y)));
        }
        if(team==2.&&x< -1.838&&x> -2.558){
            float a=x+2.4;
            float drop=.43+a*(.329-.165*a)-y;
            float lane=smoothstep(.037,.082,z);
            float endDart=x+2.542-.026*lane*lane;
            float lower=.0536+.0105*(x+2.366)+.158*max(.0,x+2.116);
            lower=mix(.0416+.021*(x+2.48),lower,smoothstep(-2.185,-2.149,x));
            float sideMask=max(1.-smoothstep(-2.455,-2.401,x),smoothstep(.041,.082,z));
            float edge=smoothstep(-.0013,.0013,endDart)*(1.-smoothstep(-1.926,-1.838,x));
            float corner=1.-smoothstep(-.0015,.0015,drop-lower);
            float rail=edge*corner*sideMask;
            float excess=(1.-corner)*(1.-smoothstep(.060,.097,drop))*edge*sideMask;
            excess*=smoothstep(.052,.229,coat.r-coat.b)*(1.-smoothstep(-2.185,-2.149,x));
            coat=mix(coat,vec3(.055,.063,.082),excess);
            coat=mix(coat,vec3(1.,.475,.071),rail*(1.-smoothstep(.159,.307,coat.b)));
        }
        if(team==3.&&x< -2.673){
            float front=(1.-smoothstep(-2.745,-2.673,x))*(1.-smoothstep(.091,.118,z));
            float lip=front*(1.-smoothstep(-.0015,.0015,y-.221-.777*z*z));
            coat=mix(coat,vec3(.043,.043,.074),lip);
        }
        if(team==4.&&x< -1.854&&x> -2.885){
            float a=x+2.4;
            float drop=.45+a*(.298-.121*a)-y;
            float pearl=smoothstep(-2.879,-2.797,x)*(1.-smoothstep(-2.128,-2.046,x));
            pearl*=(1.-smoothstep(.026,.049,drop))*smoothstep(.02,.065,coat.g-coat.r);
            pearl*=smoothstep(.145,.515,n.y)*(1.-smoothstep(.306,.64,coat.r));
            coat=mix(coat,vec3(.0,.416,.404),.84*pearl);
            float limit=.068+.069*(x+2.405);
            float stroke=.0069+.029*a;
            float cheek=smoothstep(.031,.064,z)*smoothstep(-2.885,-2.859,x);
            cheek*=1.-smoothstep(-1.88,-1.854,x);
            float foot=cheek*smoothstep(-.002,.003,drop-limit)*(1.-smoothstep(.103,.293,coat.r));
            coat=mix(coat,vec3(.035,.039,.067),foot);
            float edge=cheek*smoothstep(-2.614,-2.402,x);
            edge*=(1.-smoothstep(-.002,.002,drop-limit))*smoothstep(-.002,.002,drop-limit+stroke);
            coat=mix(coat,vec3(.765,.816,.149),edge);
        }
        if(team==7.&&fore<.33){
            // Develop one continuous boundary through the rolled cheek.
            // The stencil carries only the crest and Ford oval here.
            float radius=max(.0,1.-111.*z*z);
            float bow=.084+.113*radius*(1.-radius);
            float edge=.269+.208*max(.209-fore,.0)+.245*max(fore-.263,.0);
            float offset=mix(fore-bow,1.84*(y-edge),smoothstep(.063,.103,z));
            float sun=smoothstep(-.0009,.0009,offset);
            vec3 lemon=mix(vec3(1.,.816,.027),vec3(1.,.718,.039),smoothstep(.021,.085,z));
            vec3 field=mix(carbon,lemon,sun);
            float emblem=(1.-smoothstep(.053,.061,z))*smoothstep(.215,.238,y);
            float white=smoothstep(.43,.71,min(nose.g,nose.b));
            float blue=smoothstep(.076,.228,nose.b-nose.r);
            float royal=blue*smoothstep(.072,.086,fore)*(1.-smoothstep(.192,.202,fore));
            field=mix(field,nose,max(white,royal)*emblem);
            float bull=smoothstep(.258,.289,fore)*smoothstep(.037,.159,coat.r);
            bull*=1.-smoothstep(.048,.18,coat.g);
            float gate=(1.-smoothstep(.302,.33,fore))*smoothstep(.152,.179,y);
            coat=mix(coat,field,gate*(1.-bull));
        }
        if(team==8.&&x< -1.962){
            float a=x+2.4;
            float drop=.419+a*(.302-.052*a)-y;
            float edge=smoothstep(.022,.049,z)*(1.-smoothstep(-1.988,-1.962,x));
            edge*=smoothstep(.0358,.0402,drop)*(1.-smoothstep(.0568,.0612,drop));
            coat=mix(coat,vec3(.651,.016,.055),edge);
            float u=x+2.877;
            vec2 inset=vec2(-u,z-.038-.0164*u);
            float corner=length(max(inset,vec2(0.)))+min(.0,max(inset.x,inset.y));
            float cap=(1.-smoothstep(-2.849,-2.824,x))*(1.-smoothstep(.021,.036,drop));
            coat=mix(coat,vec3(.933,.941,.937),cap*(1.-smoothstep(.039,.042,corner)));
            float perimeter=smoothstep(.0388,.0412,corner)*(1.-smoothstep(.0568,.0592,corner));
            perimeter*=(1.-smoothstep(-2.066,-1.986,x))*(1.-smoothstep(.045,.069,drop));
            coat=mix(coat,vec3(.745,.024,.082),perimeter);
        }
        if(team==0.&&z>.124&&x<-.672&&x> -1.479&&y>.444&&y<.642){
            float u=-x;
            float level=y+.012*(u-1.14);
            float reveal=smoothstep(-.0013,.0013,u-.704-1.02*(y-.481));
            float tongue=silverBand(level,.481,.577,.0015)*reveal;
            float pin=smoothstep(.789,.861,u)*silverBand(level,.594,.631,.0015);
            vec3 tub=mix(vec3(.055,.063,.078),vec3(.69,.706,.733),tongue);
            tub=mix(tub,vec3(.012,.557,.533),pin);
            vec2 signAt=vec2(x+1.008,y-.529-.005*(x+1.008));
            if(abs(signAt.x)<.172&&abs(signAt.y)<.0175){
                vec2 origin=vec2(-1.010,.525)+signAt*vec2(1.,1.);
                origin.y-=.0122*signAt.x;
                vec2 st=vec2(1901.5,815.)-origin*730.;
                if(side>0.)st.x=4096.-st.x;
                float ink=PLATE(vec2(0.,side>0.?832.:0.),vec2(4096.,832.),st/vec2(4096.,832.)).r;
                tub=mix(tub,vec3(.031,.035,.039),1.-smoothstep(.155,.682,ink));
            }
            coat=mix(coat,tub,smoothstep(.124,.168,z));
        }
        if(team==2.&&p.z>.082&&x< -1.566&&x> -1.658){
            float d=length(p-vec3(-1.6086,.6053,.1151));
            coat=mix(coat,vec3(.098,.098,.122),1.-smoothstep(.0146,.016,d));
            coat=mix(coat,vec3(.455,.443,.447),1.-smoothstep(.0129,.014,d));
        }
        if(team==5.&&x< -1.445&&x> -2.158){
            float depth=.54879+.258*(x+1.76438)-y;
            float zone=smoothstep(.087,.12,z)*smoothstep(1.445,1.561,-x)*(1.-smoothstep(2.042,2.158,-x));
            float stray=zone*smoothstep(.001,.009,depth)*smoothstep(.226,.639,coat.r)*smoothstep(.264,.505,coat.b);
            coat=mix(coat,vec3(.047,.259,.604),stray);
            float line=smoothstep(-.0042,-.0018,depth)*(1.-smoothstep(.0078,.0102,depth));
            coat=mix(coat,vec3(.075,.141,.259),zone*line);
        }
        if(team==8.&&x< -2.584){
            float seam=.220+.118*(x+2.943);
            float depth=(1.-smoothstep(-2.758,-2.584,x))*(1.-smoothstep(-.002,.004,y-seam));
            coat=mix(coat,vec3(.063,.063,.082),depth);
        }
        if(team==1.&&fore<.152){
            // The rectangular badge sits above the turn. The print stops
            // at the carbon lip before the rolled rectangular opening.
            float rise=.2216+.0046*smoothstep(.047,.085,z);
            float reverse=1.-smoothstep(.189,.218,y);
            float cap=(1.-smoothstep(.034+.078*reverse,.07+.081*reverse,fore))*(1.-smoothstep(-.001,.001,y-rise));
            float wall=(1.-smoothstep(.017,.0177,z))*(1.-smoothstep(.005,.0058,abs(y-.1960625)));
            float recess=wall*smoothstep(.00032,.0035,fore)*(1.-smoothstep(.0155,.018,fore));
            coat=mix(coat,mix(vec3(.066,.068,.076),vec3(.011,.012,.015),recess),cap);
        }
        if(team==3.&&x< -2.07){
            // Preserve the white transfer edge and the fastener below
            // the blue oval. The yellow is deeper on the rolled flank.
            float mask=smoothstep(.68,.93,coat.r)*smoothstep(.42,.66,coat.g);
            mask*=1.-smoothstep(.18,.32,coat.b);
            float crown=1.-smoothstep(.027,.101,z);
            vec3 sun=mix(vec3(1.,.605,.027),vec3(1.,.815,.082),crown);
            coat=mix(coat,sun,mask*(.66+.28*crown));
        }
        if(team==6.&&x< -1.837&&z<.119){
            float paint=maskTop*smoothstep(.28,.54,coat.r);
            paint*=(1.-smoothstep(.036,.119,coat.g))*(1.-smoothstep(.075,.171,coat.b));
            coat=mix(coat,vec3(.7961,.1451,.1961),paint);
            float cobalt=smoothstep(.28,.647,coat.b)*(1.-smoothstep(.055,.131,coat.g));
            coat=mix(coat,vec3(.0353,.3490,.8275),cobalt*(1.-smoothstep(.008,.042,coat.r))*maskTop);
            float t=x+2.4;
            float drop=.407+t*(.336-.158*t)-y;
            float d=drop-(.030+.015*smoothstep(-2.786,-2.512,x));
            float reach=smoothstep(-2.877,-2.841,x)*(1.-smoothstep(-2.219,-2.183,x));
            reach*=smoothstep(.062,.085,z)*smoothstep(-.023,-.019,d)*(1.-smoothstep(.0269,.0291,d));
            vec3 rail=mix(vec3(.035,.322,.686),vec3(.741,.125,.231),smoothstep(-.00365,-.00235,d));
            rail=mix(rail,vec3(.953,.953,.949),smoothstep(-.00053,.00093,d));
            rail=mix(rail,vec3(.035,.047,.078),smoothstep(.0042,.0064,d));
            coat=mix(coat,rail,reach);
        }
        if(team==9.&&x< -1.142){
            float red=smoothstep(.425,.761,coat.r)*(1.-smoothstep(.014,.128,coat.g));
            coat=mix(coat,vec3(.9294,.0392,.0784),red*maskTop);
            float edge=(1.-smoothstep(.008,.039,fore))*(1.-smoothstep(.062,.094,z))*
                       (1.-smoothstep(.241,.255,y));
            vec3 inlet=mix(vec3(.282,.286,.310),vec3(.647,.647,.663),smoothstep(.213,.233,y));
            coat=mix(coat,inlet,edge);
        }
        if(team==10.&&p.z>.030&&x< -1.330){
            // The other MAC-26 flank is carbon under the white spine.
            // Stop extrapolating the nose spline at the front bulkhead.
            float row=(min(x,-1.925)+2.3669)/.52;
            float crest=.44257905+row*(.17149731+row*(-.03126411+row*(-.01321567+row*(-.00867838+
                        row*(.01203439+row*(.00847291-row*.00810458))))));
            float u=max(x+1.925,.0);
            float depth=crest+u*(.192-.097*u)-y;
            float border=.0175+.006*smoothstep(-2.852,-2.550,x)+.033*smoothstep(-1.911,-1.492,x);
            float inside=smoothstep(.030,.065,p.z)*smoothstep(-2.897,-2.865,x);
            inside*=1.-smoothstep(-1.430,-1.330,x);
            float reach=inside*smoothstep(-.0007,.0007,depth-border);
            float seal=abs(x+2.038)<.053&&abs(y-.397-.176*(x+2.038))<.035?1.:0.;
            vec3 layup=mix(carbon,vec3(.835,.851,.875),seal*(1.-smoothstep(.14,.85,coat.r)));
            coat=mix(coat,layup,reach);
        }
        coat=witnessPrint(p,team,coat);
    }
    if(team==8.&&(mat==1.||mat==2.))return vfReturn(p,mat,coat);
    if(team==0.){
        if((mat==2.||mat==3.)&&x>-.251&&x<-.132&&z>.143&&z<.28&&y>.571){
            vec2 uv=vec2(.5+(p.z-side*.218)/.157,.5-(x+.196)/.049);
            float label=PRINT_AT(vec2(3156.,2863.)+(uv-.5)*vec2(472.,109.)).r;
            return mix(second,vec3(.959),smoothstep(.124,.836,label)*rect(uv));
        }
        if(mat==2.)return silverShoulders(p,n,coat,base,second,trim,TEX_PASS);
        // The cyan band follows the halo. Keep the monocoque underneath
        // black, including the exposed return either side of the post.
        if(mat==1.&&x>-.68&&n.y>.1)coat=second;
        if(mat==1.&&x>-.854&&x<-.266&&n.x<-.43&&n.y<.37)coat=second;
        if(mat==3.){
            if(x<.097&&y>.834&&y<.867&&z>.074)coat=trim;
            // One line per sponsor, developed over both sides of the airbox.
            float across=z-.067*(y-.655);
            float lower=.765-.011*(x-.689)-y;
            if(x>.138&&x<.912&&y>.732&&y<.993&&z>.027&&z<.257){
                coat=second;
                float strength=smoothstep(.054,.076,z);
                float v=.136*(.116-z)+.90*(y-.899);
                float u=side*(x-.429-.047*side);
                // Follow the roll-hoop wall over the engine-cover shoulder.
                // Only the word bends. Keep all four panes on their surveyed
                // stations and move the join between the i and the c.
                float turnIn=smoothstep(.383,.445,x);
                float taper=smoothstep(.478,.638,x);
                float nearBank=.016+.0035*smoothstep(.321,.420,x)-.0095*smoothstep(.442,.642,x);
                float farBank=smoothstep(.250,.410,x)-smoothstep(.431,.597,x);
                float shift=side>0.?nearBank:-.013-.015*farBank;
                float level=.909-.005*taper+(side<0.?.004*(1.-turnIn):0.);
                float acrossInk=.130-.023*taper-z;
                float heightInk=(.921+.08*turnIn)*(y-level)+(.110+.21*turnIn)*acrossInk;
                float firstLeg=side>0.?1.-smoothstep(.379,.432,x):smoothstep(.426,.475,x);
                float lineInk=(1.-.121*firstLeg)*mix(v,heightInk,.58)-.003*turnIn*(1.-taper);
                vec2 mark=vec2((u-side*shift)/.317,lineInk/.055);
                float bank=side<0.?.5:0.;
                if(rect(mark+.5)>.5){
                    vec2 st=vec2(.558-.016*side+.347*mark.x,
                                 (.122-.038*mark.y-.00422*side*mark.x)/.776+bank);
                    float sampleInk=PLATE(vec2(3400.,2280.),vec2(696.,776.),st).r;
                    coat=mix(second,vec3(.980,.976,.969),strength*smoothstep(.10,.94,sampleInk));
                }
                vec2 pane=vec2(u+.226,v);
                if(abs(pane.x)<.043&&abs(v)<.039){
                    vec3 upper=pane.x<0.?vec3(.949,.314,.133):vec3(.498,.729,0.);
                    vec3 bottom=pane.x<0.?vec3(0.,.643,.937):vec3(1.,.725,0.);
                    float cut=smoothstep(.0015,.0025,abs(pane.x))*smoothstep(.0018,.0028,abs(v));
                    coat=mix(second,v>0.?upper:bottom,cut*strength);
                }
                float run=side*(x-.689);
                vec2 solera=vec2((run>.155?run-.311:run)/.306,lower/.038);
                if(rect(solera+.5)>.5&&run<.212){
                    vec2 st=vec2(.5+.142*side+.364*solera.x,
                                 (.195+.028*solera.y)/.776+bank);
                    float paper=PLATE(vec2(3400.,2280.),vec2(696.,776.),st).r;
                    coat=mix(second,vec3(.980,.976,.969),strength*smoothstep(.09,.954,paper));
                }
            }
            coat=silverRailPrint(p,coat,TEX_PASS);
            if(x>.171&&x<.443&&y>.612&&y<.858&&z>.124&&z<.308&&n.y>.156){
                float row=x>.285?.246:.147;
                coat=mix(coat,vec3(.714),serviceLine(p));
                float mark=.243+(across-row)*1.053;
                if(abs(mark-.243)<.034){
                    vec2 st=vec2(.5+side*(x-.49),mark/.776+(side<0.?.5:0.));
                    vec3 sticker=PLATE(vec2(3400.,2280.),vec2(696.,776.),st);
                    coat=mix(coat,sticker,smoothstep(.19,.531,sticker.r));
                }
            }
            // W17. Locate each metallic applique on the reprofiled shell,
            // excluding the spine and the two adjacent wordmarks.
            if(x>.676&&y>.469&&z>.014&&!(x<.912&&abs(lower)<.022)){
                bool onRail=x<.721&&y>.574&&y<.715&&z>.246;
                if(x<1.507&&y<.894&&z<.32&&!(x<.911&&y>.736)&&!onRail){
                    float reach=x+.167*z;
                    float ink=coverFoil(p);
                    float band=smoothstep(.721,.758,reach)*smoothstep(.024,.038,z)
                              *(1.-smoothstep(.304,.32,z))*smoothstep(.492,.499,y);
                    vec3 film=mix(second,vec3(.973,.98,1.),sqrt(ink));
                    coat=mix(coat,film,band);
                }
                if(x>1.241&&x<1.604){
                    float edge=z-.129+.253*(x-1.431);
                    vec2 uv=vec2(.5+side*(x-1.431)/.266,.5+edge/.045);
                    vec3 vinyl=PLATE(vec2(3400.,2595.),vec2(352.,72.),uv);
                    coat=mix(coat,vinyl,rect(uv));
                }
            }
        }
    }
    return coat;
}
