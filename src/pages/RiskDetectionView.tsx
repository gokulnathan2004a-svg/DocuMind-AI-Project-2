import { useEffect, useState } from 'react';
import { AlertTriangle, RefreshCw, ShieldAlert } from 'lucide-react';
import { apiJson } from '../services/apiClient';
import type { DocumentItem } from '../types';

export function RiskDetectionView() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [runningAi, setRunningAi] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fallbackNotice, setFallbackNotice] = useState<string | null>(null);

  useEffect(() => {
    apiJson<DocumentItem[]>('/api/documents?status_filter=completed').then((list) => {
      setDocs(list);
      if (list.length > 0) setSelectedId(list[0].id);
    });
  }, []);

  const doc = docs.find((d) => d.id === selectedId) || null;

  const handleRunDeepRisk = async () => {
    if (!doc) return;
    setRunningAi(true);
    setError(null);
    setFallbackNotice(null);
    try {
      const res = await apiJson<{
        risk_analysis: DocumentItem['risk_analysis'];
        fallback_used?: boolean;
      }>(`/api/ai/risk/${doc.id}?include_ai=true`, {
        method: 'POST',
      });
      setDocs((prev) => prev.map((x) => (x.id === doc.id ? { ...x, risk_analysis: res.risk_analysis } : x)));
      if (res.fallback_used) {
        setFallbackNotice('Document-based fallback risk scan · Gemini AI unavailable. Rule and statistical checks completed.');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Risk analysis failed');
    } finally {
      setRunningAi(false);
    }
  };

  const risk = doc?.risk_analysis;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">
            AI Risk Detection
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Transparent rule checks, statistical invoice anomaly scoring, and AI clause review indicators.
          </p>
        </div>
        {doc && (
          <div className="flex items-center gap-2">
            <select
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
              className="px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 max-w-[240px]"
            >
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.filename} ({d.risk_analysis?.overall_risk_level || 'low'})
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={runningAi}
              onClick={handleRunDeepRisk}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold disabled:opacity-50 cursor-pointer shrink-0"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>{runningAi ? 'Analyzing...' : 'Run Deep AI Risk Scan'}</span>
            </button>
          </div>
        )}
      </div>

      {/* Mandatory Human Review Notice */}
      <div className="rounded-xl border border-amber-200 dark:border-amber-900/70 bg-amber-50 dark:bg-amber-950/30 p-4 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
        <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
        <div>
          <strong>Human Review Required:</strong> Automated risk indicators highlight potential discrepancies, missing
          fields, statistical outliers, and clauses for operational review. They do not constitute legal certainty or legal
          safety determinations.
        </div>
      </div>

      {fallbackNotice && (
        <div className="rounded-xl border border-amber-200 dark:border-amber-900/70 bg-amber-50 dark:bg-amber-950/30 p-3.5 text-xs text-amber-800 dark:text-amber-200">
          {fallbackNotice}
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-4 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {!doc ? (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-10 text-center text-sm text-slate-500">
          No processed documents available for risk inspection.
        </div>
      ) : (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4 pb-3 border-b border-slate-100 dark:border-slate-800">
            <div>
              <h2 className="font-display text-base font-semibold">{doc.filename}</h2>
              <div className="text-xs text-slate-500 mt-0.5">
                Category: {doc.category} · Overall Indicator:{' '}
                <strong
                  className={
                    risk?.overall_risk_level === 'high'
                      ? 'text-red-600 dark:text-red-400'
                      : risk?.overall_risk_level === 'medium'
                      ? 'text-amber-600 dark:text-amber-400'
                      : 'text-emerald-600 dark:text-emerald-400'
                  }
                >
                  {(risk?.overall_risk_level || 'low').toUpperCase()}
                </strong>{' '}
                · Findings: {risk?.finding_count ?? 0}
              </div>
            </div>
          </div>

          {!risk?.findings?.length ? (
            <div className="py-8 text-center text-xs text-slate-500">
              No automated risk indicators triggered by rule engine. Run Deep AI Risk Scan for clause-level checks, and verify manually before approval.
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {risk.findings.map((f, idx) => (
                <div key={idx} className="py-4 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <AlertTriangle
                        className={`w-4 h-4 ${
                          f.risk_level === 'high'
                            ? 'text-red-600'
                            : f.risk_level === 'medium'
                            ? 'text-amber-600'
                            : 'text-slate-500'
                        }`}
                      />
                      <span className="font-semibold text-sm text-slate-900 dark:text-white">{f.risk_category}</span>
                      <span className="text-xs text-slate-500">
                        · Severity: <strong className="uppercase">{f.risk_level}</strong> · Source: {f.source_reference}
                      </span>
                    </div>
                    <span className="text-[11px] font-mono text-slate-400">{f.source || 'rule_engine'}</span>
                  </div>
                  <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">{f.reason}</p>
                  {f.evidence && (
                    <div className="text-[11px] text-slate-500 dark:text-slate-400 italic">
                      Evidence: {f.evidence}
                    </div>
                  )}
                  <div className="text-xs text-blue-700 dark:text-blue-400">
                    Recommended Human Action: {f.recommended_action}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
