"use client";

import { useEffect, useRef, useState } from "react";
import { apiGet, apiPost } from "@/lib/api/client";

type Conversation = {
  id: string;
  investigation_id: string;
  title: string;
  created_at: string;
  updated_at: string;
};

type ChatCitation = {
  citation_id: string;
  document_chunk_id: string;
  document_version_id: string;
  document_name: string;
  filename: string;
  version_number: number;
  page_number: number | null;
  rank: number;
};

type ChatMessage = {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  retrieval_query: string | null;
  created_at: string;
  citations: ChatCitation[];
};

type InvestigationChatProps = {
  investigationId: string;
};

function formatDate(value: string) {
  return new Date(value).toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function InvestigationChat({
  investigationId,
}: InvestigationChatProps) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loadingConversations, setLoadingConversations] = useState(true);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [sending, setSending] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chatMessagesRef = useRef<HTMLDivElement>(null);

  async function loadMessages(conversationId: string) {
    setLoadingMessages(true);
    setError(null);

    try {
      const data = await apiGet<ChatMessage[]>(
        `/conversations/${conversationId}/messages?limit=50`,
      );
      setMessages(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to load chat history.",
      );
      setMessages([]);
    } finally {
      setLoadingMessages(false);
    }
  }

  useEffect(() => {
    let cancelled = false;

    async function loadConversations() {
      try {
        setLoadingConversations(true);
        const data = await apiGet<Conversation[]>(
          `/investigations/${investigationId}/conversations`,
        );

        if (cancelled) return;

        setConversations(data);

        if (data.length > 0) {
          setSelectedId(data[0].id);
          const history = await apiGet<ChatMessage[]>(
            `/conversations/${data[0].id}/messages?limit=50`,
          );

          if (!cancelled) setMessages(history);
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : "Unable to load conversations.",
          );
        }
      } finally {
        if (!cancelled) setLoadingConversations(false);
      }
    }

    loadConversations();

    return () => {
      cancelled = true;
    };
  }, [investigationId]);

  useEffect(() => {
    const container = chatMessagesRef.current;
    if (container) {
      container.scrollTo({
        top: container.scrollHeight,
        behavior: "smooth",
      });
    }
  }, [messages, sending]);

  async function selectConversation(conversationId: string) {
    if (conversationId === selectedId) return;

    setSelectedId(conversationId);
    setMessages([]);
    await loadMessages(conversationId);
  }

  async function createConversation() {
    try {
      setCreating(true);
      setError(null);

      const conversation = await apiPost<
        Conversation,
        { title: string }
      >(`/investigations/${investigationId}/conversations`, {
        title: "New conversation",
      });

      setConversations((current) => [conversation, ...current]);
      setSelectedId(conversation.id);
      setMessages([]);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to create conversation.",
      );
    } finally {
      setCreating(false);
    }
  }

  async function sendMessage() {
    const content = input.trim();
    if (!content || !selectedId || sending) return;

    const conversationId = selectedId;
    const optimisticMessage: ChatMessage = {
      id: `pending-${Date.now()}`,
      conversation_id: conversationId,
      role: "user",
      content,
      retrieval_query: null,
      created_at: new Date().toISOString(),
      citations: [],
    };

    setInput("");
    setError(null);
    setMessages((current) => [...current, optimisticMessage]);
    setSending(true);

    try {
      const response = await apiPost<ChatMessage, { content: string }>(
        `/conversations/${conversationId}/messages`,
        { content },
      );

      if (selectedId === conversationId) {
        // Keep the optimistic user message visible.
        // The POST endpoint returns only the assistant message.
        setMessages((current) => [...current, response]);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to send your message.",
      );

      // The backend persists the user message before generating the answer.
      // Reload history so a failed generation does not hide that message.
      try {
        const history = await apiGet<ChatMessage[]>(
          `/conversations/${conversationId}/messages?limit=50`,
        );
        if (selectedId === conversationId) setMessages(history);
      } catch {
        // Keep the current UI if history cannot be reloaded.
      }
    } finally {
      setSending(false);
    }
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void sendMessage();
    }
  }

  return (
    <section className="panel investigation-chat">
      <div className="panel-header">
        <div>
          <p className="eyebrow">AI assistant</p>
          <h2>Investigation chat</h2>
          <p>Ask questions grounded in this investigation&apos;s evidence.</p>
        </div>
        <span className="chat-grounding-label">Evidence-grounded</span>
      </div>

      <div className="chat-layout">
        <aside className="chat-conversations">
          <button
            type="button"
            className="primary-button chat-new-button"
            onClick={createConversation}
            disabled={creating}
          >
            {creating ? "Creating..." : "+ New conversation"}
          </button>

          <div className="chat-conversation-list">
            {loadingConversations ? (
              <p className="chat-muted">Loading conversations...</p>
            ) : conversations.length === 0 ? (
              <p className="chat-muted">No conversations yet.</p>
            ) : (
              conversations.map((conversation) => (
                <button
                  type="button"
                  key={conversation.id}
                  className={`chat-conversation-item ${
                    selectedId === conversation.id ? "active" : ""
                  }`}
                  onClick={() => selectConversation(conversation.id)}
                >
                  <span className="chat-conversation-title">
                    {conversation.title}
                  </span>
                  <span className="chat-conversation-date">
                    {formatDate(conversation.updated_at)}
                  </span>
                </button>
              ))
            )}
          </div>
        </aside>

        <div className="chat-main">
          <div className="chat-messages" ref={chatMessagesRef}>
            {!selectedId && !loadingConversations ? (
              <div className="chat-empty">
                <div className="chat-empty-icon">✦</div>
                <h3>Start an investigation conversation</h3>
                <p>
                  Ask about evidence, timelines, entities, or inconsistencies
                  across the documents attached to this investigation.
                </p>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={createConversation}
                  disabled={creating}
                >
                  {creating ? "Creating..." : "Start conversation"}
                </button>
              </div>
            ) : loadingMessages ? (
              <div className="chat-empty">
                <p className="chat-muted">Loading messages...</p>
              </div>
            ) : messages.length === 0 ? (
              <div className="chat-empty">
                <div className="chat-empty-icon">✦</div>
                <h3>What would you like to investigate?</h3>
                <p>
                  Ask a question. The assistant will search the evidence
                  available to this investigation and cite its sources.
                </p>
              </div>
            ) : (
              messages.map((message) => (
                <article
                  key={message.id}
                  className={`chat-message ${
                    message.role === "user" ? "user" : "assistant"
                  }`}
                >
                  <div className="chat-message-role">
                    {message.role === "user" ? "You" : "Cluebert"}
                  </div>

                  <div className="chat-message-content">
                    {message.content}
                  </div>

                  {message.role === "assistant" &&
                    message.citations.length > 0 && (
                      <div className="chat-citations">
                        <p className="chat-citations-heading">
                          Sources referenced
                        </p>

                        {message.citations.map((citation) => (
                          <div
                            className="chat-citation-card"
                            key={citation.citation_id}
                          >
                            <span className="chat-citation-rank">
                              S{citation.rank}
                            </span>
                            <div className="chat-citation-details">
                              <strong>{citation.document_name}</strong>
                              <span>
                                {citation.filename} · Version{" "}
                                {citation.version_number}
                                {citation.page_number !== null
                                  ? ` · Page ${citation.page_number}`
                                  : ""}
                              </span>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                  <time className="chat-message-time">
                    {formatDate(message.created_at)}
                  </time>
                </article>
              ))
            )}

            {sending && (
              <div className="chat-typing">
                Cluebert is connecting the dots...
              </div>
            )}

          </div>

          {error && <div className="chat-error">{error}</div>}

          <div className="chat-composer">
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={
                selectedId
                  ? "Ask a question about this investigation..."
                  : "Create a conversation to start chatting..."
              }
              rows={3}
              disabled={!selectedId || sending}
              maxLength={20000}
            />
            <div className="chat-composer-footer">
              <span>Enter to send · Shift + Enter for a new line</span>
              <button
                type="button"
                className="primary-button"
                onClick={sendMessage}
                disabled={!selectedId || !input.trim() || sending}
              >
                {sending ? "Thinking..." : "Send"}
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
