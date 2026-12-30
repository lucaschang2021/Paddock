"""Single A526 heel datum for the hero surface and mobile paint.

Local chassis coordinates, mm. This is a photographic fit. Use the signed
original die and the same orientation on both sides. The painted plate
stays independent from the control points on the curved support.
"""
HEEL = (839., 704., 76., 56.)


def shader():
    # This compact fit uses the developed coordinates of the mounted
    # external rail. It is constant past the front tangent and returns to
    # zero, with a horizontal tangent, at the retained rear sockets.
    return """// BEGIN A526 FITTED ARCH
vec4 alpineFootFilm(){
    return vec4(%s);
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
// END A526 FITTED ARCH"""%','.join('%.7f'%(v*.001) for v in HEEL)
