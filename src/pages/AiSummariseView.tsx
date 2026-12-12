import { useEffect, useState } from 'react';
import { AlertTriangle, Clock, RefreshCw, Sparkles } from 'lucide-react';
import { ApiError, apiJson } from '../services/apiClient';
import type { DocumentItem } from '../types';

interface SummaryErrorState {
  message: string;
  errorType?: string;
}

export function AiSummariseView() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [generating, setGenerating] = useState(false);
  const [errorState, setErrorState] = useState<SummaryErrorState | null>(null);
  const [cooldownSeconds, setCooldownSeconds] = useState(0);

  const [summarySource, setSummarySource] = useState<'gemini' | 'fallback' | 'cached' | null>(null);

  const loadDocs = async () => {
    try {
      const list = await apiJson<DocumentItem[]>('/api/documents?status_filter=completed');
      setDocs(list);
      if (!selectedId && list.length > 0) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      setErrorState({
        message: err instanceof Error ? err.message : 'Failed to load completed documents.',
      });
    }
  };

  useEffect(() => {
    loadDocs();
  }, []);

  useEffect(() => {
    if (cooldownSeconds <= 0) return;
    const timer = window.setInterval(() => {
      setCooldownSeconds((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldownSeconds]);

  const doc = docs.find((d) => d.id === selectedId) || null;

  const handleSummarize = async (forceRefresh = false, allowFallback = false) => {
    if (!doc || generating || (!allowFallback && cooldownSeconds > 0)) return;
    setGenerating(true);
    setErrorState(null);
    try {
      const res = await apiJson<{
        summary: DocumentItem['summary'];
        source?: 'gemini' | 'fallback' | 'cached';
      }>('/api/ai/summarize', {
        method: 'POST',
        body: JSON.stringify({
          document_id: doc.id,
          force_refresh: forceRefresh,
          ...(allowFallback ? { allow_fallback: true } : {}),
        }),
      });
      setSummarySource(res.source || 'gemini');
      setDocs((prev) => prev.map((x) => (x.id === doc.id ? { ...x, summary: res.summary } : x)));
    } catch (err) {
      if (err instanceof ApiError) {
        const retrySecs =
          err.status === 429
            ? Math.max(5, err.retryAfterSeconds || (err.errorType === 'quota_exhausted' ? 60 : 15))
            : 0;
        if (retrySecs > 0) {
          setCooldownSeconds(retrySecs);
        }
        setErrorState({
          message: err.message,
          errorType: err.errorType || (err.status === 429 ? 'rate_limit' : undefined),
        });
      } else {
        setErrorState({
          message: err instanceof Error ? err.message : 'Summarization failed',
        });
      }
    } finally {
      setGenerating(false);
    }
  };

  const summary = doc?.summary;
  const hasSummary = Boolean(summary?.short_summary);
  const actionDisabled = generating || cooldownSeconds > 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">
            AI Summarise
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Structured executive summaries, key points, entities, dates, action items, and obligations grounded in source pages.
          </p>
        </div>
        {doc && (
          <div className="flex items-center gap-2 shrink-0">
            <select
              value={selectedId}
              onChange={(e) => {
                setSelectedId(e.target.value);
                setSummarySource(null);
              }}
              className="px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 max-w-[240px]"
            >
              {docs.map((d) => (
                <option key={d.id} value={d.id}>{d.filename}</option>
              ))}
            </select>
            <button
              type="button"
              disabled={actionDisabled}
              onClick={() => handleSummarize(hasSummary)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
            >
              {hasSummary ? (
                <RefreshCw className={`w-3.5 h-3.5 ${generating ? 'animate-spin' : ''}`} />
              ) : (
                <Sparkles className="w-3.5 h-3.5" />
              )}
              <span>
                {generating
                  ? 'Summarizing...'
                  : cooldownSeconds > 0
                  ? `Wait ${cooldownSeconds}s`
                  : hasSummary
                  ? 'Regenerate'
                  : 'Generate Summary'}
              </span>
            </button>
          </div>
        )}
      </div>

      {errorState && (
        <div
          role="alert"
          className={`rounded-xl border p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
            errorState.errorType === 'quota_exhausted'
              ? 'border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/30 text-amber-900 dark:text-amber-200'
              : 'border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 text-red-700 dark:text-red-300'
          }`}
        >
          <div className="flex items-start gap-2.5 text-xs">
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">
                {errorState.errorType === 'quota_exhausted'
                  ? 'Gemini API Quota Exhausted'
                  : errorState.errorType === 'rate_limit'
                  ? 'Gemini Temporary Rate Limit Reached'
                  : 'Summarization Unavailable'}
              </div>
              <p className="mt-0.5 leading-relaxed">{errorState.message}</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {(errorState.errorType === 'quota_exhausted' || errorState.errorType === 'rate_limit') && doc && (
              <button
                type="button"
                disabled={generating}
                onClick={() => handleSummarize(true, true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-current/30 bg-white/90 dark:bg-slate-900/80 text-xs font-semibold disabled:opacity-50 cursor-pointer"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>Document-Based Fallback Summary</span>
              </button>
            )}
            <button
              type="button"
              disabled={actionDisabled}
              onClick={() => handleSummarize(hasSummary)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-current/30 bg-white/80 dark:bg-slate-900/70 text-xs font-semibold shrink-0 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
            >
              {cooldownSeconds > 0 ? (
                <>
                  <Clock className="w-3.5 h-3.5" />
                  <span className="tabular-nums">Retry in {cooldownSeconds}s</span>
                </>
              ) : (
                <>
                  <RefreshCw className={`w-3.5 h-3.5 ${generating ? 'animate-spin' : ''}`} />
                  <span>{generating ? 'Retrying...' : 'Retry'}</span>
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {(summarySource === 'fallback' || summary?.short_summary?.startsWith('Document-based fallback summary')) && (
        <div className="rounded-lg border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/30 px-3.5 py-2 text-xs font-medium text-amber-900 dark:text-amber-200">
          Document-based fallback summary (generated deterministically from extracted fields and OCR pages while Gemini AI was unavailable).
        </div>
      )}

      {docs.length === 0 ? (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-10 text-center text-sm text-slate-500">
          No completed documents yet. Upload and process a document first.
        </div>
      ) : !hasSummary ? (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-10 text-center space-y-3">
          <p className="text-sm text-slate-600 dark:text-slate-300">
            Ready to summarize <strong>{doc?.filename}</strong> ({doc?.category}, {doc?.page_count} pages).
          </p>
          <button
            type="button"
            disabled={actionDisabled}
            onClick={() => handleSummarize(false)}
            className="px-5 py-2.5 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
          >
            {generating
              ? 'Generating with Gemini AI...'
              : cooldownSeconds > 0
              ? `Retry available in ${cooldownSeconds}s`
              : 'Generate Structured Summary'}
          </button>
        </div>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
              <h2 className="font-display text-base font-semibold mb-2">Short Summary</h2>
              <p className="text-sm text-slate-700 dark:text-slate-300 leading-relaxed">{summary?.short_summary}</p>
            </div>
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
              <h2 className="font-display text-base font-semibold mb-2">Important Entities</h2>
              <div className="text-sm text-slate-700 dark:text-slate-300 leading-relaxed">
                {(summary?.important_entities || []).join(' · ') || 'None identified'}
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
            <h2 className="font-display text-base font-semibold mb-2">Detailed Summary</h2>
            <p className="text-sm text-slate-700 dark:text-slate-300 leading-relaxed whitespace-pre-wrap">
              {summary?.detailed_summary}
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
              <h2 className="font-display text-base font-semibold mb-3">Key Points</h2>
              <ul className="space-y-2.5 text-sm">
                {(summary?.key_points || []).map((kp, i) => (
                  <li key={i} className="flex justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-2 last:border-none">
                    <span className="text-slate-700 dark:text-slate-300">{kp.point}</span>
                    <span className="text-xs font-mono text-slate-500 shrink-0">{kp.page_ref}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-5">
              <div>
                <h2 className="font-display text-base font-semibold mb-2">Important Dates</h2>
                {(summary?.important_dates || []).length === 0 ? (
                  <p className="text-xs text-slate-500">No explicit dates identified.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {summary?.important_dates?.map((dt, i) => (
                      <li key={i} className="flex justify-between gap-2">
                        <span className="text-slate-700 dark:text-slate-300">{dt.label}: <strong>{dt.date}</strong></span>
                        <span className="font-mono text-slate-500">{dt.page_ref}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="pt-3 border-t border-slate-100 dark:border-slate-800">
                <h2 className="font-display text-base font-semibold mb-2">Action Items</h2>
                {(summary?.action_items || []).length === 0 ? (
                  <p className="text-xs text-slate-500">No action items found.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {summary?.action_items?.map((ai, i) => (
                      <li key={i} className="flex justify-between gap-2">
                        <span className="text-slate-700 dark:text-slate-300">{ai.action} ({ai.owner || 'Unassigned'})</span>
                        <span className="font-mono text-slate-500">{ai.page_ref}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="pt-3 border-t border-slate-100 dark:border-slate-800">
                <h2 className="font-display text-base font-semibold mb-2">Risks &amp; Obligations</h2>
                {(summary?.risks_and_obligations || []).length === 0 ? (
                  <p className="text-xs text-slate-500">No specific obligations highlighted.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {summary?.risks_and_obligations?.map((ro, i) => (
                      <li key={i} className="flex justify-between gap-2">
                        <span className="text-slate-700 dark:text-slate-300">{ro.item}</span>
                        <span className="font-mono text-slate-500">{ro.page_ref}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
