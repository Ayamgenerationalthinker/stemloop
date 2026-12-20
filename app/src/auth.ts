import { useSyncExternalStore, useEffect } from "react";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { API } from "@/api";

export type Me = { id: string; name: string; email: string; free_left: number; free_per_month: number; credits: number;
  free_max_minutes?: number; max_minutes?: number; pass_until?: number | null; pass_left?: number };
export type Pack = { id: string; kind?: "songs" | "pass"; songs?: number; days?: number; price_ghs: number };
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

const subscribe = (f: () => void) => { const g = () => f(); subs.add(g); return () => { subs.delete(g); }; };
export function useAuth() {
  useEffect(() => { boot(); }, []);
  return useSyncExternalStore(subscribe, () => state, () => state);
}

// songs left: the Unlimited pass, or free this month plus paid songs
export const passActive = (me: Me | null) => !!me?.pass_until && me.pass_until * 1000 > Date.now();
export const songsLeft = (me: Me | null) => (!me ? 0 : passActive(me) ? (me.pass_left ?? 0) + me.free_left + me.credits : me.free_left + me.credits);
export const passEnds = (me: Me | null) =>
  me?.pass_until ? new Date(me.pass_until * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "";
