import { useEffect, useState } from 'react';
import { AppShell } from './components/AppShell';
import { GlobalChatbox } from './components/GlobalChatbox';
import { LandingPage } from './components/LandingPage';
import { AiSummariseView } from './pages/AiSummariseView';
import { AnalyticsDashboardView } from './pages/AnalyticsDashboardView';
import { ComparisonView } from './pages/ComparisonView';
import { DashboardView } from './pages/DashboardView';
import { DocumentQaView } from './pages/DocumentQaView';
import { ExportCenterView } from './pages/ExportCenterView';
import { MultiDocChatView } from './pages/MultiDocChatView';
import { OcrExtractionView } from './pages/OcrExtractionView';
import { ReviewApprovalView } from './pages/ReviewApprovalView';
import { RiskDetectionView } from './pages/RiskDetectionView';
import { UploadProcessView } from './pages/UploadProcessView';
import { setAuthToken } from './services/apiClient';
import type { ModuleId, UserProfile } from './types';

export default function App() {
  const [darkMode, setDarkMode] = useState(false);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [activeModule, setActiveModule] = useState<ModuleId>('dashboard');
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [globalChatOpen, setGlobalChatOpen] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
  }, [darkMode]);

  const handleAuthenticated = (token: string, profile: UserProfile) => {
    setAuthToken(token);
    setUser(profile);
    if (profile.preferences?.theme === 'dark') {
      setDarkMode(true);
    } else if (profile.preferences?.theme === 'light') {
      setDarkMode(false);
    }
    setActiveModule('dashboard');
  };

  const handleLogout = () => {
    setAuthToken(null);
    setUser(null);
    setGlobalChatOpen(false);
  };

  const openDocInOcr = (docId: string) => {
    setSelectedDocId(docId);
    setActiveModule('ocr');
  };

  if (!user) {
    return (
      <LandingPage
        darkMode={darkMode}
        onToggleTheme={() => setDarkMode((d) => !d)}
        onAuthenticated={handleAuthenticated}
      />
    );
  }

  return (
    <>
      <AppShell
        user={user}
        activeModule={activeModule}
        darkMode={darkMode}
        onSelectModule={setActiveModule}
        onToggleTheme={() => setDarkMode((d) => !d)}
        onOpenGlobalChat={() => setGlobalChatOpen(true)}
        onLogout={handleLogout}
        onUserUpdated={setUser}
      >
        {activeModule === 'dashboard' && (
          <DashboardView
            darkMode={darkMode}
            onNavigate={setActiveModule}
            onSelectDocForOcr={openDocInOcr}
          />
        )}
        {activeModule === 'analytics' && <AnalyticsDashboardView darkMode={darkMode} />}
        {activeModule === 'upload' && (
          <UploadProcessView
            defaultChunkMb={Number(user.preferences?.chunk_size_mb || 1)}
            defaultConcurrency={Number(user.preferences?.parallel_uploads || 3)}
            onViewDocument={openDocInOcr}
          />
        )}
        {activeModule === 'ocr' && <OcrExtractionView initialDocId={selectedDocId} />}
        {activeModule === 'summarise' && <AiSummariseView />}
        {activeModule === 'qa' && <DocumentQaView />}
        {activeModule === 'multi_chat' && <MultiDocChatView />}
        {activeModule === 'compare' && <ComparisonView />}
        {activeModule === 'risk' && <RiskDetectionView />}
        {activeModule === 'review' && <ReviewApprovalView />}
        {activeModule === 'export' && <ExportCenterView />}
      </AppShell>

      <GlobalChatbox
        open={globalChatOpen}
        currentModule={activeModule}
        onClose={() => setGlobalChatOpen(false)}
        onNavigate={(m) => {
          setActiveModule(m);
          setGlobalChatOpen(false);
        }}
      />
    </>
  );
}
