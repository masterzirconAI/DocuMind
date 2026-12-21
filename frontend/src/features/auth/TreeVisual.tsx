import { t } from "@/i18n";

/** Login hero: an "intelligent tree". Documents are the roots; the platform is the trunk; what it produces
 *  (classification, extraction, search, workflows, decisions) are the branches. Sap flows from the roots up to
 *  the leaves. Pure SVG; motion is dropped for people who prefer reduced motion. */
const ROOTS = [
  { x: 70, label: "Factures" }, { x: 165, label: "Contrats" }, { x: 260, label: "Scans" },
  { x: 355, label: "E-mails" }, { x: 450, label: "Dossiers RH" },
];
const BRANCHES = [
  { x: 78, y: 92, label: "Classement" }, { x: 160, y: 46, label: "Extraction" }, { x: 260, y: 26, label: "Recherche" },
  { x: 360, y: 46, label: "Workflows" }, { x: 442, y: 92, label: "Décisions" },
];
const GROUND = 186;
const TRUNK_TOP = 128;
const CX = 260;

// Deterministic "random" leaves inside an elliptical canopy (same picture on every render).
const LEAVES = Array.from({ length: 70 }, (_, i) => {
  const a = (i * 137.508 * Math.PI) / 180;
  const r = Math.sqrt((i + 0.5) / 70);
  return { x: CX + Math.cos(a) * r * 225, y: 66 + Math.sin(a) * r * 62, s: 1.4 + ((i * 7) % 5) * 0.45, o: 0.25 + ((i * 13) % 7) * 0.08 };
});

