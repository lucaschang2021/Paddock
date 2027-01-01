#include <metal_stdlib>
#include <SwiftUI/SwiftUI_Metal.h>
using namespace metal;

struct Impression {
    float coverage;
    float exposure;
    float3 pigment;
};

static float stroke(float distance, float thickness, float aa) {
    return 1.0 - smoothstep(max(0.0, thickness - aa), thickness + aa, abs(distance));
}

static float window(float x, float a, float b, float soft) {
    return smoothstep(a, a + soft, x) * (1.0 - smoothstep(b - soft, b, x));
}

static float luma(float3 c) { return dot(c, float3(0.26, 0.64, 0.10)); }

// Shanghai: pressure streamlines divide around the nose and rejoin over the front wing.
static Impression airflow(float2 p, float3 m, float3 seed, float aa, float edge) {
    float x = p.x;
    float axis = 0.425 + 0.53 * (x - 0.37) + 0.17 * (x - 0.37) * (x - 0.37);
    float offset = p.y - axis;
    float spread = 0.021 + 0.021 * exp(-35.0 * (x - 0.68) * (x - 0.68));
    float lane = abs(offset) / spread;
    float lines = stroke((lane - round(lane)) * spread, 0.0020, aa);
    float print = lines * window(lane, 0.45, 5.8, 0.65) * window(x, 0.27, 1.13, 0.14);
    float body = edge * window(x, 0.4, 1.03, 0.1) * (1.0 - smoothstep(0.035, 0.10, abs(offset)));
    float sweep = 1.0 - smoothstep(0.025, 0.32, abs(x + 0.065 * lane - (0.73 + m.x * 0.41 - m.y * 0.18)));
    float metal = smoothstep(-0.7, 0.85, m.x * 1.1 + 0.12 * lane - 0.2 + 0.1 * seed.y);
    return {saturate(print + body), sweep,
            mix(float3(0.07, 0.85, 0.76), float3(0.91, 0.97, 1.0), metal)};
}

// Teamwear: the silver shoulder tapes and the bias-cut twill have different grain directions.
static Impression textile(float2 p, float3 m, float3 seed, float aa, float lightness) {
    float dx = p.x - 0.42;
    float top = 0.19 + 0.44 * dx + 0.57 * dx * dx;
    float tapes = window(p.y - top, -0.017, 0.133, 0.025) * smoothstep(0.38, 0.49, p.x)
                * smoothstep(0.23, 0.65, lightness);
    float selvedge = 0.36 + 0.86 * p.x + 0.055 * sin(8.0 * p.x);
    float swatch = window(p.x, 0.29, 0.98, 0.12) * window(p.y - selvedge + 0.29, -0.18, 0.04, 0.04);
    float2 loom = float2((p.x + p.y * 0.53) * 43.0, (p.y - p.x * 0.57) * 35.0);
    loom *= 0.92 + 0.16 * seed.x;
    float pick = fmod(floor(loom.y) + 3.0 * floor(loom.x) + 512.0, 4.0);
    float threads = stroke(fract(loom.y) - 0.5, 0.18, aa * 34.0)
                  * window(fract(loom.x), 0.02, 0.98, 0.23) * (pick < 2.0 ? 1.0 : 0.27);
    float gleam = 0.5 + 0.5 * cos((p.y - p.x * 0.44) * 13.0 - m.y * 5.4 + m.x * 2.8);
    float3 mint = mix(float3(0.16, 0.53, 0.48), float3(0.77, 1.0, 0.87), gleam);
    float3 silver = mix(float3(0.57, 0.70, 0.81), float3(1.0, 0.95, 0.80), saturate(0.48 + 0.62 * m.x));
    return {saturate(tapes * 0.92 + swatch * threads), gleam, mix(mint, silver, tapes)};
}

// The Bund: two variable-width steam ribbons open above the photographed espresso cup.
static Impression espresso(float2 p, float3 m, float3 seed, float aa) {
    float rise = (0.636 - p.y) / 0.40;
    float t = saturate(rise);
    float center = 0.515 - 0.054 * sin(6.0 * t) + 0.046 * t + 0.017 * sin(13.2 * t);
    float opening = (0.012 + 0.055 * sin(3.05 * t)) * sin(6.6 * t - 0.47 + 0.25 * seed.x);
    float left = p.x - center - opening;
    float right = p.x - center + opening * 0.73;
    float vapor = window(rise, -0.03, 1.05, 0.13);
    float main = stroke(left, 0.0035 + 0.009 * sin(3.14 * t), aa);
    float fine = stroke(left - 0.017, 0.002, aa) + stroke(right, 0.0045, aa);
    float rim = length((p - float2(0.513, 0.638)) / float2(0.085, 0.018));
    float copper = stroke((rim - 1.0) * 0.025, 0.0023, aa);
    float warmth = smoothstep(-0.65, 0.7, m.y * 0.9 - m.x * 0.62 + t - 0.38);
    float gleam = 1.0 - smoothstep(0.04, 0.48, abs(t - (0.44 + m.y * 0.44 - m.x * 0.24)));
    float3 pigment = mix(float3(0.93, 0.39, 0.15), float3(1.0, 0.88, 0.60), warmth);
    return {saturate(vapor * (main + 0.77 * fine) + copper), max(gleam, copper * warmth), pigment};
}

// Monza: a swept crowd banner with three ink separations. Light catches fold after fold.
static Impression tifosi(float2 p, float3 m, float3 seed, float aa) {
    float x = p.x;
    float along = (x - 0.34) / 0.74;
    float fold = sin(along * (8.4 + seed.x * 1.8) - 1.1);
    float hem = 0.37 + 0.047 * fold - 0.085 * along + 0.024 * sin(12.2 * along);
    float width = 0.10 + 0.045 * smoothstep(0.0, 1.0, along) + 0.017 * fold;
    float across = (p.y - hem) / width;
    float tip = 1.0 - smoothstep(0.0, 0.06, 0.13 * abs(across - 0.5) - along);
    float cloth = window(across, 0.0, 1.0, aa / width * 1.8) * tip * smoothstep(-0.02, 0.16, along);
    // The thin gaps in the screenprint keep the trees visible through the fabric.
    float hatching = 0.50 + 0.50 * smoothstep(-0.3, 0.35, sin((along + across * 0.028) * 195.0));
    float gleam = 0.5 + 0.5 * cos(along * 10.2 + across * 0.81 - m.x * 3.9 - m.y * 1.2);
    float3 red = mix(float3(0.56, 0.035, 0.075), float3(1.0, 0.31, 0.20), gleam);
    float3 pigment = across < 0.31 ? float3(0.18, 0.67, 0.46) : (across < 0.58 ? float3(0.98, 0.90, 0.73) : red);
    return {cloth * hatching, gleam, pigment};
}

