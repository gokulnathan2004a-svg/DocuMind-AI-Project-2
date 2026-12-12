import { useEffect, useState } from 'react';
import { Check, RefreshCw, Save } from 'lucide-react';
import { apiJson } from '../services/apiClient';
import type { DocumentItem } from '../types';

const CATEGORIES = [
  'Resume / CV',
  'Invoice',
  'Agreement',
  'Contract',
  'Business documents',
  'Reports',
  'Certificates',
  'Other documents',
];

export function OcrExtractionView({ initialDocId }: { initialDocId?: string | null }) {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(initialDocId || null);
  const [loading, setLoading] = useState(true);

  const [editTitle, setEditTitle] = useState('');
  const [editCategory, setEditCategory] = useState('');
  const [editDates, setEditDates] = useState('');
  const [editAmounts, setEditAmounts] = useState('');
  const [editInvoiceNo, setEditInvoiceNo] = useState('');
  const [editInvoiceDate, setEditInvoiceDate] = useState('');
  const [editDueDate, setEditDueDate] = useState('');
  const [editCurrency, setEditCurrency] = useState('');
  const [editSubtotal, setEditSubtotal] = useState('');
  const [editTaxGst, setEditTaxGst] = useState('');
  const [editPrimaryAmount, setEditPrimaryAmount] = useState('');
  const [saving, setSaving] = useState(false);
  const [rerunning, setRerunning] = useState(false);
  const [savedBanner, setSavedBanner] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const loadDocs = async () => {
    setLoading(true);
    try {
      const list = await apiJson<DocumentItem[]>('/api/documents');
      setDocs(list);
      if (!selectedId && list.length > 0) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to load documents.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDocs();
  }, []);

  useEffect(() => {
    if (initialDocId) setSelectedId(initialDocId);
  }, [initialDocId]);

  const doc = docs.find((d) => d.id === selectedId) || null;

  useEffect(() => {
    if (!doc) return;
    const imp = doc.extracted_data?.important_fields || {};
    setEditTitle(doc.extracted_data?.title || doc.filename);
    setEditCategory(doc.category);
    setEditDates((doc.extracted_data?.dates || []).join(', '));
    setEditAmounts((doc.extracted_data?.amounts || []).join(', '));
    setEditInvoiceNo(String(imp.invoice_number || ''));
    setEditInvoiceDate(String(imp.invoice_date || ''));
    setEditDueDate(String(imp.due_date || ''));
    setEditCurrency(String(imp.currency || ''));
    setEditSubtotal(String(imp.subtotal || ''));
    setEditTaxGst(String(imp.tax_gst || ''));
    setEditPrimaryAmount(String(imp.grand_total || imp.primary_amount || ''));
    setSavedBanner(false);
    setActionError(null);
  }, [doc?.id, doc?.updated_at]);

  const handleSave = async () => {
    if (!doc) return;
    setSaving(true);
    setSavedBanner(false);
    setActionError(null);
    try {
      const updatedDates = editDates.split(',').map((s) => s.trim()).filter(Boolean);
      const updatedAmounts = editAmounts.split(',').map((s) => s.trim()).filter(Boolean);
      const existingImp = { ...(doc.extracted_data?.important_fields || {}) };
      const cleanImp: Record<string, unknown> = {
        ...existingImp,
        invoice_number: editInvoiceNo.trim() || undefined,
        invoice_date: editInvoiceDate.trim() || undefined,
        due_date: editDueDate.trim() || undefined,
        currency: editCurrency.trim() || undefined,
        subtotal: editSubtotal.trim() || undefined,
        tax_gst: editTaxGst.trim() || undefined,
        primary_amount: editPrimaryAmount.trim() || undefined,
        grand_total: editPrimaryAmount.trim() || undefined,
      };
      Object.keys(cleanImp).forEach((k) => {
        if (cleanImp[k] === undefined) delete cleanImp[k];
      });

      const updatedExtracted = {
        ...(doc.extracted_data || {}),
        title: editTitle.trim(),
        document_type: editCategory,
        dates: updatedDates,
        amounts: updatedAmounts,
        important_fields: cleanImp,
      };
      const updated = await apiJson<DocumentItem>(`/api/documents/${doc.id}/extracted`, {
        method: 'PATCH',
        body: JSON.stringify({
          category: editCategory,
          extracted_data: updatedExtracted,
          comment: 'Edited in OCR & Extraction',
        }),
      });
      setDocs((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      setSavedBanner(true);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to save extraction edits.');
    } finally {
      setSaving(false);
    }
  };

  const handleRerunOcr = async () => {
    if (!doc || rerunning) return;
    setRerunning(true);
    setSavedBanner(false);
    setActionError(null);
    const targetId = doc.id;
    try {
      await apiJson(`/api/documents/${targetId}/retry?force=true`, { method: 'POST' });
      let refreshed: DocumentItem | null = null;
      for (let attempt = 0; attempt < 40; attempt++) {
        await new Promise((r) => setTimeout(r, 350));
        const latest = await apiJson<DocumentItem>(`/api/documents/${targetId}`);
        refreshed = latest;
        if (latest.status === 'completed' || latest.status === 'failed') {
          break;
        }
      }
      if (refreshed) {
        setDocs((prev) => prev.map((x) => (x.id === refreshed!.id ? refreshed! : x)));
      } else {
        await loadDocs();
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to re-run OCR extraction.');
    } finally {
      setRerunning(false);
    }
  };

  const renderFieldConf = (key: string) => {
    const score = doc?.extracted_data?.field_confidence?.[key];
    if (typeof score !== 'number') return null;
    if (score <= 0) {
      return <span className="ml-1.5 text-[10px] font-normal text-amber-600 dark:text-amber-400">· Not detected</span>;
    }
    return (
      <span className="ml-1.5 text-[10px] font-normal text-slate-400 tabular-nums">
        · {Math.round(score * 100)}%
      </span>
    );
  };

  if (loading && docs.length === 0) {
    return <div className="h-64 rounded-xl bg-slate-200 dark:bg-slate-800 animate-pulse" />;
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">
          OCR &amp; Structured Extraction
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
          Inspect page-level OCR text, extracted tables, confidence indicators, missing fields, and edit structured values.
        </p>
      </div>

      {docs.length === 0 ? (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-10 text-center text-sm text-slate-500">
          No documents available. Upload documents first to inspect OCR and extracted fields.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Document selector */}
          <div className="lg:col-span-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 space-y-1 max-h-[700px] overflow-y-auto">
            {docs.map((d) => (
              <button
                key={d.id}
                type="button"
                onClick={() => setSelectedId(d.id)}
                className={`w-full text-left px-3 py-2.5 rounded-lg text-xs transition-colors cursor-pointer ${
                  d.id === selectedId
                    ? 'bg-blue-700 text-white'
                    : 'hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300'
                }`}
              >
                <div className="font-semibold truncate">{d.filename}</div>
                <div className={`mt-0.5 text-[11px] ${d.id === selectedId ? 'text-blue-100' : 'text-slate-400'}`}>
                  {d.category} · {d.page_count}p · {Math.round((d.confidence_score || 0) * 100)}%
                </div>
              </button>
            ))}
          </div>

          {/* Extraction detail & editor */}
          {doc && (
            <div className="lg:col-span-9 space-y-6">
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-slate-100 dark:border-slate-800">
                  <div>
                    <h2 className="font-display text-lg font-bold text-slate-900 dark:text-white">{doc.filename}</h2>
                    <div className="text-xs text-slate-500 mt-0.5 tabular-nums">
                      Confidence: {Math.round((doc.confidence_score || 0) * 100)}% · OCR Used: {doc.ocr_used ? 'Yes (Tesseract)' : 'Native Text'} · Pages: {doc.page_count}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={handleRerunOcr}
                      disabled={rerunning}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-medium hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${rerunning ? 'animate-spin' : ''}`} />
                      <span>{rerunning ? 'Re-running...' : 'Re-run OCR'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={handleSave}
                      disabled={saving || rerunning}
                      className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold disabled:opacity-60 cursor-pointer"
                    >
                      {savedBanner ? <Check className="w-3.5 h-3.5" /> : <Save className="w-3.5 h-3.5" />}
                      <span>{saving ? 'Saving...' : savedBanner ? 'Saved' : 'Save Edits'}</span>
                    </button>
                  </div>
                </div>

                {(actionError || doc.status === 'failed') && (
                  <div className="rounded-lg border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 px-4 py-2.5 text-xs text-red-700 dark:text-red-300">
                    {actionError || doc.error_message || 'Document extraction failed because the file is unreadable or corrupted.'}
                  </div>
                )}

                {doc.status === 'completed' && !(doc.raw_text || '').trim() && (
                  <div className="rounded-lg border border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30 px-4 py-2.5 text-xs text-amber-800 dark:text-amber-300">
                    No readable text could be extracted from this document. Verify scan quality or enter structured values manually.
                  </div>
                )}

                {doc.missing_fields?.length > 0 && (
                  <div className="rounded-lg border border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30 px-4 py-2.5 text-xs text-amber-800 dark:text-amber-300">
                    Missing expected fields for {doc.category}: {doc.missing_fields.join(', ')}
                  </div>
                )}

                {doc.extracted_data?.optional_missing_fields && doc.extracted_data.optional_missing_fields.length > 0 && (
                  <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 px-4 py-2 text-[11px] text-slate-500 dark:text-slate-400">
                    Optional fields not present in {doc.category}: {doc.extracted_data.optional_missing_fields.join(', ')}
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">Document Title</label>
                    <input
                      type="text"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">Category</label>
                    <select
                      value={editCategory}
                      onChange={(e) => setEditCategory(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    >
                      {CATEGORIES.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">
                      Invoice Number{renderFieldConf('invoice_number')}
                    </label>
                    <input
                      type="text"
                      value={editInvoiceNo}
                      onChange={(e) => setEditInvoiceNo(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">
                      Currency{renderFieldConf('currency')}
                    </label>
                    <input
                      type="text"
                      value={editCurrency}
                      onChange={(e) => setEditCurrency(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">
                      Invoice Date{renderFieldConf('invoice_date')}
                    </label>
                    <input
                      type="text"
                      value={editInvoiceDate}
                      onChange={(e) => setEditInvoiceDate(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">
                      Due Date{renderFieldConf('due_date')}
                    </label>
                    <input
                      type="text"
                      value={editDueDate}
                      onChange={(e) => setEditDueDate(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">
                      Subtotal{renderFieldConf('subtotal')}
                    </label>
                    <input
                      type="text"
                      value={editSubtotal}
                      onChange={(e) => setEditSubtotal(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">
                      Tax / GST{renderFieldConf('tax_gst')}
                    </label>
                    <input
                      type="text"
                      value={editTaxGst}
                      onChange={(e) => setEditTaxGst(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">
                      Primary Amount / Grand Total{renderFieldConf('primary_amount')}
                    </label>
                    <input
                      type="text"
                      value={editPrimaryAmount}
                      onChange={(e) => setEditPrimaryAmount(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">Detected Dates</label>
                    <input
                      type="text"
                      value={editDates}
                      onChange={(e) => setEditDates(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">Detected Amounts</label>
                    <input
                      type="text"
                      value={editAmounts}
                      onChange={(e) => setEditAmounts(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                </div>

                {/* Contact Info & Key Details */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs pt-2 border-t border-slate-100 dark:border-slate-800">
                  <div>
                    <div className="font-semibold text-slate-700 dark:text-slate-300 mb-1">
                      Contact Information{renderFieldConf('emails')}
                    </div>
                    <div className="text-slate-600 dark:text-slate-400">
                      Emails: {(doc.extracted_data?.contact_info?.emails || []).join(', ') || 'None'}
                    </div>
                    <div className="text-slate-600 dark:text-slate-400 mt-0.5">
                      Phones: {(doc.extracted_data?.contact_info?.phones || []).join(', ') || 'None'}
                    </div>
                  </div>
                  <div>
                    <div className="font-semibold text-slate-700 dark:text-slate-300 mb-1">Names &amp; Entities</div>
                    <div className="text-slate-600 dark:text-slate-400">
                      {(doc.extracted_data?.names || []).join(', ') || 'None extracted'}
                    </div>
                  </div>
                </div>
              </div>

              {/* Extracted Tables */}
              {doc.extracted_data?.tables && doc.extracted_data.tables.length > 0 && (
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
                  <h3 className="font-display text-base font-semibold">Extracted Tables</h3>
                  {doc.extracted_data.tables.map((tbl, tIdx) => (
                    <div key={tIdx} className="overflow-x-auto">
                      <div className="text-xs text-slate-500 mb-1">Source: Page {tbl.page}</div>
                      <table className="w-full text-left text-xs border border-slate-200 dark:border-slate-800">
                        <tbody>
                          {tbl.rows.slice(0, 15).map((r, rIdx) => (
                            <tr key={rIdx} className={rIdx === 0 ? 'bg-slate-50 dark:bg-slate-950 font-semibold' : ''}>
                              {r.map((cell, cIdx) => (
                                <td key={cIdx} className="p-2 border border-slate-200 dark:border-slate-800">
                                  {cell}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ))}
                </div>
              )}

              {/* Page-by-Page Raw Extracted Text */}
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-3">
                <h3 className="font-display text-base font-semibold">Extracted Text by Page</h3>
                {(doc.pages || []).map((p) => (
                  <div key={p.page} className="rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-3">
                    <div className="text-[11px] font-mono text-slate-500 mb-1">
                      Page {p.page} {p.ocr ? '· OCR' : ''}
                    </div>
                    <pre className="text-xs whitespace-pre-wrap text-slate-700 dark:text-slate-300 font-sans leading-relaxed max-h-60 overflow-y-auto">
                      {p.text || '(No text extracted on this page)'}
                    </pre>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
