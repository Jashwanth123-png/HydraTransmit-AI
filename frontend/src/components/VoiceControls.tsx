import { useEffect, useRef, useState } from "react";
import { Mic, MicOff, Volume2, VolumeX } from "lucide-react";
import type { Language } from "../types/transit";

const SPEECH_LOCALE: Record<Language, string> = {
  en: "en-IN",
  te: "te-IN",
  hi: "hi-IN",
};

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  resultIndex?: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionInstance {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onstart: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

// Keep active utterance & cancel callback at module level to avoid Chromium GC cutoff
// and ensure starting a new utterance resets any previous button cleanly.
let activeUtteranceRef: SpeechSynthesisUtterance | null = null;
let activeCancelCallback: (() => void) | null = null;
let speechRunToken = 0;

export function stopAllSpeech(): void {
  speechRunToken += 1;
  activeUtteranceRef = null;
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // Ignore synthesis cancel errors
    }
  }
  const cb = activeCancelCallback;
  activeCancelCallback = null;
  cb?.();
}

export function cleanTextForSpeech(text: string, lang: Language): string {
  const rupeeWord = lang === "te" ? "రూపాయలు" : lang === "hi" ? "रुपये" : "rupees";
  const thenWord = lang === "te" ? ", తర్వాత " : lang === "hi" ? ", फिर " : ", then ";
  return text
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/[*_`#]+/g, "")
    .replace(/\s*(?:->|→)\s*/g, thenWord)
    .replace(/₹\s*(\d+(?:\.\d+)?)/g, `$1 ${rupeeWord}`)
    .replace(/₹/g, ` ${rupeeWord} `)
    .replace(/\bmins?\b/gi, lang === "en" ? "minutes" : "mins")
    .replace(/\bMMTS\b/g, "M M T S")
    .replace(/\bkm\b/gi, "kilometers")
    .replace(/\s*\n+\s*/g, ". ")
    .replace(/\s{2,}/g, " ")
    .trim();
}

function splitSpeechChunks(text: string, maxLen = 175): string[] {
  const cleaned = text.trim();
  if (!cleaned) return [];
  if (cleaned.length <= maxLen) return [cleaned];

  const parts = cleaned.split(/(?<=[.!?।;])\s+/);
  const chunks: string[] = [];
  let current = "";
  for (const part of parts) {
    if (!part) continue;
    if ((current + " " + part).trim().length <= maxLen) {
      current = (current + " " + part).trim();
    } else {
      if (current) chunks.push(current);
      if (part.length <= maxLen) {
        current = part;
      } else {
        // Split very long single clauses by comma or whitespace
        const words = part.split(/\s+/);
        let buf = "";
        for (const w of words) {
          if ((buf + " " + w).trim().length <= maxLen) {
            buf = (buf + " " + w).trim();
          } else {
            if (buf) chunks.push(buf);
            buf = w;
          }
        }
        current = buf;
      }
    }
  }
  if (current) chunks.push(current);
  return chunks;
}

function pickBestVoice(
  voices: SpeechSynthesisVoice[],
  lang: Language
): { voice: SpeechSynthesisVoice | null; exactLangMatch: boolean } {
  if (!voices.length) return { voice: null, exactLangMatch: false };
  const targetLocale = SPEECH_LOCALE[lang].toLowerCase();
  const langPrefix = lang.toLowerCase();

  const exact = voices.find((v) => v.lang.toLowerCase() === targetLocale);
  if (exact) return { voice: exact, exactLangMatch: true };

  const prefix = voices.find((v) => v.lang.toLowerCase().startsWith(langPrefix));
  if (prefix) return { voice: prefix, exactLangMatch: true };

  const indianEn = voices.find((v) => v.lang.toLowerCase() === "en-in");
  if (indianEn && lang === "en") return { voice: indianEn, exactLangMatch: true };

  const defaultVoice = voices.find((v) => v.default) || voices[0];
  return { voice: defaultVoice, exactLangMatch: false };
}

function getVoicesWithWait(): Promise<SpeechSynthesisVoice[]> {
  return new Promise((resolve) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      resolve([]);
      return;
    }
    const immediate = window.speechSynthesis.getVoices();
    if (immediate.length > 0) {
      resolve(immediate);
      return;
    }
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      window.speechSynthesis.removeEventListener?.("voiceschanged", onChange);
      resolve(window.speechSynthesis.getVoices());
    };
    const onChange = () => finish();
    window.speechSynthesis.addEventListener?.("voiceschanged", onChange);
    setTimeout(finish, 350);
  });
}

export async function speakText(
  rawText: string,
  lang: Language,
  handlers: {
    onStart?: () => void;
    onEnd?: () => void;
    onError?: (notice: string) => void;
    onNotice?: (notice: string) => void;
  } = {}
): Promise<void> {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    handlers.onError?.("Audio speech is unavailable in this browser — read the text reply instead.");
    return;
  }

  stopAllSpeech();
  const runId = ++speechRunToken;

  const cleaned = cleanTextForSpeech(rawText, lang);
  const chunks = splitSpeechChunks(cleaned);
  if (chunks.length === 0) {
    handlers.onEnd?.();
    return;
  }

  const voices = await getVoicesWithWait();
  if (runId !== speechRunToken) return;

  const { voice, exactLangMatch } = pickBestVoice(voices, lang);
  if (!exactLangMatch && lang !== "en" && voices.length > 0) {
    handlers.onNotice?.(
      `No ${SPEECH_LOCALE[lang]} voice pack found in this browser — speaking with default voice.`
    );
  }

  activeCancelCallback = () => {
    handlers.onEnd?.();
  };
  handlers.onStart?.();

  let index = 0;
  const speakNext = () => {
    if (runId !== speechRunToken) return;
    if (index >= chunks.length) {
      activeUtteranceRef = null;
      activeCancelCallback = null;
      handlers.onEnd?.();
      return;
    }

    const utter = new SpeechSynthesisUtterance(chunks[index]);
    index += 1;
    utter.lang = voice?.lang || SPEECH_LOCALE[lang];
    if (voice) utter.voice = voice;
    utter.rate = 0.96;
    utter.pitch = 1.0;

    utter.onend = () => {
      if (runId !== speechRunToken) return;
      speakNext();
    };
    utter.onerror = (event) => {
      if (runId !== speechRunToken) return;
      const errCode = (event as SpeechSynthesisErrorEvent).error;
      if (errCode === "canceled" || errCode === "interrupted") return;
      activeUtteranceRef = null;
      activeCancelCallback = null;
      handlers.onError?.(
        "Voice playback failed in this browser — please follow the text directions."
      );
    };

    activeUtteranceRef = utter;
    try {
      window.speechSynthesis.speak(utter);
      if (window.speechSynthesis.paused) {
        window.speechSynthesis.resume();
      }
    } catch {
      activeUtteranceRef = null;
      activeCancelCallback = null;
      handlers.onError?.("Voice synthesis could not start — read the text reply instead.");
    }
  };

  speakNext();
}

export function VoiceMicButton({
  lang,
  onTranscript,
  onInterim,
  onListeningChange,
  onStatusMessage,
}: {
  lang: Language;
  onTranscript: (text: string) => void;
  onInterim?: (text: string) => void;
  onListeningChange?: (listening: boolean) => void;
  onStatusMessage?: (msg: string | null) => void;
}) {
  const [listening, setListening] = useState(false);
  const recRef = useRef<SpeechRecognitionInstance | null>(null);
  const sentRef = useRef(false);
  const latestBufferRef = useRef("");
  const onTranscriptRef = useRef(onTranscript);
  const onInterimRef = useRef(onInterim);
  const onListeningChangeRef = useRef(onListeningChange);
  const onStatusRef = useRef(onStatusMessage);

  useEffect(() => {
    onTranscriptRef.current = onTranscript;
    onInterimRef.current = onInterim;
    onListeningChangeRef.current = onListeningChange;
    onStatusRef.current = onStatusMessage;
  }, [onTranscript, onInterim, onListeningChange, onStatusMessage]);

  useEffect(() => {
    return () => {
      try {
        recRef.current?.abort();
      } catch {
        // Ignore abort errors
      }
      recRef.current = null;
    };
  }, []);

  const getRecognitionCtor = () => {
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    return win.SpeechRecognition || win.webkitSpeechRecognition || null;
  };

  const setListeningState = (next: boolean) => {
    setListening(next);
    onListeningChangeRef.current?.(next);
  };

  const handleToggle = () => {
    const isLocalhost =
      window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
    if (!window.isSecureContext && !isLocalhost) {
      onStatusRef.current?.(
        "Microphone requires HTTPS or localhost — type your question in the box instead."
      );
      return;
    }

    const Ctor = getRecognitionCtor();
    if (!Ctor) {
      onStatusRef.current?.(
        "Voice input is unsupported in this browser (try Chrome or Edge) — type your question below."
      );
      return;
    }

    if (listening && recRef.current) {
      try {
        recRef.current.stop();
      } catch {
        setListeningState(false);
      }
      return;
    }

    // Stop any active TTS so mic does not transcribe the chatbot speaking
    stopAllSpeech();
    sentRef.current = false;
    latestBufferRef.current = "";
    onStatusRef.current?.("Listening... speak now.");

    try {
      const rec = new Ctor();
      recRef.current = rec;
      rec.lang = SPEECH_LOCALE[lang];
      rec.continuous = false;
      rec.interimResults = true;
      rec.maxAlternatives = 1;

      rec.onstart = () => {
        setListeningState(true);
      };

      rec.onresult = (event) => {
        let finalText = "";
        let interimText = "";
        for (let i = 0; i < event.results.length; i += 1) {
          const result = event.results[i];
          const text = result?.[0]?.transcript || "";
          if (result.isFinal) finalText += `${text} `;
          else interimText += `${text} `;
        }

        const cleanedFinal = finalText.trim();
        const cleanedInterim = interimText.trim();
        latestBufferRef.current = (cleanedFinal || cleanedInterim).trim();

        if (cleanedInterim) {
          onInterimRef.current?.(latestBufferRef.current);
          onStatusRef.current?.(`Hearing: "${latestBufferRef.current}"`);
        }

        if (cleanedFinal && !sentRef.current) {
          sentRef.current = true;
          onInterimRef.current?.(cleanedFinal);
          onStatusRef.current?.(null);
          onTranscriptRef.current(cleanedFinal);
        }
      };

      rec.onerror = (event) => {
        const code = event?.error || "unknown";
        setListeningState(false);
        if (code === "aborted") {
          onStatusRef.current?.(null);
          return;
        }
        const messages: Record<string, string> = {
          "no-speech": "No speech detected — tap the mic and speak clearly near your microphone.",
          "audio-capture": "No microphone found — check your mic device or type your query below.",
          "not-allowed":
            "Microphone permission denied — allow mic access in the browser address bar, or type below.",
          "service-not-allowed":
            "Browser speech service is blocked — use text input or try Chrome/Edge.",
          network:
            "Speech recognition needs an active internet connection — type your question below instead.",
        };
        onStatusRef.current?.(
          messages[code] || `Voice input error (${code}) — type your question in the box instead.`
        );
      };

      rec.onend = () => {
        setListeningState(false);
        recRef.current = null;
        // If recognition ended naturally with buffered speech not yet marked final, send once.
        if (!sentRef.current && latestBufferRef.current) {
          sentRef.current = true;
          onStatusRef.current?.(null);
          onTranscriptRef.current(latestBufferRef.current);
        } else if (!sentRef.current && latestBufferRef.current === "") {
          // Leave any error notice visible; clear plain "Listening..."
          onStatusRef.current?.(null);
        }
      };

      rec.start();
    } catch {
      setListeningState(false);
      onStatusRef.current?.("Voice recognition could not start — use text input fallback.");
    }
  };

  return (
    <button
      type="button"
      onClick={handleToggle}
      aria-label={listening ? "Stop listening" : "Speak your query"}
      aria-pressed={listening}
      title={listening ? "Listening... click to stop" : "Speak query (EN / తెలుగు / हिंदी)"}
      className={`inline-flex shrink-0 items-center justify-center rounded-xl border p-2 transition ${
        listening
          ? "border-rose-500 bg-rose-50 text-rose-600 animate-pulse"
          : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
      }`}
    >
      {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
    </button>
  );
}

export function SpeakDirectionsButton({
  text,
  lang,
  label = "Speak",
}: {
  text: string;
  lang: Language;
  label?: string;
}) {
  const [speaking, setSpeaking] = useState(false);
  const [fallbackNotice, setFallbackNotice] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      if (activeUtteranceRef && speaking) {
        stopAllSpeech();
      }
    };
  }, [speaking]);

  const toggleSpeak = () => {
    if (speaking) {
      stopAllSpeech();
      setSpeaking(false);
      return;
    }
    setFallbackNotice(null);
    void speakText(text, lang, {
      onStart: () => setSpeaking(true),
      onEnd: () => setSpeaking(false),
      onNotice: (msg) => setFallbackNotice(msg),
      onError: (msg) => {
        setSpeaking(false);
        setFallbackNotice(msg);
      },
    });
  };

  return (
    <div className="inline-flex flex-col items-end">
      <button
        type="button"
        onClick={toggleSpeak}
        className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
          speaking
            ? "border-indigo-500 bg-indigo-50 text-indigo-700"
            : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
        }`}
      >
        {speaking ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
        <span>{speaking ? "Stop Audio" : label}</span>
      </button>
      {fallbackNotice && (
        <span className="mt-1 max-w-[220px] text-right text-[10px] text-amber-700">
          {fallbackNotice}
        </span>
      )}
    </div>
  );
}
