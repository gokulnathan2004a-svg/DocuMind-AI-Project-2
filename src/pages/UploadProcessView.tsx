import React, { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  FileUp,
  Loader2,
  RotateCcw,
  Trash2,
  XCircle,
} from 'lucide-react';
import { apiJson, checkBackendHealth } from '../services/apiClient';
import {
  loadStagedTasks,
  removeStagedTask,
  runResumableFileUpload,
  saveStagedTask,
} from '../services/resumableUploader';
import type { DocumentItem, LocalUploadTask, UploadSession } from '../types';

const ACCEPTED_EXTENSIONS = new Set([
  'pdf', 'docx', 'doc', 'txt', 'rtf', 'xlsx', 'xls', 'csv', 'pptx', 'png', 'jpg', 'jpeg',
]);

interface UploadProcessViewProps {
  defaultChunkMb: number;
  defaultConcurrency: number;
  onViewDocument: (docId: string) => void;
}

export function UploadProcessView({
  defaultChunkMb,
  defaultConcurrency,
  onViewDocument,
}: UploadProcessViewProps) {
  const [tasks, setTasks] = useState<LocalUploadTask[]>([]);
  const [chunkSizeMb, setChunkSizeMb] = useState(defaultChunkMb || 1);
  const [concurrency, setConcurrency] = useState(defaultConcurrency || 3);
  const [maxFileSizeMb, setMaxFileSizeMb] = useState(50);
  const [dragOver, setDragOver] = useState(false);
  const [backendAvailable, setBackendAvailable] = useState(true);
  const [uploadHistory, setUploadHistory] = useState<UploadSession[]>([]);
  const [processedDocs, setProcessedDocs] = useState<DocumentItem[]>([]);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);

  const controllersRef = useRef<Record<string, AbortController>>({});
  const tasksRef = useRef<LocalUploadTask[]>([]);
  tasksRef.current = tasks;

  const refreshServerData = async () => {
    try {
      const [cfg, sessions, docs] = await Promise.all([
        apiJson<{ max_file_size_mb: number }>('/api/uploads/config'),
        apiJson<UploadSession[]>('/api/uploads/sessions'),
        apiJson<DocumentItem[]>('/api/documents'),
      ]);
      setMaxFileSizeMb(cfg.max_file_size_mb);
      setUploadHistory(sessions);
      setProcessedDocs(docs);
      // Sync local batch tasks with actual server-side pipeline results per file
      const docsById = new Map(docs.map((d) => [d.id, d]));
      setTasks((prev) =>
        prev.map((t) => {
          if (!t.documentId) return t;
          const serverDoc = docsById.get(t.documentId);
          if (!serverDoc) return t;
          if (serverDoc.status === 'completed' && t.status !== 'completed') {
            return { ...t, status: 'completed', errorMessage: undefined };
          }
          if (serverDoc.status === 'failed' && t.status !== 'failed') {
            return {
              ...t,
              status: 'failed',
              errorMessage: serverDoc.error_message || 'Document processing failed on server.',
            };
          }
          return t;
        }),
      );
      setBackendAvailable(true);
    } catch {
      // Backend temporarily unavailable
    }
  };

  useEffect(() => {
    loadStagedTasks().then((staged) => {
      if (staged.length > 0) {
        setTasks(staged);
      }
    });
    refreshServerData();
  }, []);

  // Poll processing queue & backend recovery
  useEffect(() => {
    const timer = setInterval(async () => {
      const hasActiveQueue = tasksRef.current.some((t) => t.status === 'queued') ||
        processedDocs.some((d) => d.status === 'queued' || d.status === 'processing');
      const hasPaused = tasksRef.current.some((t) => t.status === 'paused_offline');

      if (!backendAvailable || hasPaused) {
        try {
          await checkBackendHealth();
          setBackendAvailable(true);
          // Auto-resume paused offline uploads
          const paused = tasksRef.current.filter((t) => t.status === 'paused_offline' && t.file);
          for (const p of paused) {
            triggerUpload(p);
          }
          refreshServerData();
        } catch {
          setBackendAvailable(false);
        }
      } else if (hasActiveQueue) {
        refreshServerData();
      }
    }, 2500);
    return () => clearInterval(timer);
  }, [backendAvailable, processedDocs]);

  const updateTask = (updated: LocalUploadTask) => {
    setTasks((prev) => prev.map((t) => (t.localId === updated.localId ? updated : t)));
  };

  const triggerUpload = (task: LocalUploadTask) => {
    if (controllersRef.current[task.localId]) {
      return;
    }
    const ctrl = new AbortController();
    controllersRef.current[task.localId] = ctrl;
    runResumableFileUpload(task, updateTask, ctrl.signal)
      .catch(() => {
        // Error state already isolated to task via onUpdate
      })
      .finally(() => {
        delete controllersRef.current[task.localId];
        refreshServerData();
      });
  };

  const handleFilesSelected = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList);
    const errors: string[] = [];
    const batchId = `batch-${Date.now()}`;
    const chunkBytes = Math.round(chunkSizeMb * 1024 * 1024);
    const maxBytes = maxFileSizeMb * 1024 * 1024;
    const queued: LocalUploadTask[] = [];
    const seenBatchSignatures = new Set<string>();
    const activeSignatures = new Set(
      tasksRef.current
        .filter((t) => t.status !== 'failed' && t.status !== 'cancelled')
        .map((t) => `${t.filename}:${t.fileSize}`),
    );

    for (const file of files) {
      const ext = file.name.includes('.') ? file.name.split('.').pop()?.toLowerCase() || '' : '';
      if (!ACCEPTED_EXTENSIONS.has(ext)) {
        errors.push(`"${file.name}" skipped: unsupported format (.${ext || 'unknown'}).`);
        continue;
      }
      if (file.size <= 0 || file.size > maxBytes) {
        errors.push(`"${file.name}" skipped: size must be between 1 byte and ${maxFileSizeMb} MB.`);
        continue;
      }
      const sig = `${file.name}:${file.size}`;
      if (seenBatchSignatures.has(sig) || activeSignatures.has(sig)) {
        errors.push(`"${file.name}" skipped: already queued in this upload batch.`);
        continue;
      }
      seenBatchSignatures.add(sig);

      const task: LocalUploadTask = {
        localId: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        batchId,
        file,
        filename: file.name,
        mimeType: file.type || 'application/octet-stream',
        fileSize: file.size,
        fileSha256: '',
        chunkSize: chunkBytes,
        totalChunks: Math.max(1, Math.ceil(file.size / chunkBytes)),
        uploadedChunks: 0,
        status: 'staged',
        attempts: 0,
        createdAt: Date.now(),
      };
      await saveStagedTask(task);
      queued.push(task);
    }

    setValidationErrors(errors);
    if (queued.length === 0) return;

    setTasks((prev) => [...queued, ...prev]);

    // Bounded parallel queue runner — isolate errors per file so one failed document never stops others
    let idx = 0;
    const workers = Array.from({ length: Math.min(concurrency, queued.length) }, async () => {
      while (idx < queued.length) {
        const nextTask = queued[idx++];
        const ctrl = new AbortController();
        controllersRef.current[nextTask.localId] = ctrl;
        try {
          await runResumableFileUpload(nextTask, updateTask, ctrl.signal);
        } catch (err) {
          updateTask({
            ...nextTask,
            status: 'failed',
            errorMessage: err instanceof Error ? err.message : 'Upload failed',
          });
        } finally {
          delete controllersRef.current[nextTask.localId];
        }
      }
    });
    await Promise.all(workers);
    refreshServerData();
  };

  const handleCancelTask = async (task: LocalUploadTask) => {
    controllersRef.current[task.localId]?.abort();
    if (task.sessionId) {
      await apiJson(`/api/uploads/sessions/${task.sessionId}/cancel`, { method: 'POST' }).catch(() => {});
    }
    await removeStagedTask(task.localId);
    setTasks((prev) => prev.map((t) => (t.localId === task.localId ? { ...t, status: 'cancelled' } : t)));
  };

  const handleRetryTask = (task: LocalUploadTask) => {
    if (task.documentId && task.status === 'failed' && !task.file) {
      handleRetryServerDocument(task.documentId);
      return;
    }
    triggerUpload({ ...task, status: 'staged', errorMessage: undefined });
  };

  const handleRetryServerDocument = async (docId: string) => {
    await apiJson(`/api/documents/${docId}/retry`, { method: 'POST' });
    refreshServerData();
  };

  const batchTotal = tasks.length;
  const batchCompleted = tasks.filter((t) => t.status === 'completed').length;
  const batchQueued = tasks.filter((t) => t.status === 'queued').length;
  const batchFailed = tasks.filter((t) => t.status === 'failed').length;
  const batchDone = batchCompleted + batchQueued + batchFailed;
  const batchPct = batchTotal > 0 ? Math.round((batchDone / batchTotal) * 100) : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">
            Upload &amp; Process
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Resumable chunked multi-file ingestion with SHA-256 verification, duplicate detection, and automatic recovery.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <label className="flex items-center gap-1.5">
            <span className="text-slate-500">Chunk:</span>
            <select
              value={chunkSizeMb}
              onChange={(e) => setChunkSizeMb(Number(e.target.value))}
              className="px-2 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
            >
              <option value={0.5}>0.5 MB</option>
              <option value={1}>1 MB</option>
              <option value={2}>2 MB</option>
              <option value={5}>5 MB</option>
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-slate-500">Parallel:</span>
            <select
              value={concurrency}
              onChange={(e) => setConcurrency(Number(e.target.value))}
              className="px-2 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
            >
              <option value={1}>1</option>
              <option value={2}>2</option>
              <option value={3}>3</option>
              <option value={5}>5</option>
            </select>
          </label>
        </div>
      </div>

      {!backendAvailable && (
        <div className="rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 p-4 text-xs text-amber-800 dark:text-amber-300">
          Backend temporarily unreachable. Staged files remain preserved locally in IndexedDB and will auto-resume once connectivity returns.
        </div>
      )}

      {/* Drag and Drop Zone */}
      <label
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          if (e.dataTransfer.files?.length) {
            handleFilesSelected(e.dataTransfer.files);
          }
        }}
        className={`block rounded-xl border-2 border-dashed p-10 text-center transition-colors cursor-pointer ${
          dragOver
            ? 'border-blue-600 bg-blue-50/70 dark:bg-blue-950/30'
            : 'border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:border-blue-500'
        }`}
      >
        <FileUp className="w-8 h-8 mx-auto text-blue-700 dark:text-blue-400" />
        <div className="mt-3 font-display text-base font-semibold text-slate-900 dark:text-white">
          Drop 5, 10, 20, or 50+ files here, or click to browse
        </div>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          Supported: PDF, DOCX, DOC, TXT, RTF, XLSX, XLS, CSV, PPTX, PNG, JPG, JPEG · Max {maxFileSizeMb} MB per file
        </p>
        <p className="mt-1 text-[11px] text-slate-400">
          Document category (Resume / CV, Invoice, Agreement, Contract, Report) is detected automatically from content.
        </p>
        <input
          type="file"
          multiple
          accept=".pdf,.docx,.doc,.txt,.rtf,.xlsx,.xls,.csv,.pptx,.png,.jpg,.jpeg"
          onChange={(e) => {
            if (e.target.files?.length) {
              handleFilesSelected(e.target.files);
              e.target.value = '';
            }
          }}
          className="hidden"
        />
      </label>

      {validationErrors.length > 0 && (
        <div className="rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-4 space-y-1 text-xs text-red-700 dark:text-red-300">
          {validationErrors.map((err, i) => (
            <div key={i}>{err}</div>
          ))}
        </div>
      )}

      {/* Active Batch Progress */}
      {tasks.length > 0 && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-display text-base font-semibold">Current Batch Progress</h2>
              <p className="text-xs text-slate-500 tabular-nums">
                {batchDone} of {batchTotal} files finished ({batchPct}%) · {batchCompleted} completed · {batchQueued} queued · {batchFailed} failed
              </p>
            </div>
            <button
              type="button"
              onClick={() => setTasks([])}
              className="text-xs text-slate-500 hover:text-slate-900 dark:hover:text-white cursor-pointer"
            >
              Clear finished list
            </button>
          </div>

          <div className="w-full h-2 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
            <div className="h-full bg-blue-700 transition-all" style={{ width: `${batchPct}%` }} />
          </div>

          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {tasks.map((t) => {
              const pct = t.totalChunks > 0 ? Math.round((t.uploadedChunks / t.totalChunks) * 100) : 0;
              return (
                <div key={t.localId} className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-slate-900 dark:text-white truncate">{t.filename}</span>
                      <span className="text-slate-400 tabular-nums shrink-0">
                        {(t.fileSize / 1024).toFixed(1)} KB · {t.uploadedChunks}/{t.totalChunks} chunks
                      </span>
                      {t.duplicateOfId && (
                        <span className="text-amber-600 dark:text-amber-400 font-medium">Duplicate detected</span>
                      )}
                    </div>
                    <div className="mt-1.5 w-full max-w-md h-1.5 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                      <div
                        className={`h-full transition-all ${
                          t.status === 'failed'
                            ? 'bg-red-600'
                            : t.status === 'completed' || t.status === 'queued'
                            ? 'bg-emerald-600'
                            : 'bg-blue-600'
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                    {t.errorMessage && (
                      <div className="mt-1 text-red-600 dark:text-red-400">{t.errorMessage}</div>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <span className="font-medium capitalize text-slate-600 dark:text-slate-300">
                      {t.status.replace('_', ' ')}
                    </span>
                    {(t.status === 'failed' || t.status === 'paused_offline' || t.status === 'cancelled') && (
                      <button
                        type="button"
                        onClick={() => handleRetryTask(t)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-blue-700 text-white cursor-pointer"
                      >
                        <RotateCcw className="w-3 h-3" />
                        <span>Retry</span>
                      </button>
                    )}
                    {(t.status === 'uploading' || t.status === 'staged' || t.status === 'hashing') && (
                      <button
                        type="button"
                        onClick={() => handleCancelTask(t)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-300 dark:border-slate-700 cursor-pointer"
                      >
                        <XCircle className="w-3 h-3" />
                        <span>Cancel</span>
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Processed Documents Queue */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
        <h2 className="font-display text-base font-semibold pb-3 border-b border-slate-100 dark:border-slate-800">
          Document Processing Queue &amp; Upload History
        </h2>
        {processedDocs.length === 0 && uploadHistory.length === 0 ? (
          <p className="py-8 text-xs text-slate-500 text-center">No uploaded documents yet.</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 dark:border-slate-800 text-slate-500">
                  <th className="py-2 pr-3 font-medium">Filename</th>
                  <th className="py-2 pr-3 font-medium">Detected Category</th>
                  <th className="py-2 pr-3 font-medium">Pipeline Status</th>
                  <th className="py-2 pr-3 font-medium text-right">Pages</th>
                  <th className="py-2 pr-3 font-medium text-right">Time</th>
                  <th className="py-2 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {processedDocs.map((d) => (
                  <tr key={d.id}>
                    <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-white max-w-[220px] truncate">
                      {d.filename}
                    </td>
                    <td className="py-2.5 pr-3">{d.category}</td>
                    <td className="py-2.5 pr-3">
                      {d.status === 'completed' && (
                        <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400 font-medium">
                          <CheckCircle2 className="w-3.5 h-3.5" /> Completed
                        </span>
                      )}
                      {(d.status === 'queued' || d.status === 'processing') && (
                        <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400 font-medium">
                          <Loader2 className="w-3.5 h-3.5 animate-spin" /> {d.status}
                        </span>
                      )}
                      {d.status === 'failed' && (
                        <div>
                          <span className="inline-flex items-center gap-1 text-red-600 dark:text-red-400 font-medium">
                            <AlertCircle className="w-3.5 h-3.5" /> Failed
                          </span>
                          {d.error_message && (
                            <div
                              className="text-[11px] text-red-600 dark:text-red-400 mt-0.5 max-w-[260px] truncate"
                              title={d.error_message}
                            >
                              {d.error_message}
                            </div>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 pr-3 text-right tabular-nums">{d.page_count}</td>
                    <td className="py-2.5 pr-3 text-right tabular-nums">{d.processing_time_ms} ms</td>
                    <td className="py-2.5 text-right space-x-2">
                      {d.status === 'completed' && (
                        <button
                          type="button"
                          onClick={() => onViewDocument(d.id)}
                          className="text-blue-700 dark:text-blue-400 font-medium hover:underline cursor-pointer"
                        >
                          Inspect
                        </button>
                      )}
                      {d.status === 'failed' && (
                        <button
                          type="button"
                          onClick={() => handleRetryServerDocument(d.id)}
                          className="text-amber-600 font-medium hover:underline cursor-pointer"
                        >
                          Retry
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={async () => {
                          await apiJson(`/api/documents/${d.id}`, { method: 'DELETE' });
                          refreshServerData();
                        }}
                        title="Delete document"
                        className="text-slate-400 hover:text-red-600 inline-flex items-center cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
