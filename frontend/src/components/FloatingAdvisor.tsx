import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  ArrowUp,
  Bot,
  ExternalLink,
  MessageSquareText,
  Plus,
  Sparkles,
  UserRound,
  X,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import { ApiError, formatDateTime, http } from "../api";
import type { ChatCitation, ChatResponse } from "../types";

interface FloatingMessage {
  role: "user" | "assistant";
  content: string;
  citations?: ChatCitation[];
  created_at?: string;
}

const GENERAL_TOPICS = /portfolio|holding|scheme|fixed deposit|mutual fund|nifty|sensex|market/i;

export default function FloatingAdvisor() {
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<FloatingMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [provider, setProvider] = useState("deterministic");
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const stockMatch = location.pathname.match(/^\/stock\/([^/]+)/);
  const symbol = stockMatch ? decodeURIComponent(stockMatch[1]).toUpperCase() : null;
  const exchange = new URLSearchParams(location.search).get("exchange") || "NSE";
  const isFullChat = location.pathname === "/chat";

  const suggestions = useMemo(() => {
    if (symbol) {
      return [
        `Give me a guidance summary for ${symbol}.`,
        `What are the biggest risks in ${symbol}?`,
        `Which recent news about ${symbol} needs review?`,
        `Is ${symbol} suitable for my risk profile?`,
      ];
    }
    return [
      "Review my portfolio risk and tell me what needs attention.",
      "Which holdings have negative news that I should verify?",
      "Compare my portfolio return with the NIFTY 50.",
      "Which investment schemes fit my profile?",
    ];
  }, [symbol]);

  useEffect(() => {
    if (!open) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", handleKey);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 120);
    return () => {
      window.removeEventListener("keydown", handleKey);
      window.clearTimeout(timer);
    };
  }, [open]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  function newThread() {
    setMessages([]);
    setConversationId(null);
    setError(null);
    setInput("");
    setProvider("deterministic");
    inputRef.current?.focus();
  }

  async function send(question: string) {
    const trimmed = question.trim();
    if (!trimmed || busy) return;
    setError(null);
    setInput("");
    setBusy(true);
    setMessages((current) => [...current, { role: "user", content: trimmed }]);
    const contextual =
      symbol && !trimmed.toUpperCase().includes(symbol) && !GENERAL_TOPICS.test(trimmed)
        ? `Context: current stock ${symbol} (${exchange}). User question: ${trimmed}`
        : trimmed;
    try {
      const response = await http.post<ChatResponse>("/api/chat", {
        message: contextual,
        conversation_id: conversationId,
      });
      setConversationId(response.conversation_id);
      setProvider(response.llm_provider);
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
      setError(err instanceof ApiError ? err.message : "The advisory request failed.");
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          content: "I could not complete that retrieval, so no answer has been invented. Please retry.",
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

  if (isFullChat) return null;

  return (
    <>
      {open ? (
        <section className="floating-advisor" role="dialog" aria-label="InvestWise quick advisory chat">
          <header className="floating-head">
            <div className="floating-identity">
              <div className="floating-bot-icon"><Bot size={17} /></div>
              <div>
                <strong>Ask InvestWise</strong>
                <span>Grounded stock &amp; portfolio guidance</span>
              </div>
            </div>
            <div className="floating-head-actions">
              <button className="icon-button" onClick={newThread} title="New conversation" aria-label="New conversation">
                <Plus size={16} />
              </button>
              <Link className="icon-button" to="/chat" title="Open full advisory chat" onClick={() => setOpen(false)}>
                <ExternalLink size={15} />
              </Link>
              <button className="icon-button" onClick={() => setOpen(false)} title="Close" aria-label="Close chat">
                <X size={17} />
              </button>
            </div>
          </header>

          {symbol ? (
            <div className="floating-context">
              <span className="badge tone-blue">Context: {symbol} · {exchange}</span>
              <span>Follow-up questions will focus on this stock unless you ask about the portfolio.</span>
            </div>
          ) : (
            <div className="floating-context">
              <span className="badge tone-slate">Portfolio-aware assistant</span>
              <span>It retrieves only your own holdings, risk profile, labelled data, news and cached reports.</span>
            </div>
          )}

          <div className="floating-window">
            {messages.length === 0 ? (
              <div className="floating-intro">
                <div className="floating-intro-icon"><Sparkles size={20} /></div>
                <strong>{symbol ? `Quick guidance on ${symbol}` : "How can I help?"}</strong>
                <p>
                  {symbol
                    ? `Ask about ${symbol}'s fundamentals, valuation, risks, news, annual report or fit with your risk profile.`
                    : "Ask about your portfolio, a stock, news, schemes or an annual report. Every factual claim is grounded in retrieved tools."}
                </p>
                <div className="floating-suggestions">
                  {suggestions.map((suggestion) => (
                    <button key={suggestion} onClick={() => send(suggestion)} disabled={busy}>
                      {suggestion}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((message, index) => (
                <div className={`floating-message ${message.role}`} key={`${message.role}-${index}`}>
                  <div className="floating-avatar">
                    {message.role === "assistant" ? <Bot size={14} /> : <UserRound size={14} />}
                  </div>
                  <div className="floating-bubble">
                    {message.role === "assistant" ? (
                      <div className="markdown compact-markdown">
                        <ReactMarkdown>{message.content}</ReactMarkdown>
                      </div>
                    ) : (
                      <p>{message.content}</p>
                    )}
                    {message.citations?.length ? (
                      <details className="citations">
                        <summary>{message.citations.length} sources</summary>
                        <ul>
                          {message.citations.slice(0, 10).map((citation, citationIndex) => (
                            <li key={`${citation.label}-${citationIndex}`}>
                              <strong>{citation.label}</strong>
                              <span>{citation.source} · {citation.period || "period not stated"}</span>
                              {citation.url ? (
                                <a href={citation.url} target="_blank" rel="noreferrer">
                                  Open <ExternalLink size={10} />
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
              ))
            )}
            {busy ? (
              <div className="floating-message assistant">
                <div className="floating-avatar"><Bot size={14} /></div>
                <div className="floating-bubble typing">
                  <span /><span /><span />
                  <small>Checking your data and sources…</small>
                </div>
              </div>
            ) : null}
            <div ref={bottomRef} />
          </div>

          {error ? <div className="floating-error">{error}</div> : null}

          {messages.length > 0 ? (
            <div className="floating-suggestion-row">
              {suggestions.slice(0, 2).map((suggestion) => (
                <button key={suggestion} onClick={() => send(suggestion)} disabled={busy}>
                  {suggestion}
                </button>
              ))}
            </div>
          ) : null}

          <form className="floating-composer" onSubmit={submit}>
            <textarea
              ref={inputRef}
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(input);
                }
              }}
              placeholder={symbol ? `Ask about ${symbol} or your portfolio…` : "Ask about a stock or your portfolio…"}
              rows={2}
              maxLength={4000}
            />
            <button className="send-button" type="submit" disabled={busy || !input.trim()} aria-label="Send">
              <ArrowUp size={17} />
            </button>
          </form>
          <footer className="floating-footer">
            <span>{provider} · tool-grounded</span>
            <span>Research only · no trades · no guaranteed returns</span>
          </footer>
        </section>
      ) : null}

      <button
        className={`floating-advisor-fab ${open ? "open" : ""}`}
        onClick={() => setOpen((value) => !value)}
        aria-label={open ? "Close InvestWise guidance" : "Ask InvestWise about this stock"}
        title={open ? "Close guidance" : "Ask InvestWise"}
      >
        <span className="fab-glow" />
        {open ? <X size={21} /> : <MessageSquareText size={22} />}
        {!open ? <span className="fab-label">Ask AI</span> : null}
      </button>
    </>
  );
}
