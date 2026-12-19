import AsyncStorage from "@react-native-async-storage/async-storage";

export type Recent = { id: string; title: string; bpm?: number; at: number };
const KEY = "stemloop.recent";

export async function listRecent(): Promise<Recent[]> {
  try { return JSON.parse((await AsyncStorage.getItem(KEY)) || "[]"); } catch { return []; }
}

export async function saveRecent(item: Recent) {
  const all = (await listRecent()).filter((r) => r.id !== item.id);
  // results are kept for 7 days on the server
  const fresh = [item, ...all].filter((r) => Date.now() - r.at < 7 * 86400e3).slice(0, 12);
  await AsyncStorage.setItem(KEY, JSON.stringify(fresh));
}
