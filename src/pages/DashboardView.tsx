import { useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileCheck,
  FileSpreadsheet,
  Files,
  RefreshCw,
  Timer,
  TrendingUp,
  UploadCloud,
} from 'lucide-react';
import { apiJson } from '../services/apiClient';
import type { ModuleId } from '../types';

interface DashboardData {
  metrics: {
    total_uploaded: number;
    total_processed: number;
    pending_documents: number;
    failed_documents: number;
    extraction_success_rate: number;
    total_invoices: number;
    total_agreements: number;
    pending_reviews: number;
    high_risk_documents: number;
    avg_processing_time_ms: number;
  };
  pipeline_breakdown?: {
    processed_completed: number;
    pending_or_review: number;
    processing: number;
    failed_rejected: number;
    total: number;
  };
  recent_documents: Array<{
    id: string;
    filename: string;
    category: string;
    status: string;
    confidence_score: number;
    review_status: string;
    risk_level: string;
    created_at: string;
  }>;
  recent_activity: Array<{
    id: string;
    action: string;
    document_id: string | null;
    details: Record<string, unknown>;
    created_at: string;
  }>;
}

interface DashboardViewProps {
  darkMode?: boolean;
  onNavigate: (m: ModuleId) => void;
  onSelectDocForOcr: (docId: string) => void;
}