function DocIcon({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x - 9} ${y - 11})`}>
      <path d="M0 2a2 2 0 0 1 2-2h9l7 7v13a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2z" fill="rgba(191,219,254,0.12)" stroke="#93c5fd" strokeWidth="1" />
      <path d="M11 0v5a2 2 0 0 0 2 2h5" fill="none" stroke="#93c5fd" strokeWidth="1" />
      <path d="M4 12h9M4 15.5h7" stroke="#bfdbfe" strokeOpacity="0.7" strokeWidth="1" strokeLinecap="round" />
    </g>
  );
}

export function TreeVisual() {
  const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const rootPath = (x: number) => `M ${x} 252 C ${x} ${GROUND + 30}, ${CX + (x - CX) * 0.15} ${GROUND + 18}, ${CX} ${GROUND}`;
  const trunkPath = `M ${CX} ${GROUND} L ${CX} ${TRUNK_TOP}`;
  const branchPath = (b: { x: number; y: number }) =>
    `M ${CX} ${TRUNK_TOP} C ${CX} ${TRUNK_TOP - 30}, ${b.x + (CX - b.x) * 0.25} ${b.y + 34}, ${b.x} ${b.y + 8}`;
  // Flow of one root through the trunk to one branch: drawn as a single path so a dot can travel it end to end.
  const flow = (i: number) => `${rootPath(ROOTS[i].x)} L ${CX} ${TRUNK_TOP} ${branchPath(BRANCHES[i]).replace(/^M [\d.]+ [\d.]+/, "")}`;

  return (
    <svg viewBox="10 -4 500 296" className="mx-auto block max-h-[250px] w-full [@media(max-height:800px)]:max-h-[200px]" role="img"
         aria-label={t("Un arbre : vos documents en racines, Doctasens AI en tronc, vos décisions en branches")}>
      <defs>
        <linearGradient id="tree-ground" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#60a5fa" stopOpacity="0.16" />
          <stop offset="1" stopColor="#60a5fa" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="tree-trunk" x1="0" x2="0" y1="1" y2="0">
          <stop offset="0" stopColor="#93c5fd" />
          <stop offset="1" stopColor="#a5b4fc" />
        </linearGradient>
        <radialGradient id="tree-soil" cx="0.5" cy="0" r="0.75">
          <stop offset="0" stopColor="#60a5fa" stopOpacity="0.22" />
          <stop offset="1" stopColor="#60a5fa" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="tree-canopy" cx="0.5" cy="0.55" r="0.6">
          <stop offset="0" stopColor="#6366f1" stopOpacity="0.28" />
          <stop offset="1" stopColor="#6366f1" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="tree-leaf">
          <stop offset="0" stopColor="#c7d2fe" stopOpacity="0.9" />
          <stop offset="1" stopColor="#818cf8" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* soil */}
      <ellipse cx={CX} cy={GROUND} rx="260" ry="104" fill="url(#tree-soil)" />
      <path d={`M 30 ${GROUND} Q ${CX} ${GROUND - 8} 490 ${GROUND}`} fill="none" stroke="#93c5fd" strokeOpacity="0.35" strokeDasharray="2 5" />

      {/* canopy */}
      <ellipse cx={CX} cy="66" rx="245" ry="80" fill="url(#tree-canopy)" />
      {LEAVES.map((l, i) => (
        <circle key={i} cx={l.x} cy={l.y} r={l.s} fill="#c7d2fe" opacity={l.o}>
          {!reduce && i % 6 === 0 && <animate attributeName="opacity" values={`${l.o};0.95;${l.o}`} dur={`${2.5 + (i % 5) * 0.6}s`} repeatCount="indefinite" />}
        </circle>
      ))}

      {/* roots → documents */}
      {ROOTS.map((r) => (
        <g key={r.label}>
          <path d={rootPath(r.x)} fill="none" stroke="#93c5fd" strokeOpacity="0.55" strokeWidth="1.4" />
          <path d={`M ${r.x + (CX - r.x) * 0.45} ${GROUND + 24} q ${r.x < CX ? -14 : 14} 6 ${r.x < CX ? -20 : 20} 20`} fill="none" stroke="#93c5fd" strokeOpacity="0.25" />
          <DocIcon x={r.x} y={262} />
          <text x={r.x} y={286} textAnchor="middle" fontSize="10" fill="#bfdbfe">{t(r.label)}</text>
        </g>
      ))}

      {/* trunk */}
      <path d={`M ${CX - 9} ${GROUND + 2} C ${CX - 5} ${GROUND - 25}, ${CX - 3} ${TRUNK_TOP + 20}, ${CX - 2} ${TRUNK_TOP} L ${CX + 2} ${TRUNK_TOP} C ${CX + 3} ${TRUNK_TOP + 20}, ${CX + 5} ${GROUND - 25}, ${CX + 9} ${GROUND + 2} Z`}
            fill="url(#tree-trunk)" opacity="0.85" />
      <path d={trunkPath} stroke="#e0e7ff" strokeOpacity="0.35" strokeWidth="1" />

      {/* branches → capabilities, each with a crown of leaves */}
      {BRANCHES.map((b, i) => (
        <g key={b.label}>
          <path d={branchPath(b)} fill="none" stroke="#a5b4fc" strokeOpacity="0.7" strokeWidth="2" strokeLinecap="round" />
          <circle cx={b.x} cy={b.y} r="26" fill="url(#tree-leaf)" opacity="0.55">
            {!reduce && <animate attributeName="opacity" values="0.35;0.7;0.35" dur={`${3 + i * 0.4}s`} repeatCount="indefinite" />}
          </circle>
          {[[-13, -6], [12, -8], [-6, 10], [10, 8], [0, -14]].map(([dx, dy], k) => (
            <circle key={k} cx={b.x + dx} cy={b.y + dy} r={2.2} fill="#e0e7ff" opacity="0.75" />
          ))}
          <rect x={b.x - 38} y={b.y - 9} width="76" height="18" rx="9" fill="rgba(15,23,42,0.75)" stroke="rgba(165,180,252,0.45)" />
          <text x={b.x} y={b.y + 3.5} textAnchor="middle" fontSize="10" fill="#e0e7ff">{t(b.label)}</text>
        </g>
      ))}

      {/* core on the trunk */}
      <circle cx={CX} cy={GROUND - 30} r="24" fill="#0b1b3f" stroke="#60a5fa" strokeWidth="1.5" />
      {!reduce && (
        <circle cx={CX} cy={GROUND - 30} r="24" fill="none" stroke="#93c5fd" strokeOpacity="0.5">
          <animate attributeName="r" values="24;36;24" dur="3.4s" repeatCount="indefinite" />
          <animate attributeName="stroke-opacity" values="0.5;0;0.5" dur="3.4s" repeatCount="indefinite" />
        </circle>
      )}
      <text x={CX} y={GROUND - 32} textAnchor="middle" fontSize="8.5" fontWeight="600" fill="#ffffff">Doctasens</text>
      <text x={CX} y={GROUND - 22} textAnchor="middle" fontSize="8" fill="#93c5fd">AI</text>

      {/* sap: from each document up to its branch */}
      {!reduce && ROOTS.map((_, i) => (
        <circle key={i} r="2.4" fill="#dbeafe">
          <animateMotion dur={`${4.2 + i * 0.35}s`} repeatCount="indefinite" begin={`-${i * 0.8}s`} path={flow(i)} />
        </circle>
      ))}
    </svg>
  );
}
