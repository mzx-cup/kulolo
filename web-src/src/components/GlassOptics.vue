<script setup lang="ts">
import { onMounted, ref } from "vue";

// Based on the RGB displacement-map approach demonstrated by
// https://github.com/shuding/liquid-glass and https://github.com/rdev/liquid-glass-react.
// The map is static: pointer movement only changes CSS lighting.
const lenses = ref<{ id: string; map: string; scale: number }[]>([]);

function bevelMap(width: number, height: number, radius: number, bevel: number): string {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (!context) return "";

  const image = context.createImageData(width, height);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const px = x + .5 - width / 2;
      const py = y + .5 - height / 2;
      const qx = Math.abs(px) - width / 2 + radius;
      const qy = Math.abs(py) - height / 2 + radius;
      const cornerX = Math.max(qx, 0);
      const cornerY = Math.max(qy, 0);
      const cornerDistance = Math.hypot(cornerX, cornerY);
      const distance = radius - cornerDistance - Math.min(Math.max(qx, qy), 0);
      const depth = Math.max(0, Math.min(1, 1 - Math.max(distance, 0) / bevel));
      const bend = 110 * depth * depth * (3 - 2 * depth);
      const nx = cornerDistance ? cornerX / cornerDistance : Number(qx >= qy);
      const ny = cornerDistance ? cornerY / cornerDistance : Number(qy > qx);
      const index = (y * width + x) * 4;
      image.data[index] = 128 - Math.sign(px) * nx * bend;
      image.data[index + 1] = 128 - Math.sign(py) * ny * bend;
      image.data[index + 3] = 255;
    }
  }
  context.putImageData(image, 0, 0);
  return canvas.toDataURL();
}

onMounted(() => {
  // Some engines accept the CSS syntax yet cannot render SVG backdrop filters.
  if (!/\b(?:Chrome|Chromium)\//.test(navigator.userAgent) || /\bAndroid\b/.test(navigator.userAgent)) return;
  if (!CSS.supports("backdrop-filter", "url(#pr-glass-card)")) return;
  lenses.value = [
    { id: "pr-glass-card", map: bevelMap(192, 176, 16, 13), scale: .085 },
    { id: "pr-glass-dock", map: bevelMap(236, 54, 27, 12), scale: .09 },
  ].filter(lens => lens.map);
});
</script>

<template>
  <svg v-if="lenses.length" class="glass-optics" width="0" height="0" aria-hidden="true">
    <defs>
      <filter v-for="lens in lenses" :id="lens.id" :key="lens.id"
        x="0%" y="0%" width="100%" height="100%"
        primitiveUnits="objectBoundingBox" color-interpolation-filters="sRGB">
        <feImage :href="lens.map" x="0" y="0" width="1" height="1" preserveAspectRatio="none" result="bevel" />
        <feDisplacementMap in="SourceGraphic" in2="bevel" :scale="lens.scale" xChannelSelector="R" yChannelSelector="G" />
      </filter>
    </defs>
  </svg>
</template>
