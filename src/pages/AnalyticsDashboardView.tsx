import React, { useEffect, useState } from 'react';
import { RefreshCw, Upload } from 'lucide-react';
import { PlotlyChart } from '../components/PlotlyChart';
import { apiJson } from '../services/apiClient';

interface AnalyticsPayload {
  has_data: boolean;
  summary: {
    total_documents: number;
    completed_documents: number;
    failed_documents: number;
    avg_processing_time_ms: number;
    avg_confidence_score: number;
    total_invoice_value: number;
    ocr_usage_rate: number;
  };
  missing_value_stats: Array<{ field: string; missing_count: number; missing_pct: number }>;
  charts: Record<string, { data: Plotly.Data[]; layout: Partial<Plotly.Layout> }>;
}

interface MLQuality {
  total_documents: number;
  exact_duplicates: Array<{ sha256: string; files: Array<{ id: string; filename: string }> }>;
  near_duplicates: Array<{ doc_a: string; doc_b: string; similarity: number }>;
  missing_value_summary: Record<string, { missing_count: number; missing_pct: number }>;
  numeric_profile?: { mean_word_count: number; median_word_count: number; mean_confidence: number };
}

interface MLModelsState {
  status: string;
  message?: string;
  models: Array<{
    id: string;
    model_name: string;
    target_type: string;
    status: string;
    metrics: Record<string, number>;
    confusion_matrix: { labels: string[]; matrix: number[][] };
    feature_count: number;
    sample_count: number;
    trained_at: string;
  }>;
}

const CATEGORIES = [
  'All',
  'Resume / CV',
  'Invoice',
  'Agreement',
  'Contract',
  'Business documents',
  'Reports',
  'Certificates',
  'Other documents',
];