// Incoming editions: spot varnish follows the actual poster contrast. With no image it picks
// up the event's own relief lettering. The screen position, pitch and phase belong to this UUID.
static Impression editionPrint(float2 p, float3 m, float3 seed, float3 accent, float3 paper,
                               float edge, int subject) {
    float2 axis = normalize(float2(0.38 + seed.x, seed.y * 1.5 - 0.65));
    float field = dot(p, axis);
    float across = dot(p, float2(-axis.y, axis.x));
    float pitch = 14.0 + 11.0 * seed.z;
    float grain;
    float3 metal = mix(accent, float3(0.94, 0.89, 0.77), 0.50);
    switch (subject) {
        case 0:
            field += 0.18 * sin(5.0 * p.y);
            grain = stroke(fract(field * pitch) - 0.5, 0.065, 0.035);
            break;
        case 1: {
            field = p.x - p.y * (0.45 + seed.y);
            float2 cell = fract(float2(field, across) * (1.8 * pitch));
            grain = stroke(cell.y - 0.5, 0.14, 0.045) * window(cell.x, 0.02, 0.95, 0.19);
            break;
        }
        case 2:
            field = p.y + 0.11 * sin(7.0 * p.x + seed.z * 3.0) + 0.05 * sin(14.0 * across);
            grain = stroke(fract(field * pitch * 0.65) - 0.5, 0.08 + 0.055 * sin(p.x * 6.0), 0.028);
            metal = float3(1.0, 0.78, 0.53);
            break;
        case 3: {
            field += 0.15 * sin(p.x * 10.0 + seed.z * 5.0);
            float fold = fract(field * (3.5 + 2.0 * seed.y));
            grain = window(fold, 0.16, 0.65, 0.08) * (0.55 + 0.45 * cos(across * pitch * 7.0));
            break;
        }
        case 4:
            field = p.x + 0.32 * p.y + 0.18 * sin(p.x * 5.0);
            grain = window(fract(field * pitch), 0.10, 0.82, 0.08)
                  * stroke(fract(across * pitch * 0.7) - 0.50, 0.10, 0.035);
            break;
        default:
            grain = pow(0.5 + 0.5 * cos(field * pitch * 7.0 + luma(paper) * 8.0), 4.0);
            break;
    }
    float density = luma(paper);
    float midtones = window(density, 0.08, 0.82, 0.17);
    float sweep = 0.5 + 0.5 * cos(field * 7.3 - m.x * (2.9 + seed.x) + m.y * (1.9 + seed.z) + seed.y * 4.0);
    float3 localInk = mix(accent, paper / max(0.30, max(paper.r, max(paper.g, paper.b))), 0.42);
    return {saturate(edge * 0.91 + grain * midtones * 0.68),
            sweep, mix(localInk, metal, smoothstep(0.06, 0.91, sweep))};
}

// A diffuse graphite substrate, a brushed grain fixed to the stock, and a moving strip-light.
// All lengths are in points so the bevel reads consistently on different display densities.
static float3 cardStock(float2 position, float2 size, float3 motion, float3 accent, float seed) {
    float2 uv = position / max(size, 1.0);
    float2 grainCell = floor(position * float2(0.65, 2.7));
    float3 hash = fract(float3(grainCell.xyx) * 0.1031 + seed);
    hash += dot(hash, hash.yzx + 33.33);
    float grain = fract((hash.x + hash.y) * hash.z) - 0.5;
    float distance = uv.x * 0.71 + uv.y * 0.34 - 0.49 - 0.54 * motion.x + 0.32 * motion.y;
    float satin = exp(-distance * distance * 14.0);
    float narrow = exp(-distance * distance * 165.0);
    float incidence = saturate(length(motion.xy));
    float3 stock = float3(0.038, 0.042, 0.052) + accent * 0.027;
    float3 sheen = mix(float3(0.73, 0.79, 0.85), accent, 0.13);
    return stock + sheen * (satin * 0.087 + narrow * (0.018 + incidence * 0.076))
         + grain * (0.025 + satin * 0.016);
}

[[ stitchable ]] half4 posterFoil(float2 position, SwiftUI::Layer artwork, float2 size, float3 motion,
                                 half4 accent, float style, float registered, float3 seed) {
    half4 ink = artwork.sample(position);
    if (ink.a < 0.001h || any(size < 1.0)) return ink;
    float2 uv = position / size;
    float2 photo = (position - size * 0.5) / max(size.x, size.y) + 0.5;
    float3 paper = float3(ink.rgb) / float(ink.a);
    int subject = int(style);
    float edge = 0.0;
    if (registered < 0.5 || subject == 0) {
        float3 right = float3(artwork.sample(position + float2(1.25, 0.0)).rgb);
        float3 down = float3(artwork.sample(position + float2(0.0, 1.25)).rgb);
        edge = saturate((length(right - paper) + length(down - paper)) * 2.30);
    }
    float aa = 0.48 / max(size.x, size.y);
    Impression mark;
    if (registered < 0.5) mark = editionPrint(uv, motion, seed, float3(accent.rgb), paper, edge, subject);
    else if (subject == 0) mark = airflow(photo, motion, seed, aa, edge);
    else if (subject == 1) mark = textile(photo, motion, seed, aa, luma(paper));
    else if (subject == 2) mark = espresso(photo, motion, seed, aa);
    else mark = tifosi(photo, motion, seed, aa);

    float intensity = saturate(motion.z + 0.13 * abs(motion.x));
    float varnish = mark.coverage * (0.23 + intensity * (0.29 + 0.46 * mark.exposure));
    float3 reflected = mix(mark.pigment, float3(1.0), 0.19 * intensity * mark.exposure * mark.exposure);
    float header = 1.0 - smoothstep(0.04, 0.37, uv.y);
    float footer = smoothstep(0.45, 1.0, uv.y) * (0.42 + 0.58 * (1.0 - smoothstep(0.28, 0.86, uv.x)));
    float shade = 0.87 - 0.44 * header - 0.62 * footer;
    float3 stock = cardStock(position, size, motion, float3(accent.rgb), seed.z);
    float density = luma(paper);
    float3 etching = mix(float3(density), paper, 0.48) * shade;
    float imageWeight = 0.46 + 0.28 * smoothstep(0.10, 0.70, density);
    float3 surface = stock + etching * imageWeight;
    float polish = pow(mark.exposure, 5.0) * intensity;
    reflected = mix(reflected, float3(0.96, 0.97, 1.0), polish * 0.30);
    return half4(half3(mix(surface, reflected, varnish)) * ink.a, ink.a);
}

// Fixed grating in print coordinates. The observer changes, the grooves don't.
// Roll sweeps the strip light, pitch changes the diffraction order independently.
static float3 diffract(float coordinate, float3 light, float facet) {
    float order = coordinate + 0.54 * light.x - 0.81 * light.y + 0.18 * light.z + facet;
    float3 bands = 0.5 + 0.5 * cos(6.2831853 * (order + float3(0, 0.33, 0.66)));
    return 0.14 + 0.86 * bands * (1.5 - 0.5 * bands);
}

// BEGIN PRESS OPTICS
// Positions, radii and screening in card-width units. Only the incident
// light changes. The engraving cannot swim across a flat photograph.
static float3 pressLight(float3 sensor) {
    // A short acceleration normal to the screen has no roll or pitch. Use
    // the filtered pulse to move the strip light and let it ease back.
    float impulse = saturate(sensor.z - length(sensor.xy));
    return float3(sensor.xy + float2(0.39, -0.22) * impulse, sensor.z);
}

static float beam(float x, float width) {
    float d = x / width;
    return exp(-d * d);
}

static float incision(float x, float radius, float aa) {
    float blur = max(aa, 0.00001);
    return (1.0 - smoothstep(radius - blur, radius + blur, abs(x))) * min(1.0, 1.5 * radius / blur);
}

