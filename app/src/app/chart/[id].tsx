import { useEffect, useMemo, useState } from "react";
import { View, Text, Pressable, ScrollView, ActivityIndicator, Platform, useWindowDimensions } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { getJob, Job } from "@/api";
import TopBar from "@/components/TopBar";
import { BackIcon } from "@/components/Icon";
import { C, F, WIDE } from "@/theme";
import { transposeChord, transposeKey, pretty, toNumber } from "@/mixer/music";

// hidden when printing (web): the menu, the back link and the controls
const noPrint = Platform.OS === "web" ? ({ dataSet: { noprint: "1" } } as object) : {};

type Bar = { cells: (string | null)[] };   // one entry per beat: a chord where it changes, null where it holds
type Block = { name: string; bars: Bar[] };

// Bar-by-bar chord chart for the band: the chord on each beat where it changes, by song part.
function buildChart(beats: number[], downbeats: number[], chords: [number, number, string][],
  sections: { start: number; end: number; name: string }[] | undefined): Block[] {
  if (downbeats.length < 2 || !chords.length) return [];
  const at = (t: number) => chords.find(([s, e]) => s <= t + 0.05 && t + 0.05 < e)?.[2] ?? "N";
  const secs = sections?.length ? sections : [{ start: 0, end: 1e9, name: "Song" }];
  return secs.map((sec) => {
    let prev: string | null = null;
    const bars: Bar[] = [];
    downbeats.forEach((d, i) => {
      if (d < sec.start - 0.05 || d >= sec.end - 0.05) return;
      const end = downbeats[i + 1] ?? d + (d - downbeats[i - 1]);
      const inBar = beats.filter((b) => b >= d - 0.05 && b < end - 0.05);
      const cells = (inBar.length ? inBar : [d]).map((b) => {
        const c = at(b);
        const out = c === prev ? null : c;
        prev = c;
        return out;
      });
      bars.push({ cells });
    });
    return { name: sec.name, bars };
  }).filter((b) => b.bars.length);
}

