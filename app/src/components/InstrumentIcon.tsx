import Svg, { Path, Rect, Circle, Ellipse, Line } from "react-native-svg";

// Line icons for each part of a song, drawn for this app (24 x 24, rounded strokes).
export type Instrument = "vocals" | "lead" | "backing" | "drums" | "bass" | "guitar" | "piano" | "other" | "click" | "instrumental";

export default function InstrumentIcon({ name: given, size = 22, color = "#15161C" }: { name: Instrument | string; size?: number; color?: string }) {
  const name = given === "lead" ? "vocals" : given;
  const p = { stroke: color, strokeWidth: 1.8, strokeLinecap: "round" as const, strokeLinejoin: "round" as const, fill: "none" };
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" accessibilityElementsHidden importantForAccessibility="no">
      {name === "backing" ? (
        <>
          {/* two singers side by side */}
          <Circle cx="8" cy="7.5" r="3" {...p} />
          <Circle cx="16.5" cy="7.5" r="3" {...p} />
          <Path d="M2.5 20c0-3.3 2.5-5.6 5.5-5.6s5.5 2.3 5.5 5.6" {...p} />
          <Path d="M13.8 15.1c.8-.5 1.7-.7 2.7-.7 3 0 5 2.3 5 5.6" {...p} />
        </>
      ) : name === "vocals" ? (
        <>
          <Rect x="8.5" y="2.5" width="7" height="11" rx="3.5" {...p} />
          <Path d="M5.5 11a6.5 6.5 0 0 0 13 0" {...p} />
          <Line x1="12" y1="17.5" x2="12" y2="21" {...p} />
          <Line x1="8.5" y1="21" x2="15.5" y2="21" {...p} />
        </>
      ) : name === "drums" ? (
        <>
          <Ellipse cx="12" cy="9" rx="8" ry="3" {...p} />
          <Path d="M4 9v7c0 1.7 3.6 3 8 3s8-1.3 8-3V9" {...p} />
          <Line x1="7" y1="13" x2="7" y2="18" {...p} />
          <Line x1="17" y1="13" x2="17" y2="18" {...p} />
          <Line x1="9" y1="2.5" x2="12.5" y2="7.5" {...p} />
          <Line x1="16.5" y1="2.5" x2="14" y2="7.5" {...p} />
        </>
      ) : name === "bass" ? (
        <>
          <Path d="M13.5 10.5 20 4" {...p} />
          <Path d="M18.5 2.5 21.5 5.5" {...p} />
          <Path d="M10 9.5c-1.6-1.2-4-.9-5.3.8-1 1.2-.6 2.6-1.6 3.6-1.3 1.3-.8 3.7.9 5.3 1.6 1.6 4 2.2 5.3.9 1-1 2.4-.6 3.6-1.6 1.7-1.3 2-3.7.8-5.3" {...p} />
          <Line x1="7.2" y1="14.6" x2="9.4" y2="16.8" {...p} />
          <Circle cx="10.8" cy="13.2" r="1" {...p} />
        </>
      ) : name === "guitar" ? (
        <>
          <Path d="M14 10 20.5 3.5" {...p} />
          <Path d="M19 2 22 5" {...p} />
          <Path d="M10.6 8.6c-1.2-.4-2.6.1-3.3 1.2-.4.6-.4 1.4-1 1.9-.6.5-1.5.4-2.2 1-1.7 1.5-1.4 4.4.6 6.4s4.9 2.3 6.4.6c.6-.7.5-1.6 1-2.2.5-.6 1.3-.6 1.9-1 1.1-.7 1.6-2.1 1.2-3.3" {...p} />
          <Circle cx="10" cy="14" r="1.6" {...p} />
        </>
      ) : name === "piano" ? (
        <>
          <Rect x="2.5" y="5" width="19" height="14" rx="2.5" {...p} />
          <Line x1="7.3" y1="12" x2="7.3" y2="19" {...p} />
          <Line x1="12" y1="12" x2="12" y2="19" {...p} />
          <Line x1="16.7" y1="12" x2="16.7" y2="19" {...p} />
          <Rect x="6" y="5" width="2.6" height="7" rx="0.6" fill={color} stroke="none" />
          <Rect x="10.7" y="5" width="2.6" height="7" rx="0.6" fill={color} stroke="none" />
          <Rect x="15.4" y="5" width="2.6" height="7" rx="0.6" fill={color} stroke="none" />
        </>
      ) : name === "click" ? (
        <>
          <Path d="M9 3h6l4 17H5L9 3Z" {...p} />
          <Line x1="7" y1="15" x2="17" y2="15" {...p} />
          <Line x1="12" y1="15" x2="16.5" y2="5.5" {...p} />
          <Circle cx="16.5" cy="5.5" r="1" fill={color} stroke="none" />
        </>
      ) : name === "instrumental" ? (
        <>
          <Path d="M9 18V5l11-2v13" {...p} />
          <Circle cx="6.5" cy="18" r="2.5" {...p} />
          <Circle cx="17.5" cy="16" r="2.5" {...p} />
        </>
      ) : (
        // other instruments: horns, strings, pads
        <>
          <Path d="M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6L12 3Z" {...p} />
          <Path d="M18.5 14.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2Z" {...p} />
          <Path d="M5.5 15.5l.6 1.6 1.6.6-1.6.6-.6 1.6-.6-1.6-1.6-.6 1.6-.6.6-1.6Z" {...p} />
        </>
      )}
    </Svg>
  );
}
