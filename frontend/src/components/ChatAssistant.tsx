import { useEffect, useRef, useState } from "react";
import { Bot, Check, ChevronDown, ChevronUp, Copy, MapPin, RotateCcw, Send, ShieldCheck, User, Volume2, VolumeX } from "lucide-react";
import { transitApi } from "../api/client";
import { UI_LABELS, stopNameByLang } from "../i18n/labels";
import { SpeakDirectionsButton, VoiceMicButton, speakText, stopAllSpeech } from "./VoiceControls";
import type { Language, PlanResult, TrustTraceItem } from "../types/transit";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  plan?: PlanResult | null;
  focusOptionId?: string | null;
  trust_trace?: TrustTraceItem[];
  engine?: string;
}

interface ChatAssistantProps {
  lang: Language;
  onOpenPlanInMap: (plan: PlanResult, focusOptionId?: string | null) => void;
}

const SAMPLE_PROMPTS: Record<Language, string[]> = {
  en: [
    "How do I go from Miyapur to Secunderabad?",
    "What is the cheapest option?",
    "How do I buy a Metro ticket?",
    "Tell me about Ameerpet stop",
  ],
  te: [
    "మియాపూర్ నుండి సికింద్రాబాద్ ఎలా వెళ్ళాలి?",
    "చౌకైన మార్గం ఏది?",
    "మెట్రో టికెట్ ఎలా తీసుకోవాలి?",
  ],
  hi: [
    "मियापुर से चारमीनार कैसे जाएं?",
    "सबसे सस्ता रास्ता कौन सा है?",
    "मेट्रो टिकट कैसे खरीदें?",
  ],
};

function renderInlineBold(line: string) {
  const parts = line.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) =>
    part.startsWith("**") && part.endsWith("**") ? (
      <strong key={idx} className="font-bold">
        {part.slice(2, -2)}
      </strong>
    ) : (
      <span key={idx}>{part}</span>
    )
  );
}

