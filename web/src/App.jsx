import { useEffect, useRef, useState } from "react";
import { Streamdown } from "streamdown";
import "streamdown/styles.css";

const GREETING =
  "Ask me about the weather, exchange rates, driving times, or places to visit in Georgia.";

const SUGGESTIONS = [
  "What's the weather in Tbilisi?",
  "How much is 100 USD in GEL?",
  "How long is the drive from Tbilisi to Kazbegi?",
  "What should I see in Sighnaghi?",
];

let nextId = 0;

function errorText(data) {
  if (typeof data?.detail === "string") return data.detail;
  if (Array.isArray(data?.detail)) {
    return data.detail.map((item) => item.msg).filter(Boolean).join(" ");
  }
  return "The assistant could not answer.";
}

function MessageBody({ message }) {
  if (message.role === "user") {
    return <p>{message.text}</p>;
  }
  return (
    <>
      {message.toolCalls?.length > 0 && (
        <ul className="tool-calls" aria-label="Tool calls">
          {message.toolCalls.map((call, index) => (
            <li key={`${call}-${index}`}>{call}</li>
          ))}
        </ul>
      )}
      {message.error ? (
        <p>{message.text}</p>
      ) : message.streaming && !message.text ? (
        <p className="pending-line">Looking that up…</p>
      ) : (
        <Streamdown
          className="markdown"
          mode={message.streaming ? "streaming" : "static"}
          isAnimating={Boolean(message.streaming)}
          animated
        >
          {message.text}
        </Streamdown>
      )}
    </>
  );
}

