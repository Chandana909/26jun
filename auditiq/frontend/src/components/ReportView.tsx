import type { ValuationReport } from "../api/client";

interface Props {
  report: ValuationReport;
  onBackToChat: () => void;
}

const SEVERITY_STYLES: Record<string, string> = {
  HIGH: "bg-red-100 text-red-700 border-red-200",
  MEDIUM: "bg-amber-100 text-amber-700 border-amber-200",
  LOW: "bg-slate-100 text-slate-600 border-slate-200",
};

function formatCr(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 2 })} Cr`;
}

/**
 * Minimal renderer for the constrained markdown subset produced by
 * REPORT_NARRATION_SYSTEM: "## Heading" lines, "**bold**" spans, and
 * "- bullet" lists. Avoids pulling in a markdown dependency for a
 * narrow, well-known input shape.
 */
function renderNarrative(markdown: string) {
  const lines = markdown.split("\n");
  const blocks: JSX.Element[] = [];
  let listBuffer: string[] = [];

  const flushList = (key: string) => {
    if (listBuffer.length > 0) {
      blocks.push(
        <ul key={key}>
          {listBuffer.map((item, i) => (
            <li key={i} dangerouslySetInnerHTML={{ __html: inlineFormat(item) }} />
          ))}
        </ul>
      );
      listBuffer = [];
    }
  };

  function inlineFormat(text: string): string {
    return text.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  }

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trim();
    if (line.startsWith("## ")) {
      flushList(`list-${idx}`);
      blocks.push(<h2 key={idx}>{line.replace(/^##\s*/, "")}</h2>);
    } else if (line.startsWith("- ") || line.startsWith("* ")) {
      listBuffer.push(line.replace(/^[-*]\s*/, ""));
    } else if (line.length === 0) {
      flushList(`list-${idx}`);
    } else {
      flushList(`list-${idx}`);
      blocks.push(
        <p key={idx} dangerouslySetInnerHTML={{ __html: inlineFormat(line) }} />
      );
    }
  });
  flushList("list-end");
  return blocks;
}

export default function ReportView({ report, onBackToChat }: Props) {
  const v = report.valuation;
  const triggeredFlags = report.forensic_flags.filter((f) => f.triggered);

  return (
    <div className="h-full overflow-y-auto scrollbar-thin bg-slate-50">
      <div className="max-w-3xl mx-auto px-6 py-8">
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-2xl font-bold text-brand-900">{report.company_name}</h1>
            <p className="text-sm text-slate-500">Indicative Valuation Report</p>
          </div>
          <button
            onClick={onBackToChat}
            className="text-sm text-brand-600 hover:text-brand-700 font-medium"
          >
            ← Back to chat
          </button>
        </div>

        <div className="grid grid-cols-3 gap-3 mb-6">
          <div className="bg-white rounded-xl border border-slate-200 p-4 text-center">
            <div className="text-xs text-slate-500 mb-1">Low</div>
            <div className="text-lg font-semibold text-slate-700">
              {formatCr(v.equity_value_low_cr)}
            </div>
          </div>
          <div className="bg-brand-600 rounded-xl p-4 text-center text-white shadow-sm">
            <div className="text-xs text-brand-100 mb-1">Mid (Best Estimate)</div>
            <div className="text-xl font-bold">{formatCr(v.equity_value_mid_cr)}</div>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-4 text-center">
            <div className="text-xs text-slate-500 mb-1">High</div>
            <div className="text-lg font-semibold text-slate-700">
              {formatCr(v.equity_value_high_cr)}
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-4 mb-6 text-sm text-slate-600 flex flex-wrap gap-x-6 gap-y-1">
          <span>
            Method: <strong className="text-slate-800">{v.primary_method}</strong>
          </span>
          <span>
            Private discount:{" "}
            <strong className="text-slate-800">
              {Math.round(v.private_discount_applied * 100)}%
            </strong>
          </span>
          <span>
            Peers used: <strong className="text-slate-800">{v.peer_count_used}</strong>
          </span>
          <span>
            Universe scanned:{" "}
            <strong className="text-slate-800">{v.universe_size}</strong>
          </span>
        </div>

        {report.peers.length > 0 && (
          <div className="bg-white rounded-xl border border-slate-200 mb-6 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-100 font-semibold text-sm text-slate-700">
              Selected Peers
            </div>
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-slate-500 text-xs uppercase">
                <tr>
                  <th className="text-left px-4 py-2">Company</th>
                  <th className="text-left px-4 py-2">Ticker</th>
                  <th className="text-right px-4 py-2">EV/EBITDA</th>
                  <th className="text-right px-4 py-2">Similarity</th>
                </tr>
              </thead>
              <tbody>
                {report.peers.map((p) => (
                  <tr key={p.ticker} className="border-t border-slate-100">
                    <td className="px-4 py-2">{p.company_name}</td>
                    <td className="px-4 py-2 text-slate-500">{p.ticker}</td>
                    <td className="px-4 py-2 text-right">
                      {p.ev_ebitda ? p.ev_ebitda.toFixed(1) + "x" : "—"}
                    </td>
                    <td className="px-4 py-2 text-right">
                      {(p.similarity_score * 100).toFixed(0)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="bg-white rounded-xl border border-slate-200 mb-6 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-100 font-semibold text-sm text-slate-700 flex items-center justify-between">
            <span>Forensic Integrity Flags</span>
            <span className="text-xs text-slate-400">
              {triggeredFlags.length} of {report.forensic_flags.length} triggered
            </span>
          </div>
          <div className="divide-y divide-slate-100">
            {report.forensic_flags.map((f) => (
              <div key={f.flag_id} className="px-4 py-3 flex gap-3">
                <span
                  className={
                    "shrink-0 text-[10px] font-semibold px-2 py-0.5 rounded-full border h-fit " +
                    (f.triggered
                      ? SEVERITY_STYLES[f.severity]
                      : "bg-slate-50 text-slate-400 border-slate-200")
                  }
                >
                  {f.triggered ? f.severity : "CLEAR"}
                </span>
                <div className="text-sm">
                  <div className="font-medium text-slate-800">
                    {f.flag_id} — {f.name}
                  </div>
                  <div className="text-slate-500">{f.detail}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 mb-6 markdown-body text-sm text-slate-700">
          {renderNarrative(report.narrative)}
        </div>

        <div className="flex justify-end mb-10">
          <a
            href={`/api/report/${report.session_id}/pdf`}
            className="inline-flex items-center gap-2 bg-brand-600 hover:bg-brand-700 text-white text-sm font-medium rounded-xl px-4 py-2.5"
          >
            Download PDF
          </a>
        </div>
      </div>
    </div>
  );
}