static float3 burnish(float3 ink, float3 tint, float power) {
    return ink + (1.0 - ink) * tint * saturate(power);
}

// A graded screen of individual foiled dots on the two flanks of the trophy.
static float3 crownPress(float2 p, float3 ink, float relief, float3 light, float aa) {
    float2 q = float2(abs(p.x - 0.5), (p.y - 0.67) / 1.586);
    float r = length(q);
    float a = atan2(q.y, q.x + 0.0001);
    float ring = floor(r * 94.0) + 0.5;
    float2 cell = float2(r * 94.0 - ring, fract(a * ring) - 0.5);
    float gate = smoothstep(0.206, 0.267, q.x) * window(p.y, 0.068, 0.932, 0.155);
    float envelope = beam(r - 0.373, 0.045) + 0.81 * beam(r - 0.476, 0.037);
    float radius = (0.112 + 0.256 * envelope) * smoothstep(0.268, 0.325, r);
    float screen = incision(length(cell), radius, 60.0 * aa) * (0.40 + 0.60 * envelope);
    float line = incision(abs(r - 0.425) - 0.004, 0.00065, aa) * 0.61;
    float axis = (p.x - 0.5) - light.x * 0.49 + light.y * 0.23;
    float turn = a + 0.44 + 0.67 * light.y - 1.25 * light.x * (p.x < 0.5 ? -1.0 : 1.0);
    float flash = beam(turn + 3.2 * (r - 0.428), 0.29) + 0.34 * beam(axis, 0.19);
    float3 gold = float3(1.0, 0.77, 0.42);
    float3 spectrum = diffract(2.18 * r - 0.48 * a + 0.08, light, 0.0);
    float3 leaf = mix(float3(0.40, 0.92, 0.79), gold, smoothstep(0.374, 0.453, r));
    leaf = mix(leaf, spectrum, 0.084 + 0.31 * saturate(flash) + 0.45 * light.z);
    leaf = mix(leaf, float3(1.0, 0.96, 0.82), 0.41 * beam(turn, 0.092));
    float press = gate * max(screen, line) * (0.47 + (0.47 + 0.50 * light.z) * flash);
    float ridge = axis + 0.028 * sin(18.0 * p.y);
    float bronze = saturate(1.8 * (ink.r - ink.b) + 0.76 * relief + 0.19 * luma(ink));
    float glint = (0.42 + 0.58 * light.z) * (0.66 * beam(ridge, 0.10) + 0.49 * beam(ridge - 0.11, 0.026));
    float3 polished = burnish(ink, float3(1.0, 0.87, 0.59), bronze * glint);
    return burnish(polished, leaf, press);
}

// Shanghai. The grooved vermilion sun is occluded by the ivory skyline.
// Porcelain and red enamel each have a different, achromatic clear coat.
static float3 shanghaiPress(float2 p, float3 ink, float relief, float3 light, float aa) {
    float2 q = (p - float2(0.707, 0.267)) * float2(1.0, 0.63052);
    float r = length(q);
    float red = smoothstep(0.152, 0.346, ink.r - ink.g);
    float disc = (1.0 - smoothstep(0.126, 0.133, r)) * red;
    float groove = incision(fract(r * 159.0) - 0.5, 0.125, aa * 110.0);
    float edge = incision(r - 0.124, 0.0014, aa);
    float2 normalized = q / max(0.001, r);
    float angle = 0.63 + 1.52 * light.x - 0.74 * light.y;
    float flash = beam(dot(normalized, float2(cos(angle), sin(angle))), 0.32);
    float3 leaf = float3(1.0, 0.703, 0.30);
    float3 outInk = burnish(ink, leaf, disc * (max(groove * 0.71, edge) * (0.38 + 0.56 * flash) + 0.18 * flash));
    float axis = p.x - 0.49 + 0.25 * (p.y - 0.5) - 0.53 * light.x + 0.19 * light.y;
    float china = window(p.y, 0.021, 0.581, 0.086) * (1.0 - red);
    float ridge = beam(axis, 0.156) + 0.3 * beam(axis + 0.185, 0.028);
    float porcelain = smoothstep(0.32, 0.65, luma(ink));
    float exposure = 0.54 * china * porcelain * ridge * (0.49 + 0.51 * relief);
    float glaze = window(p.y, 0.405, 0.863, 0.061) * saturate(0.51 * red + 0.65 * relief);
    float strokeAxis = p.x + p.y * 0.48 - 0.8 - 0.51 * light.x - 0.25 * light.y;
    float shine = (0.40 + 0.60 * light.z) * (0.18 * beam(strokeAxis, 0.091) + 0.34 * beam(strokeAxis + 0.084, 0.023));
    return burnish(outInk, float3(1.0, 0.94, 0.83), exposure + glaze * shine);
}

// Night Watch. The emitting LED ink and its red reflections stay saturated.
// A strip-light travels over the brushed gantry and the wet starting box.
static float3 gridPress(float2 p, float3 ink, float relief, float3 light, float aa) {
    float shield = 1.0 - smoothstep(0.06, 0.31, ink.r - ink.g);
    float axis = p.x - 0.52 - 0.51 * light.x + 0.21 * light.y;
    float glint = beam(axis + 0.21 * (p.y - 0.26), 0.136);
    float housing = window(p.y, 0.0, 0.598, 0.070) * saturate(1.28 * relief + 0.68 * luma(ink));
    float lamp = housing * (0.31 * glint + 0.35 * beam(axis - 0.18, 0.021));
    float road = window(p.y, 0.572, 0.974, 0.076);
    float ripples = 0.5 + 0.5 * cos(798.0 * p.y + 2.1 * sin(21.0 * p.x));
    float sweep = axis - (p.x - 0.5) * (p.y - 0.61) * 1.92 + 0.17 * light.y;
    float beamOnRoad = 0.32 * beam(sweep, 0.117) + 0.17 * beam(sweep + 0.15, 0.031);
    float wet = road * saturate(1.17 * relief + luma(ink) + 0.10 * ripples) * beamOnRoad;
    float checks = window(p.y, 0.796, 0.835, 0.006) * smoothstep(0.122, 0.29, luma(ink));
    float ruled = incision(fract((p.x + p.y * 0.63) * 135.0) - 0.5, 0.17, 90.0 * aa);
    float metalInk = checks * (0.31 + 0.39 * ruled) * beam(axis + p.y * 0.11, 0.252);
    float power = (0.48 + 0.52 * light.z) * (lamp + wet) + metalInk;
    return burnish(ink, float3(0.76, 0.88, 1.0), shield * power);
}

