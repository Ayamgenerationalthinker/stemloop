import Svg, { Circle, Line, Rect, Text as SvgText } from "react-native-svg";
import { noteIndex } from "@/mixer/music";
import { C } from "@/theme";

// Chord shapes for the chord playing now: a guitar fretboard or a piano keyboard.
// The chords we detect are major and minor triads, so every one has a shape here.

type Fingering = { frets: (number | null)[]; base: number }; // low E to high E; null = don't play

const OPEN: Record<string, (number | null)[]> = {
  C: [null, 3, 2, 0, 1, 0], D: [null, null, 0, 2, 3, 2], E: [0, 2, 2, 1, 0, 0], G: [3, 2, 0, 0, 0, 3],
  A: [null, 0, 2, 2, 2, 0], Am: [null, 0, 2, 2, 1, 0], Dm: [null, null, 0, 2, 3, 1], Em: [0, 2, 2, 0, 0, 0],
};
const SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];

export function parseChord(c: string): { root: number; minor: boolean } | null {
  const m = /^([A-G][#b]?)(m?)/.exec(c);
  if (!m) return null;
  const root = noteIndex(m[1]);
  return root < 0 ? null : { root, minor: m[2] === "m" };
}

export function guitarShape(c: string): Fingering | null {
  const p = parseChord(c);
  if (!p) return null;
  const open = OPEN[SHARP[p.root] + (p.minor ? "m" : "")];
  if (open) return { frets: open, base: 1 };
  const e = (p.root - 4 + 12) % 12 || 12;                 // E-shape barre: root on the 6th string
  const a = (p.root - 9 + 12) % 12 || 12;                 // A-shape barre: root on the 5th string
  if (e <= a) {
    return { base: e, frets: p.minor ? [e, e + 2, e + 2, e, e, e] : [e, e + 2, e + 2, e + 1, e, e] };
  }
  return { base: a, frets: p.minor ? [null, a, a + 2, a + 2, a + 1, a] : [null, a, a + 2, a + 2, a + 2, a] };
}

export function Guitar({ chord, size = 1 }: { chord: string; size?: number }) {
  const f = guitarShape(chord);
  if (!f) return null;
  const W = 92 * size, H = 104 * size, x0 = 14 * size, y0 = 18 * size, gx = (W - 2 * x0) / 5, gy = (H - y0 - 8 * size) / 4;
  const played = f.frets.filter((x): x is number => x !== null && x > 0);
  const low = f.base === 1 ? 1 : Math.min(...played);
  const barre = f.base > 1 && f.frets.filter((x) => x === low).length >= 2 ? low : null;
  return (
    <Svg width={W} height={H} accessibilityLabel={`${chord} on guitar`}>
      {low === 1 ? <Rect x={x0} y={y0 - 3 * size} width={gx * 5} height={3 * size} fill={C.ink} /> : (
        <SvgText x={2} y={y0 + gy * 0.65} fontSize={10 * size} fill={C.muted}>{`${low}`}</SvgText>
      )}
      {[0, 1, 2, 3, 4].map((i) => <Line key={`f${i}`} x1={x0} x2={x0 + gx * 5} y1={y0 + gy * i} y2={y0 + gy * i} stroke="#C9CCD6" strokeWidth={1} />)}
      {[0, 1, 2, 3, 4, 5].map((i) => <Line key={`s${i}`} x1={x0 + gx * i} x2={x0 + gx * i} y1={y0} y2={y0 + gy * 4} stroke="#9EA3B0" strokeWidth={1} />)}
      {barre ? <Rect x={x0 - 4 * size} y={y0 + gy * 0.5 - 5 * size} width={gx * 5 + 8 * size} height={10 * size} rx={5 * size} fill={C.blue} /> : null}
      {f.frets.map((fr, i) => {
        const x = x0 + gx * i;
        if (fr === null) return <SvgText key={i} x={x} y={y0 - 7 * size} fontSize={10 * size} fill={C.muted} textAnchor="middle">×</SvgText>;
        if (fr === 0) return <Circle key={i} cx={x} cy={y0 - 10 * size} r={3.2 * size} stroke={C.muted} strokeWidth={1.3} fill="none" />;
        if (barre && fr === barre) return null;
        const row = fr - low;
        return <Circle key={i} cx={x} cy={y0 + gy * (row + 0.5)} r={5.5 * size} fill={C.blue} />;
      })}
    </Svg>
  );
}

export function Piano({ chord, size = 1 }: { chord: string; size?: number }) {
  const p = parseChord(chord);
  if (!p) return null;
  const notes = new Set([p.root, (p.root + (p.minor ? 3 : 4)) % 12, (p.root + 7) % 12].map((n) => n));
  const WHITE = [0, 2, 4, 5, 7, 9, 11];
  const BLACK: [number, number][] = [[1, 0], [3, 1], [6, 3], [8, 4], [10, 5]]; // note, after white key index
  const ww = 13 * size, H = 60 * size, octaves = 2, n = 7 * octaves;
  // start on the root's octave so the shape reads left to right
  const on = (note: number, oct: number) => {
    const abs = oct * 12 + note;
    return notes.has(note) && abs >= p.root && abs < p.root + 12;
  };
  return (
    <Svg width={ww * n + 2} height={H + 2} accessibilityLabel={`${chord} on piano`}>
      {Array.from({ length: n }, (_, i) => {
        const note = WHITE[i % 7], oct = Math.floor(i / 7);
        return <Rect key={`w${i}`} x={1 + i * ww} y={1} width={ww} height={H} rx={2} fill={on(note, oct) ? C.blue : "#fff"} stroke="#C9CCD6" />;
      })}
      {Array.from({ length: octaves }, (_, oct) => BLACK.map(([note, after]) => (
        <Rect key={`b${oct}-${note}`} x={1 + (oct * 7 + after + 1) * ww - ww * 0.3} y={1} width={ww * 0.6} height={H * 0.6} rx={1.5}
          fill={on(note, oct) ? "#6B7DFF" : C.ink} />
      )))}
    </Svg>
  );
}
