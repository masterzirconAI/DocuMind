import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatBytes } from "@/utils/format";

export interface ReportDefinitionT {
  source: "documents" | "workflows";
  filters: Record<string, unknown>;
  group_by: string;
  split_by?: string | null;
  metric: "count" | "size" | "sum" | "avg" | "duration";
  metric_field?: string | null;
  chart: "bar" | "line" | "pie" | "table" | "kpi";
  limit: number;
}
export interface ReportResult {
  rows: { key: string; label: string; value: number; series: Record<string, number> }[];
  series: string[];
  total: number | null;
  computed_at: string;
}

// Categorical palette (blue-led, distinguishable in light and dark themes)
export const PALETTE = ["#3b82f6", "#8b5cf6", "#14b8a6", "#f59e0b", "#ef4444", "#22c55e", "#ec4899", "#64748b", "#0ea5e9", "#a855f7"];

export function formatMetric(v: number | null | undefined, metric: ReportDefinitionT["metric"]) {
  if (v == null) return "—";
  if (metric === "size") return formatBytes(v);
  if (metric === "duration") return `${v.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} j`;
  return v.toLocaleString("fr-FR", { maximumFractionDigits: 2 });
}

export function ReportChart({ def, result, height = 300 }: { def: ReportDefinitionT; result: ReportResult; height?: number }) {
  const fmt = (v: number) => formatMetric(v, def.metric);
  if (def.chart === "kpi" || !result.rows.length) {
    return (
      <div className="flex flex-col items-center justify-center py-10" style={{ minHeight: def.chart === "kpi" ? 120 : height }}>
        <div className="text-4xl font-semibold tabular-nums">{fmt(result.total ?? result.rows.reduce((a, r) => a + r.value, 0))}</div>
        {!result.rows.length && def.chart !== "kpi" && <div className="mt-2 text-sm text-muted-foreground">Aucune donnée pour ces critères.</div>}
      </div>
    );
  }
  if (def.chart === "table") {
    return (
      <div className="max-h-[420px] overflow-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 border-b bg-card text-xs text-muted-foreground">
            <tr><th className="px-3 py-2 text-left font-medium">Valeur</th>
              {result.series.map((s) => <th key={s} className="px-3 py-2 text-right font-medium">{s}</th>)}
              <th className="px-3 py-2 text-right font-medium">Total</th></tr>
          </thead>
          <tbody className="divide-y">
            {result.rows.map((r) => (
              <tr key={r.key}><td className="px-3 py-1.5">{r.label}</td>
                {result.series.map((s) => <td key={s} className="px-3 py-1.5 text-right tabular-nums">{fmt(r.series[s] ?? 0)}</td>)}
                <td className="px-3 py-1.5 text-right font-medium tabular-nums">{fmt(r.value)}</td></tr>
            ))}
          </tbody>
          {result.total != null && <tfoot className="border-t text-sm font-semibold"><tr><td className="px-3 py-2">Total</td>
            {result.series.map((s) => <td key={s} />)}<td className="px-3 py-2 text-right tabular-nums">{fmt(result.total)}</td></tr></tfoot>}
        </table>
      </div>
    );
  }
  const data = result.rows.map((r) => ({ name: r.label, value: r.value, ...r.series }));
  const keys = result.series.length ? result.series : ["value"];
  const axis = { stroke: "hsl(var(--muted-foreground))", fontSize: 12, tickLine: false, axisLine: false };
  const tooltip = <Tooltip formatter={(v) => fmt(Number(v))} contentStyle={{ background: "hsl(var(--card))", border: "1px solid hsl(var(--border))", borderRadius: 8, fontSize: 12 }} />;
  if (def.chart === "pie") {
    return (
      <ResponsiveContainer width="100%" height={height}>
        <PieChart>
          <Pie data={data} dataKey="value" nameKey="name" innerRadius="55%" outerRadius="85%" paddingAngle={2} stroke="hsl(var(--card))">
            {data.map((d, i) => <Cell key={d.name} fill={PALETTE[i % PALETTE.length]} />)}
          </Pie>
          {tooltip}
          <Legend wrapperStyle={{ fontSize: 12 }} />
        </PieChart>
      </ResponsiveContainer>
    );
  }
  if (def.chart === "line") {
    return (
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={data} margin={{ left: 0, right: 12, top: 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
          <XAxis dataKey="name" {...axis} /><YAxis {...axis} width={56} tickFormatter={fmt} />
          {tooltip}
          {keys.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
          {keys.map((k, i) => <Line key={k} type="monotone" dataKey={k} name={k === "value" ? "Valeur" : k} stroke={PALETTE[i % PALETTE.length]} strokeWidth={2} dot={false} />)}
        </LineChart>
      </ResponsiveContainer>
    );
  }
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ left: 0, right: 12, top: 8 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
        <XAxis dataKey="name" {...axis} interval={0} tick={{ fontSize: 11 }} /><YAxis {...axis} width={56} tickFormatter={fmt} />
        {tooltip}
        {keys.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
        {keys.map((k, i) => <Bar key={k} dataKey={k} name={k === "value" ? "Valeur" : k} stackId={keys.length > 1 ? "s" : undefined}
                                 fill={PALETTE[i % PALETTE.length]} radius={keys.length > 1 ? 0 : [4, 4, 0, 0]} maxBarSize={48} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}