// Silverstone. A matching pair of engine-turned chapters and an independent
// reflection around each centre-lock hub. Rubber and green lacquer stay dark.
static float3 silverstonePress(float2 p, float3 ink, float relief, float3 light, float aa) {
    float2 q = float2(min(p.x, 1.0 - p.x) + 0.042, (p.y - 0.416) / 1.586);
    float r = length(q);
    float a = atan2(q.y, q.x);
    float side = p.x < 0.5 ? 1.0 : -1.0;
    float phase = a + 0.81 + 0.96 * light.x * side - 0.59 * light.y;
    float roll = beam(phase + 2.5 * (r - 0.215), 0.23);
    float gate = (1.0 - smoothstep(0.29, 0.389, p.y)) * (1.0 - smoothstep(0.245, 0.299, q.x));
    float radius = r + 0.012 * cos(18.0 * a + 31.0 * r);
    float counter = r + 0.012 * cos(18.0 * a - 31.0 * r);
    float face = incision(fract(radius * 112.0) - 0.5, 0.096, aa * 91.0);
    float back = incision(fract(counter * 112.0) - 0.5, 0.083, aa * 91.0);
    float lathe = max(face, 0.58 * back) * window(r, 0.165, 0.335, 0.022);
    float minor = incision(fract(a * 28.648 + 0.5) - 0.5, 0.076, aa * 112.0);
    float major = incision(fract(a * 5.7296 + 0.5) - 0.5, 0.024, aa * 25.0);
    float ticks = max(minor * window(r, 0.128, 0.145, 0.003), major * window(r, 0.110, 0.145, 0.003));
    float rims = incision(abs(r - 0.151) - 0.0032, 0.00084, aa);
    float plate = gate * max(0.71 * lathe, max(rims, ticks)) * (0.48 + 0.75 * roll);
    float3 gilt = mix(float3(0.82, 0.49, 0.17), float3(1.0, 0.92, 0.65), 0.18 + 0.77 * roll);
    float3 outInk = burnish(ink, gilt, plate);
    float2 hub = (p - float2(p.x < 0.5 ? 0.156 : 0.804, 0.647)) * float2(1.586, 1.0);
    float wheel = 1.0 - smoothstep(0.102, 0.12, length(hub));
    float ray = hub.x * side - 0.41 * hub.y - 0.10 * light.x + 0.079 * light.y;
    float axis = p.x + 0.17 * p.y - 0.59 - 0.5 * light.x + 0.23 * light.y;
    float chrome = mix(beam(axis, 0.158), beam(ray, 0.036), wheel);
    float silver = smoothstep(0.085, 0.47, luma(ink));
    float mask = window(p.y, 0.348, 0.881, 0.058) * (1.0 - 0.79 * smoothstep(0.013, 0.07, ink.g - ink.r));
    float exposure = saturate(0.75 * relief + 0.65 * silver) * (0.39 + 0.61 * silver);
    return burnish(outInk, float3(1.0, 0.88, 0.68), mask * exposure * (0.76 * chrome + 0.20 * beam(axis - 0.17, 0.05)));
}

// A single precision die for the apex prints. The event determines the
// bend, screen ruling, track centre and register before the phone moves.
static float3 apexPress(float2 p, float3 sensor, float3 trim, float design, float aa) {
    float3 light = pressLight(sensor);
    float x = trim.y > 0.5 ? 1.0 - p.x : p.x;
    float y = (p.y - 0.442) / 1.586;
    float shift = 0.045 + trim.x * 0.062;
    float bend = 0.281 + 0.056 * trim.z;
    float curve = y + shift * sin(6.1 * (x - bend) + 0.14 + 0.79 * trim.z);
    float2 q = float2(min(x - bend, 0.0), curve);
    float r = length(q);
    float path = min(x - bend, 0.0);
    float arc = atan2(path, abs(curve) + 0.0001) * r + max(x - bend, 0.0);
    float distance = r - (0.224 + 0.041 * trim.y);
    float frequency = 79.0 + 22.0 * trim.x;
    float2 cell = fract(float2(distance, arc) * frequency + 0.5) - 0.5;
    float field = beam(distance - 0.063, 0.041) + 0.82 * beam(distance + 0.072, 0.048);
    float screen = incision(length(cell), 0.086 + 0.283 * field, 0.63 * aa * frequency);
    float ruling = incision(fract(distance * 153.0) - 0.5, 0.148, aa * 115.0);
    float track = window(distance, -0.028, 0.012, 0.002);
    float rail = incision(abs(distance + 0.008) - 0.027, 0.0017, aa);
    float hairline = incision(abs(distance + 0.008) - 0.032, 0.00066, aa);
    float axis = p.x + 0.27 * (p.y - 0.5) - 0.5 - light.x * 0.57 + light.y * 0.18;
    float roll = cos(6.4 * arc + 0.92 * trim.z + 2.6 * light.x - 2.4 * light.y);
    float flash = 0.84 * beam(axis, 0.163) + 0.53 * beam(roll, 0.31);
    float3 rose = float3(1.0, 0.12, 0.444);
    float3 copper = float3(1.0, 0.584, 0.215);
    float3 base = mix(rose, copper, 0.48 + 0.42 * cos(6.5 * arc - 0.88 + trim.z));
    float3 spectral = diffract(arc * 0.821 + 2.3 * distance + trim.z + 0.15, light, 0.0);
    if (design < 0.5) {
        // Brushed palladium. Alternate exposed squares and opaque ink.
        float2 tile = float2(distance, arc) * (36.0 + 12.0 * trim.x);
        float2 box = abs(fract(tile) - 0.5);
        float even = fract(0.5 * (floor(tile.x) + floor(tile.y)));
        float face = incision(max(box.x, box.y), 0.41, aa * 37.0);
        float facet = 0.28 * beam(roll + (box.x - box.y) * 1.62, 0.22);
        screen = face * mix(0.49 + facet, 0.13 + 0.12 * ruling, step(0.25, even));
        base = mix(float3(0.124, 0.634, 0.642), float3(0.96, 0.99, 1.0), 0.49 + 0.47 * roll);
        spectral = mix(base, spectral, 0.32);
    } else if (design > 1.5) {
        // Grooved brass. Illuminate the two faces of each ridge in sequence.
        float curl = distance + 0.0037 * sin(arc * 49.0 + trim.z * 6.0);
        float stepIndex = curl * (93.0 + 18.0 * trim.x);
        float stripe = incision(fract(stepIndex) - 0.5, 0.104, aa * 71.0);
        float glint = beam(roll - 1.67 * distance - 0.095, 0.13);
        screen = stripe * (0.56 + 0.44 * glint);
        base = mix(float3(0.81, 0.345, 0.093), float3(1.0, 0.893, 0.577), 0.53 + 0.43 * roll);
        spectral = mix(base, float3(1.0, 0.964, 0.829), saturate(0.28 * flash + glint));
    }
    float3 foil = mix(base, spectral, 0.17 + 0.64 * saturate(0.73 * flash + 0.62 * light.z));
    float3 edge = mix(float3(0.93, 0.82, 0.68), spectral, 0.42 + 0.38 * light.z);
    edge = mix(edge, float3(1.0), 0.71 * beam(axis, 0.064));
    float grain = cos((p.y * 0.63 + x) * 931.0) * cos((p.y * 0.63 - x) * 426.0);
    float3 stock = float3(0.051, 0.050, 0.065) + 0.011 * grain;
    float header = smoothstep(0.237, 0.391, abs(p.x - 0.50)) * (1.0 - smoothstep(0.054, 0.169, p.y));
    float footer = window(p.x, 0.09, 0.91, 0.21) * smoothstep(0.679, 0.804, p.y);
    float knockout = 1.0 - 0.95 * max(header, footer);
    stock += base * (0.030 * field + 0.031 * track);
    float ink = max(field * screen * (0.55 + 0.61 * flash), track * (0.21 + 0.24 * ruling + 0.49 * flash));
    stock = burnish(stock, foil, ink * knockout);
    return burnish(stock, edge, max(rail, hairline) * (0.38 + 0.61 * flash) * knockout);
}