export default function App() {
  const [messages, setMessages] = useState([
    { id: nextId++, role: "assistant", text: GREETING },
  ]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [apiDown, setApiDown] = useState(false);
  const threadRef = useRef(null);
  const sessionRef = useRef(null);
  const stickRef = useRef(true);
  const lastScrollTop = useRef(0);
  const programmatic = useRef(0);
  const [pinned, setPinned] = useState(true);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    fetch("/health")
      .then((response) => setApiDown(!response.ok))
      .catch(() => setApiDown(true));
  }, []);

  function scrollToLatest(behavior) {
    const thread = threadRef.current;
    if (!thread) return;
    const token = programmatic.current + 1;
    programmatic.current = token;
    thread.scrollTo({ top: thread.scrollHeight, behavior });
    const settle = () => {
      if (programmatic.current !== token) return;
      const current = threadRef.current;
      if (!current || !stickRef.current) {
        programmatic.current = 0;
        return;
      }
      const nearBottom = current.scrollHeight - current.scrollTop - current.clientHeight < 72;
      if (!nearBottom) {
        requestAnimationFrame(settle);
        return;
      }
      programmatic.current = 0;
      lastScrollTop.current = current.scrollTop;
    };
    requestAnimationFrame(settle);
  }

  function unpin() {
    stickRef.current = false;
    programmatic.current = 0;
    setPinned(false);
  }

  function onThreadScroll() {
    const thread = threadRef.current;
    if (!thread) return;
    const top = thread.scrollTop;
    if (thread.scrollHeight - thread.clientHeight <= 8) {
      stickRef.current = true;
      lastScrollTop.current = top;
      setPinned(true);
      setScrolled(false);
      return;
    }
    const nearBottom = thread.scrollHeight - top - thread.clientHeight < 72;
    if (programmatic.current) {
      lastScrollTop.current = top;
      setScrolled(top > 12);
      setPinned(stickRef.current && nearBottom);
      return;
    }
    const goingUp = top < lastScrollTop.current - 4;
    lastScrollTop.current = top;
    if (goingUp) stickRef.current = false;
    else if (nearBottom) stickRef.current = true;
    setPinned(stickRef.current && nearBottom);
    setScrolled(top > 12);
  }

  function onWheel(event) {
    if (event.deltaY < 0) unpin();
  }

  useEffect(() => {
    const thread = threadRef.current;
    if (thread && thread.scrollHeight - thread.clientHeight <= 8) {
      stickRef.current = true;
      setPinned(true);
      setScrolled(false);
      return;
    }
    if (!stickRef.current) return;
    const streaming = messages.some((message) => message.streaming && message.text);
    scrollToLatest(streaming ? "auto" : "smooth");
  }, [messages]);

  useEffect(() => {
    const thread = threadRef.current;
    if (!thread) return undefined;
    const observer = new ResizeObserver(() => onThreadScroll());
    observer.observe(thread);
    return () => observer.disconnect();
  }, []);

  function updateMessage(id, patch) {
    setMessages((current) =>
      current.map((item) => (item.id === id ? { ...item, ...patch(item) } : item)),
    );
  }

  function reset() {
    if (busy) return;
    sessionRef.current = null;
    setMessages([{ id: nextId++, role: "assistant", text: GREETING }]);
    setInput("");
  }

  async function readStream(response, assistantId) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\n\n");
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        const line = frame.split("\n").find((item) => item.startsWith("data:"));
        if (!line) continue;
        const event = JSON.parse(line.slice(5).trim());
        if (event.type === "session") {
          sessionRef.current = event.session_id;
        } else if (event.type === "delta") {
          updateMessage(assistantId, (item) => ({ text: item.text + event.text }));
        } else if (event.type === "tool_call") {
          updateMessage(assistantId, (item) => ({
            toolCalls: [...(item.toolCalls ?? []), event.text],
          }));
        } else if (event.type === "error") {
          updateMessage(assistantId, (item) =>
            item.text
              ? { text: `${item.text}\n\n${event.detail}`, streaming: false }
              : { text: event.detail, streaming: false, error: true },
          );
        } else if (event.type === "done") {
          updateMessage(assistantId, () => ({ streaming: false }));
        }
      }
    }
    updateMessage(assistantId, (item) => ({ streaming: false }));
  }

  async function send(text) {
    const message = text.trim();
    if (!message || busy) return;
    stickRef.current = true;
    setPinned(true);
    const assistantId = nextId++;
    setInput("");
    setMessages((current) => [
      ...current,
      { id: nextId++, role: "user", text: message },
      { id: assistantId, role: "assistant", text: "", toolCalls: [], streaming: true },
    ]);
    setBusy(true);
    try {
      const response = await fetch("/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ message, session_id: sessionRef.current }),
      });
      const type = response.headers.get("content-type") ?? "";
      if (!response.ok || !type.includes("text/event-stream")) {
        const data = await response.json().catch(() => ({}));
        throw new Error(errorText(data));
      }
      await readStream(response, assistantId);
    } catch (error) {
      const detail = error instanceof TypeError ? "The API is not running." : error.message;
      updateMessage(assistantId, (item) =>
        item.text && !item.error
          ? { text: item.text, streaming: false }
          : { text: detail, streaming: false, error: true },
      );
    } finally {
      setBusy(false);
    }
  }

  const showSuggestions = messages.length === 1 && !busy;

  return (
    <main className="app">
      <header className="top">
        <h1>
          Mogzauri <span lang="ka">მოგზაური</span>
        </h1>
        <button type="button" onClick={reset} disabled={busy}>
          New chat
        </button>
      </header>

      {apiDown && (
        <p className="banner" role="status">
          The API is not reachable. Start it with <code>uv run mogzauri</code>.
        </p>
      )}

      <div className={`thread-wrap${scrolled ? " scrolled" : ""}`}>
        <section
          className="thread"
          ref={threadRef}
          onScroll={onThreadScroll}
          onWheel={onWheel}
          aria-live="polite"
        >
          {messages.map((message) => (
            <article
              key={message.id}
              className={`bubble ${message.role}${message.error ? " error" : ""}`}
            >
              <MessageBody message={message} />
            </article>
          ))}
        </section>
        {!pinned && (
          <button
            type="button"
            className="latest"
            onClick={() => {
              stickRef.current = true;
              scrollToLatest("smooth");
            }}
          >
            Latest
          </button>
        )}
      </div>

      {showSuggestions && (
        <div className="suggestions">
          <span>Try</span>
          {SUGGESTIONS.map((prompt) => (
            <button key={prompt} type="button" onClick={() => send(prompt)}>
              {prompt}
            </button>
          ))}
        </div>
      )}

      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          send(input);
        }}
      >
        <label className="sr" htmlFor="message">
          Message
        </label>
        <textarea
          id="message"
          rows={2}
          value={input}
          placeholder="Ask about a trip in Georgia"
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              send(input);
            }
          }}
        />
        <button type="submit" disabled={busy || !input.trim()}>
          Send
        </button>
      </form>
    </main>
  );
}
