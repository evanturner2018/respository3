// Breaks up a tiling texture's repeats, so a street or a wall doesn't show the same tile over and over.
// A kit's kit.json "vary" names its materials that want it ("<kit>_<name>": mode), set by tools/textures.py:
//   "blend": each tile of the texture is drawn at its own random offset, with the seams between tiles blended over
//            wavy bands (grime, paint, asphalt: textures with no pattern to keep in line);
//   "turn":  each tile stays in place but is mirrored and toned at random (a texture that is one cell of a pattern,
//            like a sidewalk flag with its joints at the edges, so the joints still meet).
// Only the viewer does this (the shader below); exported scenes carry the plain textures.

import { ShaderChunk } from "three";

const MODES = { blend: 1, turn: 2 };

const HEADER = /* glsl */ `
float varyHash(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * 0.1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}
vec2 varyHash2(vec2 p) { return vec2(varyHash(p), varyHash(p + 17.31)); }
float varyNoise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(varyHash(i), varyHash(i + vec2(1.0, 0.0)), f.x),
             mix(varyHash(i + vec2(0.0, 1.0)), varyHash(i + vec2(1.0, 1.0)), f.x), f.y);
}
#if VARY_MODE == 1
// Four neighbouring tiles' copies, each at its own offset; a pixel takes its own tile's copy, blended with the next
// tile's only near the (wavy) edge between them. textureGrad keeps the mip level of the unbroken texture.
vec4 varySample(sampler2D t, vec2 uv) {
  vec2 dx = dFdx(uv), dy = dFdy(uv);
  vec2 q = uv - 0.5 + 0.35 * (vec2(varyNoise(uv * 2.3), varyNoise(uv * 2.3 + 7.7)) - 0.5);
  vec2 p = floor(q), b = smoothstep(0.38, 0.62, fract(q));
  vec4 c00 = textureGrad(t, uv + varyHash2(p), dx, dy);
  vec4 c10 = textureGrad(t, uv + varyHash2(p + vec2(1.0, 0.0)), dx, dy);
  vec4 c01 = textureGrad(t, uv + varyHash2(p + vec2(0.0, 1.0)), dx, dy);
  vec4 c11 = textureGrad(t, uv + varyHash2(p + vec2(1.0, 1.0)), dx, dy);
  return mix(mix(c00, c10, b.x), mix(c01, c11, b.x), b.y);
}
vec3 varyNormal(sampler2D t, vec2 uv) { return varySample(t, uv).xyz * 2.0 - 1.0; }
vec4 varyColor(sampler2D t, vec2 uv) { return varySample(t, uv); }
#else
// The tile's mirror: none, across u, across v, or both (a half turn). These four leave a normal map's sense of
// up and down alone, so its x and y only change sign with them.
vec2 varyMirror(vec2 uv) {
  float h = varyHash(floor(uv));
  return vec2(h < 0.5 ? 1.0 : -1.0, fract(h * 2.0) < 0.5 ? 1.0 : -1.0);
}
vec4 varySample(sampler2D t, vec2 uv) {
  vec2 c = floor(uv) + 0.5, s = varyMirror(uv);
  return textureGrad(t, c + (uv - c) * s, dFdx(uv) * s, dFdy(uv) * s);
}
vec3 varyNormal(sampler2D t, vec2 uv) {
  vec3 n = varySample(t, uv).xyz * 2.0 - 1.0;
  n.xy *= varyMirror(uv);
  return n;
}
// Each tile a little lighter or darker (flags poured on different days).
vec4 varyColor(sampler2D t, vec2 uv) {
  return varySample(t, uv) * vec4(vec3(0.93 + 0.14 * varyHash(floor(uv) + 41.7)), 1.0);
}
#endif
`;

// Where three.js samples each map, and what samples it instead.
const SWAPS = [
  ["map_fragment", "texture2D( map, vMapUv )", "varyColor( map, vMapUv )"],
  ["roughnessmap_fragment", "texture2D( roughnessMap, vRoughnessMapUv )", "varySample( roughnessMap, vRoughnessMapUv )"],
  ["metalnessmap_fragment", "texture2D( metalnessMap, vMetalnessMapUv )", "varySample( metalnessMap, vMetalnessMapUv )"],
  ["normal_fragment_maps", "texture2D( normalMap, vNormalMapUv ).xyz * 2.0 - 1.0", "varyNormal( normalMap, vNormalMapUv )"],
];

/** Draws a material's textures with their repeats broken up (mode "blend" or "turn"); any other mode leaves it be. */
export function vary(material, mode) {
  const n = MODES[mode];
  if (!n || !material?.isMeshStandardMaterial || material.userData.vary) return material;
  material.userData.vary = mode;
  material.defines = { ...(material.defines || {}), VARY_MODE: n };
  material.onBeforeCompile = (shader) => {
    let fs = shader.fragmentShader.replace("#include <common>", "#include <common>\n" + HEADER);
    for (const [chunk, from, to] of SWAPS) fs = fs.replace(`#include <${chunk}>`, ShaderChunk[chunk].replaceAll(from, to));
    shader.fragmentShader = fs;
  };
  material.customProgramCacheKey = () => "vary" + n;
  material.needsUpdate = true;
  return material;
}