// Commissioned photographs. Their margins are uncoated type stock. Inside
// the image, a different local response follows each material's relief.
static float3 eventPress(float2 p, float3 ink, float relief, float3 light, float plate, float aa) {
    float lum = luma(ink);
    float scan = 0.48 * light.x - 0.23 * light.y;
    float3 tint;
    float coverage;
    float sweep;
    if (plate < 11.5) {
        float wind = p.x - 0.674 - 0.213 * (p.y - 0.32) + 0.052 * sin(6.3 * p.y);
        float fin = incision(fract(113.0 * wind) - 0.5, 0.12, 78.0 * aa);
        float metal = smoothstep(0.074, 0.33, lum);
        coverage = smoothstep(0.406, 0.548, p.x) * saturate(0.55 * relief + 0.73 * metal + 0.18 * fin);
        sweep = wind - 0.68 * scan;
        tint = float3(0.549, 1.0, 0.902);
    } else if (plate < 12.5) {
        float tape = p.x - 0.145 - 0.29 * (p.y - 0.22);
        float weave = incision(fract((tape + p.y * 0.94) * 124.0) - 0.5, 0.16, 94.0 * aa);
        coverage = (1.0 - smoothstep(0.39, 0.62, lum)) * (1.0 - smoothstep(0.44, 0.61, p.x));
        coverage *= saturate(0.59 * relief + 0.32 * weave + 0.66 * lum);
        sweep = tape + 0.29 * (p.y - 0.43) - 0.64 * scan;
        tint = float3(0.718, 0.920, 0.829);
    } else if (plate < 13.5) {
        float2 q = (p - float2(0.718, 0.583)) * float2(1.0, 0.903);
        float cup = window(length(q), 0.049, 0.245, 0.068);
        float steam = beam(p.x - 0.716 - 0.029 * sin(p.y * 24.0), 0.047) * window(p.y, 0.126, 0.432, 0.09);
        coverage = saturate(cup * (0.4 + 0.74 * relief + ink.r - ink.b) + steam * 0.57);
        sweep = q.x - 0.16 * q.y - 0.39 * scan;
        tint = float3(1.0, 0.654, 0.326);
    } else if (plate < 14.5) {
        float fold = p.x - p.y * 0.414 + 0.07 * sin(7.8 * p.y);
        float threads = incision(fract((p.y - 0.84 * p.x) * 114.0) - 0.5, 0.18, 81.0 * aa);
        coverage = smoothstep(0.21, 0.66, ink.r) * (1.0 - smoothstep(0.42, 0.67, p.x));
        coverage *= saturate(0.32 + relief + 0.42 * threads);
        sweep = fold - scan * 0.46 + light.y * (p.y - 0.5) * 0.29;
        tint = float3(1.0, 0.464, 0.157);
    } else if (plate < 15.5) {
        float papaya = smoothstep(0.08, 0.58, ink.r - ink.b);
        coverage = smoothstep(0.391, 0.522, p.x) * saturate(0.81 * relief + papaya * 0.59 + 0.17 * lum);
        sweep = p.x - 0.721 + 0.21 * (p.y - 0.51) - 0.61 * scan;
        tint = mix(float3(0.89, 0.92, 1.0), float3(1.0, 0.789, 0.414), papaya);
    } else {
        float ribs = abs(p.x - 0.22) - 0.087 - (p.y - 0.35) * 0.079;
        float floorLine = incision(fract(p.y * 81.0) - 0.5, 0.13, 56.0 * aa);
        coverage = (1.0 - smoothstep(0.441, 0.55, p.x)) * saturate(0.61 * relief + lum * (0.42 + floorLine));
        sweep = ribs + (p.y - 0.411) * light.y * 0.28 - 0.26 * scan;
        tint = mix(float3(0.577, 0.95, 1.0), float3(1.0, 0.77, 0.328), smoothstep(0.026, 0.18, ink.r - ink.b));
    }
    float shine = 0.52 * beam(sweep, 0.089) + 0.28 * beam(sweep + 0.099, 0.021);
    return burnish(ink, tint, coverage * shine * (0.41 + 0.59 * light.z));
}

static float3 photoPress(float2 p, float3 ink, float relief, float3 sensor, float plate, float aa) {
    float3 light = pressLight(sensor);
    if (plate < 1.5) return crownPress(p, ink, relief, light, aa);
    if (plate < 2.5) return shanghaiPress(p, ink, relief, light, aa);
    if (plate < 3.5) return gridPress(p, ink, relief, light, aa);
    if (plate < 5.5) return silverstonePress(p, ink, relief, light, aa);
    return eventPress(p, ink, relief, light, plate, aa);
}
// END PRESS OPTICS

[[ stitchable ]] half4 printedStock(float2 pos, SwiftUI::Layer art, float2 size,
                                   float3 light, float plate, float scale) {
    half4 pixel = art.sample(pos);
    if (pixel.a < 0.001h || any(size < 1.0)) return pixel;
    float3 ink = float3(pixel.rgb) / float(pixel.a);
    float2 delta = min(float2(1.0), max(size - pos, float2(0.0)));
    float3 dx = float3(art.sample(pos + float2(delta.x, 0.0)).rgb) - ink;
    float3 dy = float3(art.sample(pos + float2(0.0, delta.y)).rgb) - ink;
    float relief = saturate(3.8 * (length(dx) + length(dy)));
    float aa = 1.05 / (size.x * max(1.0, scale));
    float3 colour = photoPress(pos / size, ink, relief, light, plate, aa);
    return half4(half3(saturate(colour)) * pixel.a, pixel.a);
}

[[ stitchable ]] half4 hairpinStock(float2 pos, half4 pixel, float2 size,
                                    float3 light, float3 trim, float design, float scale) {
    if (any(size < 1.0)) return pixel;
    float aa = 1.05 / (size.x * max(1.0, scale));
    return half4(half3(saturate(apexPress(pos / size, light, trim, design, aa))) * pixel.a, pixel.a);
}

// Engine-turned foil under the serial number. The two families of fine
// engraved curves are fixed to the reverse, with a separate glint on each.
[[ stitchable ]] half4 reverseStock(float2 position, half4 ink, float2 size, float3 motion,
                                    half4 accent, float seed) {
    if (ink.a < 0.001h || any(size < 1.0)) return ink;
    float3 stock = cardStock(position, size, motion, float3(accent.rgb), seed);
    float2 uv = position / size;
    float2 q = (uv - float2(0.79, 0.50)) * float2(1.586, 1.0);
    float r = length(q);
    if (r > 0.09 && r < 0.55) {
        float angle = atan2(q.y, q.x);
        float phase = 6.2831853 * seed;
        float lobes = 7.0 + floor(seed * 4.0);
        float lobe = lobes * angle + phase;
        float2 radii = r * (1.0 + float2(0.112*sin(lobe), 0.089*cos(lobe + 3.4*r)));
        float pitch = min(225.0, size.y*1.2);
        float2 grooves = 0.5 + 0.5*cos(radii*pitch + phase);
        float2 ridges = grooves*grooves*grooves;
        float paper = window(r, 0.11, 0.50, 0.14) * smoothstep(0.49, 0.74, uv.x);
        float sweep = angle * 2.0 + phase - 3.6*motion.x + 2.4*motion.y;
        float2 gleam = max(float2(0), float2(sin(sweep), cos(sweep + 4.0*r)));
        float strength = dot(ridges, 0.28 + 0.72*gleam*gleam);
        float3 hue = diffract(r*2.4 + seed, motion, 0.16*sin(3.0*angle));
        float incidence = saturate(max(length(motion.xy), motion.z));
        float3 nickel = mix(float3(0.67, 0.73, 0.82), hue, 0.43 + 0.52*incidence);
        stock += (1.0 - stock) * nickel * paper * strength * (0.073 + 0.16*incidence);
    }
    return half4(half3(saturate(stock)) * ink.a, ink.a);
}

