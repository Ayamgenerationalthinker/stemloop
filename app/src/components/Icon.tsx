import Svg, { Path, Rect } from "react-native-svg";

type P = { size?: number; color: string };

export const PlayIcon = ({ size = 18, color }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24"><Path d="M8 5.5v13l11-6.5z" fill={color} /></Svg>
);
export const PauseIcon = ({ size = 18, color }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24"><Rect x="6" y="5" width="4" height="14" rx="1" fill={color} /><Rect x="14" y="5" width="4" height="14" rx="1" fill={color} /></Svg>
);
export const DownloadIcon = ({ size = 20, color }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round"><Path d="M12 4v11m0 0l-4-4m4 4l4-4M5 19h14" /></Svg>
);
export const UploadIcon = ({ size = 22, color }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round"><Path d="M12 19V7m0 0l-5 5m5-5l5 5" /></Svg>
);
export const BackIcon = ({ size = 22, color }: P) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round"><Path d="M15 5l-7 7 7 7" /></Svg>
);