export function DashboardView({ darkMode = false, onNavigate, onSelectDocForOcr }: DashboardViewProps) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [hoveredStage, setHoveredStage] = useState<string | null>(null);

  const load = async (silent = false) => {
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    try {
      const res = await apiJson<DashboardData>('/api/analytics/dashboard');
      setData(res);
    } catch (err) {
      if (!silent) {
        setError(err instanceof Error ? err.message : 'Failed to load dashboard metrics');
      }
    } finally {
      if (!silent) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    load(false);
  }, []);

  const pendingCount = data?.metrics?.pending_documents ?? 0;

  useEffect(() => {
    if (pendingCount <= 0) return;
    const timer = window.setInterval(() => {
      load(true);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [pendingCount]);

  if (loading && !data) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {Array.from({ length: 8 }).map((_, idx) => (
            <div key={idx} className="h-24 rounded-xl bg-slate-200 dark:bg-slate-800" />
          ))}
        </div>
        <div className="h-72 rounded-xl bg-slate-200 dark:bg-slate-800" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-6">
        <p className="text-sm text-red-700 dark:text-red-300">{error}</p>
        <button
          type="button"
          onClick={() => load(false)}
          className="mt-3 px-4 py-2 text-xs font-semibold rounded-lg bg-red-700 text-white cursor-pointer"
        >
          Retry
        </button>
      </div>
    );
  }

  const m = data?.metrics;
  const totalUploaded = m?.total_uploaded ?? 0;
  const totalProcessed = m?.total_processed ?? 0;
  const pendingDocuments = m?.pending_documents ?? 0;
  const failedDocuments = m?.failed_documents ?? 0;

  const kpiCards = [
    {
      label: 'Total Uploaded',
      value: totalUploaded,
      valueClass: 'text-[#000000] dark:text-white',
      icon: Files,
      iconClass: 'text-[#000000] dark:text-slate-200 bg-slate-100 dark:bg-slate-800',
    },
    {
      label: 'Total Processed',
      value: totalProcessed,
      valueClass: 'text-[#16A34A]',
      icon: CheckCircle2,
      iconClass: 'text-[#16A34A] bg-emerald-50 dark:bg-emerald-950/50',
    },
    {
      label: 'Pending Queue',
      value: pendingDocuments,
      valueClass: 'text-[#F97316]',
      icon: Clock,
      iconClass: 'text-[#F97316] bg-orange-50 dark:bg-orange-950/50',
    },
    {
      label: 'Failed Documents',
      value: failedDocuments,
      valueClass: 'text-[#DC2626]',
      icon: AlertCircle,
      iconClass: 'text-[#DC2626] bg-red-50 dark:bg-red-950/50',
    },
    {
      label: 'Extraction Success Rate',
      value: `${m?.extraction_success_rate ?? 0}%`,
      valueClass: 'text-slate-900 dark:text-white',
      icon: TrendingUp,
      iconClass: 'text-blue-700 dark:text-blue-400 bg-blue-50 dark:bg-blue-950/50',
    },
    {
      label: 'Total Invoices',
      value: m?.total_invoices ?? 0,
      valueClass: 'text-slate-900 dark:text-white',
      icon: FileSpreadsheet,
      iconClass: 'text-indigo-700 dark:text-indigo-400 bg-indigo-50 dark:bg-indigo-950/50',
    },
    {
      label: 'Agreements & Contracts',
      value: m?.total_agreements ?? 0,
      valueClass: 'text-slate-900 dark:text-white',
      icon: FileCheck,
      iconClass: 'text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800',
    },
    {
      label: 'Avg Processing Time',
      value: `${m?.avg_processing_time_ms ?? 0} ms`,
      valueClass: 'text-slate-900 dark:text-white',
      icon: Timer,
      iconClass: 'text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800',
    },
  ];

  // Mutually exclusive backend pipeline counts that always equal total documents
  const breakdown = data?.pipeline_breakdown;
  const processedCompletedCount = breakdown ? breakdown.processed_completed : totalProcessed;
  const pendingReviewCount = breakdown ? breakdown.pending_or_review : pendingDocuments;
  const processingStageCount = breakdown ? breakdown.processing : 0;
  const failedRejectedCount = breakdown ? breakdown.failed_rejected : failedDocuments;
  const donutTotal = breakdown ? breakdown.total : totalUploaded;

  const donutStages = [
    {
      key: 'processed',
      label: 'Processed / Completed',
      count: processedCompletedCount,
      color: '#16A34A',
      dotClass: 'bg-[#16A34A]',
      countClass: 'text-[#16A34A]',
    },
    {
      key: 'pending',
      label: 'Pending / Queued / Pending Review',
      count: pendingReviewCount,
      color: '#F97316',
      dotClass: 'bg-[#F97316]',
      countClass: 'text-[#F97316]',
    },
    {
      key: 'processing',
      label: 'Processing',
      count: processingStageCount,
      color: '#2563EB',
      dotClass: 'bg-[#2563EB]',
      countClass: 'text-[#2563EB] dark:text-blue-400',
    },
    {
      key: 'failed',
      label: 'Failed / Rejected',
      count: failedRejectedCount,
      color: '#DC2626',
      dotClass: 'bg-[#DC2626]',
      countClass: 'text-[#DC2626]',
    },
  ];

  const radius = 84;
  const strokeWidth = 24;
  const circumference = 2 * Math.PI * radius;
  const nonZeroStages = donutStages.filter((s) => s.count > 0);
  const gapSize = nonZeroStages.length > 1 ? 3 : 0;

  let runningOffset = 0;
  const donutSegments = nonZeroStages.map((stage) => {
    const rawArc = donutTotal > 0 ? (stage.count / donutTotal) * circumference : 0;
    const visibleArc = Math.max(2, rawArc - (rawArc > 6 ? gapSize : 0));
    const dashOffset = -runningOffset;
    runningOffset += rawArc;
    return {
      ...stage,
      visibleArc,
      dashOffset,
    };
  });

  const activeHovered = donutStages.find((s) => s.key === hoveredStage) || null;

  return (
    <div className="space-y-7">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">
            Operations Overview
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Live database metrics across uploaded documents, extraction jobs, and review queues.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => load(false)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            onClick={() => onNavigate('upload')}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold cursor-pointer"
          >
            <UploadCloud className="w-3.5 h-3.5" />
            <span>Upload Documents</span>
          </button>
        </div>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {kpiCards.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <div
              key={kpi.label}
              className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 flex items-start justify-between gap-3"
            >
              <div className="min-w-0">
                <div className="text-xs font-medium text-slate-500 dark:text-slate-400">{kpi.label}</div>
                <div
                  data-testid={`kpi-value-${kpi.label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                  className={`mt-2 font-display text-2xl font-bold tabular-nums ${kpi.valueClass}`}
                >
                  {kpi.value}
                </div>
              </div>
              <div className={`p-2 rounded-lg shrink-0 ${kpi.iconClass}`}>
                <Icon className="w-4 h-4" />
              </div>
            </div>
          );
        })}
      </div>

      {/* Human Verification & Pipeline Status Circular Donut Chart */}
      <section
        aria-labelledby="pipeline-status-heading"
        className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-5 border-b border-slate-100 dark:border-slate-800">
          <div>
            <h2 id="pipeline-status-heading" className="font-display text-base font-semibold text-slate-900 dark:text-white">
              Human Verification &amp; Pipeline Status
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Live breakdown across verification, queued, active processing, and failed or rejected stages.
            </p>
          </div>

          <div
            data-testid="pipeline-total-files"
            className="text-sm font-semibold text-slate-800 dark:text-slate-200 tabular-nums shrink-0"
          >
            Total Files: <span className="font-bold text-slate-950 dark:text-white">{donutTotal}</span>
          </div>
        </div>

        {donutTotal === 0 ? (
          <div className="py-10 flex flex-col items-center justify-center text-center">
            <div className="relative w-44 h-44 flex items-center justify-center">
              <svg viewBox="0 0 220 220" className="w-full h-full" aria-hidden="true">
                <circle
                  cx="110"
                  cy="110"
                  r={radius}
                  fill="none"
                  stroke={darkMode ? '#1E293B' : '#E2E8F0'}
                  strokeWidth={strokeWidth}
                />
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center">
                <span data-testid="donut-total-count" className="font-display text-3xl font-bold text-slate-900 dark:text-white tabular-nums">
                  0
                </span>
                <span className="text-xs font-medium text-slate-500 dark:text-slate-400 mt-0.5">Documents</span>
              </div>
            </div>
            <p className="mt-4 text-sm text-slate-500 dark:text-slate-400 max-w-md">
              No documents uploaded yet. Upload files to monitor live processing and human verification stages.
            </p>
            <button
              type="button"
              onClick={() => onNavigate('upload')}
              className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold cursor-pointer"
            >
              <UploadCloud className="w-3.5 h-3.5" />
              <span>Upload Documents</span>
            </button>
          </div>
        ) : (
          <div className="pt-6 flex flex-col md:flex-row md:items-center gap-8 lg:gap-12">
            {/* Circular Donut Chart (Left on Desktop, Top on Mobile) */}
            <div className="relative w-56 h-56 mx-auto md:mx-0 shrink-0 flex items-center justify-center">
              <svg
                viewBox="0 0 220 220"
                className="w-full h-full -rotate-90"
                role="img"
                aria-label={`Human Verification and Pipeline Status donut chart showing ${donutTotal} total documents`}
              >
                <circle
                  cx="110"
                  cy="110"
                  r={radius}
                  fill="none"
                  stroke={darkMode ? '#1E293B' : '#F1F5F9'}
                  strokeWidth={strokeWidth}
                />
                {donutSegments.map((seg) => {
                  const isDimmed = hoveredStage !== null && hoveredStage !== seg.key;
                  const isActive = hoveredStage === seg.key;
                  return (
                    <circle
                      key={seg.key}
                      data-testid={`donut-segment-${seg.key}`}
                      cx="110"
                      cy="110"
                      r={radius}
                      fill="none"
                      stroke={seg.color}
                      strokeWidth={isActive ? strokeWidth + 4 : strokeWidth}
                      strokeDasharray={`${seg.visibleArc} ${circumference - seg.visibleArc}`}
                      strokeDashoffset={seg.dashOffset}
                      strokeLinecap="butt"
                      onMouseEnter={() => setHoveredStage(seg.key)}
                      onMouseLeave={() => setHoveredStage(null)}
                      style={{
                        transition:
                          'stroke-dasharray 600ms cubic-bezier(0.16, 1, 0.3, 1), stroke-dashoffset 600ms cubic-bezier(0.16, 1, 0.3, 1), stroke-width 180ms ease, opacity 180ms ease',
                        opacity: isDimmed ? 0.35 : 1,
                        cursor: 'pointer',
                      }}
                    >
                      <title>{`${seg.label}: ${seg.count}`}</title>
                    </circle>
                  );
                })}
              </svg>

              {/* Hollow Center Readout */}
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center px-6">
                <span
                  data-testid="donut-total-count"
                  className="font-display text-3xl sm:text-4xl font-bold text-slate-900 dark:text-white tabular-nums transition-all duration-300"
                >
                  {activeHovered ? activeHovered.count : donutTotal}
                </span>
                <span className="text-xs font-medium text-slate-500 dark:text-slate-400 mt-1 truncate max-w-[120px]">
                  {activeHovered ? activeHovered.label.split(' / ')[0] : 'Documents'}
                </span>
              </div>
            </div>

            {/* Status Legend & Far-Right Aligned Counts */}
            <div className="flex-1 min-w-0 divide-y divide-slate-100 dark:divide-slate-800/80" aria-label="Pipeline status legend">
              {donutStages.map((stage) => {
                const pct = donutTotal > 0 ? Math.round((stage.count / donutTotal) * 100) : 0;
                const isActive = hoveredStage === stage.key;
                return (
                  <div
                    key={stage.key}
                    data-testid={`legend-row-${stage.key}`}
                    onMouseEnter={() => setHoveredStage(stage.key)}
                    onMouseLeave={() => setHoveredStage(null)}
                    className={`flex items-center justify-between gap-4 py-3.5 px-3 rounded-lg transition-colors cursor-default ${
                      isActive ? 'bg-slate-50 dark:bg-slate-800/60' : ''
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <span
                        className={`w-3.5 h-3.5 rounded-full shrink-0 ${stage.dotClass}`}
                        aria-hidden="true"
                      />
                      <span className="text-sm font-medium text-slate-800 dark:text-slate-200 truncate">
                        {stage.label}
                      </span>
                    </div>

                    <div className="flex items-center gap-4 shrink-0 ml-auto">
                      <span className="text-xs text-slate-500 dark:text-slate-400 tabular-nums w-10 text-right">
                        {pct}%
                      </span>
                      <span
                        data-testid={`legend-count-${stage.key}`}
                        className={`font-display text-base font-bold tabular-nums min-w-[2.25rem] text-right ${stage.countClass}`}
                      >
                        {stage.count}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

      {/* Quick Actions */}
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
        {(
          [
            { id: 'analytics', title: 'Analytics & ML Lab', sub: 'Plotly distributions & training' },
            { id: 'compare', title: 'Compare Documents', sub: 'Side-by-side diffs & AI summary' },
            { id: 'risk', title: 'Risk Detection', sub: `${m?.high_risk_documents ?? 0} high-risk flagged` },
            { id: 'review', title: 'Review & Approval', sub: `${m?.pending_reviews ?? 0} awaiting review` },
          ] as Array<{ id: ModuleId; title: string; sub: string }>
        ).map((qa) => (
          <button
            key={qa.id}
            type="button"
            onClick={() => onNavigate(qa.id)}
            className="text-left rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 hover:border-blue-600 dark:hover:border-blue-500 transition-colors flex items-center justify-between gap-3 cursor-pointer"
          >
            <div>
              <div className="text-sm font-semibold text-slate-900 dark:text-white">{qa.title}</div>
              <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 tabular-nums">{qa.sub}</div>
            </div>
            <ArrowRight className="w-4 h-4 text-slate-400 shrink-0" />
          </button>
        ))}
      </div>

      {/* Recent Documents & Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-8 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
          <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
            <h2 className="font-display text-base font-semibold text-slate-900 dark:text-white">
              Recent Documents
            </h2>
            <button
              type="button"
              onClick={() => onNavigate('ocr')}
              className="text-xs font-medium text-blue-700 dark:text-blue-400 hover:underline cursor-pointer"
            >
              View all in Extraction
            </button>
          </div>

          {!data?.recent_documents.length ? (
            <div className="py-10 text-center">
              <p className="text-sm text-slate-500 dark:text-slate-400">
                No documents uploaded yet. Upload your first batch to populate live intelligence metrics.
              </p>
              <button
                type="button"
                onClick={() => onNavigate('upload')}
                className="mt-4 px-4 py-2 rounded-lg bg-blue-700 text-white text-xs font-semibold cursor-pointer"
              >
                Upload First Document
              </button>
            </div>
          ) : (
            <div className="mt-2 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-100 dark:border-slate-800 text-slate-500">
                    <th className="py-2.5 pr-3 font-medium">Filename</th>
                    <th className="py-2.5 pr-3 font-medium">Category</th>
                    <th className="py-2.5 pr-3 font-medium">Status</th>
                    <th className="py-2.5 pr-3 font-medium text-right">Confidence</th>
                    <th className="py-2.5 font-medium text-right">Review</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data.recent_documents.map((doc) => (
                    <tr
                      key={doc.id}
                      onClick={() => onSelectDocForOcr(doc.id)}
                      className="hover:bg-slate-50 dark:hover:bg-slate-800/50 cursor-pointer"
                    >
                      <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-white max-w-[220px] truncate">
                        {doc.filename}
                      </td>
                      <td className="py-2.5 pr-3 text-slate-600 dark:text-slate-300">{doc.category}</td>
                      <td className="py-2.5 pr-3">
                        <span
                          className={
                            doc.status === 'completed'
                              ? 'text-emerald-600 dark:text-emerald-400 font-medium'
                              : doc.status === 'failed'
                              ? 'text-red-600 dark:text-red-400 font-medium'
                              : 'text-amber-600 dark:text-amber-400 font-medium'
                          }
                        >
                          {doc.status}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3 text-right tabular-nums">
                        {Math.round((doc.confidence_score || 0) * 100)}%
                      </td>
                      <td className="py-2.5 text-right text-slate-600 dark:text-slate-300">{doc.review_status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="lg:col-span-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
          <h2 className="font-display text-base font-semibold text-slate-900 dark:text-white pb-3 border-b border-slate-100 dark:border-slate-800">
            Recent Activity
          </h2>
          {!data?.recent_activity.length ? (
            <p className="py-8 text-xs text-slate-500 text-center">No workspace events logged yet.</p>
          ) : (
            <div className="mt-3 space-y-3">
              {data.recent_activity.map((ev) => (
                <div key={ev.id} className="text-xs border-b border-slate-100 dark:border-slate-800/70 pb-2.5 last:border-none">
                  <div className="font-medium text-slate-900 dark:text-white">
                    {ev.action.replace(/_/g, ' ')}
                  </div>
                  <div className="text-slate-500 dark:text-slate-400 mt-0.5 tabular-nums">
                    {new Date(ev.created_at).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
