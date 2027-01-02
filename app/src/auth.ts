import { useSyncExternalStore, useEffect } from "react";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { API } from "@/api";

export type Me = { id: string; name: string; email: string; welcome: boolean; free_songs_left: number;
  free_songs_per_month: number; free_max_minutes: number; max_minutes: number; preview_seconds?: number; credits: number;
  pass_until?: number | null; pass_plan?: string | null; pass_left?: number;
  songs_this_month?: number; member_since?: number;
  payments?: { ref: string; plan: string; amount_ghs: number; paid_at: number; until: number }[] };
export type Pack = { id: string; kind?: "songs" | "pass"; songs?: number; days?: number; price_ghs: number; name?: string };
type State = { ready: boolean; token: string | null; me: Me | null; packs: Pack[]; payments: boolean };

const KEY = "stemloop.session";
let state: State = { ready: false, token: null, me: null, packs: [], payments: false };
const subs = new Set<(s: State) => void>();
const set = (p: Partial<State>) => { state = { ...state, ...p }; subs.forEach((f) => f(state)); };

export const token = () => state.token;

async function call(path: string, init: RequestInit = {}) {
  const headers: Record<string, string> = { "content-type": "application/json", ...(init.headers as any) };
  if (state.token) headers.authorization = `Bearer ${state.token}`;
  let r: Response;
  try { r = await fetch(`${API}${path}`, { ...init, headers }); }
  catch { throw new Error("No connection. Check your internet and try again."); }
  let body: any = {};
  try { body = await r.json(); } catch {}
  if (r.status === 401 && state.token && !path.startsWith("/api/auth")) await signOutLocal();
  if (!r.ok) throw Object.assign(new Error(body.detail || "Something went wrong. Try again."), { status: r.status });
  return body;
}
export const api = call;

async function signOutLocal() {
  await AsyncStorage.removeItem(KEY).catch(() => {});
  set({ token: null, me: null });
}

export async function refresh() {
  if (!state.token) return;
  try {
    const b = await call("/api/me");
    set({ me: b.me, packs: b.packs, payments: b.payments });
  } catch {}
}

export async function boot() {
  if (state.ready) return;
  const t = await AsyncStorage.getItem(KEY).catch(() => null);
  set({ token: t });
  if (t) await refresh();
  set({ ready: true });
}

async function start(path: string, body: object) {
  const b = await call(path, { method: "POST", body: JSON.stringify(body) });
  await AsyncStorage.setItem(KEY, b.token);
  set({ token: b.token, me: b.me });
  await refresh();
}
export const signUp = (name: string, email: string, password: string) => start("/api/auth/signup", { name, email, password });
export const signIn = (email: string, password: string) => start("/api/auth/login", { email, password });
export async function signOut() {
  try { await call("/api/auth/logout", { method: "POST" }); } catch {}
  await signOutLocal();
}
export const setMe = (me: Me) => set({ me });
/** A reset link from email: choose a new password and stay signed in on this device. */
export const resetPassword = (tok: string, password: string) => start("/api/auth/reset", { token: tok, password });
export async function deleteAccount(password: string) {
  await call("/api/me/delete", { method: "POST", body: JSON.stringify({ password }) });
  await signOutLocal();
}
/** Changing the password signs out every other device; this one gets a new session. */
export async function changePassword(current: string, next: string) {
  const b = await call("/api/me/password", { method: "POST", body: JSON.stringify({ current, new: next }) });
  if (b.token) { await AsyncStorage.setItem(KEY, b.token); set({ token: b.token }); }
}

const subscribe = (f: () => void) => { const g = () => f(); subs.add(g); return () => { subs.delete(g); }; };
export function useAuth() {
  useEffect(() => { boot(); }, []);
  return useSyncExternalStore(subscribe, () => state, () => state);
}

// what the person can do right now
export const passActive = (me: Me | null) => !!me?.pass_until && me.pass_until * 1000 > Date.now();
export const passEnds = (me: Me | null) =>
  me?.pass_until ? new Date(me.pass_until * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
export const canUpload = (me: Me | null) =>
  !me || passActive(me) || me.welcome || me.free_songs_left > 0 || me.credits > 0;
export const fmtMin = (m: number) => (Number.isInteger(m) ? String(m) : m.toFixed(1));
// short label for the top bar
export const planLabel = (me: Me | null) => {
  if (!me) return "";
  if (passActive(me)) return "Unlimited";
  if (me.welcome) return "1 free song";
  if (me.free_songs_left > 0) return `${me.free_songs_left} free ${me.free_songs_left === 1 ? "song" : "songs"} left`;
  if (me.credits > 0) return `${me.credits} songs left`;
  return "Go Unlimited";
};
// one sentence for menus and the plans page
export const planSentence = (me: Me | null) => {
  if (!me) return "";
  if (passActive(me)) return `${me.pass_plan || "Unlimited"} plan, unlimited songs until ${passEnds(me)}.`;
  if (me.welcome) return "Your first song is free, with every part and tool.";
  if (me.free_songs_left <= 0) return "You've used this month's free songs.";
  return freeLine(me);
};

/** The free plan in one line: songs left, how long, what they get. */
export const freeLine = (me: Me) =>
  `${me.free_songs_left} of ${me.free_songs_per_month} free songs left this month: the first ${Math.round((me.preview_seconds ?? 120) / 60)} minutes of each, vocals and the rest.`;
