import React, { useEffect, useState } from 'react';
import { MessageSquare, Plus, Send, Trash2, X } from 'lucide-react';
import { apiJson } from '../services/apiClient';
import type { ChatCitation, ChatMessageItem, ModuleId } from '../types';

interface GlobalChatboxProps {
  open: boolean;
  currentModule: ModuleId;
  onClose: () => void;
  onNavigate: (module: ModuleId) => void;
}

export function GlobalChatbox({ open, currentModule, onClose, onNavigate }: GlobalChatboxProps) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    apiJson<Array<{ id: string }>>('/api/ai/chat/sessions?mode=global')
      .then(async (sessions) => {
        if (sessions.length > 0 && !sessionId) {
          const detail = await apiJson<{ id: string; messages: ChatMessageItem[] }>(`/api/ai/chat/sessions/${sessions[0].id}`);
          setSessionId(detail.id);
          setMessages(detail.messages);
        }
      })
      .catch(() => {});
  }, [open, sessionId]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || sending) return;
    const text = input.trim();
    setInput('');
    setError(null);

    const optimistic: ChatMessageItem = {
      id: `local-${Date.now()}`,
      role: 'user',
      content: text,
      citations: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimistic]);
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
          session_id: sessionId,
          mode: 'global',
          document_ids: [],
          message: text,
          current_route: currentModule,
        }),
      });
      setSessionId(res.session_id);
      setMessages((prev) => [
        ...prev,
        {
          id: `ai-${Date.now()}`,
          role: 'assistant',
          content: res.answer,
          citations: res.citations || [],
          created_at: new Date().toISOString(),
          source: res.source,
          fallback_used: res.fallback_used,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to send message');
    } finally {
      setSending(false);
    }
  };

  const handleClear = async () => {
    if (sessionId) {
      await apiJson(`/api/ai/chat/sessions/${sessionId}`, { method: 'DELETE' }).catch(() => {});
    }
    setSessionId(null);
    setMessages([]);
    setError(null);
  };

  if (!open) return null;

  return (
    <div className="fixed inset-y-0 right-0 z-50 w-full max-w-md border-l border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-2xl flex flex-col">
      <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200 dark:border-slate-800">
        <div className="flex items-center gap-2.5">
          <MessageSquare className="w-4 h-4 text-blue-700 dark:text-blue-400" />
          <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-white">
            DOCMIND AI Assistant
          </h3>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={handleClear}
            title="New conversation"
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
          >
            {messages.length > 0 ? <Trash2 className="w-4 h-4" /> : <Plus className="w-4 h-4" />}
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close global chat"
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      <div className="px-5 py-2.5 border-b border-slate-100 dark:border-slate-800/80 flex items-center gap-2 overflow-x-auto text-xs">
        <span className="text-slate-500 shrink-0">Quick jump:</span>
        {(
          [
            ['upload', 'Upload'],
            ['ocr', 'Extraction'],
            ['risk', 'Risk'],
            ['export', 'Export'],
          ] as Array<[ModuleId, string]>
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => onNavigate(id)}
            className="px-2 py-1 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700 whitespace-nowrap shrink-0 cursor-pointer"
          >
            {label}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto p-5 space-y-4">
        {messages.length === 0 && (
          <div className="text-sm text-slate-500 dark:text-slate-400 space-y-2">
            <p className="font-medium text-slate-700 dark:text-slate-200">
              Ask across your permitted documents or request navigation help.
            </p>
            <p className="text-xs leading-relaxed">
              Examples: &ldquo;Which invoices have missing fields?&rdquo;, &ldquo;Summarize recent agreements&rdquo;, or
              &ldquo;How do I compare two contracts?&rdquo;
            </p>
          </div>
        )}

        {messages.map((m) => (
          <div
            key={m.id}
            className={`rounded-xl p-3.5 text-sm leading-relaxed ${
              m.role === 'user'
                ? 'bg-blue-700 text-white ml-8'
                : 'bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-100 mr-6'
            }`}
          >
            {m.role === 'assistant' && m.fallback_used && (
              <div className="mb-1.5 inline-flex items-center px-2 py-0.5 rounded bg-amber-100 dark:bg-amber-950/60 border border-amber-300 dark:border-amber-800 text-[11px] font-medium text-amber-800 dark:text-amber-200">
                Document-based fallback answer · Gemini AI unavailable
              </div>
            )}
            <div className="whitespace-pre-wrap">{m.content}</div>
            {m.citations && m.citations.length > 0 && (
              <div className="mt-2 pt-2 border-t border-slate-200/50 dark:border-slate-700/60 space-y-1">
                {m.citations.map((c, idx) => (
                  <div key={idx} className="text-xs text-slate-600 dark:text-slate-300">
                    Source: {c.filename} · Page {c.page}
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}

        {sending && (
          <div className="text-xs text-slate-500 dark:text-slate-400">Retrieving document context...</div>
        )}
        {error && (
          <div className="rounded-lg border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/40 p-3 text-xs text-red-700 dark:text-red-300">
            {error}
          </div>
        )}
      </div>

      <form onSubmit={handleSend} className="p-4 border-t border-slate-200 dark:border-slate-800 flex gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about your documents..."
          className="flex-1 px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-600"
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          aria-label="Send message"
          className="px-3.5 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-white disabled:opacity-50 cursor-pointer"
        >
          <Send className="w-4 h-4" />
        </button>
      </form>
    </div>
  );
}
