// src/hooks/useChatbot.js
import { useEffect, useRef, useState } from "react";

const BOT_AVATAR = "🤖";
const USER_AVATAR = "🧑";

export const API_BASE = "http://localhost:8000";

const SESSION_STORAGE_KEY = "session_id";
export let SESSION_ID = (() => localStorage.getItem(SESSION_STORAGE_KEY) || "default-session")();

export function newSessionId() {
  return (crypto?.randomUUID?.() ||
    `session-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`);
}

export function getSessionId() {
  return localStorage.getItem(SESSION_STORAGE_KEY) || "default-session";
}

export function setSessionId(id) {
  localStorage.setItem(SESSION_STORAGE_KEY, id);
  // broadcast so any component (and the hook) can react
  SESSION_ID = id; // keep exported var in sync
  // broadcast so any component (and the hook) can react
  window.dispatchEvent(new CustomEvent("session:changed", { detail: id }));
}

// Map /chat/all_chat items[] to UI messages
function mapItemsToMessages(items) {
  const out = [];
  const arr = Array.isArray(items) ? items : [];
  for (const it of arr) {
    const when = Date.parse(it?.ts || "") || Date.now();
    if (typeof it?.human === "string" && it.human.trim()) {
      out.push({
        id: `hist-u-${when}-${Math.random().toString(36).slice(2, 6)}`,
        role: "user",
        avatar: USER_AVATAR,
        content: it.human,
        ts: when,
      });
    }
    // ASSISTANT: show only `reply` (ignore `ai`)
   if (typeof it?.reply === "string" && it.reply.trim()) {
      out.push({
        id: `hist-a-${when}-${Math.random().toString(36).slice(2, 6)}`,
        role: "assistant",
        avatar: BOT_AVATAR,
        content: it.reply,
        agentName: "",  // unknown from history; safe default
        ts: when,
      });
    }
  }
  // Ensure chronological order just in case
  out.sort((a, b) => (a.ts || 0) - (b.ts || 0));
  return out;
}

