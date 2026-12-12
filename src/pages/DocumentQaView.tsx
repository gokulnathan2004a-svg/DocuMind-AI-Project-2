import React, { useEffect, useState } from 'react';
import { Plus, Send, Trash2 } from 'lucide-react';
import { apiJson } from '../services/apiClient';
import type { ChatCitation, ChatMessageItem, ChatSessionSummary, DocumentItem } from '../types';

export function DocumentQaView() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string>('');
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [question, setQuestion] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiJson<DocumentItem[]>('/api/documents?status_filter=completed'),
      apiJson<ChatSessionSummary[]>('/api/ai/chat/sessions?mode=single'),
    ])
      .then(([docList, sessList]) => {
        setDocs(docList);
        setSessions(sessList);
        if (docList.length > 0) setSelectedDocId(docList[0].id);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : 'Failed to load documents for Q&A');
      });
  }, []);

  const loadSession = async (id: string) => {
    const detail = await apiJson<{ id: string; document_ids: string[]; messages: ChatMessageItem[] }>(
      `/api/ai/chat/sessions/${id}`,
    );
    setActiveSessionId(detail.id);
    setMessages(detail.messages);
    if (detail.document_ids?.length) {
      setSelectedDocId(detail.document_ids[0]);
    }
  };

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDocId || !question.trim() || sending) return;
    const text = question.trim();
    setQuestion('');
    setError(null);
    setMessages((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: 'user', content: text, citations: [], created_at: new Date().toISOString() },
    ]);
    setSending(true);
    try {
      const res = await apiJson<{
        session_id: string;
        answer: string;
        citations: ChatCitation[];
        source?: 'gemini' | 'fallback';
        fallback_used?: boolean;
      }>('/api/ai/qa', {
        method: 'POST',
        body: JSON.stringify({
          session_id: activeSessionId,
          mode: 'single',
          document_ids: [selectedDocId],
          message: text,
        }),
      });
      setActiveSessionId(res.session_id);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: res.answer,
          citations: res.citations || [],
          created_at: new Date().toISOString(),
          source: res.source,
          fallback_used: res.fallback_used,
        },
      ]);
      const updatedSessions = await apiJson<ChatSessionSummary[]>('/api/ai/chat/sessions?mode=single');
      setSessions(updatedSessions);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Q&A request failed');
    } finally {
      setSending(false);
    }
  };

  const handleClearSession = async () => {
    if (activeSessionId) {
      await apiJson(`/api/ai/chat/sessions/${activeSessionId}`, { method: 'DELETE' }).catch(() => {});
      setSessions((prev) => prev.filter((s) => s.id !== activeSessionId));
    }
    setActiveSessionId(null);
    setMessages([]);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">Document Q&amp;A</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
          Retrieval-based single-document question answering with source page citations and isolated session history.
        </p>
      </div>

      {docs.length === 0 ? (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-10 text-center text-sm text-slate-500">
          No completed documents available for Q&amp;A.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-4 space-y-4">
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2">
                Target Document
              </label>
              <select
                value={selectedDocId}
                onChange={(e) => {
                  setSelectedDocId(e.target.value);
                  setActiveSessionId(null);
                  setMessages([]);
                }}
                className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
              >
                {docs.map((d) => (
                  <option key={d.id} value={d.id}>{d.filename} ({d.category})</option>
                ))}
              </select>
            </div>

            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">Saved Sessions</span>
                <button
                  type="button"
                  onClick={() => { setActiveSessionId(null); setMessages([]); }}
                  className="inline-flex items-center gap-1 text-xs text-blue-700 dark:text-blue-400 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" /> New
                </button>
              </div>
              <div className="space-y-1 max-h-72 overflow-y-auto">
                {sessions.length === 0 ? (
                  <p className="text-xs text-slate-400 py-2">No previous Q&amp;A sessions.</p>
                ) : (
                  sessions.map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => loadSession(s.id)}
                      className={`w-full text-left px-2.5 py-2 rounded-lg text-xs truncate cursor-pointer ${
                        s.id === activeSessionId
                          ? 'bg-blue-700 text-white'
                          : 'hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300'
                      }`}
                    >
                      {s.title}
                    </button>
                  ))
                )}
              </div>
            </div>
          </div>

          <div className="lg:col-span-8 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-col h-[600px]">
            <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <span className="text-sm font-semibold truncate">
                {docs.find((d) => d.id === selectedDocId)?.filename || 'Select a document'}
              </span>
              {messages.length > 0 && (
                <button
                  type="button"
                  onClick={handleClearSession}
                  className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-red-600 cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" /> Clear
                </button>
              )}
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              {messages.length === 0 && (
                <p className="text-xs text-slate-500">
                  Ask specific questions about the selected document. Answers cite exact page numbers and explicitly state if a claim is unsupported.
                </p>
              )}
              {messages.map((m) => {
                const isFallback =
                  m.role === 'assistant' &&
                  (m.fallback_used || m.source === 'fallback' || m.content.startsWith('Document-based fallback answer'));
                return (
                  <div
                    key={m.id}
                    className={`rounded-xl p-4 text-sm leading-relaxed ${
                      m.role === 'user'
                        ? 'bg-blue-700 text-white ml-12'
                        : 'bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-100 mr-8'
                    }`}
                  >
                    {isFallback && (
                      <div className="mb-1.5 text-[11px] font-semibold text-amber-700 dark:text-amber-300">
                        Document-based fallback answer · Gemini AI unavailable
                      </div>
                    )}
                    <div className="whitespace-pre-wrap">{m.content}</div>
                    {m.citations?.length > 0 && (
                      <div className="mt-2.5 pt-2 border-t border-slate-200/60 dark:border-slate-700/60 space-y-1.5 text-xs">
                        {m.citations.map((c, idx) => (
                          <div key={idx} className="text-slate-600 dark:text-slate-300">
                            <div className="font-medium">
                              Reference: {c.filename} · Page {c.page}
                            </div>
                            {c.snippet && (
                              <div className="mt-0.5 pl-2.5 text-[11px] text-slate-500 dark:text-slate-400 italic">
                                Evidence: &ldquo;{c.snippet}&rdquo;
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
              {sending && <div className="text-xs text-slate-500">Searching document chunks and generating answer...</div>}
              {error && <div className="text-xs text-red-600">{error}</div>}
            </div>

            <form onSubmit={handleAsk} className="p-4 border-t border-slate-200 dark:border-slate-800 flex gap-2">
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask a question about this document..."
                className="flex-1 px-3.5 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
              />
              <button
                type="submit"
                disabled={sending || !question.trim()}
                className="px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Ask</span>
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