// The car is a separate RGBA plate. Shade the exposed substrate only.
[[ stitchable ]] half4 circuitLacquer(float2 pos, half4 pixel, float2 size,
                                     float3 light, float seed, float lava) {
    if (pixel.a < 0.001h || any(size < 1.0)) return pixel;
    float3 base = float3(pixel.rgb) / float(pixel.a);
    float2 uv = pos / size;
    float2 p = (uv - 0.5) * float2(1.586, 1.0);
    float lum = luma(base);
    float incidence = saturate(max(light.z, length(light.xy)));
    float roll = 0.66*light.x - 0.26*light.y;
    float phi = seed*6.2831853;
    float field, mask, glint;
    if (lava < 0.5) {
        // A bowed ring of oil. Pigmented veins take foil; ivory paper stays matte.
        float r = length(p * float2(0.76, 1.15));
        float bend = sin(9.0*p.x + phi)*cos(8.0*p.y - phi);
        field = 1.65*r + 0.22*bend + 0.23*p.x;
        float sat = max(base.r, max(base.g, base.b)) - min(base.r, min(base.g, base.b));
        mask = saturate(sat*1.65 + 0.38*window(lum, 0.025, 0.6, 0.075));
        float angle = 4.5*p.x - 2.1*p.y + bend - 5.2*roll;
        glint = pow(0.5 + 0.5*cos(angle), 5.0);
    } else {
        // Broad molten reflections behind the black racing line, then a
        // separate, much finer fuchsia caustic inside the metal edge.
        float wave = sin(8.0*p.x + 2.1*p.y + phi + light.y*1.2);
        float molten = 0.11 * wave + 0.065*sin(17.0*p.y + 4.0*p.x + phi);
        field = p.x*0.87 + 0.34*p.y + molten;
        float edge = min(min(pos.x, size.x-pos.x), min(pos.y, size.y-pos.y)) / size.x;
        float rim = 1.0 - smoothstep(0.02, 0.032, edge);
        float d = field - roll;
        glint = exp(-27.0*d*d) + 0.42*exp(-180.0*(d+0.39)*(d+0.39));
        // The fuchsia border is stamped in a second direction. Narrow,
        // discontinuous bright ridges sit between dark folds in the foil.
        float warp = dot(p, float2(5.0, 6.6)) + 0.53*wave + 0.37*sin(phi + 18.0*p.y);
        float vein = 0.5 + 0.5*cos(5.1*warp + 7.3*molten + 4.7*roll + phi);
        float ridge = pow(vein, 10.0);
        float3 ruby = mix(float3(0.22, 0.014, 0.13), float3(0.99, 0.2, 0.55), vein);
        ruby += (1.0 - ruby) * ridge * (0.16 + 0.43*incidence);
        base = mix(base, ruby, 0.83*rim);
        glint += rim * ridge * 0.53;
        mask = mix(smoothstep(0.11, 0.45, lum), 0.21 + 0.43*vein, rim);
    }
    float3 spectrum = diffract(1.31*field + seed, light, 0);
    float groove = 0.94 + 0.06*cos(min(490.0, 1.2*size.x) * (p.x + p.y*0.12));
    float weight = saturate(mask * groove * (0.19 + 0.69*incidence) * (0.62 + 0.52*glint));
    float3 stock = mix(base, spectrum, weight);
    stock += (1.0-stock) * mask * glint * (0.12 + 0.33*incidence);
    return half4(half3(saturate(stock)) * pixel.a, pixel.a);
}

// A narrow die-cut edge is exposed around the silhouette, not over the
// tyres or the cockpit. Interior reflections follow silver clear-coat only.
[[ stitchable ]] half4 vehicleLacquer(float2 pos, SwiftUI::Layer artwork, float width,
                                      float3 light, float seed, float engraved) {
    half4 pixel = artwork.sample(pos);
    if (width < 1.0) return pixel;
    float radius = clamp(width * 0.0047, 0.66, 2.4);
    float2 x = float2(radius, 0), y = float2(0, radius);
    float4 around = float4(artwork.sample(pos + x).a, artwork.sample(pos - x).a,
                           artwork.sample(pos + y).a, artwork.sample(pos - y).a);
    float a = float(pixel.a);
    float outer = max(max(around.x, around.y), max(around.z, around.w));
    if (outer + a < 0.001) return pixel;
    float inner = min(min(around.x, around.y), min(around.z, around.w));
    float2 p = pos / width;
    float incidence = saturate(max(length(light.xy), light.z));
    float axis = p.x + 0.38*p.y - 0.61 - 0.48*light.x + 0.25*light.y;
    float shine = exp(-64.0*axis*axis) + 0.44*exp(-1230.0*(axis+0.09)*(axis+0.09));
    float3 hue = diffract(1.7*p.x - 0.53*p.y + seed, light, 0);
    float3 nickel = mix(float3(0.76, 0.81, 0.87), hue, 0.43 + incidence*0.54);
    if (engraved > 0.5) {
        // A silver die edge separates the orange body from the colour-changing
        // printed curve. The earlier ink-wash and lava plates keep their lip.
        nickel = mix(float3(0.94, 0.82, 0.70), hue, 0.11 + incidence * 0.21);
    }
    nickel += (1.0 - nickel) * saturate(shine * (0.68 + incidence));
    float3 colour = saturate(float3(pixel.rgb) / max(0.001, a));
    float silver = smoothstep(0.26, 0.8, luma(colour))
                 * (1.0 - smoothstep(0.08, 0.34, abs(colour.r - colour.b)));
    float bevel = saturate(a - inner);
    float spec = saturate((0.52*bevel + 0.43*silver*shine) * (0.21 + incidence));
    colour += (1.0 - colour) * nickel * spec;
    float lip = outer * (1.0 - a) * (engraved > 0.5 ? 0.64 : 0.87);
    return half4(half3(colour*a + nickel*lip), half(a + lip));
}

