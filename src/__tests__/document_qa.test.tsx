import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DocumentQaView } from '../pages/DocumentQaView';

const sampleDoc = {
  id: 'doc-qa-1',
  filename: 'Sample_Invoice_Northstar.pdf',
  category: 'Invoice',
  status: 'completed',
  page_count: 2,
  confidence_score: 0.96,
  review_status: 'pending',
  risk_level: 'low',
  created_at: '2026-12-09T00:00:00Z',
};

describe('DocumentQaView fallback and evidence display', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('displays Document-based fallback answer label, page references, evidence snippets, exact not-found message for absent bank account, and Gemini primary path', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/api/documents')) {
        return new Response(JSON.stringify([sampleDoc]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/ai/chat/sessions')) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/ai/qa')) {
        const body = JSON.parse(String(init?.body || '{}'));
        const q = String(body.message || '').toLowerCase();

        if (q.includes('bank account')) {
          return new Response(
            JSON.stringify({
              session_id: 'sess-1',
              mode: 'single',
              answer: 'This information was not found in the uploaded document.',
              supported: false,
              citations: [],
              source: 'fallback',
              fallback_used: true,
              fallback_reason: 'quota_exhausted',
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }

        if (q.includes('email')) {
          return new Response(
            JSON.stringify({
              session_id: 'sess-1',
              mode: 'single',
              answer: 'The contact email is accounts@example.com.',
              supported: true,
              citations: [
                {
                  document_id: 'doc-qa-1',
                  filename: 'Sample_Invoice_Northstar.pdf',
                  page: 1,
                  snippet: 'Email: accounts@example.com',
                },
              ],
              source: 'gemini',
              fallback_used: false,
              fallback_reason: null,
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }

        return new Response(
          JSON.stringify({
            session_id: 'sess-1',
            mode: 'single',
            answer:
              'Document-based fallback answer (Gemini AI unavailable):\n\n- Invoice Number: NS-2026-1048 [Sample_Invoice_Northstar.pdf, Page 1]\n- Grand Total: ₹7,670.00 [Sample_Invoice_Northstar.pdf, Page 1]',
            supported: true,
            citations: [
              {
                document_id: 'doc-qa-1',
                filename: 'Sample_Invoice_Northstar.pdf',
                page: 1,
                snippet: 'Invoice Number: NS-2026-1048',
              },
              {
                document_id: 'doc-qa-1',
                filename: 'Sample_Invoice_Northstar.pdf',
                page: 1,
                snippet: 'Grand Total: 7,670.00 INR',
              },
            ],
            source: 'fallback',
            fallback_used: true,
            fallback_reason: 'quota_exhausted',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 404 });
    });

    vi.stubGlobal('fetch', fetchMock);

    render(<DocumentQaView />);

    const input = await screen.findByPlaceholderText('Ask a question about this document...');
    const askBtn = screen.getByRole('button', { name: 'Ask' });

    // 1. Ask supported question -> fallback response with evidence
    fireEvent.change(input, { target: { value: 'What is the invoice number and grand total?' } });
    fireEvent.click(askBtn);

    await screen.findByText(/Document-based fallback answer · Gemini AI unavailable/i);
    expect(screen.getAllByText(/NS-2026-1048/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText(/Reference: Sample_Invoice_Northstar\.pdf · Page 1/).length).toBe(2);
    expect(
      screen.getByText(/Invoice Number: NS-2026-1048/, { selector: 'div.italic, div.italic *' }),
    ).toBeTruthy();
    expect(screen.getAllByText(/Grand Total: 7,670\.00 INR/).length).toBeGreaterThanOrEqual(1);

    // 2. Ask absent bank account number question -> exact not found message with fallback label
    fireEvent.change(input, { target: { value: 'What is the bank account number mentioned in this invoice?' } });
    fireEvent.click(askBtn);

    await screen.findByText('This information was not found in the uploaded document.');
    expect(screen.getAllByText(/Document-based fallback answer · Gemini AI unavailable/i).length).toBe(2);

    // 3. Ask Gemini primary question -> Gemini response renders without adding extra fallback banner
    fireEvent.change(input, { target: { value: 'What is the email?' } });
    fireEvent.click(askBtn);

    await screen.findByText('The contact email is accounts@example.com.');
    await waitFor(() => {
      expect(screen.getAllByText(/Document-based fallback answer · Gemini AI unavailable/i).length).toBe(2);
    });
  });
});
