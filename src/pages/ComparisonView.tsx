import { useEffect, useState } from 'react';
import { Download, FileDiff } from 'lucide-react';
import { apiJson, fetchWithRetry } from '../services/apiClient';
import type { DocumentItem } from '../types';

interface ComparisonResult {
  comparison_id: string;
  deterministic_diff: {
    documents: Array<{
      document_id: string;
      filename: string;
      category: string;
      page_count: number;
      dates: string[];
      amounts: string[];
      missing_fields: string[];
      key_details: string[];
    }>;
    comparison_table: Array<{
      field_key: string;
      field_label: string;
      status: string;
      values: Record<string, string>;
    }>;
    matching_fields: string[];
    different_fields: string[];
    missing_fields: string[];
  };
  ai_interpretation: {
    executive_summary: string;
    key_changes: string[];
    potential_implications: string[];
    review_recommendations: string[];
  };
  source?: 'gemini' | 'fallback';
  fallback_used?: boolean;
  fallback_reason?: string | null;
}

export function ComparisonView() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [result, setResult] = useState<ComparisonResult | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiJson<DocumentItem[]>('/api/documents?status_filter=completed').then((list) => {
      setDocs(list);
      if (list.length >= 2) {
        setSelectedIds([list[0].id, list[1].id]);
      }
    });
  }, []);

  const toggle = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleCompare = async () => {
    if (selectedIds.length < 2) return;
    setRunning(true);
    setError(null);
    try {
      const res = await apiJson<ComparisonResult>('/api/ai/compare', {
        method: 'POST',
        body: JSON.stringify({ document_ids: selectedIds }),
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Comparison failed');
    } finally {
      setRunning(false);
    }
  };

  const handleExport = async (fmt: 'pdf' | 'xlsx' | 'csv') => {
    if (!result) return;
    const res = await fetchWithRetry('/api/exports/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        export_type: 'comparison',
        format: fmt,
        comparison_id: result.comparison_id,
      }),
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `documind_comparison.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">
            Documents Comparison
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Side-by-side comparison separating deterministic extracted differences from AI interpretation.
          </p>
        </div>
        <button
          type="button"
          disabled={selectedIds.length < 2 || running}
          onClick={handleCompare}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold disabled:opacity-50 cursor-pointer shrink-0"
        >
          <FileDiff className="w-3.5 h-3.5" />
          <span>{running ? 'Comparing...' : `Compare (${selectedIds.length} selected)`}</span>
        </button>
      </div>

      {/* Document selector */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
        <div className="text-xs font-semibold mb-2">Choose 2 to 6 processed documents to compare:</div>
        {docs.length < 2 ? (
          <p className="text-xs text-slate-500">Upload and process at least 2 documents to compare them.</p>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
            {docs.map((d) => (
              <label key={d.id} className="flex items-center gap-2 p-2 rounded-lg border border-slate-200 dark:border-slate-800 text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={selectedIds.includes(d.id)}
                  onChange={() => toggle(d.id)}
                />
                <span className="truncate font-medium">{d.filename}</span>
                <span className="text-slate-400 ml-auto shrink-0">{d.category}</span>
              </label>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-4 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-6">
          {/* Deterministic Section */}
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-display text-base font-semibold">
                  Part A · Deterministic Extracted Differences
                </h2>
                <div className="text-xs text-slate-500 mt-0.5 tabular-nums">
                  Matches: {result.deterministic_diff.matching_fields.length} · Differences: {result.deterministic_diff.different_fields.length} · Missing in some: {result.deterministic_diff.missing_fields.length}
                </div>
              </div>
              <div className="flex items-center gap-2">
                {(['pdf', 'xlsx', 'csv'] as const).map((fmt) => (
                  <button
                    key={fmt}
                    type="button"
                    onClick={() => handleExport(fmt)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                  >
                    <Download className="w-3 h-3" /> {fmt.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border border-slate-200 dark:border-slate-800">
                <thead>
                  <tr className="bg-slate-50 dark:bg-slate-950 border-b border-slate-200 dark:border-slate-800">
                    <th className="p-2.5 font-semibold">Field</th>
                    <th className="p-2.5 font-semibold">Comparison</th>
                    {result.deterministic_diff.documents.map((doc) => (
                      <th key={doc.document_id} className="p-2.5 font-semibold max-w-[180px] truncate">
                        {doc.filename}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {result.deterministic_diff.comparison_table.map((row) => (
                    <tr key={row.field_key}>
                      <td className="p-2.5 font-medium">{row.field_label}</td>
                      <td className="p-2.5">
                        <span
                          className={
                            row.status === 'match'
                              ? 'text-emerald-600 dark:text-emerald-400 font-medium'
                              : row.status === 'different'
                              ? 'text-amber-600 dark:text-amber-400 font-medium'
                              : 'text-slate-500'
                          }
                        >
                          {row.status.replace(/_/g, ' ')}
                        </span>
                      </td>
                      {result.deterministic_diff.documents.map((doc) => (
                        <td key={doc.document_id} className="p-2.5 tabular-nums">
                          {row.values[doc.document_id] || '—'}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* AI Interpretation Section (Explicitly Separated) */}
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-display text-base font-semibold">
                  Part B · {result.fallback_used ? 'Deterministic Summary (Advisory Fallback)' : 'AI Interpretation Summary (Advisory)'}
                </h2>
                <p className="text-xs text-slate-500">
                  {result.fallback_used
                    ? 'Document-based fallback summary · Gemini AI unavailable. Generated strictly from extracted differences above.'
                    : 'Generated by Gemini AI based on the extracted differences above; verify important clauses manually.'}
                </p>
              </div>
              {result.fallback_used && (
                <span className="inline-flex items-center px-2.5 py-1 rounded border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-[11px] font-medium text-amber-800 dark:text-amber-200">
                  Document-based fallback · Gemini AI unavailable
                </span>
              )}
            </div>
            <p className="text-sm text-slate-700 dark:text-slate-300 leading-relaxed">
              {result.ai_interpretation.executive_summary}
            </p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div>
                <div className="font-semibold mb-1.5">Key Changes Noted</div>
                <ul className="list-disc pl-4 space-y-1 text-slate-600 dark:text-slate-300">
                  {(result.ai_interpretation.key_changes || []).map((c, i) => <li key={i}>{c}</li>)}
                </ul>
              </div>
              <div>
                <div className="font-semibold mb-1.5">Recommended Human Review</div>
                <ul className="list-disc pl-4 space-y-1 text-slate-600 dark:text-slate-300">
                  {(result.ai_interpretation.review_recommendations || []).map((r, i) => <li key={i}>{r}</li>)}
                </ul>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
