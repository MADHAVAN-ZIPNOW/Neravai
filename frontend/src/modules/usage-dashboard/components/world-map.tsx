import { useMemo } from 'react';

type Pt = [number, number];
const LAND: Pt[][] = [
  [[7, 14], [47, 10], [70, 21], [56, 36], [46, 42], [34, 32], [30, 22]],
  [[56, 44], [81, 54], [69, 69], [60, 80], [58, 58]],
  [[94, 30], [94, 17], [117, 11], [124, 25], [108, 32]],
  [[91, 42], [97, 30], [119, 32], [128, 43], [122, 58], [111, 69], [105, 50]],
  [[118, 26], [122, 12], [168, 10], [188, 22], [165, 36], [150, 40], [143, 48], [135, 38], [124, 38]],
  [[163, 62], [185, 64], [181, 72], [164, 69]],
];

function inside(x: number, y: number, poly: Pt[]): boolean {
  let hit = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

/** A dotted world map with a pin on Tamil Nadu, where the app is used. */
export function WorldMap() {
  const dots = useMemo(() => {
    const out: Pt[] = [];
    for (let y = 6; y < 90; y += 3.2) for (let x = 3; x < 197; x += 3.2) if (LAND.some((p) => inside(x, y, p))) out.push([x, y]);
    return out;
  }, []);
  return (
    <svg viewBox="0 0 200 100" role="img" aria-label="World map" className="h-full w-full">
      {dots.map(([x, y]) => <circle key={`${x}-${y}`} cx={x} cy={y} r="0.9" fill="#9db8d8" />)}
      <circle cx="144" cy="43" r="7" fill="#0f6cbd" opacity="0.15" />
      <circle cx="144" cy="43" r="3.2" fill="#0f6cbd" opacity="0.35" />
      <circle cx="144" cy="43" r="1.6" fill="#0f6cbd" />
    </svg>
  );
}
