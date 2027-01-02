import { useEffect, useState } from "react";
import { API } from "@/api";
import type { Pack } from "@/auth";

export type Info = { packs: Pack[]; reset_by_email: boolean; support_email: string };
let cached: Info | null = null;

/** Prices, whether password reset by email is on, and the support address. No sign-in needed. */
export function useInfo() {
  const [info, setInfo] = useState<Info | null>(cached);
  useEffect(() => {
    if (cached) return;
    fetch(`${API}/api/info`).then((r) => r.json()).then((b) => { cached = b; setInfo(b); }).catch(() => {});
  }, []);
  return info;
}