export function useChatbot() {
  const [messages, setMessages] = useState([]);
  const [isTyping, setIsTyping] = useState(false);
  const [input, setInput] = useState("");
  const [agentsLog, setAgentsLog] = useState([]);
  const [sessionId, setSessionIdState] = useState(getSessionId());

  // keep hook in sync if someone changes the session globally
  useEffect(() => {
    const onChange = (e) => setSessionIdState(e?.detail || getSessionId());
    window.addEventListener("session:changed", onChange);
    return () => window.removeEventListener("session:changed", onChange);
  }, []);

   // Hydrate messages when a session is selected from history
  useEffect(() => {
    const onHydrate = (e) => {
      const payload = e?.detail || {};
      if (payload?.session_id) {
        setSessionId(payload.session_id);     // sync global + broadcast
        setSessionIdState(payload.session_id);
      }
      const nextMsgs = mapItemsToMessages(payload?.items || []);
      setMessages(nextMsgs);                  // replace with session messages
    };
    window.addEventListener("history:load", onHydrate);
    return () => window.removeEventListener("history:load", onHydrate);
  }, []);

  const [itineraryReady, setItineraryReady] = useState(false);

  const idRef = useRef(1);
  const listEndRef = useRef(null);
  const abortRef = useRef(null);            // for streaming cancel

  // --- Streaming throttle controls (slowed down) ---
  const STREAM_MS = 140;                     // was 70 — slower tick
  const CHARS_PER_TICK = 2;                  // was 3 — fewer chars per tick
  const START_DELAY_MS = 250;                // small delay before the first ticks
  const streamBufRef = useRef("");           // accumulated raw chunks from the network
  const pumpTimerRef = useRef(null);         // interval for UI reveal
  const startDelayTimerRef = useRef(null);   // initial delay timer
  const streamDoneRef = useRef(false);       // network stream finished
  const streamBotIdRef = useRef(null);       // which message we are filling

  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isTyping]);

  const clearPumps = () => {
    if (pumpTimerRef.current) {
      clearInterval(pumpTimerRef.current);
      pumpTimerRef.current = null;
    }
    if (startDelayTimerRef.current) {
      clearTimeout(startDelayTimerRef.current);
      startDelayTimerRef.current = null;
    }
  };

  const stop = () => {
    try { abortRef.current?.abort?.(); } catch { }
    clearPumps();
  };

  const send = async (text) => {
    const trimmed = (text ?? input).trim();
    if (!trimmed || isTyping) return;

    // Reset readiness at the start of a new user turn
    setItineraryReady(false);

    const userMsg = {
      id: `m${idRef.current++}`,
      role: "user",
      avatar: USER_AVATAR,
      content: trimmed,
      ts: Date.now(),
    };
    setMessages((m) => [...m, userMsg]);
    setInput("");
    setIsTyping(true);

    const botId = `m${idRef.current++}`;
    // Create an empty assistant placeholder now so we can stream into it
    const botMsgInit = {
      id: botId,
      role: "assistant",
      avatar: BOT_AVATAR,
      content: "",
      agentName: "",
      ts: Date.now(),
    };
    setMessages((m) => [...m, botMsgInit]);

    streamBotIdRef.current = botId;
    streamBufRef.current = "";
    streamDoneRef.current = false;

    const ctrl = new AbortController();
    abortRef.current = ctrl;

    try {
      const res = await fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          input: trimmed,
          session_id: sessionId,
        }),
        signal: ctrl.signal,
      });

      if (!res.ok) {
        let errText = `Server error (${res.status})`;
        try {
          const err = await res.json();
          if (err?.detail) errText = err.detail;
        } catch { }
        throw new Error(errText);
      }

      const contentType = res.headers.get("content-type") || "";
      const canStream =
        res.body &&
        typeof res.body.getReader === "function" &&
        !contentType.includes("application/json");

      if (canStream) {
        // --- STREAM TEXT CHUNKS ---
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let done = false;

        // Kick off a UI pump that reveals characters at a steady (slower) pace
        if (!pumpTimerRef.current) {
          // Optional initial delay before starting the pump
          startDelayTimerRef.current = setTimeout(() => {
            if (pumpTimerRef.current) return; // in case something else started it
            pumpTimerRef.current = setInterval(() => {
              const id = streamBotIdRef.current;
              if (!id) return;

              // take a small slice from the buffer
              const take = Math.min(CHARS_PER_TICK, streamBufRef.current.length);
              if (take > 0) {
                const slice = streamBufRef.current.slice(0, take);
                streamBufRef.current = streamBufRef.current.slice(take);
                setMessages((msgs) =>
                  msgs.map((m) =>
                    m.id === id ? { ...m, content: (m.content || "") + slice } : m
                  )
                );
              } else if (streamDoneRef.current) {
                // Network ended and buffer drained — stop pumping
                clearPumps();
              }
            }, STREAM_MS);
          }, START_DELAY_MS);
        }

        while (!done) {
          const result = await reader.read();
          done = result.done;
          const chunk = decoder.decode(result.value || new Uint8Array(), { stream: !done });
          if (!chunk) continue;
          // Accumulate in buffer; UI pump reveals it gradually
          streamBufRef.current += chunk;
        }
        streamDoneRef.current = true;
      } else {
        // --- FALLBACK: NON-STREAMING JSON ---
        const data = await res.json();
        const finalAnswer = data?.response ?? "I couldn't find a final answer.";
        const agentName = data?.agent_name || "";
        setMessages((msgs) =>
          msgs.map((m) => (m.id === botId ? { ...m, content: finalAnswer, agentName } : m))
        );

        // ✅ Mark itinerary as ready when all conditions are met
        const ready =
          agentName === "supervisor_agent" &&
          !!data?.destination_agent_ran &&
          !!data?.weather_agent_ran;
        if (ready) setItineraryReady(true);

        // ---- Agents Log capture (only when JSON path available) ----
        const turnStamp = Date.now();
        const entries = [];
        entries.push({
          id: `log-${turnStamp}-supervisor`,
          title: agentName || "supervisor_agent",
          type: "supervisor",
          content: finalAnswer,
          ts: turnStamp,
        });

        // destination_agent snapshot (optional; keep your existing logic)
        const sanitizeImgs = (arr) =>
          (Array.isArray(arr) ? arr : [])
            .filter((u) => typeof u === "string" && u.startsWith("http") && u.length < 300)
            .slice(0, 4);

        if (data?.destination_agent_ran && data?.destination_result) {
          try {
            const obj = typeof data.destination_result === "string"
              ? JSON.parse(data.destination_result)
              : data.destination_result;

            const items = Array.isArray(obj?.response) ? obj.response.slice(0, 6) : [];
            const destMsg = {
              id: `m${idRef.current++}`,
              role: "assistant",
              avatar: "🧭",
              content: items.length ? "Top attractions for your destination:" : String(data.destination_result),
              agentName: "destination_agent",
              destinations: items.map((it) => ({
                explanation: typeof it?.explanation === "string" ? it.explanation : "",
                img: sanitizeImgs(it?.img),
              })),
              ts: Date.now(),
            };
            setMessages((m) => [...m, destMsg]);
          } catch {
            const destMsg = {
              id: `m${idRef.current++}`,
              role: "assistant",
              avatar: "🧭",
              content: String(data.destination_result),
              agentName: "destination_agent",
              ts: Date.now(),
            };
            setMessages((m) => [...m, destMsg]);
          }
        }

        setAgentsLog((prev) => [...prev, ...entries]);
      }
    } catch (e) {
      if (e?.name === "AbortError") {
        // user pressed stop — don’t show a scary error
        setMessages((msgs) =>
          msgs.map((m) =>
            m.id === streamBotIdRef.current && (m.content ?? "") === ""
              ? { ...m, content: "⏹️ Stopped." }
              : m
          )
        );
      } else {
        const botMsg = {
          id: `m${idRef.current++}`,
          role: "assistant",
          avatar: BOT_AVATAR,
          content: `⚠️ ${e?.message || "Something went wrong."}`,
          ts: Date.now(),
        };
        setMessages((m) => [...m, botMsg]);
      }
    } finally {
      setIsTyping(false);
      abortRef.current = null;
      clearPumps();
      streamBotIdRef.current = null;
      streamBufRef.current = "";
      streamDoneRef.current = false;
    }
  };

  return {
    messages,
    isTyping,
    input,
    setInput,
    send,
    listEndRef,
    agentsLog,
    stop, // (optional) expose cancel for a Stop button later
    itineraryReady
  };
}
