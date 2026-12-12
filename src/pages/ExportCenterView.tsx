import { useEffect, useState } from 'react';
import { Archive, Download } from 'lucide-react';
import { apiJson, fetchWithRetry } from '../services/apiClient';
import type { DocumentItem } from '../types';

const EXPORT_TYPES = [
  { id: 'extracted_data', label: 'Extracted Document Fields', desc: 'All extracted titles, dates, amounts, and status.' },
  { id: 'invoice_details', label: 'Invoice Details Ledger', desc: 'Filtered invoice numbers, totals, and review states.' },
  { id: 'summary', label: 'AI Summaries', desc: 'Short & detailed summaries plus extracted entities.' },
  { id: 'risk_report', label: 'Risk Detection Report', desc: 'Rule engine, outlier, and AI clause findings.' },
  { id: 'comparison', label: 'Latest Comparison Report', desc: 'Field-by-field diff table from Documents Comparison.' },
  { id: 'analytics', label: 'Analytics Summary Report', desc: 'Pandas/NumPy summary metrics and missing-value stats.' },
  { id: 'processing_history', label: 'Processing Job History', desc: 'Worker job attempts, statuses, and errors.' },
] as const;

const FORMATS = ['pdf', 'xlsx', 'csv', 'json', 'docx'] as const;

export function ExportCenterView() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [exportType, setExportType] = useState<string>('extracted_data');
  const [format, setFormat] = useState<string>('xlsx');
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiJson<DocumentItem[]>('/api/documents').then(setDocs).catch(() => {});
  }, []);

  const handleDownloadExport = async () => {
    setDownloading(true);
    setError(null);
    try {
      const res = await fetchWithRetry('/api/exports/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          export_type: exportType,
          format,
          document_ids: selectedDocIds,
        }),
      });
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `documind_${exportType}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Export generation failed');
    } finally {
      setDownloading(false);
    }
  };

  const handleDownloadProjectZip = async () => {
    setDownloading(true);
    setError(null);
    try {
      const res = await fetchWithRetry('/api/exports/project-zip', {
        method: 'GET',
        cache: 'no-store',
      });
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'DocuMind-AI-Project-2.zip';
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ZIP download failed');
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">
            Export Center
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Generate downloadable PDF, Excel, CSV, JSON, and Word reports directly from backend records.
          </p>
        </div>

        <button
          type="button"
          onClick={handleDownloadProjectZip}
          disabled={downloading}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer shrink-0"
        >
          <Archive className="w-4 h-4" />
          <span>Download Project 2 Source ZIP</span>
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-4 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
          <h2 className="font-display text-base font-semibold">1. Select Report Type</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {EXPORT_TYPES.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setExportType(t.id)}
                className={`text-left p-3.5 rounded-lg border text-xs transition-colors cursor-pointer ${
                  exportType === t.id
                    ? 'border-blue-700 bg-blue-50/60 dark:bg-blue-950/30 dark:border-blue-500'
                    : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50'
                }`}
              >
                <div className="font-semibold text-slate-900 dark:text-white">{t.label}</div>
                <div className="text-slate-500 dark:text-slate-400 mt-0.5">{t.desc}</div>
              </button>
            ))}
          </div>
        </div>

        <div className="lg:col-span-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-5">
          <div>
            <h2 className="font-display text-base font-semibold mb-3">2. Output Format</h2>
            <div className="grid grid-cols-5 gap-2">
              {FORMATS.map((fmt) => (
                <button
                  key={fmt}
                  type="button"
                  onClick={() => setFormat(fmt)}
                  className={`py-2 rounded-lg text-xs font-semibold uppercase border cursor-pointer ${
                    format === fmt
                      ? 'bg-blue-700 text-white border-blue-700'
                      : 'border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800'
                  }`}
                >
                  {fmt}
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold">3. Scope Documents (optional)</span>
              {selectedDocIds.length > 0 && (
                <button
                  type="button"
                  onClick={() => setSelectedDocIds([])}
                  className="text-xs text-blue-700 dark:text-blue-400 cursor-pointer"
                >
                  Include all ({docs.length})
                </button>
              )}
            </div>
            <div className="max-h-48 overflow-y-auto space-y-1.5 border border-slate-200 dark:border-slate-800 rounded-lg p-2.5 text-xs">
              {docs.length === 0 ? (
                <div className="text-slate-400 py-2 text-center">No documents yet.</div>
              ) : (
                docs.map((d) => (
                  <label key={d.id} className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={selectedDocIds.includes(d.id)}
                      onChange={() =>
                        setSelectedDocIds((prev) =>
                          prev.includes(d.id) ? prev.filter((x) => x !== d.id) : [...prev, d.id],
                        )
                      }
                    />
                    <span className="truncate">{d.filename}</span>
                  </label>
                ))
              )}
            </div>
          </div>

          <button
            type="button"
            disabled={downloading}
            onClick={handleDownloadExport}
            className="w-full py-2.5 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold inline-flex items-center justify-center gap-2 disabled:opacity-50 cursor-pointer"
          >
            <Download className="w-4 h-4" />
            <span>{downloading ? 'Generating File...' : `Download ${format.toUpperCase()} Report`}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
