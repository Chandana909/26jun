const { useState, useEffect, useRef } = React;

/* ---------------------------------------------------------------------- */
/* API client                                                              */
/* ---------------------------------------------------------------------- */

class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function handle(resp) {
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const body = await resp.json();
      detail = body.detail || detail;
    } catch (e) {
      /* ignore — body wasn't JSON */
    }
    throw new ApiError(resp.status, detail);
  }
  return resp.json();
}

async function createSession() {
  const resp = await fetch("/api/session", { method: "POST" });
  return handle(resp);
}

async function sendMessage(sessionId, message) {
  const resp = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, message }),
  });
  return handle(resp);
}

/* ---------------------------------------------------------------------- */
/* MessageBubble                                                          */
/* ---------------------------------------------------------------------- */

function MessageBubble({ message }) {
  const isUser = message.role === "user";
  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"} mb-3`}>
      <div
        className={
          "max-w-[75%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap shadow-sm " +
          (isUser
            ? "bg-brand-600 text-white rounded-br-sm"
            : "bg-white text-slate-800 border border-slate-200 rounded-bl-sm")
        }
      >
        {message.content}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------------- */
/* ChatWindow                                                             */
/* ---------------------------------------------------------------------- */

const OPENING_MESSAGE = {
  role: "assistant",
  content:
    "Hi, I'm Deloitte's valuation analyst. Tell me a bit about your company — " +
    "what you do, where you're based, and your latest revenue and EBITDA — " +
    "and I'll put together an indicative valuation.",
};

const STAGE_LABELS = {
  interview: "Gathering company details",
  fetch: "Fetching financial & registry data",
  peers: "Discovering listed peers",
  value: "Computing valuation",
  report: "Writing report",
  done: "Report ready",
};

function ChatWindow({ onReportReady }) {
  const [sessionId, setSessionId] = useState(null);
  const [messages, setMessages] = useState([OPENING_MESSAGE]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState("interview");
  const [error, setError] = useState(null);
  const bottomRef = useRef(null);

  useEffect(() => {
    createSession()
      .then((res) => setSessionId(res.session_id))
      .catch(() => setError("Could not start a session. Is the backend running?"));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  async function handleSend() {
    const text = input.trim();
    if (!text || !sessionId || busy) return;

    setMessages((m) => [...m, { role: "user", content: text }]);
    setInput("");
    setBusy(true);
    setError(null);

    try {
      const res = await sendMessage(sessionId, text);
      setMessages((m) => [...m, { role: "assistant", content: res.reply }]);
      setStage(res.stage);
      if (res.report) {
        onReportReady(res.report);
      }
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : "Something went wrong.";
      setError(msg);
      setMessages((m) => [
        ...m,
        { role: "assistant", content: "Sorry — I hit an error processing that. Please try again." },
      ]);
    } finally {
      setBusy(false);
    }
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  return (
    <div className="flex flex-col h-full max-w-2xl mx-auto bg-slate-50">
      <div className="px-5 py-4 border-b border-slate-200 bg-white">
        <h1 className="text-lg font-bold text-brand-900">Deloitte</h1>
        <p className="text-xs text-slate-500">
          {STAGE_LABELS[stage] ?? "Conversational valuation analyst"}
        </p>
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-4 scrollbar-thin">
        {messages.map((m, i) => (
          <MessageBubble key={i} message={m} />
        ))}
        {busy && (
          <div className="flex justify-start mb-3">
            <div className="bg-white border border-slate-200 rounded-2xl rounded-bl-sm px-4 py-2.5 text-sm text-slate-400">
              Thinking…
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {error && (
        <div className="px-4 py-2 text-xs text-red-600 bg-red-50 border-t border-red-100">
          {error}
        </div>
      )}

      <div className="border-t border-slate-200 bg-white p-3 flex items-end gap-2">
        <textarea
          className="flex-1 resize-none rounded-xl border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500 max-h-32"
          rows={1}
          placeholder="Type your message…"
          value={input}
          disabled={!sessionId || busy}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
        />
        <button
          className="bg-brand-600 hover:bg-brand-700 disabled:opacity-40 text-white text-sm font-medium rounded-xl px-4 py-2.5 transition-colors"
          disabled={!sessionId || busy || !input.trim()}
          onClick={handleSend}
        >
          Send
        </button>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------------- */
/* ReportView                                                             */
/* ---------------------------------------------------------------------- */

const SEVERITY_STYLES = {
  HIGH: "bg-red-100 text-red-700 border-red-200",
  MEDIUM: "bg-amber-100 text-amber-700 border-amber-200",
  LOW: "bg-slate-100 text-slate-600 border-slate-200",
};

function formatCr(n) {
  if (n === null || n === undefined) return "—";
  return `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 2 })} Cr`;
}

function inlineFormat(text) {
  return text.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}

function renderNarrative(markdown) {
  const lines = markdown.split("\n");
  const blocks = [];
  let listBuffer = [];

  const flushList = (key) => {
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
      blocks.push(<p key={idx} dangerouslySetInnerHTML={{ __html: inlineFormat(line) }} />);
    }
  });
  flushList("list-end");
  return blocks;
}

function ReportView({ report, onBackToChat }) {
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
            Universe scanned: <strong className="text-slate-800">{v.universe_size}</strong>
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

/* ---------------------------------------------------------------------- */
/* App                                                                    */
/* ---------------------------------------------------------------------- */

function App() {
  const [report, setReport] = useState(null);
  const [view, setView] = useState("chat");

  function handleReportReady(r) {
    setReport(r);
    setView("report");
  }

  return (
    <div className="h-screen w-screen bg-slate-100">
      {view === "report" && report ? (
        <ReportView report={report} onBackToChat={() => setView("chat")} />
      ) : (
        <div className="h-full flex flex-col">
          {report && (
            <div className="bg-brand-50 border-b border-brand-100 px-4 py-2 text-center">
              <button
                className="text-sm font-medium text-brand-700 hover:text-brand-900"
                onClick={() => setView("report")}
              >
                View your valuation report →
              </button>
            </div>
          )}
          <div className="flex-1 overflow-hidden">
            <ChatWindow onReportReady={handleReportReady} />
          </div>
        </div>
      )}
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
