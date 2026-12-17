import "./globals.css";
import type { Metadata, Viewport } from "next";

export const metadata: Metadata = {
  title: "StemLoop — stems, drum loops and click from any song",
  description: "Upload a song and get vocals, drums, bass, keys and guitar separated, the song's own drum loop, and a click track.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0e1013" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
