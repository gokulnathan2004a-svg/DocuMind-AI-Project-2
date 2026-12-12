import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ComparisonView } from '../pages/ComparisonView';
import { RiskDetectionView } from '../pages/RiskDetectionView';
import { UploadProcessView } from '../pages/UploadProcessView';
import { apiJson } from '../services/apiClient';

describe('DOCMIND AI Reliability Priorities (Frontend)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('sanitizes raw Gemini API errors in apiClient so raw SDK traces or keys never appear in UI', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail:
              'RESOURCE_EXHAUSTED on https://generativelanguage.googleapis.com/v1beta/models with key AIzaLeakyTestKey1234567890',
          }),
          { status: 429, headers: { 'Content-Type': 'application/json' } },
        ),
      ),
    );

    let caught: Error | null = null;
    try {
      await apiJson('/api/ai/qa', { method: 'POST', body: JSON.stringify({ message: 'test' }) }, 0);
    } catch (err) {
      caught = err as Error;
    }

    expect(caught).toBeTruthy();
    expect(caught?.message).not.toContain('AIzaLeakyTestKey');
    expect(caught?.message).not.toContain('generativelanguage.googleapis.com');
    expect(caught?.message).not.toContain('RESOURCE_EXHAUSTED');
    expect(caught?.message).toContain('Deterministic extraction and fallback tools remain available');
  });

  it('renders deterministic fallback notice in ComparisonView and RiskDetectionView when Gemini quota is exhausted', async () => {
    const docs = [
      {
        id: 'd1',
        filename: 'Invoice_A.pdf',
        category: 'Invoice',
        status: 'completed',
        page_count: 1,
        confidence_score: 0.95,
        risk_analysis: {
          overall_risk_level: 'low',
          finding_count: 1,
          findings: [
            {
              risk_category: 'Incomplete Information',
              risk_level: 'medium',
              reason: 'Required fields for Invoice were not detected across Page 1: due_date.',
              source_reference: 'Page 1',
              evidence: 'Checked Page 1',
              recommended_action: 'Verify Page 1.',
              source: 'rule_engine',
            },
          ],
        },
      },
      {
        id: 'd2',
        filename: 'Invoice_B.pdf',
        category: 'Invoice',
        status: 'completed',
        page_count: 1,
        confidence_score: 0.96,
        risk_analysis: { overall_risk_level: 'low', finding_count: 0, findings: [] },
      },
    ];

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/api/documents')) {
          return new Response(JSON.stringify(docs), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        if (url.includes('/api/ai/compare')) {
          return new Response(
            JSON.stringify({
              comparison_id: 'cmp-1',
              source: 'fallback',
              fallback_used: true,
              fallback_reason: 'quota_exhausted',
              created_at: new Date().toISOString(),
              deterministic_diff: {
                documents: [
                  {
                    document_id: 'd1',
                    filename: 'Invoice_A.pdf',
                    category: 'Invoice',
                    page_count: 1,
                    dates: ['01 Dec 2026'],
                    amounts: ['₹5,900.00'],
                    missing_fields: [],
                    key_details: [],
                  },
                  {
                    document_id: 'd2',
                    filename: 'Invoice_B.pdf',
                    category: 'Invoice',
                    page_count: 1,
                    dates: ['05 Dec 2026'],
                    amounts: ['₹9,440.00'],
                    missing_fields: [],
                    key_details: [],
                  },
                ],
                comparison_table: [
                  {
                    field_key: 'primary_amount',
                    field_label: 'Primary Amount',
                    status: 'different',
                    values: { d1: '₹5,900.00', d2: '₹9,440.00' },
                  },
                ],
                matching_fields: ['Document Category'],
                different_fields: ['Primary Amount'],
                missing_fields: [],
              },
              ai_interpretation: {
                executive_summary: 'Document-based fallback summary (Gemini AI unavailable): Compared 2 documents.',
                key_changes: ['Primary Amount: Invoice_A.pdf: ₹5,900.00, Invoice_B.pdf: ₹9,440.00'],
                potential_implications: ['Monetary values differ across the selected documents.'],
                review_recommendations: ['Manually verify differing fields: Primary Amount.'],
              },
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }
        if (url.includes('/api/ai/risk/d1')) {
          return new Response(
            JSON.stringify({
              document_id: 'd1',
              filename: 'Invoice_A.pdf',
              source: 'fallback',
              fallback_used: true,
              fallback_reason: 'quota_exhausted',
              risk_analysis: docs[0].risk_analysis,
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }
        return new Response('{}', { status: 404 });
      }),
    );

    render(<ComparisonView />);
    const compareBtn = await screen.findByRole('button', { name: /Compare \(2 selected\)/i });
    fireEvent.click(compareBtn);

    await screen.findByText(/Document-based fallback · Gemini AI unavailable/i);
    expect(screen.getByText(/Document-based fallback summary \(Gemini AI unavailable\)/i)).toBeTruthy();

    cleanup();
    render(<RiskDetectionView />);
    const scanBtn = await screen.findByRole('button', { name: /Run Deep AI Risk Scan/i });
    fireEvent.click(scanBtn);

    await screen.findByText(/Document-based fallback risk scan · Gemini AI unavailable/i);
    expect(screen.getByText(/Evidence: Checked Page 1/i)).toBeTruthy();
  });

  it('displays accurate per-file completed and failed statuses with error reasons in UploadProcessView', async () => {
    const serverDocs = [
      {
        id: 'doc-ok',
        filename: 'valid_resume.pdf',
        category: 'Resume / CV',
        status: 'completed',
        page_count: 2,
        processing_time_ms: 140,
        error_message: null,
      },
      {
        id: 'doc-bad',
        filename: 'corrupted.pdf',
        category: 'Other documents',
        status: 'failed',
        page_count: 0,
        processing_time_ms: 0,
        error_message: 'Unable to open PDF document (file may be corrupted or invalid)',
      },
    ];

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/api/uploads/config')) {
          return new Response(JSON.stringify({ max_file_size_mb: 50 }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        if (url.includes('/api/uploads/sessions')) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        if (url.includes('/api/documents')) {
          return new Response(JSON.stringify(serverDocs), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        return new Response('{}', { status: 404 });
      }),
    );

    render(<UploadProcessView defaultChunkMb={1} defaultConcurrency={3} onViewDocument={vi.fn()} />);

    await screen.findByText('valid_resume.pdf');
    expect(screen.getByText('corrupted.pdf')).toBeTruthy();
    expect(screen.getByText('Completed')).toBeTruthy();
    expect(screen.getByText('Failed')).toBeTruthy();
    expect(screen.getByText(/Unable to open PDF document/i)).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Inspect' })).toBeTruthy();
      expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
    });
  });
});
