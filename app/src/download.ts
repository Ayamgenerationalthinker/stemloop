import { Platform } from "react-native";
import * as FileSystem from "expo-file-system/legacy";
import * as Sharing from "expo-sharing";

// Web: a normal browser download. Phone: save, then the share sheet (Files, WhatsApp, Drive…).
export async function download(url: string, name: string) {
  const safe = name.replace(/[^\p{L}\p{N} ._-]/gu, "").trim() || "tunewell";
  if (Platform.OS === "web") {
    const a = document.createElement("a");
    a.href = `${url}${url.includes("?") ? "&" : "?"}download=${encodeURIComponent(safe)}`;
    a.download = safe;
    document.body.appendChild(a);
    a.click();
    a.remove();
    return;
  }
  const dest = `${FileSystem.cacheDirectory}${safe}`;
  const res = await FileSystem.downloadAsync(url, dest);
  if (await Sharing.isAvailableAsync()) await Sharing.shareAsync(res.uri, { dialogTitle: safe });
}
