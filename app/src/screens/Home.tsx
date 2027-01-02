import { useCallback, useEffect, useRef, useState } from "react";
import { View, Text, Pressable, ScrollView, Platform, TextInput, useWindowDimensions } from "react-native";
import { useFocusEffect, router } from "expo-router";
import * as DocumentPicker from "expo-document-picker";
import TopBar from "@/components/TopBar";
import { UploadIcon } from "@/components/Icon";
import InstrumentIcon from "@/components/InstrumentIcon";
import { C, F, WIDE, STEM, STEM_ORDER } from "@/theme";
import { listRecent } from "@/recent";
import { api, canUpload, freeLine, passActive, refresh, useAuth } from "@/auth";
import type { Picked } from "@/api";

type Song = { id: string; title: string; status: string; progress: number; bpm?: number | null; created: number };

export default function Home({ onPick, onLink, onOpen, error }:
  { onPick: (s: Picked) => void; onLink: (url: string) => void; onOpen: (id: string) => void; error?: string | null }) {
  const auth = useAuth();
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const [songs, setSongs] = useState<Song[] | null>(null);

  // refresh whenever this screen comes back into view (songs finish while you are away)
  const load = useCallback(() => {
    refresh();
    api("/api/my/jobs")
      .then((b) => setSongs(b.jobs.filter((j: Song) => j.status !== "error")))
      .catch(() => listRecent().then((r) => setSongs(r.map((x) => ({ id: x.id, title: x.title, status: x.bpm ? "done" : "processing", progress: 0, bpm: x.bpm, created: x.at / 1000 })))));
  }, []);
  useFocusEffect(load);
  // keep songs that are still processing up to date
  useEffect(() => {
    if (!songs?.some((s) => s.status === "queued" || s.status === "processing")) return;
    const t = setTimeout(load, 5000);
    return () => clearTimeout(t);
  }, [songs, load]);

  const out = !canUpload(auth.me);
  const choose = async () => {
    if (out) return router.push("/plans");
    const res = await DocumentPicker.getDocumentAsync({ type: ["audio/*"], copyToCacheDirectory: true, multiple: false });
    if (res.canceled || !res.assets?.length) return;
    const a = res.assets[0];
    onPick({ name: a.name, size: a.size ?? undefined, uri: a.uri, mimeType: a.mimeType ?? undefined, file: (a as any).file });
  };

  const hello = auth.me?.name ? auth.me.name.split(" ")[0] : "";

  const upload = (
    <View>
      <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.muted }}>{hello ? `Hi ${hello}` : " "}</Text>
      <Text accessibilityRole="header" style={{ marginTop: 6, fontFamily: F.bold, fontSize: wide ? 46 : 36, lineHeight: wide ? 50 : 40, letterSpacing: wide ? -1.7 : -1.2, color: C.ink }}>
        Pull a song apart.
      </Text>
      <Text style={{ marginTop: 12, maxWidth: 520, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted }}>
        Every part on its own track, with the chords, tempo and a click.
      </Text>
      <View style={{ marginTop: 16, flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {(["lead", "backing", "drums", "bass", "guitar", "piano"] as const).map((k) => (
          <View key={k} style={{ height: 34, paddingHorizontal: 12, borderRadius: 17, flexDirection: "row", alignItems: "center", gap: 7,
            backgroundColor: STEM[k].color + "14" }}>
            <InstrumentIcon name={k} size={16} color={STEM[k].color} />
            <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.ink }}>{STEM[k].title}</Text>
          </View>
        ))}
      </View>
      <DropZone out={out} onChoose={choose} onFile={onPick} wide={wide}
        hint={!auth.me ? "" : passActive(auth.me) ? `Unlimited is on. Songs up to ${auth.me.max_minutes} minutes.`
          : auth.me.welcome ? `Your first song is free: the first ${Math.round((auth.me.preview_seconds ?? 120) / 60)} minutes, with every part and tool.`
          : freeLine(auth.me)} />
      {out ? null : <LinkBox onAdd={onLink} />}
      {error ? <Text accessibilityLiveRegion="polite" style={{ marginTop: 14, fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: C.danger }}>{error}</Text> : null}
    </View>
  );

  const list = (
    <View style={wide ? { borderWidth: 1, borderColor: C.line, borderRadius: 24, padding: 8, paddingTop: 18 } : { marginTop: 36 }}>
      <Text style={{ paddingHorizontal: wide ? 14 : 0, marginBottom: 6, fontFamily: F.bold, fontSize: 18, letterSpacing: -0.3, color: C.ink }}>Your songs</Text>
      {songs === null ? (
        <View style={{ height: 120 }} />
      ) : songs.length === 0 ? (
        <Text style={{ paddingHorizontal: wide ? 14 : 0, paddingVertical: 16, fontFamily: F.regular, fontSize: 15, lineHeight: 22, color: C.muted }}>
          Songs you upload show up here for 7 days.
        </Text>
      ) : (
        songs.slice(0, 20).map((s, i) => <SongRow key={s.id} s={s} first={i === 0} wide={wide} onOpen={() => onOpen(s.id)} />)
      )}
    </View>
  );

  return (
    <View style={{ flex: 1 }}>
      <TopBar />
      <ScrollView contentContainerStyle={{ flexGrow: 1 }}>
        <View style={{ width: "100%", maxWidth: wide ? 1120 : 520, alignSelf: "center", paddingHorizontal: wide ? 20 : 22,
          paddingTop: wide ? 56 : 28, paddingBottom: 40, flexDirection: wide ? "row" : "column", gap: wide ? 56 : 0, alignItems: "flex-start" }}>
          <View style={{ flex: wide ? 1 : undefined, width: wide ? undefined : "100%" }}>{upload}</View>
          <View style={{ width: wide ? 420 : "100%" }}>{list}</View>
        </View>
      </ScrollView>
    </View>
  );
}

