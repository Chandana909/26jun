import { useEffect, useRef, useState } from "react";
import { createSession, sendMessage, ApiError } from "../api/client";
import type { ChatMessage, ValuationReport } from "../api/client";
import MessageBubble from "./MessageBubble";

interface Props {
  onReportReady: (report: ValuationReport) => void;
}

const OPENING_MESSAGE: ChatMessage = {
  role: "assistant",
  content:
    "Hi, I'm Deloitte's valuation analyst. Tell me a bit about your company — " +
    "what you do, where you're based, and your latest revenue and EBITDA — " +
    "and I'll put together an indicative valuation.",
};

export default function ChatWindow({ onReportReady }: Props) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([OPENING_MESSAGE]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState("interview");
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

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

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  const stageLabels: Record<string, string> = {
    interview: "Gathering company details",
    fetch: "Fetching financial & registry data",
    peers: "Discovering listed peers",
    value: "Computing valuation",
    report: "Writing report",
    done: "Report ready",
  };

  return (
    <div className="flex flex-col h-full max-w-2xl mx-auto bg-slate-50">
      <div className="px-5 py-4 border-b border-slate-200 bg-white">
        <h1 className="text-lg font-bold text-brand-900">Deloitte</h1>
        <p className="text-xs text-slate-500">
          {stageLabels[stage] ?? "Conversational valuation analyst"}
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
