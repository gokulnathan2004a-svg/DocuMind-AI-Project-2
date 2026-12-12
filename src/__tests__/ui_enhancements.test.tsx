import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppShell } from '../components/AppShell';
import { LandingPage } from '../components/LandingPage';
import { AiSummariseView } from '../pages/AiSummariseView';
import { DashboardView } from '../pages/DashboardView';
import type { UserProfile } from '../types';

const sampleUser: UserProfile = {
  id: 'u-1',
  email: 'alex@docmind.test',
  full_name: 'Alex Morgan',
  role: 'member',
  preferences: { theme: 'light', chunk_size_mb: 1, parallel_uploads: 3 },
  created_at: '2026-12-08T00:00:00Z',
};

describe('DOCMIND AI UI & Gemini 429 Enhancements', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('renders exact Dashboard KPI number colors and circular Human Verification & Pipeline Status donut chart in Light and Dark modes', async () => {
    const dashboardPayload = {
      metrics: {
        total_uploaded: 12,
        total_processed: 9,
        pending_documents: 2,
        failed_documents: 1,
        extraction_success_rate: 75,
        total_invoices: 5,
        total_agreements: 4,
        pending_reviews: 4,
        high_risk_documents: 1,
        avg_processing_time_ms: 420,
      },
      pipeline_breakdown: {
        processed_completed: 5,
        pending_or_review: 4,
        processing: 2,
        failed_rejected: 1,
        total: 12,
      },
      recent_documents: [],
      recent_activity: [],
    };

    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify(dashboardPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    );

    const { rerender } = render(
      <DashboardView darkMode={false} onNavigate={vi.fn()} onSelectDocForOcr={vi.fn()} />,
    );

    const uploadedVal = await screen.findByTestId('kpi-value-total-uploaded');
    const processedVal = screen.getByTestId('kpi-value-total-processed');
    const pendingVal = screen.getByTestId('kpi-value-pending-queue');
    const failedVal = screen.getByTestId('kpi-value-failed-documents');

    expect(uploadedVal.textContent).toBe('12');
    expect(uploadedVal.className).toContain('text-[#000000]');
    expect(uploadedVal.className).toContain('dark:text-white');

    expect(processedVal.textContent).toBe('9');
    expect(processedVal.className).toContain('text-[#16A34A]');

    expect(pendingVal.textContent).toBe('2');
    expect(pendingVal.className).toContain('text-[#F97316]');

    expect(failedVal.textContent).toBe('1');
    expect(failedVal.className).toContain('text-[#DC2626]');

    // Circular Donut Chart verification
    expect(screen.getByRole('heading', { name: /Human Verification & Pipeline Status/i })).toBeTruthy();
    expect(screen.getByTestId('pipeline-total-files').textContent).toContain('Total Files: 12');
    expect(screen.getByTestId('donut-total-count').textContent).toBe('12');
    expect(screen.getByText('Documents')).toBeTruthy();

    const segProcessed = screen.getByTestId('donut-segment-processed');
    const segPending = screen.getByTestId('donut-segment-pending');
    const segProcessing = screen.getByTestId('donut-segment-processing');
    const segFailed = screen.getByTestId('donut-segment-failed');

    expect(segProcessed.getAttribute('stroke')).toBe('#16A34A');
    expect(segPending.getAttribute('stroke')).toBe('#F97316');
    expect(segProcessing.getAttribute('stroke')).toBe('#2563EB');
    expect(segFailed.getAttribute('stroke')).toBe('#DC2626');

    expect(screen.getByTestId('legend-count-processed').textContent).toBe('5');
    expect(screen.getByTestId('legend-count-pending').textContent).toBe('4');
    expect(screen.getByTestId('legend-count-processing').textContent).toBe('2');
    expect(screen.getByTestId('legend-count-failed').textContent).toBe('1');

    // Hovering a legend row highlights segment count in center
    fireEvent.mouseEnter(screen.getByTestId('legend-row-processed'));
    expect(screen.getByTestId('donut-total-count').textContent).toBe('5');
    fireEvent.mouseLeave(screen.getByTestId('legend-row-processed'));
    expect(screen.getByTestId('donut-total-count').textContent).toBe('12');

    // Switch to Dark Mode and verify donut stays intact
    rerender(<DashboardView darkMode={true} onNavigate={vi.fn()} onSelectDocForOcr={vi.fn()} />);
    expect(screen.getByTestId('donut-total-count').textContent).toBe('12');
  });

  it('shows clean empty state for Pipeline Status donut chart when no documents exist', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            metrics: {
              total_uploaded: 0,
              total_processed: 0,
              pending_documents: 0,
              failed_documents: 0,
              extraction_success_rate: 0,
              total_invoices: 0,
              total_agreements: 0,
              pending_reviews: 0,
              high_risk_documents: 0,
              avg_processing_time_ms: 0,
            },
            pipeline_breakdown: {
              processed_completed: 0,
              pending_or_review: 0,
              processing: 0,
              failed_rejected: 0,
              total: 0,
            },
            recent_documents: [],
            recent_activity: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      ),
    );

    render(<DashboardView darkMode={false} onNavigate={vi.fn()} onSelectDocForOcr={vi.fn()} />);
    await screen.findByTestId('kpi-value-total-uploaded');
    expect(screen.getByTestId('donut-total-count').textContent).toBe('0');
    expect(
      screen.getByText(/No documents uploaded yet\. Upload files to monitor live processing and human verification stages\./i),
    ).toBeTruthy();
  });

  it('applies Navy Blue theme solely to AppShell sidebar, supports all 11 modules, and toggles navigation via hamburger on desktop and mobile', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    );

    Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: 1280 });
    const onSelectModule = vi.fn();

    const { container } = render(
      <AppShell
        user={sampleUser}
        activeModule="dashboard"
        darkMode={false}
        onSelectModule={onSelectModule}
        onToggleTheme={vi.fn()}
        onOpenGlobalChat={vi.fn()}
        onLogout={vi.fn()}
        onUserUpdated={vi.fn()}
      >
        <div>Workspace Content</div>
      </AppShell>,
    );

    // Only sidebar uses Navy Blue (#0B1F3A), main workspace wrapper retains slate-50/dark:bg-[#0B0F19]
    const rootLayout = container.firstElementChild as HTMLElement;
    expect(rootLayout.className).toContain('bg-slate-50');
    expect(rootLayout.className).not.toContain('bg-[#0B1F3A]');

    const navySidebar = screen.getByTestId('navy-sidebar-surface');
    expect(navySidebar.className).toContain('bg-[#0B1F3A]');
    expect(navySidebar.className).toContain('border-[#334B68]');

    const activeDashboardBtn = screen.getByRole('button', { name: 'Dashboard' });
    expect(activeDashboardBtn.className).toContain('bg-[#2563EB]');
    expect(activeDashboardBtn.className).toContain('text-[#FFFFFF]');

    const expectedModules = [
      'Dashboard',
      'Analytics Dashboard',
      'Upload & Process',
      'OCR & Extraction',
      'AI Summarise',
      'Document Q&A',
      'Multi-Document Chat',
      'Documents Comparison',
      'AI Risk Detection',
      'Review & Approval',
      'Export Center',
    ];
    for (const label of expectedModules) {
      expect(screen.getAllByRole('button', { name: label }).length).toBeGreaterThanOrEqual(1);
    }

    const summariseBtn = screen.getByRole('button', { name: 'AI Summarise' });
    expect(summariseBtn.className).toContain('hover:bg-[#17365D]');
    fireEvent.click(summariseBtn);
    expect(onSelectModule).toHaveBeenCalledWith('summarise');

    // Desktop hamburger toggle collapses and restores desktop sidebar
    const hamburger = screen.getByRole('button', { name: 'Toggle navigation' });
    const desktopSidebar = screen.getByTestId('desktop-sidebar');
    expect(desktopSidebar.className).toContain('lg:block');
    expect(hamburger.getAttribute('aria-expanded')).toBe('true');

    fireEvent.click(hamburger);
    expect(desktopSidebar.className).toContain('lg:hidden');
    expect(hamburger.getAttribute('aria-expanded')).toBe('false');

    fireEvent.click(hamburger);
    expect(desktopSidebar.className).toContain('lg:block');

    // Mobile hamburger toggle opens mobile drawer
    Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: 390 });
    fireEvent.click(hamburger);
    const mobileDrawer = screen.getByTestId('mobile-sidebar');
    expect(mobileDrawer).toBeTruthy();

    fireEvent.click(within(mobileDrawer).getByRole('button', { name: 'Close navigation' }));
    expect(screen.queryByTestId('mobile-sidebar')).toBeNull();
  });

  it('displays exact DOCMIND AI branding cleanly in Light & Dark modes and opens Get Started and Sign In modals', () => {
    const onToggleTheme = vi.fn();
    const { container, rerender } = render(
      <LandingPage darkMode={false} onToggleTheme={onToggleTheme} onAuthenticated={vi.fn()} />,
    );

    const text = container.textContent || '';
    expect(text).not.toMatch(/DOCNIND/i);
    expect(text).not.toMatch(/DOCUMIND/i);

    const heroBrand = screen.getByRole('heading', { level: 1, name: 'DOCMIND AI' });
    expect(heroBrand).toBeTruthy();
    expect(heroBrand.closest('.text-center')).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'How DOCMIND AI Works' })).toBeTruthy();
    expect(screen.getByText(/DOCMIND AI · Document Intelligence Platform/i)).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Toggle color theme' }));
    expect(onToggleTheme).toHaveBeenCalledTimes(1);

    // Rerender in Dark Mode
    rerender(<LandingPage darkMode={true} onToggleTheme={onToggleTheme} onAuthenticated={vi.fn()} />);
    expect(screen.getByRole('heading', { level: 1, name: 'DOCMIND AI' })).toBeTruthy();

    // Test Get Started button opens registration modal
    const getStartedBtns = screen.getAllByRole('button', { name: /Get Started/i });
    fireEvent.click(getStartedBtns[0]);
    expect(screen.getByRole('heading', { name: 'Create Account' })).toBeTruthy();
    expect(screen.getByPlaceholderText('Alex Morgan')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Close modal' }));

    // Test Sign In button opens login modal
    const signInBtns = screen.getAllByRole('button', { name: /^Sign In$/i });
    fireEvent.click(signInBtns[0]);
    expect(screen.getByRole('heading', { name: 'Sign In' })).toBeTruthy();
    expect(screen.getByPlaceholderText('name@company.com')).toBeTruthy();
  });

  it('handles Gemini 429 rate-limit/quota cooldown in AiSummariseView without duplicate calls and recovers after Retry countdown', async () => {
    const completedDoc = {
      id: 'doc-123',
      filename: 'Sample_Invoice_Northstar.pdf',
      category: 'Invoice',
      status: 'completed',
      page_count: 1,
      confidence_score: 0.98,
      review_status: 'pending',
      risk_level: 'low',
      created_at: new Date().toISOString(),
      summary: null,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/documents')) {
        return new Response(JSON.stringify([completedDoc]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/ai/summarize')) {
        // First click -> 429 with Retry-After: 5; second click (after cooldown) -> 200 success
        const summarizeCalls = fetchMock.mock.calls.filter((c) => String(c[0]).includes('/api/ai/summarize')).length;
        if (summarizeCalls === 1) {
          return new Response(
            JSON.stringify({
              detail: 'Gemini API temporary rate limit reached. Please retry in 5 seconds.',
            }),
            {
              status: 429,
              headers: {
                'Content-Type': 'application/json',
                'Retry-After': '5',
                'X-Gemini-Error-Type': 'rate_limit',
              },
            },
          );
        }
        return new Response(
          JSON.stringify({
            document_id: 'doc-123',
            filename: 'Sample_Invoice_Northstar.pdf',
            summary: {
              short_summary: 'Invoice totals 7,670.00 INR due on 21 December 2026.',
              detailed_summary: 'Complete verified summary from Page 1.',
              key_points: [{ point: 'Grand Total: 7,670.00 INR', page_ref: 'Page 1' }],
              important_dates: [],
              important_entities: ['Northstar'],
              action_items: [],
              risks_and_obligations: [],
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 404 });
    });

    vi.stubGlobal('fetch', fetchMock);

    render(<AiSummariseView />);

    const genBtn = await screen.findByRole('button', { name: 'Generate Summary' });

    vi.useFakeTimers();
    await act(async () => {
      fireEvent.click(genBtn);
      await Promise.resolve();
      await Promise.resolve();
    });

    // Browser apiClient must NOT auto-retry /api/ai/* 429s
    const summarizeCallsAfterFirst = fetchMock.mock.calls.filter((c) =>
      String(c[0]).includes('/api/ai/summarize'),
    ).length;
    expect(summarizeCallsAfterFirst).toBe(1);

    const alert = screen.getByRole('alert');
    expect(alert.textContent).toContain('Gemini Temporary Rate Limit Reached');

    const retryBtn = screen.getByRole('button', { name: /Retry in 5s/i }) as HTMLButtonElement;
    expect(retryBtn.disabled).toBe(true);

    // Advance 5 seconds for cooldown timer to hit 0
    for (let i = 0; i < 5; i += 1) {
      await act(async () => {
        vi.advanceTimersByTime(1000);
      });
    }

    const enabledRetry = screen.getByRole('button', { name: /^Retry$/i }) as HTMLButtonElement;
    expect(enabledRetry.disabled).toBe(false);

    await act(async () => {
      fireEvent.click(enabledRetry);
      await Promise.resolve();
      await Promise.resolve();
    });

    vi.useRealTimers();
    expect(screen.getByText('Invoice totals 7,670.00 INR due on 21 December 2026.')).toBeTruthy();
  });
});