// The upload area: a button everywhere, plus drag and drop on computers.
function DropZone({ out, onChoose, onFile, wide, hint }: { out: boolean; onChoose: () => void; onFile: (s: Picked) => void; wide: boolean; hint: string }) {
  const ref = useRef<any>(null);
  const [over, setOver] = useState(false);
  useEffect(() => {
    if (Platform.OS !== "web" || out) return;
    const el = ref.current as unknown as HTMLElement | null;
    if (!el?.addEventListener) return;
    const on = (e: DragEvent) => { e.preventDefault(); setOver(true); };
    const off = () => setOver(false);
    const drop = (e: DragEvent) => {
      e.preventDefault(); setOver(false);
      const f = e.dataTransfer?.files?.[0];
      if (f) onFile({ name: f.name, size: f.size, uri: URL.createObjectURL(f), mimeType: f.type, file: f });
    };
    el.addEventListener("dragover", on); el.addEventListener("dragleave", off); el.addEventListener("drop", drop);
    return () => { el.removeEventListener("dragover", on); el.removeEventListener("dragleave", off); el.removeEventListener("drop", drop); };
  }, [out, onFile]);

  return (
    <View ref={ref} style={{ marginTop: 28, borderRadius: 24, borderWidth: 2, borderStyle: "dashed",
      borderColor: over ? C.blue : "#D3D6DF", backgroundColor: over ? "#F1F3FF" : "#FAFBFC",
      paddingVertical: wide ? 44 : 30, paddingHorizontal: 22, alignItems: "center" }}>
      <StemStack />
      <Pressable onPress={onChoose} accessibilityRole="button" accessibilityLabel={out ? "Go Unlimited" : "Upload a song"}
        style={({ pressed }) => ({ marginTop: 22, height: 56, paddingHorizontal: 30, borderRadius: 18, backgroundColor: C.blue, opacity: pressed ? 0.85 : 1,
          flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 10, alignSelf: wide ? "center" : "stretch" })}>
        {out ? null : <UploadIcon color={C.onBlue} />}
        <Text style={{ fontFamily: F.semibold, fontSize: 17, color: C.onBlue }}>{out ? "Go Unlimited" : "Upload a song"}</Text>
      </Pressable>
      <Text style={{ marginTop: 12, textAlign: "center", fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>
        {out ? "You've used this month's free songs." : Platform.OS === "web" && wide ? "or drop it here. MP3, WAV or M4A, up to 50 MB" : "MP3, WAV or M4A, up to 50 MB"}
      </Text>
      {out || !hint ? null : <Text style={{ marginTop: 2, textAlign: "center", fontFamily: F.regular, fontSize: 13, color: C.muted }}>{hint}</Text>}
    </View>
  );
}

// small coloured bars: the parts you get
function StemStack() {
  const lens = [0.9, 0.62, 0.78, 0.5];
  return (
    <View style={{ width: 120, gap: 6 }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {(["vocals", "drums", "bass", "other"] as const).map((k, i) => (
        <View key={k} style={{ height: 8, width: `${lens[i] * 100}%`, borderRadius: 4, backgroundColor: STEM[k].color, alignSelf: i % 2 ? "flex-end" : "flex-start" }} />
      ))}
    </View>
  );
}

function SongRow({ s, first, wide, onOpen }: { s: Song; first: boolean; wide: boolean; onOpen: () => void }) {
  const busy = s.status === "queued" || s.status === "processing";
  const meta = busy ? `Working on it, ${Math.max(1, s.progress || 0)}%` : s.bpm && s.bpm > 0 ? `${Math.round(s.bpm)} BPM, ready` : "Ready";
  return (
    <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={`Open ${s.title}, ${meta}`}
      style={({ hovered, pressed }: any) => ({ flexDirection: "row", alignItems: "center", gap: 14, paddingVertical: 14, paddingHorizontal: wide ? 14 : 0,
        borderRadius: wide ? 14 : 0, borderTopWidth: wide || first ? 0 : 1, borderTopColor: C.line,
        backgroundColor: wide && (hovered || pressed) ? C.chip : "transparent" })}>
      <View style={{ width: 44, height: 44, borderRadius: 12, backgroundColor: busy ? C.chip : C.card, padding: 9, justifyContent: "space-between" }}>
        {STEM_ORDER.filter((k) => k !== "instrumental").map((k, i) => (
          <View key={k} style={{ height: 3, borderRadius: 2, width: `${[100, 70, 85, 55][i]}%`,
            backgroundColor: busy ? "#C9CCD6" : STEM[k].color === C.blue ? "#6B7DFF" : STEM[k].color }} />
        ))}
      </View>
      <View style={{ flex: 1 }}>
        <Text numberOfLines={1} style={{ fontFamily: F.semibold, fontSize: 16, color: C.ink }}>{s.title}</Text>
        <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: busy ? C.blue : C.muted }}>{meta}</Text>
      </View>
      <Text style={{ fontFamily: F.regular, fontSize: 20, color: "#B4B8C4" }}>›</Text>
    </Pressable>
  );
}

// Add a song from a share link: our server downloads it, so nothing is sent from the phone.
function LinkBox({ onAdd }: { onAdd: (url: string) => void }) {
  const [url, setUrl] = useState("");
  const [focus, setFocus] = useState(false);
  const ok = /\S+\.\S+/.test(url.trim());
  const add = () => { if (ok) onAdd(url.trim()); };
  return (
    <View style={{ marginTop: 16 }}>
      <Text nativeID="linkLabel" style={{ fontFamily: F.semibold, fontSize: 14, color: C.ink }}>Or add it from a link</Text>
      <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>
        Paste a Google Drive, Dropbox or file link. It saves your data.
      </Text>
      <View style={{ marginTop: 10, flexDirection: "row", gap: 8 }}>
        <TextInput value={url} onChangeText={setUrl} onSubmitEditing={add} onFocus={() => setFocus(true)} onBlur={() => setFocus(false)}
          placeholder="https://drive.google.com/file/d/…" placeholderTextColor="#A3A8B5" autoCapitalize="none" autoCorrect={false}
          keyboardType="url" returnKeyType="go" accessibilityLabel="Song link"
          style={[{ flex: 1, height: 50, borderRadius: 14, borderWidth: 1.5, borderColor: focus ? C.blue : C.line, paddingHorizontal: 14,
            fontFamily: F.regular, fontSize: 15, color: C.ink, backgroundColor: C.bg }, { outlineStyle: "none" } as any]} />
        <Pressable onPress={add} disabled={!ok} accessibilityRole="button" accessibilityLabel="Add song from link"
          style={({ pressed }) => ({ height: 50, paddingHorizontal: 20, borderRadius: 14, backgroundColor: C.ink, opacity: !ok ? 0.35 : pressed ? 0.85 : 1,
            alignItems: "center", justifyContent: "center" })}>
          <Text style={{ fontFamily: F.semibold, fontSize: 15, color: "#fff" }}>Add</Text>
        </Pressable>
      </View>
    </View>
  );
}
