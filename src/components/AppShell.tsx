import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  Bell,
  CheckSquare,
  Download,
  FileCheck2,
  FileDiff,
  FileSearch,
  Files,
  History,
  Layers,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Settings,
  Sparkles,
  Sun,
  UploadCloud,
  X,
} from 'lucide-react';
import { apiJson } from '../services/apiClient';
import type { ModuleId, NotificationItem, ProcessingJobItem, UserProfile } from '../types';

interface AppShellProps {
  user: UserProfile;
  activeModule: ModuleId;
  darkMode: boolean;
  onSelectModule: (m: ModuleId) => void;
  onToggleTheme: () => void;
  onOpenGlobalChat: () => void;
  onLogout: () => void;
  onUserUpdated: (user: UserProfile) => void;
  children: React.ReactNode;
}

type NavGroup = 'overview' | 'intelligence' | 'governance';

interface NavItem {
  id: ModuleId;
  label: string;
  group: NavGroup;
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', label: 'Dashboard', group: 'overview', icon: LayoutDashboard },
  { id: 'analytics', label: 'Analytics Dashboard', group: 'overview', icon: BarChart3 },
  { id: 'upload', label: 'Upload & Process', group: 'intelligence', icon: UploadCloud },
  { id: 'ocr', label: 'OCR & Extraction', group: 'intelligence', icon: FileSearch },
  { id: 'summarise', label: 'AI Summarise', group: 'intelligence', icon: Sparkles },
  { id: 'qa', label: 'Document Q&A', group: 'intelligence', icon: FileCheck2 },
  { id: 'multi_chat', label: 'Multi-Document Chat', group: 'intelligence', icon: Files },
  { id: 'compare', label: 'Documents Comparison', group: 'governance', icon: FileDiff },
  { id: 'risk', label: 'AI Risk Detection', group: 'governance', icon: AlertTriangle },
  { id: 'review', label: 'Review & Approval', group: 'governance', icon: CheckSquare },
  { id: 'export', label: 'Export Center', group: 'governance', icon: Download },
];

const NAV_GROUPS: Array<{ key: NavGroup; title: string }> = [
  { key: 'overview', title: 'Overview' },
  { key: 'intelligence', title: 'Pipeline & AI' },
  { key: 'governance', title: 'Review & Export' },
];

