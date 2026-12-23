// Studio Light: crisp white, deep ink, one strong blue.
export const C = {
  bg: "#FFFFFF",
  ink: "#15161C",
  muted: "#5E6270",
  line: "#E6E8EE",
  blue: "#2E44F0",
  onBlue: "#FFFFFF",
  chip: "#EEF0F6",
  card: "#15161C",
  cardInk: "#FFFFFF",
  cardMuted: "#A7ABB8",
  cardLine: "#3A3D48",
  danger: "#C62B2B",
};

export const F = {
  regular: "Figtree_400Regular",
  semibold: "Figtree_600SemiBold",
  bold: "Figtree_700Bold",
};

export const MAX_W = 480; // phone-width column, also on desktop web

export const WIDE = 900; // from here on the web gets the two-column layout

// one colour per part, the same everywhere (artwork, results, song list)
export const STEM = {
  vocals: { title: "Vocals", note: "Lead and backing vocals", color: "#5B6BFF" },
  lead: { title: "Lead vocals", note: "The main singer", color: "#5B6BFF" },
  backing: { title: "Backing vocals", note: "Choir, harmonies and responses", color: "#A35BE8" },
  instrumental: { title: "Instrumental", note: "Everything except the vocals", color: "#15161C" },
  drums: { title: "Drums", note: "Kit and percussion", color: "#2E44F0" },
  bass: { title: "Bass", note: "Bass guitar and low synths", color: "#D99A1E" },
  guitar: { title: "Guitar", note: "Lead and rhythm guitar", color: "#E2574C" },
  piano: { title: "Piano and keys", note: "Piano, organ and keyboards", color: "#8A4FD8" },
  other: { title: "Keys and other", note: "Keys, guitars, horns, pads", color: "#139E8C" },
  click: { title: "Metronome", note: "A click on every beat, in time with the song", color: "#6E7382" },
} as const;
export type StemKey = keyof typeof STEM;
export const STEM_ORDER: StemKey[] = ["vocals", "lead", "backing", "instrumental", "drums", "bass", "guitar", "piano", "other"];
export const tint = (hex: string, a = 0.22) => hex + Math.round(a * 255).toString(16).padStart(2, "0");
