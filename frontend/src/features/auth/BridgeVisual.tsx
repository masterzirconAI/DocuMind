import { t } from "@/i18n";

/** Login hero: sources on the left, the Doctasens AI core in the middle, outcomes on the right, with data flowing
 *  across. Pure SVG; the motion is dropped for people who prefer reduced motion. */
const LEFT = ["E-mails", "Scans & papier", "Cloud & GED", "ERP & API"];
const RIGHT = ["Décisions", "Workflows", "Projets", "Conformité"];

export function BridgeVisual() {
  const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const ys = [40, 100, 160, 220];
  const cx = 260, cy = 130;
  return (
    <svg viewBox="0 0 520 260" className="mx-auto block max-h-[180px] w-full" role="img" aria-label={t("Vos sources reliées à vos décisions par Doctasens AI")}>
      <defs>
        <linearGradient id="bridge-line" x1="0" x2="1">
          <stop offset="0" stopColor="#93c5fd" stopOpacity="0.15" />
          <stop offset="0.5" stopColor="#60a5fa" stopOpacity="0.8" />
          <stop offset="1" stopColor="#a5b4fc" stopOpacity="0.15" />
        </linearGradient>
        <radialGradient id="bridge-core">
          <stop offset="0" stopColor="#3b82f6" stopOpacity="0.55" />
          <stop offset="1" stopColor="#3b82f6" stopOpacity="0" />
        </radialGradient>
      </defs>
      {ys.map((y, i) => {
        const inPath = `M 104 ${y} C 180 ${y}, 200 ${cy}, ${cx - 46} ${cy}`;
        const outPath = `M ${cx + 46} ${cy} C 320 ${cy}, 340 ${y}, 416 ${y}`;
        return (
          <g key={y}>
            <path d={inPath} fill="none" stroke="url(#bridge-line)" strokeWidth="1.5" />
            <path d={outPath} fill="none" stroke="url(#bridge-line)" strokeWidth="1.5" />
            {!reduce && (
              <>
                <circle r="2.6" fill="#bfdbfe">
                  <animateMotion dur={`${2.6 + i * 0.35}s`} repeatCount="indefinite" path={inPath} begin={`-${i * 0.4}s`} />
                </circle>
                <circle r="2.6" fill="#c7d2fe">
                  <animateMotion dur={`${2.8 + i * 0.3}s`} repeatCount="indefinite" path={outPath} begin={`-${0.9 + i * 0.4}s`} />
                </circle>
              </>
            )}
            <g transform={`translate(4 ${y - 14})`}>
              <rect width="100" height="28" rx="8" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.14)" />
              <text x="50" y="18" textAnchor="middle" fontSize="11" fill="#dbeafe">{t(LEFT[i])}</text>
            </g>
            <g transform={`translate(416 ${y - 14})`}>
              <rect width="100" height="28" rx="8" fill="rgba(99,102,241,0.14)" stroke="rgba(165,180,252,0.35)" />
              <text x="50" y="18" textAnchor="middle" fontSize="11" fill="#e0e7ff">{t(RIGHT[i])}</text>
            </g>
          </g>
        );
      })}
      <circle cx={cx} cy={cy} r="70" fill="url(#bridge-core)" />
      <circle cx={cx} cy={cy} r="46" fill="#0b1b3f" stroke="#60a5fa" strokeWidth="1.5" />
      {!reduce && (
        <circle cx={cx} cy={cy} r="46" fill="none" stroke="#93c5fd" strokeOpacity="0.5">
          <animate attributeName="r" values="46;62;46" dur="3.2s" repeatCount="indefinite" />
          <animate attributeName="stroke-opacity" values="0.5;0;0.5" dur="3.2s" repeatCount="indefinite" />
        </circle>
      )}
      <text x={cx} y={cy - 3} textAnchor="middle" fontSize="12" fontWeight="600" fill="#ffffff">Doctasens AI</text>
      <text x={cx} y={cy + 12} textAnchor="middle" fontSize="8.5" fill="#93c5fd">{t("IA · OCR · Agents")}</text>
    </svg>
  );
}