export function AnalyticsDashboardView({ darkMode }: { darkMode: boolean }) {
  const [tab, setTab] = useState<'analytics' | 'ml'>('analytics');
  const [category, setCategory] = useState('All');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');

  const [analytics, setAnalytics] = useState<AnalyticsPayload | null>(null);
  const [loading, setLoading] = useState(true);

  const [quality, setQuality] = useState<MLQuality | null>(null);
  const [mlModels, setMlModels] = useState<MLModelsState | null>(null);
  const [trainMsg, setTrainMsg] = useState<string | null>(null);
  const [training, setTraining] = useState(false);

  const loadAnalytics = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (category && category !== 'All') params.set('category', category);
      if (startDate) params.set('start_date', startDate);
      if (endDate) params.set('end_date', endDate);
      const res = await apiJson<AnalyticsPayload>(`/api/analytics/science?${params.toString()}`);
      setAnalytics(res);
    } finally {
      setLoading(false);
    }
  };

  const loadMl = async () => {
    const [q, m] = await Promise.all([
      apiJson<MLQuality>('/api/ml/quality'),
      apiJson<MLModelsState>('/api/ml/models'),
    ]);
    setQuality(q);
    setMlModels(m);
  };

  useEffect(() => {
    loadAnalytics();
  }, [category, startDate, endDate]);

  useEffect(() => {
    if (tab === 'ml') {
      loadMl();
    }
  }, [tab]);

  const handleTrainWorkspace = async () => {
    setTraining(true);
    setTrainMsg(null);
    try {
      const res = await apiJson<{ status: string; reason?: string; model_name?: string }>('/api/ml/train', {
        method: 'POST',
        body: JSON.stringify({ target_type: 'category', test_size: 0.25 }),
      });
      if (res.status === 'untrained') {
        setTrainMsg(res.reason || 'Insufficient labelled training data.');
      } else {
        setTrainMsg(`Trained model ${res.model_name} successfully.`);
      }
      await loadMl();
    } finally {
      setTraining(false);
    }
  };

  const handleDatasetUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setTraining(true);
    setTrainMsg(null);
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('target_type', 'category');
      form.append('test_size', '0.25');
      const res = await apiJson<{ status: string; reason?: string; model_name?: string }>('/api/ml/train-dataset', {
        method: 'POST',
        body: form,
      });
      if (res.status === 'untrained') {
        setTrainMsg(res.reason || 'Dataset had insufficient samples or classes.');
      } else {
        setTrainMsg(`Trained model ${res.model_name} from uploaded dataset.`);
      }
      await loadMl();
    } catch (err) {
      setTrainMsg(err instanceof Error ? err.message : 'Dataset training failed');
    } finally {
      setTraining(false);
      e.target.value = '';
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">
            Data Science &amp; Analytics
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Pandas, NumPy, Plotly, and Scikit-learn computations derived strictly from stored database records.
          </p>
        </div>

        <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-200/70 dark:bg-slate-800 w-fit">
          <button
            type="button"
            onClick={() => setTab('analytics')}
            className={`px-3.5 py-1.5 text-xs font-semibold rounded-md transition-colors cursor-pointer ${
              tab === 'analytics'
                ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs'
                : 'text-slate-600 dark:text-slate-300'
            }`}
          >
            Plotly Analytics
          </button>
          <button
            type="button"
            onClick={() => setTab('ml')}
            className={`px-3.5 py-1.5 text-xs font-semibold rounded-md transition-colors cursor-pointer ${
              tab === 'ml'
                ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs'
                : 'text-slate-600 dark:text-slate-300'
            }`}
          >
            ML &amp; Data Quality Lab
          </button>
        </div>
      </div>

      {tab === 'analytics' && (
        <>
          {/* Filters */}
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 flex flex-wrap items-end gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">Category</label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">Start Date</label>
              <input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">End Date</label>
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
              />
            </div>
            <button
              type="button"
              onClick={() => { setCategory('All'); setStartDate(''); setEndDate(''); }}
              className="px-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
            >
              Reset Filters
            </button>
            <button
              type="button"
              onClick={loadAnalytics}
              className="ml-auto inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Recompute</span>
            </button>
          </div>

          {loading ? (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 animate-pulse">
              <div className="h-80 rounded-xl bg-slate-200 dark:bg-slate-800" />
              <div className="h-80 rounded-xl bg-slate-200 dark:bg-slate-800" />
            </div>
          ) : !analytics?.has_data ? (
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-12 text-center">
              <p className="text-sm font-medium text-slate-700 dark:text-slate-300">
                No records match the current filter criteria.
              </p>
              <p className="text-xs text-slate-500 mt-1">
                Upload documents in Upload &amp; Process to generate real statistical charts.
              </p>
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
                  <div className="text-xs text-slate-500">Filtered Documents</div>
                  <div className="font-display text-2xl font-bold mt-1 tabular-nums">{analytics.summary.total_documents}</div>
                </div>
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
                  <div className="text-xs text-slate-500">Mean Confidence</div>
                  <div className="font-display text-2xl font-bold mt-1 tabular-nums">
                    {Math.round(analytics.summary.avg_confidence_score * 100)}%
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
                  <div className="text-xs text-slate-500">Total Invoice Value</div>
                  <div className="font-display text-2xl font-bold mt-1 tabular-nums">
                    ${analytics.summary.total_invoice_value.toLocaleString()}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
                  <div className="text-xs text-slate-500">OCR Usage Rate</div>
                  <div className="font-display text-2xl font-bold mt-1 tabular-nums">{analytics.summary.ocr_usage_rate}%</div>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {['category_distribution', 'upload_trends', 'processing_status', 'confidence_histogram', 'processing_time', 'risk_distribution', 'invoice_analytics', 'correlation_heatmap'].map(
                  (key) =>
                    analytics.charts[key] && (
                      <div
                        key={key}
                        className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4"
                      >
                        <PlotlyChart figure={analytics.charts[key]} darkMode={darkMode} height={310} />
                      </div>
                    ),
                )}
              </div>

              {analytics.missing_value_stats.length > 0 && (
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
                  <h3 className="font-display text-base font-semibold mb-3">Missing-Value Statistics</h3>
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-center">
                    <PlotlyChart figure={analytics.charts.missing_values} darkMode={darkMode} height={260} />
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                          <th className="py-2 font-medium">Expected Field</th>
                          <th className="py-2 font-medium text-right">Missing Count</th>
                          <th className="py-2 font-medium text-right">Missing %</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                        {analytics.missing_value_stats.map((mv) => (
                          <tr key={mv.field}>
                            <td className="py-2 font-medium">{mv.field}</td>
                            <td className="py-2 text-right tabular-nums">{mv.missing_count}</td>
                            <td className="py-2 text-right tabular-nums">{mv.missing_pct}%</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}
        </>
      )}

      {tab === 'ml' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Data Quality & Duplicate Detection */}
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
              <h3 className="font-display text-base font-semibold">Data Quality &amp; Duplicate Audit</h3>
              {quality ? (
                <>
                  <div className="grid grid-cols-3 gap-3 text-xs">
                    <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800">
                      <div className="text-slate-500">Documents</div>
                      <div className="text-lg font-bold tabular-nums mt-0.5">{quality.total_documents}</div>
                    </div>
                    <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800">
                      <div className="text-slate-500">Exact Duplicates</div>
                      <div className="text-lg font-bold tabular-nums mt-0.5">{quality.exact_duplicates.length}</div>
                    </div>
                    <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800">
                      <div className="text-slate-500">Near Duplicates</div>
                      <div className="text-lg font-bold tabular-nums mt-0.5">{quality.near_duplicates.length}</div>
                    </div>
                  </div>

                  {quality.near_duplicates.length > 0 && (
                    <div className="text-xs space-y-1">
                      <div className="font-semibold text-slate-700 dark:text-slate-300">TF-IDF Near Duplicates (&ge; 0.85 cosine)</div>
                      {quality.near_duplicates.map((nd, idx) => (
                        <div key={idx} className="text-slate-600 dark:text-slate-400">
                          {nd.doc_a} &harr; {nd.doc_b} · Similarity {nd.similarity}
                        </div>
                      ))}
                    </div>
                  )}

                  <div>
                    <div className="text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2">
                      Column Missingness (Pandas)
                    </div>
                    <div className="space-y-1.5 text-xs">
                      {Object.entries(quality.missing_value_summary).map(([col, info]) => (
                        <div key={col} className="flex justify-between">
                          <span className="text-slate-600 dark:text-slate-300">{col}</span>
                          <span className="tabular-nums font-mono">{info.missing_count} missing ({info.missing_pct}%)</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </>
              ) : (
                <p className="text-xs text-slate-500">Loading data quality audit...</p>
              )}
            </div>

            {/* Scikit-learn Model Training */}
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
              <h3 className="font-display text-base font-semibold">
                Scikit-learn TF-IDF Document Classifier
              </h3>
              <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                Trains a real TF-IDF + Logistic Regression pipeline with stratified train-test split, accuracy, precision,
                recall, F1 score, and confusion matrix. Metrics are never fabricated when untrained.
              </p>

              <div className="flex flex-wrap gap-3">
                <button
                  type="button"
                  disabled={training}
                  onClick={handleTrainWorkspace}
                  className="px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold disabled:opacity-50 cursor-pointer"
                >
                  {training ? 'Training...' : 'Train on Processed Documents'}
                </button>

                <label className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-medium hover:bg-slate-50 dark:hover:bg-slate-800 cursor-pointer">
                  <Upload className="w-3.5 h-3.5" />
                  <span>Upload Labelled CSV / JSON</span>
                  <input type="file" accept=".csv,.json" onChange={handleDatasetUpload} className="hidden" />
                </label>
              </div>

              {trainMsg && (
                <div className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 p-3 text-xs text-slate-700 dark:text-slate-200">
                  {trainMsg}
                </div>
              )}

              {mlModels?.status === 'untrained' && (
                <div className="rounded-lg border border-amber-200 dark:border-amber-900/60 bg-amber-50 dark:bg-amber-950/30 p-3 text-xs text-amber-800 dark:text-amber-300">
                  Status: Untrained — {mlModels.message}
                </div>
              )}

              {mlModels?.models?.slice(0, 1).map((model) => (
                <div key={model.id} className="space-y-3 pt-2 border-t border-slate-200 dark:border-slate-800">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold">{model.model_name}</span>
                    <span className="text-slate-500 tabular-nums">
                      {model.sample_count} samples · {model.feature_count} TF-IDF features
                    </span>
                  </div>
                  <div className="grid grid-cols-4 gap-2 text-xs">
                    <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800">
                      <div className="text-slate-500">Accuracy</div>
                      <div className="font-bold tabular-nums">{(model.metrics.accuracy * 100).toFixed(1)}%</div>
                    </div>
                    <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800">
                      <div className="text-slate-500">Precision</div>
                      <div className="font-bold tabular-nums">{(model.metrics.precision_weighted * 100).toFixed(1)}%</div>
                    </div>
                    <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800">
                      <div className="text-slate-500">Recall</div>
                      <div className="font-bold tabular-nums">{(model.metrics.recall_weighted * 100).toFixed(1)}%</div>
                    </div>
                    <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800">
                      <div className="text-slate-500">F1 Score</div>
                      <div className="font-bold tabular-nums">{(model.metrics.f1_weighted * 100).toFixed(1)}%</div>
                    </div>
                  </div>

                  {model.confusion_matrix?.labels?.length > 0 && (
                    <div className="overflow-x-auto">
                      <div className="text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">Confusion Matrix</div>
                      <table className="text-xs border border-slate-200 dark:border-slate-800">
                        <thead>
                          <tr className="bg-slate-50 dark:bg-slate-950">
                            <th className="p-1.5 border border-slate-200 dark:border-slate-800">Actual \ Pred</th>
                            {model.confusion_matrix.labels.map((lbl) => (
                              <th key={lbl} className="p-1.5 border border-slate-200 dark:border-slate-800">{lbl}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {model.confusion_matrix.matrix.map((row, rIdx) => (
                            <tr key={rIdx}>
                              <td className="p-1.5 font-medium border border-slate-200 dark:border-slate-800">
                                {model.confusion_matrix.labels[rIdx]}
                              </td>
                              {row.map((val, cIdx) => (
                                <td key={cIdx} className="p-1.5 text-center tabular-nums border border-slate-200 dark:border-slate-800">
                                  {val}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
