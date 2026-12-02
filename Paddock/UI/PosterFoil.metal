#include <metal_stdlib>
using namespace metal;

// Staggered concentric rows engraved in the card. Only the reflected light moves.
[[ stitchable ]] half4 posterFoil(float2 position, half4 ink, float2 size, float3 motion, half4 accent, float cut) {
    constexpr float tau = 6.2831853;
    float width = max(size.x, 1.0);
    float2 p = (position - float2(size.x * 0.74, size.y * 1.04)) / width;
    float radius = length(p);
    float envelope = smoothstep(0.09, 0.22, radius) * (1.0 - smoothstep(0.50, 0.56, radius));
    if (envelope < 0.001 || ink.a < 0.001h) return half4(0.0h);

    float pitch = 1.0 / clamp(width / 8.2, 12.0, 38.0);
    float row = max(1.0, round(radius / pitch));
    float count = round(tau * row);
    float angle = atan2(p.y, p.x);
    float sector = angle * count / tau + fmod(row, 2.0) * 0.5;
    float2 cell = float2((fract(sector + 0.5) - 0.5) * tau * row / count, radius / pitch - row);
    float dist = length(cell);
    if (cut == 1.0) dist = mix(dist, max(abs(cell.x), abs(cell.y)), 0.65);
    if (cut == 2.0) dist = length(float2(cell.x + cell.y * 0.34, cell.y * 1.28));
    float radialOffset = (radius - 0.365) / 0.112;
    float band = exp(-radialOffset * radialOffset);
    float dotSize = (0.12 + 0.235 * band) * envelope;
    float aa = min(0.115, 0.38 / max(1.0, width * pitch));
    float disc = 1.0 - smoothstep(dotSize - aa, dotSize + aa, dist);
    // A recessed chevron in the largest stamps catches the two sides differently.
    float notch = (1.0 - smoothstep(0.024, 0.055, abs(cell.y + 0.055 - abs(cell.x) * 0.72)))
                * (1.0 - smoothstep(0.065, 0.13, abs(cell.x))) * band;
    disc *= 1.0 - 0.74 * notch;

    float2 direction = p / max(radius, 0.001);
    float sweep = dot(direction, float2(0.63, -0.78)) + motion.x * 1.15 + motion.y * 0.72;
    float angularOffset = (sweep - 0.42) * 2.35;
    float glint = exp(-angularOffset * angularOffset);
    float hue = 0.71 + direction.x * 0.17 + radius * 0.28 + motion.x * 0.62 - motion.y * 0.44 + motion.z * 0.40;
    float3 spectrum = 0.57 + 0.43 * cos(tau * (hue + float3(0.0, 0.667, 0.333)));
    spectrum = mix(spectrum, float3(accent.rgb), 0.38);
    float3 foil = mix(float3(0.65, 0.68, 0.71), spectrum, min(1.0, motion.z * 1.75));
    foil = mix(foil, float3(1.0), glint * motion.z * 0.28);
    float amount = disc * envelope * (0.17 + motion.z * (0.47 + 0.34 * glint));
    half alpha = half(amount) * ink.a;
    return half4(half3(foil) * alpha, alpha);
}
