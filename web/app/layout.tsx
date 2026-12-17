import "@fontsource-variable/bricolage-grotesque";
import "./globals.css";
import type { Metadata, Viewport } from "next";

export const metadata: Metadata = {
  title: "StemLoop: stems and percussion loops from any song",
  description: "Upload a song and get vocals, instrumental, drums, bass, keys and guitar separated, plus Ghana praise, gospel highlife and reggae percussion loops at the song's tempo.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#17142E" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
