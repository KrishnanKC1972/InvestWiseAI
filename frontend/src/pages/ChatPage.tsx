import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowUp,
  Bot,
  ExternalLink,
  MessageSquarePlus,
  ShieldCheck,
  Sparkles,
  UserRound,
  Wrench,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import { ApiError, formatDateTime, http } from "../api";
import { ErrorBanner, Loading } from "../components/ui";
import type { ChatCitation, ChatMessage, ChatResponse } from "../types";

const SUGGESTIONS = [
  "Give me a risk review of my portfolio and tell me what needs action.",
  "Which negative news items should I verify first? Cite the sources.",
  "Compare my portfolio return with the NIFTY 50 and explain the caveat.",
  "Which investment schemes fit my risk profile and horizon?",
  "Summarise TCS fundamentals, valuation and annual-report evidence.",
];

const WELCOME: ChatMessage = {
  role: "assistant",
  content:
    "I'm your **grounded portfolio research assistant**. I can retrieve your holdings, labelled market data, fundamentals, news and cached annual-report passages — then explain the evidence, risks and limitations.\n\nI cannot execute trades, guarantee returns, or invent missing data. Ask me about your portfolio, a specific stock, news, schemes or an annual report.",
};

export default function ChatPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([WELCOME]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [provider, setProvider] = useState("deterministic");
  const [specialists, setSpecialists] = useState<string[]>([]);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    async function loadLatest() {
      try {
        const list = await http.get<{ conversations: { conversation_id: string }[] }>("/api/chat/conversations");
        if (!active || !list.conversations.length) return;
        const latest = list.conversations[0].conversation_id;
        const history = await http.get<{ messages: ChatMessage[] }>(`/api/chat/history?conversation_id=${latest}`);
        if (!active) return;
        setConversationId(latest);
        setMessages(history.messages.length ? history.messages : [WELCOME]);
      } catch {
        // A missing history is not an application error; start a fresh thread.
      } finally {
        if (active) setLoadingHistory(false);
      }
    }
    void loadLatest();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  function newChat() {
    setConversationId(null);
    setMessages([WELCOME]);
    setError(null);
    setProvider("deterministic");
    setSpecialists([]);
  }

  async function send(question: string) {
    const trimmed = question.trim();
    if (!trimmed || busy) return;
    setError(null);
    setInput("");
    setBusy(true);
    const userMessage: ChatMessage = { role: "user", content: trimmed };
    setMessages((current) => [...current, userMessage]);
    try {
      const response = await http.post<ChatResponse>("/api/chat", {
        message: trimmed,
        conversation_id: conversationId,
      });
      setConversationId(response.conversation_id);
      setProvider(response.llm_provider);
      setSpecialists(response.specialists || []);
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          content: response.answer,
          citations: response.citations,
          created_at: new Date().toISOString(),
        },
      ]);
      if (response.errors.length) {
        setError(`Some retrieval steps failed: ${response.errors.join(" · ")}`);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The advisory workflow failed.");
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          content: "I could not complete that retrieval. No answer has been invented. Please retry or check the data providers.",
        },
      ]);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void send(input);
  }

  return (
    <div className="chat-shell">
      <section className="chat-main">
        <div className="chat-top">
          <div>
            <span className="eyebrow">LangGraph advisory workflow</span>
            <h2>Evidence first. Answers second.</h2>
          </div>
          <div className="chat-top-actions">
            <span className="badge tone-slate"><Wrench size={12} /> {provider}</span>
            {specialists.length ? (
              <span className="badge tone-blue" title="Specialist agent roles routed for the last question">
                <Sparkles size={12} /> {specialists.join(" · ")}
              </span>
            ) : null}
            <button className="button ghost small" onClick={newChat}>
              <MessageSquarePlus size={15} /> New chat
            </button>
          </div>
        </div>

        {loadingHistory ? (
          <Loading label="Restoring your latest conversation…" />
        ) : (
          <div className="chat-window">
            {messages.map((message, index) => (
              <div className={`chat-message ${message.role}`} key={`${message.role}-${index}`}>
                <div className="chat-avatar">
                  {message.role === "assistant" ? <Bot size={17} /> : <UserRound size={17} />}
                </div>
                <div className="chat-bubble">
                  {message.role === "assistant" ? (
                    <div className="markdown">
                      <ReactMarkdown>{message.content}</ReactMarkdown>
                    </div>
                  ) : (
                    <p>{message.content}</p>
                  )}
                  {message.citations?.length ? (
                    <details className="citations">
                      <summary>{message.citations.length} citations</summary>
                      <ul>
                        {message.citations.map((citation, citationIndex) => (
                          <li key={`${citation.label}-${citationIndex}`}>
                            <strong>{citation.label}</strong>
                            <span>{citation.source} · {citation.period || "period not stated"} · {citation.data_type || "source"}</span>
                            {citation.url ? (
                              <a href={citation.url} target="_blank" rel="noreferrer">
                                Open <ExternalLink size={11} />
                              </a>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    </details>
                  ) : null}
                  {message.created_at ? <small>{formatDateTime(message.created_at)}</small> : null}
                </div>
              </div>
            ))}
            {busy ? (
              <div className="chat-message assistant">
                <div className="chat-avatar"><Bot size={17} /></div>
                <div className="chat-bubble typing">
                  <span /><span /><span />
                  <small>Retrieving tools and checking sources…</small>
                </div>
              </div>
            ) : null}
            <div ref={bottomRef} />
          </div>
        )}

        <ErrorBanner message={error} />

        <form className="chat-composer" onSubmit={submit}>
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void send(input);
              }
            }}
            placeholder="Ask about your portfolio, a stock, news, schemes or an annual report…"
            rows={2}
            maxLength={4000}
          />
          <button className="send-button" type="submit" disabled={busy || !input.trim()} aria-label="Send question">
            <ArrowUp size={19} />
          </button>
        </form>
        <p className="chat-hint">
          <ShieldCheck size={13} /> Answers are tool-grounded. The LLM never supplies missing prices or facts.
        </p>
      </section>

      <aside className="chat-aside">
        <div className="panel">
          <h3><Sparkles size={16} /> Suggested questions</h3>
          <div className="suggestion-list">
            {SUGGESTIONS.map((suggestion) => (
              <button key={suggestion} onClick={() => send(suggestion)} disabled={busy}>
                {suggestion}
              </button>
            ))}
          </div>
        </div>
        <div className="panel aside-note">
          <h3>What the agent can access</h3>
          <ul className="tight-list">
            <li>Your own holdings and profile only</li>
            <li>Labelled quotes and history</li>
            <li>Fundamentals with period and source</li>
            <li>Deduplicated news headlines</li>
            <li>Your cached, hash-verified annual reports</li>
            <li>Scheme suitability analysis</li>
          </ul>
          <div className="alert alert-warn">
            No trade execution. No guaranteed returns. Research classifications are not personalised advice.
          </div>
        </div>
      </aside>
    </div>
  );
}
