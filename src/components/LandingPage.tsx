import React, { useState } from 'react';
import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Cpu,
  FileSearch,
  FileText,
  Layers,
  Lock,
  Mail,
  Moon,
  ScanText,
  ShieldAlert,
  ShieldCheck,
  Sun,
  UploadCloud,
  User,
  X,
} from 'lucide-react';
import { apiJson } from '../services/apiClient';
import type { UserProfile } from '../types';

interface LandingPageProps {
  darkMode: boolean;
  onToggleTheme: () => void;
  onAuthenticated: (token: string, user: UserProfile) => void;
}

export function LandingPage({ darkMode, onToggleTheme, onAuthenticated }: LandingPageProps) {
  const [authModal, setAuthModal] = useState<'login' | 'register' | null>(null);
  const [email, setEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [heroImgFailed, setHeroImgFailed] = useState(false);
  const [scanImgFailed, setScanImgFailed] = useState(false);

  const openModal = (mode: 'login' | 'register') => {
    setError(null);
    setAuthModal(mode);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError('Please enter both email and password.');
      return;
    }
    if (authModal === 'register' && fullName.trim().length < 2) {
      setError('Please enter your full name.');
      return;
    }
    if (authModal === 'register' && password.length < 8) {
      setError('Password must be at least 8 characters.');
      return;
    }

    setLoading(true);
    try {
      const endpoint = authModal === 'register' ? '/api/auth/register' : '/api/auth/login';
      const body =
        authModal === 'register'
          ? { email: email.trim(), full_name: fullName.trim(), password }
          : { email: email.trim(), password };
      const res = await apiJson<{ access_token: string; user: UserProfile }>(endpoint, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      onAuthenticated(res.access_token, res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 dark:bg-[#090D18] dark:text-slate-100 overflow-x-hidden">
      {/* Top Bar: Clean 3-zone contract */}
      <header className="sticky top-0 z-30 border-b border-slate-200/80 dark:border-slate-800/80 bg-white/85 dark:bg-[#090D18]/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-8 px-6 py-3.5">
          <a
            href="#top"
            className="font-display text-lg font-extrabold tracking-tight bg-gradient-to-r from-blue-700 via-indigo-600 to-cyan-600 dark:from-blue-400 dark:via-indigo-300 dark:to-cyan-300 bg-clip-text text-transparent whitespace-nowrap shrink-0"
          >
            DOCMIND AI
          </a>

          <nav aria-label="Primary" className="hidden md:flex items-center gap-7 text-sm font-medium text-slate-600 dark:text-slate-300">
            <a
              href="#capabilities"
              className="hover:text-blue-700 dark:hover:text-blue-300 transition-colors whitespace-nowrap shrink-0"
            >
              Capabilities
            </a>
            <a
              href="#workflow"
              className="hover:text-blue-700 dark:hover:text-blue-300 transition-colors whitespace-nowrap shrink-0"
            >
              How It Works
            </a>
            <a
              href="#benefits"
              className="hover:text-blue-700 dark:hover:text-blue-300 transition-colors whitespace-nowrap shrink-0"
            >
              Benefits
            </a>
            <button
              type="button"
              onClick={() => openModal('login')}
              className="hover:text-blue-700 dark:hover:text-blue-300 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
            >
              Sign In
            </button>
          </nav>

          <div className="flex items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={onToggleTheme}
              aria-label="Toggle color theme"
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 hover:border-blue-400 dark:hover:border-blue-500 transition-colors cursor-pointer"
            >
              {darkMode ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-indigo-600" />}
            </button>
            <button
              type="button"
              onClick={() => openModal('register')}
              className="px-4 py-2 text-sm font-semibold text-white bg-gradient-to-r from-blue-600 via-indigo-600 to-cyan-600 hover:from-blue-700 hover:via-indigo-700 hover:to-cyan-700 rounded-lg shadow-sm shadow-blue-600/20 transition-all duration-200 whitespace-nowrap shrink-0 cursor-pointer"
            >
              Get Started
            </button>
          </div>
        </div>
      </header>

      {/* Hero Section with Atmospheric Glow & Centered DOCMIND AI Anchor */}
      <section id="top" className="relative isolate">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 top-0 -z-10 overflow-hidden flex justify-center"
        >
          <div className="h-[420px] w-[960px] rounded-full bg-gradient-to-r from-blue-500/20 via-indigo-500/20 to-teal-400/20 dark:from-blue-600/25 dark:via-indigo-500/25 dark:to-cyan-500/20 blur-3xl -translate-y-24" />
        </div>

        <div className="mx-auto max-w-7xl px-6 pt-14 pb-16 sm:pt-18 sm:pb-20">
          {/* Centered Brand Showcase */}
          <div className="mx-auto max-w-4xl text-center">
            <p className="text-xs sm:text-sm font-semibold tracking-wide text-indigo-700 dark:text-cyan-300">
              Enterprise Document Intelligence · Python FastAPI · Gemini AI · Scikit-learn
            </p>

            <div className="relative mt-4 inline-block">
              <div
                aria-hidden="true"
                className="pointer-events-none absolute -inset-x-10 -inset-y-4 rounded-full bg-gradient-to-r from-blue-500/20 via-violet-500/20 to-cyan-500/20 blur-2xl"
              />
              <h1 className="relative font-display text-5xl sm:text-6xl md:text-7xl font-extrabold tracking-tight leading-none bg-gradient-to-r from-blue-700 via-indigo-600 to-teal-500 dark:from-blue-400 dark:via-indigo-300 dark:to-cyan-300 bg-clip-text text-transparent">
                DOCMIND AI
              </h1>
            </div>

            <h2 className="mt-5 font-display text-2xl sm:text-4xl font-bold tracking-tight text-slate-900 dark:text-white leading-[1.15] [text-wrap:balance]">
              Turn complex business documents into structured, audited decisions.
            </h2>

            <p className="mx-auto mt-4 max-w-2xl text-base sm:text-lg text-slate-600 dark:text-slate-300 leading-relaxed">
              Resumable batch ingestion, Tesseract OCR, deterministic field extraction, Data Science analytics,
              grounded Q&amp;A, cross-document comparison, and human-in-the-loop approval in one unified workspace.
            </p>

            {/* Primary & Secondary CTAs */}
            <div className="mt-8 flex flex-wrap items-center justify-center gap-4">
              <button
                type="button"
                onClick={() => openModal('register')}
                className="inline-flex items-center gap-2 px-7 py-3.5 text-sm font-semibold text-white bg-gradient-to-r from-blue-600 via-indigo-600 to-cyan-600 hover:from-blue-700 hover:via-indigo-700 hover:to-cyan-700 rounded-xl shadow-md shadow-blue-600/25 hover:-translate-y-0.5 hover:shadow-lg hover:shadow-indigo-600/30 transition-all duration-200 whitespace-nowrap cursor-pointer"
              >
                <span>Get Started</span>
                <ArrowRight className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => openModal('login')}
                className="inline-flex items-center gap-2 px-6 py-3.5 text-sm font-semibold text-slate-800 dark:text-slate-100 bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 hover:border-indigo-500 dark:hover:border-cyan-400 hover:-translate-y-0.5 rounded-xl shadow-xs transition-all duration-200 whitespace-nowrap cursor-pointer"
              >
                <span>Sign In</span>
              </button>
            </div>
          </div>

          {/* Balanced 2-Column Visual Showcase Below Centered Hero */}
          <div className="mt-12 grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
            {/* Left Media Frame */}
            <div className="lg:col-span-7">
              <div className="relative h-full min-h-[320px] sm:min-h-[370px] rounded-2xl overflow-hidden border border-slate-200/90 dark:border-slate-800 bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 shadow-lg">
                {!heroImgFailed ? (
                  <img
                    src="/src/assets/images/hero_documind_studio_1796793897258.jpg"
                    alt="DOCMIND AI executive document analysis workspace"
                    referrerPolicy="no-referrer"
                    onError={() => setHeroImgFailed(true)}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center p-8 text-slate-300">
                    <Layers className="w-16 h-16 text-cyan-400" />
                  </div>
                )}
                <div className="absolute inset-0 bg-gradient-to-t from-slate-950/85 via-slate-950/30 to-transparent flex items-end p-6 sm:p-7">
                  <div className="text-white max-w-xl">
                    <div className="text-xs font-medium text-cyan-300">
                      FastAPI · SQLAlchemy · Scikit-learn · Plotly · Gemini AI
                    </div>
                    <div className="font-display text-lg sm:text-xl font-semibold mt-1">
                      Resilient document pipelines with verifiable page citations
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Right Document & AI Visual Architecture Card */}
            <div className="lg:col-span-5 rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white/90 dark:bg-slate-900/90 p-6 sm:p-7 flex flex-col justify-between shadow-sm">
              <div>
                <div className="flex items-center justify-between">
                  <h3 className="font-display text-base font-bold text-slate-900 dark:text-white">
                    Document-to-Decision Architecture
                  </h3>
                  <Cpu className="w-5 h-5 text-indigo-600 dark:text-cyan-400 shrink-0" />
                </div>
                <p className="mt-1.5 text-xs text-slate-500 dark:text-slate-400">
                  Visualizing structured extraction, retrieval indexing, and verified output generation.
                </p>

                {/* Crisp Inline SVG Document & AI Pipeline Graphic */}
                <div className="mt-5 rounded-xl border border-slate-200/80 dark:border-slate-800 bg-gradient-to-br from-blue-50/70 via-indigo-50/50 to-teal-50/70 dark:from-slate-950 dark:via-indigo-950/40 dark:to-slate-950 p-4">
                  <svg
                    viewBox="0 0 360 130"
                    className="w-full h-auto"
                    role="img"
                    aria-label="Diagram showing document ingestion, OCR extraction, AI analysis, and audited decision export"
                  >
                    <defs>
                      <linearGradient id="docmindFlowGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                        <stop offset="0%" stopColor="#2563EB" />
                        <stop offset="50%" stopColor="#6366F1" />
                        <stop offset="100%" stopColor="#0D9488" />
                      </linearGradient>
                    </defs>
                    <path
                      d="M 55 65 L 305 65"
                      stroke="url(#docmindFlowGrad)"
                      strokeWidth="3"
                      strokeDasharray="6 4"
                      fill="none"
                    />
                    <g transform="translate(18, 28)">
                      <rect width="58" height="72" rx="10" fill="#2563EB" fillOpacity="0.14" stroke="#2563EB" strokeWidth="1.8" />
                      <line x1="14" y1="24" x2="44" y2="24" stroke="#2563EB" strokeWidth="2.5" strokeLinecap="round" />
                      <line x1="14" y1="36" x2="38" y2="36" stroke="#2563EB" strokeWidth="2.5" strokeLinecap="round" />
                      <line x1="14" y1="48" x2="32" y2="48" stroke="#2563EB" strokeWidth="2.5" strokeLinecap="round" />
                    </g>
                    <g transform="translate(110, 28)">
                      <rect width="58" height="72" rx="10" fill="#4F46E5" fillOpacity="0.14" stroke="#4F46E5" strokeWidth="1.8" />
                      <circle cx="29" cy="34" r="13" fill="none" stroke="#4F46E5" strokeWidth="2.2" />
                      <path d="M 23 34 L 28 39 L 37 29" fill="none" stroke="#4F46E5" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
                    </g>
                    <g transform="translate(202, 28)">
                      <rect width="58" height="72" rx="10" fill="#0D9488" fillOpacity="0.14" stroke="#0D9488" strokeWidth="1.8" />
                      <circle cx="29" cy="24" r="5" fill="#0D9488" />
                      <circle cx="17" cy="46" r="5" fill="#0D9488" />
                      <circle cx="41" cy="46" r="5" fill="#0D9488" />
                      <line x1="29" y1="29" x2="17" y2="41" stroke="#0D9488" strokeWidth="1.8" />
                      <line x1="29" y1="29" x2="41" y2="41" stroke="#0D9488" strokeWidth="1.8" />
                    </g>
                    <g transform="translate(292, 28)">
                      <rect width="52" height="72" rx="10" fill="#D97706" fillOpacity="0.14" stroke="#D97706" strokeWidth="1.8" />
                      <rect x="13" y="40" width="6" height="16" rx="2" fill="#D97706" />
                      <rect x="23" y="30" width="6" height="26" rx="2" fill="#D97706" />
                      <rect x="33" y="20" width="6" height="36" rx="2" fill="#D97706" />
                    </g>
                  </svg>
                </div>
              </div>

              <div className="mt-6 pt-5 border-t border-slate-200/80 dark:border-slate-800 grid grid-cols-3 gap-4">
                <div>
                  <div className="font-display text-2xl font-bold text-blue-700 dark:text-blue-400 tabular-nums">12</div>
                  <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">File formats</div>
                </div>
                <div>
                  <div className="font-display text-2xl font-bold text-emerald-600 dark:text-emerald-400 tabular-nums">
                    SHA-256
                  </div>
                  <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Chunk integrity</div>
                </div>
                <div>
                  <div className="font-display text-2xl font-bold text-indigo-600 dark:text-indigo-400 tabular-nums">11</div>
                  <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">AI modules</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Capabilities Asymmetric Bento Grid */}
      <section
        id="capabilities"
        className="border-t border-slate-200/80 dark:border-slate-800/80 bg-white dark:bg-[#0E1422] py-16 sm:py-20"
      >
        <div className="mx-auto max-w-7xl px-6">
          <div className="max-w-2xl">
            <h2 className="font-display text-3xl sm:text-4xl font-bold tracking-tight text-slate-900 dark:text-white [text-wrap:balance]">
              Built for high-volume operational reliability, not brittle demos.
            </h2>
            <p className="mt-3 text-slate-600 dark:text-slate-300 leading-relaxed">
              Every module reads from persistent database records, preserves source page references, and separates
              deterministic extraction from AI interpretation.
            </p>
          </div>

          <div className="mt-10 grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 rounded-2xl border border-slate-200 dark:border-slate-800 bg-gradient-to-br from-blue-50/70 via-white to-indigo-50/60 dark:from-slate-900 dark:via-slate-900 dark:to-indigo-950/30 p-7 flex flex-col justify-between transition-all duration-200 hover:border-blue-400 dark:hover:border-blue-600">
              <div>
                <div className="flex items-center justify-between gap-4">
                  <h3 className="font-display text-xl font-bold text-slate-900 dark:text-white">
                    01. Resumable Chunked Ingestion &amp; Recovery
                  </h3>
                  <div className="w-9 h-9 rounded-xl bg-blue-600 text-white flex items-center justify-center shrink-0">
                    <UploadCloud className="w-4 h-4" />
                  </div>
                </div>
                <p className="mt-3 text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                  Upload 5 to 50+ files in parallel with IndexedDB local staging, per-chunk SHA-256 verification,
                  exponential backoff with jitter for 429/503/network drops, and automatic job recovery across backend restarts.
                </p>
              </div>
              <div className="mt-6 rounded-xl overflow-hidden border border-slate-200 dark:border-slate-800 h-56 bg-slate-900">
                {!scanImgFailed ? (
                  <img
                    src="/src/assets/images/feature_document_scan_1796793897844.jpg"
                    alt="Optical document scanning and structured ledger extraction"
                    referrerPolicy="no-referrer"
                    onError={() => setScanImgFailed(true)}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center bg-gradient-to-br from-blue-900 to-indigo-950 text-blue-200">
                    <ScanText className="w-12 h-12" />
                  </div>
                )}
              </div>
            </div>

            <div className="lg:col-span-5 grid grid-cols-1 gap-5">
              <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-gradient-to-br from-emerald-50/70 via-white to-teal-50/60 dark:from-slate-900 dark:via-slate-900 dark:to-emerald-950/30 p-6 transition-all duration-200 hover:border-emerald-400 dark:hover:border-emerald-600">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="font-display text-lg font-bold text-slate-900 dark:text-white">
                    02. Multi-Format OCR &amp; Editable Extraction
                  </h3>
                  <div className="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center shrink-0">
                    <FileSearch className="w-4 h-4" />
                  </div>
                </div>
                <p className="mt-2.5 text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                  Parses PDFs, scanned images via Tesseract, DOCX, XLSX, CSV, PPTX, TXT, and RTF. Automatically detects
                  Resume, Invoice, Agreement, or Contract categories and flags missing fields.
                </p>
              </div>

              <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-gradient-to-br from-indigo-50/70 via-white to-violet-50/60 dark:from-slate-900 dark:via-slate-900 dark:to-indigo-950/30 p-6 transition-all duration-200 hover:border-indigo-400 dark:hover:border-indigo-500">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="font-display text-lg font-bold text-slate-900 dark:text-white">
                    03. Data Science &amp; Scikit-learn Analytics
                  </h3>
                  <div className="w-9 h-9 rounded-xl bg-indigo-600 text-white flex items-center justify-center shrink-0">
                    <BarChart3 className="w-4 h-4" />
                  </div>
                </div>
                <p className="mt-2.5 text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                  Real Pandas, NumPy, and Plotly charts computed directly from database records alongside TF-IDF classifier
                  training, missing-value audits, duplicate detection, and confusion matrices.
                </p>
              </div>

              <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-gradient-to-br from-amber-50/70 via-white to-orange-50/60 dark:from-slate-900 dark:via-slate-900 dark:to-amber-950/25 p-6 transition-all duration-200 hover:border-amber-400 dark:hover:border-amber-500">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="font-display text-lg font-bold text-slate-900 dark:text-white">
                    04. Risk Signals, Review Queue &amp; Exports
                  </h3>
                  <div className="w-9 h-9 rounded-xl bg-amber-600 text-white flex items-center justify-center shrink-0">
                    <ShieldAlert className="w-4 h-4" />
                  </div>
                </div>
                <p className="mt-2.5 text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                  Combines rule checks, invoice z-score outliers, and Gemini clause review with audited human approval and
                  downloadable PDF, Excel, CSV, JSON, and DOCX reports.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* How DOCMIND AI Works */}
      <section id="workflow" className="mx-auto max-w-7xl px-6 py-16 sm:py-20">
        <div className="max-w-2xl">
          <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 dark:text-white">
            How DOCMIND AI Works
          </h2>
          <p className="mt-2 text-sm sm:text-base text-slate-600 dark:text-slate-300">
            Four deterministic and AI-assisted stages from raw file upload to audited export.
          </p>
        </div>

        <div className="mt-8 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {[
            {
              step: '01. Stage & Verify',
              desc: 'Files are hashed client-side, chunked, and staged locally so interruptions never lose progress.',
              accent: 'text-blue-700 dark:text-blue-400',
              borderHover: 'hover:border-blue-400 dark:hover:border-blue-600',
            },
            {
              step: '02. Parse & OCR',
              desc: 'Durable background workers extract text, tables, dates, amounts, and detect document category.',
              accent: 'text-emerald-700 dark:text-emerald-400',
              borderHover: 'hover:border-emerald-400 dark:hover:border-emerald-600',
            },
            {
              step: '03. Analyze & Compare',
              desc: 'Run Gemini summaries, single or multi-doc Q&A, side-by-side diffs, and risk checks with page citations.',
              accent: 'text-indigo-700 dark:text-indigo-400',
              borderHover: 'hover:border-indigo-400 dark:hover:border-indigo-500',
            },
            {
              step: '04. Review & Export',
              desc: 'Approve or edit extracted fields with full audit logs and export real PDF, XLSX, CSV, or DOCX files.',
              accent: 'text-amber-700 dark:text-amber-400',
              borderHover: 'hover:border-amber-400 dark:hover:border-amber-500',
            },
          ].map((item) => (
            <div
              key={item.step}
              className={`rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 transition-all duration-200 hover:-translate-y-1 shadow-xs ${item.borderHover}`}
            >
              <h3 className={`font-display text-base font-bold ${item.accent}`}>{item.step}</h3>
              <p className="mt-2.5 text-sm text-slate-600 dark:text-slate-300 leading-relaxed">{item.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Benefits & Final CTA */}
      <section
        id="benefits"
        className="border-t border-slate-200/80 dark:border-slate-800/80 bg-white dark:bg-[#0E1422] py-16"
      >
        <div className="mx-auto max-w-7xl px-6">
          <div className="rounded-2xl border border-blue-200/80 dark:border-indigo-900/60 bg-gradient-to-r from-blue-50 via-indigo-50/80 to-cyan-50/70 dark:from-slate-900 dark:via-indigo-950/50 dark:to-slate-900 p-8 sm:p-10 flex flex-col md:flex-row items-start md:items-center justify-between gap-8">
            <div className="max-w-2xl">
              <h2 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white">
                Verified data integrity from upload to export
              </h2>
              <div className="mt-5 grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-sm text-slate-700 dark:text-slate-200">
                <div className="flex items-center gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  <span>Per-user workspace isolation &amp; audit trail</span>
                </div>
                <div className="flex items-center gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  <span>Server-side Gemini API key confinement</span>
                </div>
                <div className="flex items-center gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  <span>No silent overwrites on reviewed fields</span>
                </div>
                <div className="flex items-center gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  <span>Non-fabricated Data Science &amp; ML metrics</span>
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 shrink-0">
              <button
                type="button"
                onClick={() => openModal('register')}
                className="px-6 py-3 text-sm font-semibold text-white bg-gradient-to-r from-blue-600 via-indigo-600 to-cyan-600 hover:from-blue-700 hover:via-indigo-700 hover:to-cyan-700 rounded-xl shadow-md shadow-blue-600/20 hover:-translate-y-0.5 transition-all duration-200 whitespace-nowrap cursor-pointer"
              >
                Get Started Free
              </button>
              <button
                type="button"
                onClick={() => openModal('login')}
                className="px-5 py-3 text-sm font-semibold text-slate-800 dark:text-slate-100 bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 hover:border-indigo-500 rounded-xl transition-colors whitespace-nowrap cursor-pointer"
              >
                Sign In
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Quiet Footer */}
      <footer className="border-t border-slate-200 dark:border-slate-800 py-8 bg-slate-50 dark:bg-[#090D18]">
        <div className="mx-auto max-w-7xl px-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-500 dark:text-slate-400">
          <div className="flex items-center gap-2 font-medium text-slate-700 dark:text-slate-300">
            <FileText className="w-4 h-4 text-blue-600 dark:text-cyan-400" />
            <span>DOCMIND AI · Document Intelligence Platform</span>
          </div>
          <div>Python FastAPI · React TypeScript · PostgreSQL / SQLite · Gemini AI</div>
        </div>
      </footer>

      {/* Login / Register Modal */}
      {authModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 backdrop-blur-xs p-4">
          <div className="w-full max-w-md rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-2xl">
            <div className="flex items-center justify-between">
              <h2 className="font-display text-xl font-bold text-slate-900 dark:text-white">
                {authModal === 'register' ? 'Create Account' : 'Sign In'}
              </h2>
              <button
                type="button"
                onClick={() => setAuthModal(null)}
                aria-label="Close modal"
                className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="mt-4 flex gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800">
              <button
                type="button"
                onClick={() => openModal('login')}
                className={`flex-1 py-1.5 text-xs font-medium rounded-md transition-colors cursor-pointer ${
                  authModal === 'login'
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => openModal('register')}
                className={`flex-1 py-1.5 text-xs font-medium rounded-md transition-colors cursor-pointer ${
                  authModal === 'register'
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                Register
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-5 space-y-4">
              {authModal === 'register' && (
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5">
                    Full Name
                  </label>
                  <div className="relative">
                    <User className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Alex Morgan"
                      className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-600"
                    />
                  </div>
                </div>
              )}

              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5">
                  Email Address
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@company.com"
                    required
                    className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-600"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5">
                  Password
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={authModal === 'register' ? 'Minimum 8 characters' : 'Enter password'}
                    required
                    className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-600"
                  />
                </div>
              </div>

              {error && (
                <div className="rounded-lg border border-red-200 dark:border-red-900/60 bg-red-50 dark:bg-red-950/40 px-3 py-2 text-xs text-red-700 dark:text-red-300">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={loading}
                className="w-full py-2.5 text-sm font-semibold text-white bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 rounded-lg transition-colors disabled:opacity-50 cursor-pointer"
              >
                {loading ? 'Authenticating...' : authModal === 'register' ? 'Create Account' : 'Sign In'}
              </button>

              <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400 pt-1">
                <ShieldCheck className="w-4 h-4 shrink-0 text-emerald-600" />
                <span>Session tokens are held strictly in memory and isolated per user workspace.</span>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