export function AppShell({
  user,
  activeModule,
  darkMode,
  onSelectModule,
  onToggleTheme,
  onOpenGlobalChat,
  onLogout,
  onUserUpdated,
  children,
}: AppShellProps) {
  const [desktopSidebarOpen, setDesktopSidebarOpen] = useState(true);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [showNotifications, setShowNotifications] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [showSettings, setShowSettings] = useState(false);

  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [jobs, setJobs] = useState<ProcessingJobItem[]>([]);
  const [prefName, setPrefName] = useState(user.full_name);
  const [chunkMb, setChunkMb] = useState(Number(user.preferences?.chunk_size_mb || 1));
  const [parallelUploads, setParallelUploads] = useState(Number(user.preferences?.parallel_uploads || 3));
  const [savingPrefs, setSavingPrefs] = useState(false);

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  const loadNotifications = async () => {
    try {
      const items = await apiJson<NotificationItem[]>('/api/auth/notifications');
      setNotifications(items);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadNotifications();
  }, [activeModule]);

  const handleToggleSidebar = () => {
    if (typeof window !== 'undefined' && window.innerWidth >= 1024) {
      setDesktopSidebarOpen((prev) => !prev);
    } else {
      setMobileNavOpen((prev) => !prev);
    }
  };

  const handleToggleNotifications = async () => {
    const next = !showNotifications;
    setShowNotifications(next);
    if (next) {
      await loadNotifications();
      if (unreadCount > 0) {
        await apiJson('/api/auth/notifications/read', { method: 'POST' }).catch(() => {});
        setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      }
    }
  };

  const handleOpenHistory = async () => {
    setShowHistory(true);
    try {
      const list = await apiJson<ProcessingJobItem[]>('/api/documents/history/jobs');
      setJobs(list);
    } catch {
      setJobs([]);
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingPrefs(true);
    try {
      const updated = await apiJson<UserProfile>('/api/auth/preferences', {
        method: 'PATCH',
        body: JSON.stringify({
          full_name: prefName,
          preferences: {
            theme: darkMode ? 'dark' : 'light',
            chunk_size_mb: chunkMb,
            parallel_uploads: parallelUploads,
          },
        }),
      });
      onUserUpdated(updated);
      setShowSettings(false);
    } finally {
      setSavingPrefs(false);
    }
  };

  const activeLabel = NAV_ITEMS.find((i) => i.id === activeModule)?.label || 'Dashboard';
  const initials = (user.full_name || user.email || 'U')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || '')
    .join('');

  const sidebarContent = (
    <div
      data-testid="navy-sidebar-surface"
      className="flex flex-col h-full bg-[#0B1F3A] text-[#FFFFFF] border-r border-[#334B68]"
    >
      <div className="px-4 py-4 bg-[#0B1F3A] border-b border-[#334B68] flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-lg bg-[#2563EB] text-[#FFFFFF] flex items-center justify-center shadow-xs shrink-0">
            <Layers className="w-4 h-4 text-[#FFFFFF]" />
          </div>
          <div className="min-w-0">
            <span className="block font-display text-sm font-bold tracking-tight text-[#FFFFFF] truncate">
              DOCMIND AI
            </span>
            <span className="block text-[11px] font-medium text-[#93C5FD] truncate">
              Intelligence Workspace
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileNavOpen(false)}
          aria-label="Close navigation"
          className="lg:hidden p-1.5 rounded-lg text-[#BFDBFE] hover:bg-[#17365D] hover:text-[#FFFFFF] transition-colors cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <nav aria-label="Workspace modules" className="flex-1 overflow-y-auto scroll-smooth px-3 py-4 space-y-5">
        {NAV_GROUPS.map((group) => {
          const groupItems = NAV_ITEMS.filter((item) => item.group === group.key);
          return (
            <div key={group.key}>
              <div className="px-3 mb-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-[#93C5FD]">
                {group.title}
              </div>
              <div className="space-y-1">
                {groupItems.map((item) => {
                  const Icon = item.icon;
                  const isActive = activeModule === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      aria-current={isActive ? 'page' : undefined}
                      onClick={() => {
                        onSelectModule(item.id);
                        setMobileNavOpen(false);
                      }}
                      className={`group w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-[13px] transition-all duration-150 whitespace-nowrap cursor-pointer ${
                        isActive
                          ? 'bg-[#2563EB] text-[#FFFFFF] shadow-sm font-semibold'
                          : 'text-[#FFFFFF] font-medium hover:bg-[#17365D] hover:text-[#FFFFFF]'
                      }`}
                    >
                      <Icon
                        className={`w-4 h-4 shrink-0 transition-colors ${
                          isActive
                            ? 'text-[#FFFFFF]'
                            : 'text-[#BFDBFE] group-hover:text-[#FFFFFF]'
                        }`}
                      />
                      <span className="truncate">{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          );
        })}
      </nav>

      <div className="p-3 border-t border-[#334B68] space-y-2.5 bg-[#0B1F3A]">
        <button
          type="button"
          onClick={onOpenGlobalChat}
          className="w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl border border-[#334B68] bg-[#112A4C] hover:bg-[#17365D] text-xs font-semibold text-[#FFFFFF] transition-colors cursor-pointer"
        >
          <MessageSquare className="w-4 h-4 text-[#BFDBFE]" />
          <span>Open Global Chat</span>
        </button>

        <div className="flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl bg-[#10294A] border border-[#334B68]">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-7 h-7 rounded-lg bg-[#2563EB] text-[#FFFFFF] text-[11px] font-bold flex items-center justify-center shrink-0">
              {initials || 'U'}
            </div>
            <div className="min-w-0">
              <div className="text-xs font-semibold text-[#FFFFFF] truncate">{user.full_name}</div>
              <div className="text-[11px] text-[#BFDBFE] truncate">{user.email}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={onLogout}
            title="Sign out"
            aria-label="Sign out"
            className="p-1.5 rounded-lg text-[#BFDBFE] hover:text-[#FFFFFF] hover:bg-[#17365D] transition-colors cursor-pointer shrink-0"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-slate-50 dark:bg-[#0B0F19] text-slate-900 dark:text-slate-100">
      {/* Desktop Sidebar */}
      <aside
        data-testid="desktop-sidebar"
        aria-hidden={!desktopSidebarOpen}
        className={`hidden ${
          desktopSidebarOpen ? 'lg:block w-[264px]' : 'lg:hidden w-0'
        } shrink-0 sticky top-0 h-screen transition-all duration-200`}
      >
        {sidebarContent}
      </aside>

      {/* Mobile Sidebar */}
      {mobileNavOpen && (
        <div data-testid="mobile-sidebar" className="fixed inset-0 z-50 lg:hidden flex">
          <div className="w-[264px] h-full shadow-2xl">{sidebarContent}</div>
          <div className="flex-1 bg-slate-950/50 backdrop-blur-[1px]" onClick={() => setMobileNavOpen(false)} />
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-20 h-14 px-5 bg-white/95 dark:bg-[#0F1523]/95 backdrop-blur-xs border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={handleToggleSidebar}
              aria-label="Toggle navigation"
              aria-expanded={desktopSidebarOpen}
              className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-2 text-sm truncate">
              <span className="text-slate-400 dark:text-slate-500">Workspace</span>
              <span className="text-slate-300 dark:text-slate-600">/</span>
              <span className="font-display font-semibold text-slate-900 dark:text-white truncate">{activeLabel}</span>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={handleOpenHistory}
              title="Processing history"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
            >
              <History className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">History</span>
            </button>

            <div className="relative">
              <button
                type="button"
                onClick={handleToggleNotifications}
                title="Notifications"
                className="relative p-2 rounded-lg border border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <Bell className="w-4 h-4" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1 -right-1 px-1 min-w-[16px] h-4 rounded-full bg-blue-700 text-white text-[10px] font-semibold flex items-center justify-center tabular-nums">
                    {unreadCount}
                  </span>
                )}
              </button>

              {showNotifications && (
                <div className="absolute right-0 mt-2 w-80 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-xl z-40 p-3">
                  <div className="flex items-center justify-between pb-2 border-b border-slate-100 dark:border-slate-800">
                    <span className="text-xs font-semibold text-slate-900 dark:text-white">Notifications</span>
                    <button
                      type="button"
                      onClick={() => setShowNotifications(false)}
                      className="text-xs text-slate-400 hover:text-slate-600 cursor-pointer"
                    >
                      Close
                    </button>
                  </div>
                  <div className="mt-2 max-h-72 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800">
                    {notifications.length === 0 ? (
                      <p className="py-4 text-xs text-slate-500 text-center">No notifications yet.</p>
                    ) : (
                      notifications.map((n) => (
                        <div key={n.id} className="py-2.5 text-xs">
                          <div className="font-semibold text-slate-900 dark:text-white">{n.title}</div>
                          <div className="text-slate-600 dark:text-slate-300 mt-0.5">{n.message}</div>
                          <div className="text-[11px] text-slate-400 mt-1 tabular-nums">
                            {new Date(n.created_at).toLocaleString()}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={onToggleTheme}
              title="Toggle light/dark theme"
              aria-label="Toggle light/dark theme"
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
            >
              {darkMode ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>

            <button
              type="button"
              onClick={() => setShowSettings(true)}
              title="Profile & Settings"
              aria-label="Profile & Settings"
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
            >
              <Settings className="w-4 h-4" />
            </button>
          </div>
        </header>

        <main className="flex-1 p-5 sm:p-7 max-w-[1440px] w-full mx-auto">
          {children}
        </main>
      </div>

      {/* Processing History Modal */}
      {showHistory && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <div className="w-full max-w-3xl rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-xl">
            <div className="flex items-center justify-between pb-3 border-b border-slate-200 dark:border-slate-800">
              <h3 className="font-display text-lg font-bold text-slate-900 dark:text-white">
                Background Processing History
              </h3>
              <button
                type="button"
                onClick={() => setShowHistory(false)}
                className="p-1 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="mt-4 max-h-96 overflow-y-auto">
              {jobs.length === 0 ? (
                <p className="text-sm text-slate-500 py-8 text-center">No processing jobs recorded yet.</p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                      <th className="py-2 pr-3 font-medium">Document</th>
                      <th className="py-2 pr-3 font-medium">Job Type</th>
                      <th className="py-2 pr-3 font-medium">Status</th>
                      <th className="py-2 pr-3 font-medium text-right">Attempts</th>
                      <th className="py-2 font-medium text-right">Updated</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {jobs.map((j) => (
                      <tr key={j.id}>
                        <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-white max-w-[200px] truncate">{j.filename}</td>
                        <td className="py-2.5 pr-3 text-slate-600 dark:text-slate-300">{j.job_type}</td>
                        <td className="py-2.5 pr-3">
                          <span className={
                            j.status === 'completed'
                              ? 'text-emerald-600 dark:text-emerald-400 font-medium'
                              : j.status === 'failed'
                              ? 'text-red-600 dark:text-red-400 font-medium'
                              : 'text-amber-600 dark:text-amber-400 font-medium'
                          }>
                            {j.status}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3 text-right tabular-nums">{j.attempts}/{j.max_attempts}</td>
                        <td className="py-2.5 text-right text-slate-500 tabular-nums">
                          {new Date(j.updated_at).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </div>
      )}

      {/* User Settings Modal */}
      {showSettings && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
          <div className="w-full max-w-md rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-xl">
            <div className="flex items-center justify-between pb-3 border-b border-slate-200 dark:border-slate-800">
              <h3 className="font-display text-lg font-bold text-slate-900 dark:text-white">
                Profile &amp; Upload Settings
              </h3>
              <button
                type="button"
                onClick={() => setShowSettings(false)}
                className="p-1 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleSaveSettings} className="mt-4 space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">Full Name</label>
                <input
                  type="text"
                  value={prefName}
                  onChange={(e) => setPrefName(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Default Upload Chunk Size (MB)
                </label>
                <select
                  value={chunkMb}
                  onChange={(e) => setChunkMb(Number(e.target.value))}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                >
                  <option value={0.5}>0.5 MB (Unstable networks)</option>
                  <option value={1}>1 MB (Balanced)</option>
                  <option value={2}>2 MB (Fast broadband)</option>
                  <option value={5}>5 MB (Large files)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Parallel Upload Concurrency
                </label>
                <select
                  value={parallelUploads}
                  onChange={(e) => setParallelUploads(Number(e.target.value))}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
                >
                  <option value={1}>1 file at a time</option>
                  <option value={2}>2 concurrent files</option>
                  <option value={3}>3 concurrent files</option>
                  <option value={5}>5 concurrent files</option>
                </select>
              </div>
              <div className="pt-2 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowSettings(false)}
                  className="px-4 py-2 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingPrefs}
                  className="px-4 py-2 text-xs font-semibold rounded-lg bg-blue-700 text-white hover:bg-blue-800 cursor-pointer"
                >
                  {savingPrefs ? 'Saving...' : 'Save Settings'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