export default function Chart() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const [job, setJob] = useState<Job | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [numbers, setNumbers] = useState(false);
  const [semi, setSemi] = useState(0);

  useEffect(() => {
    getJob(String(id)).then(setJob).catch((e) => setErr(e.message || "This song couldn't be loaded."));
  }, [id]);

  const r = job?.report;
  const blocks = useMemo(() => (r ? buildChart(r.beats || [], r.downbeats || [], r.chords || [], r.sections) : []), [r]);
  const key = transposeKey(r?.key, semi);
  const label = (c: string) => (c === "N" ? "–" : numbers ? toNumber(transposeChord(c, semi, key), key) : pretty(transposeChord(c, semi, key)));
  const title = (job?.filename || "Song").replace(/\.[^.]+$/, "");
  const perRow = wide ? 4 : 2;
  const back = () => (router.canGoBack() ? router.back() : router.replace({ pathname: "/job/[id]", params: { id: String(id) } }));

  const chip = (on: boolean, text: string, onPress: () => void, a11y?: string) => (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={a11y || text} accessibilityState={{ selected: on }}
      style={{ height: 36, paddingHorizontal: 14, borderRadius: 18, justifyContent: "center", backgroundColor: on ? C.ink : C.chip }}>
      <Text style={{ fontFamily: F.semibold, fontSize: 13, color: on ? "#fff" : C.ink }}>{text}</Text>
    </Pressable>
  );

  return (
    <View style={{ flex: 1, backgroundColor: C.bg }}>
      {Platform.OS === "web" ? <style>{"@media print { [data-noprint] { display: none !important; } }"}</style> : null}
      <View {...noPrint}><TopBar /></View>
      <ScrollView contentContainerStyle={{ paddingBottom: 48 }}>
        <View style={{ width: "100%", maxWidth: 980, alignSelf: "center", paddingHorizontal: wide ? 32 : 18, paddingTop: 12 }}>
          <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back to the song" {...noPrint}
            style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6, alignSelf: "flex-start" }}>
            <BackIcon color={C.muted} />
            <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Back to the song</Text>
          </Pressable>

          {!job && !err ? <ActivityIndicator style={{ marginTop: 60 }} color={C.blue} /> : null}
          {err ? <Text style={{ marginTop: 40, fontFamily: F.semibold, fontSize: 15, color: C.danger }}>{err}</Text> : null}

          {r && r.tier === "basic" ? (
            <View style={{ marginTop: 30, gap: 12 }}>
              <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: 26, color: C.ink }}>Chord charts are part of Unlimited</Text>
              <Text style={{ fontFamily: F.regular, fontSize: 15, lineHeight: 22, color: C.muted }}>
                Unlimited gives every song a bar-by-bar chart with names or Nashville numbers, in any key.
              </Text>
              <Pressable onPress={() => router.push("/plans")} accessibilityRole="button"
                style={{ alignSelf: "flex-start", height: 48, paddingHorizontal: 22, borderRadius: 14, backgroundColor: C.blue, justifyContent: "center" }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 15, color: "#fff" }}>See Unlimited</Text>
              </Pressable>
            </View>
          ) : r ? (
            <>
              <Text accessibilityRole="header" style={{ marginTop: 8, fontFamily: F.bold, fontSize: wide ? 34 : 28, letterSpacing: -0.8, color: C.ink }}>{title}</Text>
              <Text style={{ marginTop: 6, fontFamily: F.regular, fontSize: 15, color: C.muted }}>
                {[key ? `Key ${pretty(key)}` : null, `${Math.round(r.bpm)} BPM`, r.time_signature].filter(Boolean).join("   ")}
              </Text>

              <View {...noPrint} style={{ marginTop: 16, flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
                {chip(!numbers, "Chord names", () => setNumbers(false))}
                {chip(numbers, "Nashville numbers", () => setNumbers(true))}
                <View style={{ width: 8 }} />
                {chip(false, "−", () => setSemi(Math.max(-6, semi - 1)), "Key down")}
                <Text style={{ minWidth: 64, textAlign: "center", fontFamily: F.semibold, fontSize: 13, color: C.ink }}>
                  {semi ? `Key ${semi > 0 ? "+" : ""}${semi}` : "Song key"}
                </Text>
                {chip(false, "+", () => setSemi(Math.min(6, semi + 1)), "Key up")}
                {Platform.OS === "web" ? <View style={{ marginLeft: "auto" }}>{chip(true, "Print", () => window.print())}</View> : null}
              </View>

              {!blocks.length ? (
                <Text style={{ marginTop: 30, fontFamily: F.regular, fontSize: 15, color: C.muted }}>No chords were found in this song.</Text>
              ) : blocks.map((b, bi) => (
                <View key={bi} style={{ marginTop: 26 }}>
                  <Text style={{ fontFamily: F.bold, fontSize: 15, color: C.blue, marginBottom: 8 }}>{b.name}</Text>
                  <View style={{ flexDirection: "row", flexWrap: "wrap", borderLeftWidth: 2, borderColor: C.ink }}>
                    {b.bars.map((bar, i) => (
                      <View key={i} style={{ width: `${100 / perRow}%`, height: 56, borderRightWidth: 2, borderBottomWidth: 1, borderColor: i % perRow === perRow - 1 ? C.ink : "#C9CCD6",
                        flexDirection: "row", alignItems: "center", paddingHorizontal: 8 }}>
                        {bar.cells.map((c, k) => (
                          <Text key={k} style={{ flex: 1, fontFamily: c ? F.bold : F.regular, fontSize: wide ? 20 : 17, color: c ? C.ink : "#C9CCD6" }}>
                            {c ? label(c) : "·"}
                          </Text>
                        ))}
                      </View>
                    ))}
                  </View>
                </View>
              ))}
              <Text style={{ marginTop: 22, fontFamily: F.regular, fontSize: 12, color: C.muted }}>
                One box is one bar; a dot means the chord holds. Chords are detected by Tunewell and can be wrong in places.
              </Text>
            </>
          ) : null}
        </View>
      </ScrollView>
    </View>
  );
}
