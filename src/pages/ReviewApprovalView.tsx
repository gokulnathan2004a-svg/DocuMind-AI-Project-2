import { useEffect, useState } from 'react';
import { CheckCircle2, RotateCcw, XCircle } from 'lucide-react';
import { apiJson } from '../services/apiClient';
import type { DocumentItem } from '../types';

interface AuditEntry {
  id: string;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
}

export function ReviewApprovalView() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [filter, setFilter] = useState<'pending' | 'completed'>('pending');
  const [selectedId, setSelectedId] = useState<string>('');
  const [comment, setComment] = useState('');
  const [editInvoiceNo, setEditInvoiceNo] = useState('');
  const [editPrimaryAmount, setEditPrimaryAmount] = useState('');
  const [editTitle, setEditTitle] = useState('');
  const [auditLogs, setAuditLogs] = useState<AuditEntry[]>([]);
  const [submitting, setSubmitting] = useState(false);

  const loadDocs = async () => {
    const list = await apiJson<DocumentItem[]>('/api/documents?status_filter=completed');
    setDocs(list);
  };

  useEffect(() => {
    loadDocs();
  }, []);

  const filteredDocs = docs.filter((d) =>
    filter === 'pending' ? d.review_status === 'pending' || d.review_status === 'needs_changes' : d.review_status === 'approved' || d.review_status === 'rejected',
  );

  useEffect(() => {
    if (filteredDocs.length > 0 && !filteredDocs.some((d) => d.id === selectedId)) {
      setSelectedId(filteredDocs[0].id);
    } else if (filteredDocs.length === 0) {
      setSelectedId('');
    }
  }, [filter, docs]);

  const doc = filteredDocs.find((d) => d.id === selectedId) || null;

  useEffect(() => {
    if (!doc) {
      setAuditLogs([]);
      return;
    }
    setEditTitle(doc.extracted_data?.title || doc.filename);
    setEditInvoiceNo(String(doc.extracted_data?.important_fields?.invoice_number || ''));
    setEditPrimaryAmount(String(doc.extracted_data?.important_fields?.primary_amount || ''));
    setComment(doc.review_comment || '');
    apiJson<AuditEntry[]>(`/api/documents/${doc.id}/audit`).then(setAuditLogs).catch(() => setAuditLogs([]));
  }, [doc?.id]);

  const submitDecision = async (decision: 'approved' | 'rejected' | 'needs_changes') => {
    if (!doc) return;
    setSubmitting(true);
    try {
      const updatedExtracted = {
        ...(doc.extracted_data || {}),
        title: editTitle.trim(),
        important_fields: {
          ...(doc.extracted_data?.important_fields || {}),
          invoice_number: editInvoiceNo.trim() || undefined,
          primary_amount: editPrimaryAmount.trim() || undefined,
        },
      };
      const updated = await apiJson<DocumentItem>(`/api/documents/${doc.id}/review`, {
        method: 'POST',
        body: JSON.stringify({
          decision,
          comment: comment.trim() || undefined,
          updated_extracted_data: updatedExtracted,
        }),
      });
      setDocs((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      const logs = await apiJson<AuditEntry[]>(`/api/documents/${doc.id}/audit`);
      setAuditLogs(logs);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">
            Review &amp; Approval
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Human-in-the-loop verification with audited field edits, reviewer comments, and immutable history.
          </p>
        </div>

        <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-200/70 dark:bg-slate-800 w-fit">
          <button
            type="button"
            onClick={() => setFilter('pending')}
            className={`px-3.5 py-1.5 text-xs font-semibold rounded-md cursor-pointer ${
              filter === 'pending' ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs' : 'text-slate-600 dark:text-slate-300'
            }`}
          >
            Pending Approvals ({docs.filter((d) => d.review_status === 'pending' || d.review_status === 'needs_changes').length})
          </button>
          <button
            type="button"
            onClick={() => setFilter('completed')}
            className={`px-3.5 py-1.5 text-xs font-semibold rounded-md cursor-pointer ${
              filter === 'completed' ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs' : 'text-slate-600 dark:text-slate-300'
            }`}
          >
            Completed Approvals ({docs.filter((d) => d.review_status === 'approved' || d.review_status === 'rejected').length})
          </button>
        </div>
      </div>

      {filteredDocs.length === 0 ? (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-10 text-center text-sm text-slate-500">
          No documents in the {filter} approval queue.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 space-y-1 max-h-[640px] overflow-y-auto">
            {filteredDocs.map((d) => (
              <button
                key={d.id}
                type="button"
                onClick={() => setSelectedId(d.id)}
                className={`w-full text-left px-3 py-2.5 rounded-lg text-xs cursor-pointer ${
                  d.id === selectedId
                    ? 'bg-blue-700 text-white'
                    : 'hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300'
                }`}
              >
                <div className="font-semibold truncate">{d.filename}</div>
                <div className={`mt-0.5 text-[11px] ${d.id === selectedId ? 'text-blue-100' : 'text-slate-400'}`}>
                  {d.category} · Status: {d.review_status}
                </div>
              </button>
            ))}
          </div>

          {doc && (
            <div className="lg:col-span-8 space-y-6">
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-100 dark:border-slate-800">
                  <div>
                    <h2 className="font-display text-lg font-bold">{doc.filename}</h2>
                    <div className="text-xs text-slate-500">
                      Current Status: <strong>{doc.review_status}</strong> {doc.reviewed_by ? `· By ${doc.reviewed_by}` : ''}
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">Title</label>
                    <input
                      type="text"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">Invoice Number</label>
                    <input
                      type="text"
                      value={editInvoiceNo}
                      onChange={(e) => setEditInvoiceNo(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">Primary Amount</label>
                    <input
                      type="text"
                      value={editPrimaryAmount}
                      onChange={(e) => setEditPrimaryAmount(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                    />
                  </div>
                </div>

                <div className="text-xs">
                  <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">Reviewer Comment</label>
                  <textarea
                    rows={3}
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder="Record verification notes or rejection reason..."
                    className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                  />
                </div>

                <div className="flex flex-wrap gap-2 pt-2">
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => submitDecision('approved')}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold cursor-pointer"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                  </button>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => submitDecision('needs_changes')}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-xs font-semibold cursor-pointer"
                  >
                    <RotateCcw className="w-3.5 h-3.5" /> Request Changes
                  </button>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => submitDecision('rejected')}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-red-700 hover:bg-red-800 text-white text-xs font-semibold cursor-pointer"
                  >
                    <XCircle className="w-3.5 h-3.5" /> Reject
                  </button>
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
                <h3 className="font-display text-base font-semibold pb-2 border-b border-slate-100 dark:border-slate-800">
                  Audit History
                </h3>
                {auditLogs.length === 0 ? (
                  <p className="text-xs text-slate-500 py-4">No audit entries yet.</p>
                ) : (
                  <div className="mt-3 space-y-2.5 text-xs">
                    {auditLogs.map((log) => (
                      <div key={log.id} className="border-b border-slate-100 dark:border-slate-800/70 pb-2 last:border-none">
                        <div className="flex justify-between">
                          <span className="font-semibold text-slate-900 dark:text-white">{log.action.replace(/_/g, ' ')}</span>
                          <span className="text-slate-400 tabular-nums">{new Date(log.created_at).toLocaleString()}</span>
                        </div>
                        {typeof log.details?.comment === 'string' && log.details.comment && (
                          <div className="text-slate-600 dark:text-slate-300 mt-0.5">Note: {log.details.comment}</div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
