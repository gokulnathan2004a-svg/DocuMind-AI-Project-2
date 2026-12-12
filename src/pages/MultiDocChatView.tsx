import React, { useEffect, useState } from 'react';
import { Plus, Send, Trash2 } from 'lucide-react';
import { apiJson } from '../services/apiClient';
import type { ChatCitation, ChatMessageItem, ChatSessionSummary, DocumentItem } from '../types';

export function MultiDocChatView() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [question, setQuestion] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiJson<DocumentItem[]>('/api/documents?status_filter=completed'),
      apiJson<ChatSessionSummary[]>('/api/ai/chat/sessions?mode=multi'),
    ]).then(([docList, sessList]) => {
      setDocs(docList);
      setSessions(sessList);
      if (docList.length >= 2) {
        setSelectedIds([docList[0].id, docList[1].id]);
      } else if (docList.length === 1) {
        setSelectedIds([docList[0].id]);
      }
    });
  }, []);

  const toggleDoc = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const loadSession = async (id: string) => {
    const detail = await apiJson<{ id: string; document_ids: string[]; messages: ChatMessageItem[] }>(
      `/api/ai/chat/sessions/${id}`,
    );
    setActiveSessionId(detail.id);
    setMessages(detail.messages);
    setSelectedIds(detail.document_ids || []);
  };

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedIds.length === 0 || !question.trim() || sending) return;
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
          mode: 'multi',
          document_ids: selectedIds,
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
      const updated = await apiJson<ChatSessionSummary[]>('/api/ai/chat/sessions?mode=multi');
      setSessions(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Multi-document chat failed');
    } finally {
      setSending(false);
    }
  };

  const handleClear = async () => {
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
        <h1 className="font-display text-2xl font-bold text-slate-900 dark:text-white">Multi-Document Chat</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
          Select multiple documents and query across them simultaneously with source document and page citations.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-4 space-y-4">
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold">Select Documents ({selectedIds.length})</span>
              <button
                type="button"
                onClick={() => setSelectedIds(selectedIds.length === docs.length ? [] : docs.map((d) => d.id))}
                className="text-xs text-blue-700 dark:text-blue-400 cursor-pointer"
              >
                {selectedIds.length === docs.length ? 'Deselect all' : 'Select all'}
              </button>
            </div>
            <div className="space-y-1.5 max-h-64 overflow-y-auto">
              {docs.map((d) => (
                <label key={d.id} className="flex items-center gap-2 text-xs py-1 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(d.id)}
                    onChange={() => toggleDoc(d.id)}
                    className="rounded border-slate-300"
                  />
                  <span className="truncate">{d.filename}</span>
                  <span className="text-slate-400 ml-auto shrink-0">{d.category}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold">Chat Sessions</span>
              <button
                type="button"
                onClick={() => { setActiveSessionId(null); setMessages([]); }}
                className="inline-flex items-center gap-1 text-xs text-blue-700 dark:text-blue-400 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> New
              </button>
            </div>
            <div className="space-y-1 max-h-52 overflow-y-auto">
              {sessions.map((s) => (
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
              ))}
            </div>
          </div>
        </div>

        <div className="lg:col-span-8 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-col h-[600px]">
          <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
            <span className="text-sm font-semibold tabular-nums">
              Searching across {selectedIds.length} selected document{selectedIds.length === 1 ? '' : 's'}
            </span>
            {messages.length > 0 && (
              <button
                type="button"
                onClick={handleClear}
                className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-red-600 cursor-pointer"
              >
                <Trash2 className="w-3.5 h-3.5" /> Clear history
              </button>
            )}
          </div>

          <div className="flex-1 overflow-y-auto p-5 space-y-4">
            {messages.length === 0 && (
              <p className="text-xs text-slate-500">
                Select two or more documents on the left and ask cross-document questions. Every answer cites specific filenames and page numbers.
              </p>
            )}
            {messages.map((m) => (
              <div
                key={m.id}
                className={`rounded-xl p-4 text-sm leading-relaxed ${
                  m.role === 'user'
                    ? 'bg-blue-700 text-white ml-12'
                    : 'bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-100 mr-8'
                }`}
              >
                {m.role === 'assistant' && m.fallback_used && (
                  <div className="mb-2 inline-flex items-center px-2 py-0.5 rounded bg-amber-100 dark:bg-amber-950/60 border border-amber-300 dark:border-amber-800 text-[11px] font-medium text-amber-800 dark:text-amber-200">
                    Document-based fallback answer · Gemini AI unavailable
                  </div>
                )}
                <div className="whitespace-pre-wrap">{m.content}</div>
                {m.citations?.length > 0 && (
                  <div className="mt-2.5 pt-2 border-t border-slate-200/60 dark:border-slate-700/60 space-y-1 text-xs">
                    {m.citations.map((c, idx) => (
                      <div key={idx} className="text-slate-600 dark:text-slate-300">
                        Citation: {c.filename} · Page {c.page}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {sending && <div className="text-xs text-slate-500">Retrieving cross-document passages...</div>}
            {error && <div className="text-xs text-red-600">{error}</div>}
          </div>

          <form onSubmit={handleAsk} className="p-4 border-t border-slate-200 dark:border-slate-800 flex gap-2">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask across selected documents..."
              className="flex-1 px-3.5 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
            />
            <button
              type="submit"
              disabled={sending || selectedIds.length === 0 || !question.trim()}
              className="px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              <span>Send</span>
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
