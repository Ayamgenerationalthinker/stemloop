"use client";

export type Row = { name: string; family: string; steps: number[] };

// The loop drawn as a woven strip: one thread per instrument, one block per sixteenth.
// Bars and beats are marked so a musician can read the pattern.
export default function Weave({ rows, step, compact = false }: { rows: Row[]; step: number | null; compact?: boolean }) {
  const n = rows[0]?.steps.length ?? 32;
  return (
    <div className={`weave ${compact ? "compact" : ""}`} role="img"
         aria-label={`Pattern: ${rows.map((r) => r.name).join(", ")}, ${n / 16} bars`}>
      {rows.map((r) => (
        <div className="thread" key={r.name + r.family}>
          {!compact && <span className="thread-name">{r.name}</span>}
          <div className="cells">
            {Array.from({ length: n / 16 }, (_, b) => (
              <div className="barbox" key={b}>
                {Array.from({ length: 4 }, (_, q) => (
                  <div className="beatbox" key={q}>
                    {r.steps.slice(b * 16 + q * 4, b * 16 + q * 4 + 4).map((v, k) => {
                      const i = b * 16 + q * 4 + k;
                      return <span key={i} className={`cell f-${r.family} v${v} ${step === i ? "now" : ""}`} />;
                    })}
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