// Registered spot varnishes for the Studio masters. Work in artwork space,
// before parallax and lettering, so metallic ink stays attached to printed features.
[[ stitchable ]] half4 studioVarnish(float2 pos, SwiftUI::Layer artwork, float2 size,
                                     float3 light, float plate, float3 grating) {
    half4 pixel = artwork.sample(pos);
    if (pixel.a < 0.001h || any(size < 1.0)) return pixel;
    float2 p = pos / size;
    float3 ink = float3(pixel.rgb) / float(pixel.a);
    float lum = luma(ink);
    float3 dx = float3(artwork.sample(pos + float2(1.4, 0)).rgb) - ink;
    float3 dy = float3(artwork.sample(pos + float2(0, 1.4)).rgb) - ink;
    float relief = saturate(3.8 * (length(dx) + length(dy)));
    float peak, coverage;
    float3 metal;
    if (plate < 0.5) {
        // Visors, crown and plinth: two curved sweeps pick up the bright engraved ridges.
        float arc = length((p - float2(0.66, 0.54)) * float2(1, 0.66));
        float distance = arc + 0.16 * p.x - 0.32 - dot(light.xy, float2(0.28, -0.17));
        peak = exp(-38.0 * abs(distance)) + 0.36 * exp(-14.0 * abs(distance - 0.11));
        coverage = smoothstep(0.26, 0.50, p.x) * saturate(1.4 * lum + 0.8 * relief);
        metal = mix(float3(1.0, 0.69, 0.28), float3(0.52, 0.99, 0.91), saturate(0.4 + light.x));
    } else if (plate < 1.5) {
        // Paper facets: sharp offset ink edges flash in opposing directions.
        float axis = p.y < 0.83 - 0.64 * p.x ? p.x + 0.57*p.y : p.y - 0.44*p.x;
        float offset = fract(axis * 1.9 - light.x * 0.6 + light.y * 0.33);
        peak = exp(-12.0 * abs(offset - 0.5));
        coverage = saturate(relief * 1.7 + 0.38 * smoothstep(0.08, 0.48, ink.r - ink.b));
        metal = mix(float3(0.38, 0.96, 0.89), float3(1, 0.66, 0.42), saturate(p.y + light.y));
    } else if (plate >= 3.5) {
        // V2: restrict reflections to each print's subject and keep lettering matte.
        float tilt = light.x * 0.41 - light.y * 0.18;
        float axis;
        if (plate < 4.5) {
            axis = p.x - 0.25*p.y - 0.56 + 0.08*sin(p.y*4.0);
            coverage = smoothstep(0.37, 0.61, p.x) * saturate(lum*1.6 + relief);
            metal = float3(0.55, 1.0, 0.97);
        } else if (plate < 5.5) {
            axis = p.x + 0.31*p.y - 0.47;
            coverage = (1.0 - smoothstep(0.41, 0.56, p.x)) * saturate(relief + lum*1.9 + 0.19);
            metal = float3(0.79, 1.0, 0.88);
        } else if (plate < 6.5) {
            axis = length((p - float2(0.74, 0.58)) * float2(1.0, 0.72)) - 0.24;
            coverage = smoothstep(0.37, 0.45, p.x) * saturate(relief + ink.r - ink.b);
            metal = float3(1.0, 0.79, 0.36);
        } else if (plate < 7.5) {
            axis = p.x - 0.37 + 0.12*sin(8.0*p.y);
            coverage = (1.0 - smoothstep(0.36, 0.62, p.x)) * saturate(relief + ink.r);
            metal = float3(1.0, 0.55, 0.22);
        } else if (plate < 8.5) {
            axis = p.x + 0.18*p.y - 0.79;
            coverage = smoothstep(0.43, 0.52, p.x) * saturate(ink.r - ink.b + relief);
            metal = float3(1.0, 0.78, 0.45);
        } else if (plate < 9.5) {
            axis = abs(p.x - 0.219) - 0.083 + 0.045 * (p.y - 0.36);
            coverage = (1.0 - smoothstep(0.49, 0.57, p.x)) * saturate(relief + lum);
            metal = mix(float3(0.68, 1.0, 0.95), float3(1.0, 0.84, 0.32),
                        smoothstep(0.04, 0.44, ink.r - ink.b));
        } else if (plate < 10.5) {
            // Munich: a domed visor flanked by concentric ceiling ribs.
            float x = p.x - 0.5;
            float visor = window(p.x, 0.28, 0.72, 0.035)
                        * window(p.y - 0.85*x*x, 0.28, 0.56, 0.037);
            axis = x + 0.065 * sin(9.0 * p.y) + 0.11 * (p.y - 0.5);
            float stripe = smoothstep(0.16, 0.47, ink.r - ink.g);
            coverage = saturate(0.85 * visor + 0.81 * relief + 0.48 * lum) * (1.0 - 0.76 * stripe);
            metal = mix(float3(1, 0.86, 0.72), float3(0.6, 0.8, 1), visor);
        } else if (plate < 11.5) {
            // Silverstone: eccentric reflections run around both spoke wheels.
            float2 hub = float2(p.x < 0.5 ? 0.156 : 0.804, 0.647);
            float2 q = (p - hub) * float2(1.586, 1);
            float spokes = 1.0 - smoothstep(0.102, 0.117, length(q));
            axis = mix(p.x - 0.5 + p.y * 0.14, q.x * 2.0 - q.y, spokes);
            // Only the wires are bright inside a wheel. Keep the tyre rubber
            // and green enamel dark, even at the peak of a reflection.
            float chrome = smoothstep(0.1, 0.61, lum);
            float glaze = 1.0 - 0.65 * smoothstep(0.015, 0.09, ink.g - ink.r);
            coverage = window(p.y, 0.35, 0.85, 0.045) * glaze
                     * saturate((0.31 * spokes + 0.33 * relief + 0.42 * chrome) * (0.41 + chrome));
            metal = float3(1, 0.91, 0.70);
        } else {
            // Die-cut graphite and polished frame; leave the recessed swatches dark.
            axis = p.x - 0.5 + (p.y - 0.5) * (0.42 + grating.x);
            float mount = window(p.x, 0.32, 0.68, 0.07);
            coverage = saturate(0.74 * relief + (0.23 + 0.7 * mount) * window(lum, 0.1, 0.88, 0.17));
            metal = float3(0.83, 0.9, 1);
        }
        peak = exp(-10.0 * abs(axis - tilt)) + 0.23 * exp(-22.0 * abs(axis - tilt - 0.14));
    } else {
        // Expose long headlamp trails on the screen, keeping audience silhouettes matte.
        float lane = p.y + 0.12 * sin(6.0 * p.x) - light.y * 0.18;
        float beam = p.x - 0.54 - 0.52*light.x + 0.29*(lane - 0.46);
        peak = exp(-11.0 * abs(beam)) * (0.65 + 0.35*cos(31.0*lane));
        coverage = window(p.y, 0.10, 0.72, 0.1) * saturate(2.3 * lum + relief);
        metal = mix(float3(0.32, 0.69, 1.0), float3(1.0, 0.69, 0.37), smoothstep(-0.08, 0.16, ink.r - ink.b));
    }
    float incidence = saturate(max(light.z, length(light.xy)));
    float axis = p.x + 0.34 * p.y - 0.67 + 0.055 * sin(5.0*p.y + light.y*2.1)
               + grating.x * (p.y - 0.5);
    float d = axis - dot(light.xy, float2(0.69, -0.29));
    float satin = exp(-14.0*d*d);
    float glint = exp(-430.0*d*d);
    float2 cell = floor(pos * float2(0.82, 2.5));
    float3 h = fract(cell.xyx * 0.1031);
    h += dot(h, h.yzx + 33.33);
    float grain = fract((h.x + h.y) * h.z) - 0.5;
    float facet = floor((p.x - p.y * 0.36) * 24.0) * 0.019;
    float groove = sin(6.2831853 * (axis + p.y * 0.25) * min(88.0, size.x * 0.19));
    float3 spectrum = diffract(axis*1.76 + 0.34*p.y + 0.11*plate, light, facet + grain*0.055 + grating.z);
    float energy = coverage * saturate(peak*0.83 + satin*0.52 + glint*0.48)
                 * (0.33 + 0.64*incidence) * (0.94 + 0.06*groove);
    float3 coated = mix(ink, mix(metal, spectrum, 0.72 + 0.24*incidence), energy);
    if (plate > 9.5 && plate < 11.5) {
        // Split the varnish on the silhouette from the ground reflection.
        float x = p.x - 0.5;
        float visor = window(p.x, 0.28, 0.72, 0.026) * window(p.y - x*x, 0.29, 0.56, 0.025);
        float body = plate > 10.5 ? window(p.y, 0.35, 0.83, 0.045) : visor;
        float caustic = p.y - 0.846 - 0.082 * light.y + x * 0.044;
        float floorLight = exp(-700.0 * caustic * caustic) * window(p.x, 0.05, 0.95, 0.18);
        float contour = saturate(relief*1.6) * body;
        float3 edgeTint = diffract(1.32*p.x + 0.13*sin(p.y*12), light, 0.0);
        float mask = saturate(contour * (plate > 10.5 ? 0.29 : 0.57) + floorLight*0.69);
        coated += (1.0 - coated) * edgeTint * mask * (0.19 + 0.8*incidence);
        // Broad wave from the back foil, seen through the negative space only.
        float clearance = plate > 10.5 ? 0.25 * window(p.y, 0.20, 0.43, 0.08)
                                       : smoothstep(0.2, 0.29, abs(x)) * window(p.y, 0.06, 0.83, 0.12);
        float wave = sin(p.x * 15.0 + 1.3*light.x) * (0.13 + 0.055*light.y);
        float echo = p.y - 0.4 - wave - 0.19*light.y;
        float ribbon = exp(-240.0*echo*echo) + 0.32*exp(-920.0*(echo-0.073)*(echo-0.073));
        coated += (1.0 - coated) * spectrum * clearance * ribbon * (0.11 + 0.4*incidence);
        if (plate > 10.5) {
            // Reflected streaks in the lacquer behind the car. The letterpress
            // at top centre and the cockpit opening both stay uncoated.
            float sky = 1.0 - smoothstep(0.33, 0.412, p.y);
            float fan = abs(x) + 0.24*p.y + 0.032*sin(6.0*p.y + 3.0*light.y);
            float ray = fan - 0.41 - 0.24*light.x*sign(x) - 0.09*light.y;
            float shine = exp(-92.0*ray*ray) + 0.33*exp(-530.0*(ray-0.15)*(ray-0.15));
            float3 hue = diffract(fan*2.6 + 0.41*p.y, light, 0.21*step(0.0, x));
            float foil = sky * shine * smoothstep(0.10, 0.32, abs(x)) * (0.057 + incidence*0.49);
            coated += (1.0 - coated) * hue * foil;
        }
    }
    // Tiny separately oriented facets in the gold leaf and pearl substrate.
    if (plate > 11.5) {
        // A different die for each event. Shear around the optical centre
        // without moving the image, its recesses or the matte lettering.
        float2 die = float2(p.x + grating.x*(p.y - 0.5), p.y) * grating.y;
        float2 tile = float2(die.x + 0.21*die.y, die.y + 0.12*sin(7*die.x)) * float2(42, 27);
        float2 at = floor(tile);
        float3 f = fract(at.xyx * float3(0.1031, 0.11369, 0.13787));
        f += dot(f, f.yzx + 31.32);
        float angle = fract((f.x + f.y)*f.z);
        float flash = pow(saturate(cos(6.2831853*(angle + d*0.8 - light.y*0.52))), 8.0);
        float2 local = abs(fract(tile)-0.5);
        float leaf = (1.0 - smoothstep(0.34, 0.49, max(local.x, local.y)))
                   * smoothstep(0.65, 0.92, lum) * window(p.y, 0.02, 0.79, 0.14);
        float3 tint = abs(plate - 13.0) < 0.5 ? float3(1, 0.76, 0.32) : float3(0.78, 0.83, 0.93);
        float3 flake = mix(tint, mix(float3(1), spectrum, 0.65*incidence), flash);
        coated = mix(coated, flake, leaf * (0.27 + flash*0.5));
        if (plate < 12.5) {
            // Alternating silver checks, each cut along a diagonal.
            float2 grid = die * float2(28, 18);
            float parity = abs(fmod(floor(grid.x) + floor(grid.y), 2.0));
            float split = step(fract(grid.x), fract(grid.y));
            float3 prism = diffract(die.x*1.23 - die.y*0.44, light, parity*0.28 + split*0.09 + grating.z);
            float check = window(p.y, 0.06, 0.8, 0.08) * smoothstep(0.63, 0.94, lum);
            float strength = (0.18 + 0.21*parity + 0.12*split) * (0.62 + incidence);
            coated = mix(coated, prism, check * strength * (0.35 + 0.65*satin));
        } else if (plate < 13.5) {
            float flutes = die.x * min(142.0, size.x * 0.21);
            float flute = 0.5 + 0.5 * cos(flutes*6.2831853 + light.x*3.8);
            float gold = window(p.y, 0.05, 0.8, 0.14) * smoothstep(0.55, 0.9, lum);
            float flare = exp(-48.0 * d*d);
            float3 wire = mix(float3(1, 0.73, 0.21), spectrum, 0.5*incidence);
            coated = mix(coated, wire, gold * flute * (0.19 + 0.64*flare));
        } else {
            float2 shard = float2(die.x + die.y*0.31, die.y) * float2(11, 7);
            float side = step(fract(shard.x), fract(shard.y));
            float bearing = dot(floor(shard), float2(2.91, 5.61)) + side*1.8;
            float fire = pow(saturate(cos(bearing - light.x*3.6 + light.y*2.8)), 5.0);
            float border = smoothstep(0.26, 0.45, abs(p.x - 0.5)) * window(p.y, 0.07, 0.8, 0.13);
            coated += (1.0 - coated) * spectrum * border * fire * (0.24 + incidence*0.53);
        }
    }
    coated += (1.0 - coated) * (satin*0.044 + glint*0.10) * (0.25 + incidence);
    return half4(half3(saturate(coated + grain*0.014)) * pixel.a, pixel.a);
}

// Stamp only the opaque parts of the SwiftUI die, leaving its apertures clear.
[[ stitchable ]] half4 stampFoil(float2 pos, half4 pixel, float2 size, float3 light, float seed) {
    if (pixel.a < 0.001h || any(size < 1.0)) return pixel;
    float2 q = (pos / size - 0.5) * 2.0;
    float3 base = float3(pixel.rgb) / float(pixel.a);
    float a = atan2(q.y, q.x);
    float phase = a + 0.73 * sin(a * 2.0 + seed * 3.0);
    float beam = cos(phase*2.0 - 3.2*light.x + 2.4*light.y);
    float facet = floor((a + 3.1416) * 7.64) * 0.013;
    float3 rainbow = diffract(a*0.477465 + 0.32*q.y + seed, light, facet);
    float incidence = saturate(max(length(light.xy), light.z));
    float strength = (0.52 + incidence*0.39) * (0.68 + 0.32*beam);
    strength *= 0.91 + 0.09*cos(length(q)*min(155.0, size.x*1.08));
    float3 metal = mix(base, rainbow, strength);
    metal += (1.0 - metal) * pow(saturate(beam), 18.0) * 0.72;
    return half4(half3(metal) * pixel.a, pixel.a);
}