function FormattedReply({ text }: { text: string }) {
  const lines = text.split("\n");
  return (
    <div className="space-y-1">
      {lines.map((raw, i) => {
        const line = raw.trimEnd();
        if (!line.trim()) return <div key={i} className="h-1" />;
        const headingMatch = line.match(/^#{1,4}\s+(.*)$/);
        if (headingMatch) {
          return (
            <div key={i} className="pt-1 font-bold text-slate-900">
              {renderInlineBold(headingMatch[1])}
            </div>
          );
        }
        const bulletMatch = line.match(/^\s*[*-]\s+(.*)$/);
        if (bulletMatch) {
          return (
            <div key={i} className="flex gap-1.5 pl-1">
              <span className="font-bold text-indigo-600">•</span>
              <span>{renderInlineBold(bulletMatch[1])}</span>
            </div>
          );
        }
        return <p key={i}>{renderInlineBold(line)}</p>;
      })}
    </div>
  );
}

export function ChatAssistant({ lang, onOpenPlanInMap }: ChatAssistantProps) {
  const t = UI_LABELS[lang];
  const [sessionId, setSessionId] = useState(() => `sess_${Date.now()}`);
  const [input, setInput] = useState("");
  const [voiceNote, setVoiceNote] = useState<string | null>(null);
  const [micListening, setMicListening] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [isSpeakingReply, setIsSpeakingReply] = useState(false);
  const [sending, setSending] = useState(false);
  const [expandedTrustId, setExpandedTrustId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: "welcome",
      role: "assistant",
      content: t.chatWelcome,
    },
  ]);
  const feedRef = useRef<HTMLDivElement>(null);
  const sendingRef = useRef(false);
  const langRef = useRef(lang);
  const sessionIdRef = useRef(sessionId);
  const autoSpeakRef = useRef(autoSpeak);

  useEffect(() => {
    langRef.current = lang;
    sessionIdRef.current = sessionId;
    autoSpeakRef.current = autoSpeak;
  }, [lang, sessionId, autoSpeak]);

  useEffect(() => {
    return () => {
      stopAllSpeech();
    };
  }, []);

  useEffect(() => {
    setMessages((prev) =>
      prev.map((m) => (m.id === "welcome" ? { ...m, content: t.chatWelcome } : m))
    );
  }, [t.chatWelcome]);

  useEffect(() => {
    if (feedRef.current) {
      feedRef.current.scrollTop = feedRef.current.scrollHeight;
    }
  }, [messages, sending]);

  const sendMessage = async (textOverride?: string, fromVoice = false) => {
    const query = (textOverride ?? input).trim();
    if (!query || sendingRef.current) return;

    const userMsg: ChatMessage = {
      id: `u_${Date.now()}`,
      role: "user",
      content: query,
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    if (!fromVoice) setVoiceNote(null);
    sendingRef.current = true;
    setSending(true);

    try {
      const res = await transitApi.chat(query, langRef.current, sessionIdRef.current);
      setMessages((prev) => [
        ...prev,
        {
          id: `a_${Date.now()}`,
          role: "assistant",
          content: res.reply,
          plan: res.plan,
          focusOptionId: res.focus_option_id ?? null,
          trust_trace: res.trust_trace,
          engine: res.engine,
        },
      ]);

      if (autoSpeakRef.current || fromVoice) {
        void speakText(res.reply, res.language || langRef.current, {
          onStart: () => setIsSpeakingReply(true),
          onEnd: () => setIsSpeakingReply(false),
          onNotice: (msg) => setVoiceNote(msg),
          onError: (msg) => {
            setIsSpeakingReply(false);
            setVoiceNote(msg);
          },
        });
      }
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e_${Date.now()}`,
          role: "assistant",
          content: err instanceof Error ? err.message : "Could not process message.",
        },
      ]);
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  };

  const resetChat = () => {
    stopAllSpeech();
    setIsSpeakingReply(false);
    setVoiceNote(null);
    setSessionId(`sess_${Date.now()}`);
    setMessages([{ id: "welcome", role: "assistant", content: t.chatWelcome }]);
  };

  return (
    <div className="mx-auto max-w-4xl rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
            <Bot className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-slate-900">{t.tabChat}</h2>
            <p className="text-[11px] text-slate-500">Voice & tool-grounded assistant</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              const next = !autoSpeak;
              setAutoSpeak(next);
              if (!next) {
                stopAllSpeech();
                setIsSpeakingReply(false);
              }
            }}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
              autoSpeak
                ? "border-indigo-200 bg-indigo-50 text-indigo-700"
                : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
            }`}
          >
            {autoSpeak ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
            <span>{autoSpeak ? "Voice Reply: On" : "Voice Reply: Off"}</span>
          </button>
          {isSpeakingReply && (
            <button
              type="button"
              onClick={() => {
                stopAllSpeech();
                setIsSpeakingReply(false);
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-semibold text-rose-700 hover:bg-rose-100"
            >
              <VolumeX className="h-3.5 w-3.5" />
              <span>Stop Speaking</span>
            </button>
          )}
          <button
            type="button"
            onClick={resetChat}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span>{t.clearChat}</span>
          </button>
        </div>
      </div>

      {/* Quick Multilingual Prompts */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-100 bg-slate-50/70 px-4 py-2.5">
        {SAMPLE_PROMPTS[lang].map((prompt) => (
          <button
            key={prompt}
            type="button"
            onClick={() => sendMessage(prompt)}
            className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:border-indigo-300 hover:text-indigo-700"
          >
            {prompt}
          </button>
        ))}
      </div>

      {/* Messages Feed */}
      <div ref={feedRef} className="max-h-[440px] space-y-3 overflow-y-auto p-4">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex gap-2.5 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
          >
            {msg.role === "assistant" && (
              <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-100 text-indigo-700">
                <Bot className="h-4 w-4" />
              </div>
            )}

            <div
              className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                msg.role === "user"
                  ? "bg-indigo-600 text-white"
                  : "border border-slate-200 bg-slate-50 text-slate-800"
              }`}
            >
              <FormattedReply text={msg.content} />
              {msg.role === "assistant" && (
                <div className="mt-1.5 flex items-center justify-end gap-1.5">
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        await navigator.clipboard.writeText(msg.content);
                        setCopiedId(msg.id);
                        setTimeout(() => setCopiedId((prev) => (prev === msg.id ? null : prev)), 1500);
                      } catch {
                        // Clipboard unavailable in insecure contexts
                      }
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-50"
                    title="Copy response"
                  >
                    {copiedId === msg.id ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                    <span>{copiedId === msg.id ? "Copied" : "Copy"}</span>
                  </button>
                  <SpeakDirectionsButton text={msg.content} lang={lang} label="Listen" />
                </div>
              )}

              {msg.plan && msg.plan.options.length > 0 && msg.plan.origin && msg.plan.destination && (
                <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-indigo-200 bg-white p-2.5">
                  <div className="text-[11px] font-semibold text-slate-700">
                    {stopNameByLang(msg.plan.origin, lang)} → {stopNameByLang(msg.plan.destination, lang)} (
                    {msg.plan.options.length})
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenPlanInMap(msg.plan!, msg.focusOptionId)}
                    className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-indigo-700"
                  >
                    <MapPin className="h-3 w-3" />
                    <span>{t.openOnMap}</span>
                  </button>
                </div>
              )}

              {msg.trust_trace && msg.trust_trace.length > 0 && (
                <div className="mt-2 border-t border-slate-200/80 pt-2">
                  <button
                    type="button"
                    onClick={() =>
                      setExpandedTrustId(expandedTrustId === msg.id ? null : msg.id)
                    }
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 hover:text-emerald-900"
                  >
                    <ShieldCheck className="h-3.5 w-3.5" />
                    <span>
                      {msg.trust_trace.length}{" "}
                      {lang === "en"
                        ? msg.trust_trace.length === 1
                          ? "tool verified"
                          : "tools verified"
                        : t.toolsUsed}{" "}
                      ({msg.engine === "gemini" ? "Gemini" : "Deterministic DB"})
                    </span>
                    {expandedTrustId === msg.id ? (
                      <ChevronUp className="h-3 w-3" />
                    ) : (
                      <ChevronDown className="h-3 w-3" />
                    )}
                  </button>

                  {expandedTrustId === msg.id && (
                    <div className="mt-1.5 space-y-1.5 rounded-xl bg-white p-2 text-[11px] text-slate-700 ring-1 ring-slate-200">
                      {msg.trust_trace.map((tr, i) => (
                        <div key={i} className="border-b border-slate-100 pb-1 last:border-0 last:pb-0">
                          <div className="font-semibold text-slate-900">
                            {tr.tool} ({tr.latency_ms} ms · {tr.status})
                          </div>
                          <div className="text-[10px] text-slate-500">
                            Collections: {tr.collections.join(", ")}
                          </div>
                          <div className="text-[10px] text-slate-500 break-words">
                            Records ({tr.record_ids.length}): {tr.record_ids.slice(0, 8).join(", ")}
                            {tr.record_ids.length > 8 ? ` +${tr.record_ids.length - 8} more` : ""}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            {msg.role === "user" && (
              <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-200 text-slate-700">
                <User className="h-4 w-4" />
              </div>
            )}
          </div>
        ))}
        {sending && (
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-100 text-indigo-700">
              <Bot className="h-4 w-4 animate-pulse" />
            </div>
            <div className="rounded-2xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs font-medium text-slate-500">
              Checking verified routes &amp; fares...
            </div>
          </div>
        )}
      </div>

      {/* Chat Composer with Voice Input & Text Fallback */}
      {(micListening || voiceNote) && (
        <div
          className={`border-t px-4 py-1.5 text-[11px] font-medium ${
            micListening
              ? "border-indigo-100 bg-indigo-50 text-indigo-800"
              : "border-amber-100 bg-amber-50 text-amber-900"
          }`}
        >
          {voiceNote || "Listening... speak your question."}
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendMessage();
        }}
        className="flex items-center gap-2 border-t border-slate-100 p-3"
      >
        <VoiceMicButton
          lang={lang}
          onListeningChange={setMicListening}
          onInterim={(txt) => setInput(txt)}
          onTranscript={(txt) => {
            setInput(txt);
            void sendMessage(txt, true);
          }}
          onStatusMessage={(msg) => {
            setVoiceNote((prev) => {
              // Preserve explicit mic error messages instead of overwriting with null on normal onend
              if (msg === null && prev && !prev.startsWith("Listening") && !prev.startsWith("Hearing")) {
                return prev;
              }
              return msg;
            });
          }}
        />
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={t.chatPlaceholder}
          className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          <Send className="h-4 w-4" />
          <span>{t.send}</span>
        </button>
      </form>
    </div>
  );
}
