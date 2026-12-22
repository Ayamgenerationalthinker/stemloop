// Chord and key names under a key change, spelled the way musicians expect (Bb in flat keys, F# in sharp keys).

const SHARPS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const FLATS = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
const FLAT_MAJOR = new Set(["F", "Bb", "Eb", "Ab", "Db", "Gb"]);
const FLAT_MINOR = new Set(["D", "G", "C", "F", "Bb", "Eb"]);

export const noteIndex = (n: string) => { const i = SHARPS.indexOf(n); return i >= 0 ? i : FLATS.indexOf(n); };

function spelling(tonic: string, minor: boolean) {
  return (minor ? FLAT_MINOR : FLAT_MAJOR).has(tonic) ? FLATS : SHARPS;
}

/** "A major" moved by n semitones -> "B major". Prefers the common spelling of the new key. */
export function transposeKey(key: string | null | undefined, n: number): string | null {
  if (!key) return null;
  const [tonic, mode = "major"] = key.split(" ");
  const i = noteIndex(tonic);
  if (i < 0) return key;
  const j = (((i + n) % 12) + 12) % 12;
  // the spelling each key is normally written in
  const MAJOR_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
  const MINOR_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"];
  return `${(mode === "minor" ? MINOR_NAMES : MAJOR_NAMES)[j]} ${mode}`;
}

/** "F#m" moved by n semitones, spelled for the (transposed) key. "N" stays "N". */
export function transposeChord(chord: string, n: number, key: string | null): string {
  if (chord === "N") return chord;
  const m = /^([A-G][#b]?)(.*)$/.exec(chord);
  if (!m) return chord;
  const i = noteIndex(m[1]);
  if (i < 0) return chord;
  const j = (((i + n) % 12) + 12) % 12;
  const k = key ? key.split(" ") : null;
  const names = k ? spelling(k[0], k[1] === "minor") : SHARPS;
  return names[j] + m[2];
}

/** Display: "Bb" -> "B♭", "F#m" -> "F♯m". */
export const pretty = (s: string) => s.replace(/([A-G])b/g, "$1♭").replace(/#/g, "♯");

const DEGREES = ["1", "♭2", "2", "♭3", "3", "4", "♯4", "5", "♭6", "6", "♭7", "7"];
/** A chord as a Nashville number in a key: Gb in Db major → 4, Bbm → 6m. */
export function toNumber(chord: string, key: string | null | undefined): string {
  const m = /^([A-G][#b]?)(.*)$/.exec(chord);
  const k = key ? /^([A-G][#b]?)/.exec(key) : null;
  if (!m || !k) return chord;
  const r = noteIndex(m[1]), t = noteIndex(k[1]);
  if (r < 0 || t < 0) return chord;
  return DEGREES[(r - t + 12) % 12] + m[2];
}
