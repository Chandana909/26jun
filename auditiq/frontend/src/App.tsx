import { useState } from "react";
import ChatWindow from "./components/ChatWindow";
import ReportView from "./components/ReportView";
import type { ValuationReport } from "./api/client";

export default function App() {
  const [report, setReport] = useState<ValuationReport | null>(null);
  const [view, setView] = useState<"chat" | "report">("chat");

  function handleReportReady(r: ValuationReport) {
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
