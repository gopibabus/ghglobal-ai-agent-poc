"use client";

import { CircleAlert, LoaderCircle, MessageSquare, PanelLeft, Plus, RotateCcw, Send, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { getConversation, recentConversations, streamReply, type Conversation, type Message, type Summary } from "@/lib/chat-api";
import { cn } from "@/lib/utils";

type PendingReply = { content?: string; messageId?: string; text: string };

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

function writeAddress(id: string | null) {
  const url = new URL(window.location.href);
  if (id) url.searchParams.set("chat", id);
  else url.searchParams.delete("chat");
  window.history.replaceState(null, "", url);
}

function ReplyText({ text, streaming = false }: { text: string; streaming?: boolean }) {
  return (
    <article className="grid grid-cols-[2rem_minmax(0,1fr)] gap-3.5 py-2" aria-label="Assistant reply">
      <span className="grid size-8 place-items-center rounded-lg bg-muted text-primary">
        <MessageSquare className="size-4" aria-hidden="true" />
      </span>
      <div>
        <div className="mb-1.5 text-sm font-semibold">Assistant</div>
        {text ? <p className="whitespace-pre-wrap wrap-break-word leading-7">{text}</p> : (
          <p className="flex items-center gap-2 text-sm text-muted-foreground" role="status">
            <LoaderCircle className="size-4 motion-safe:animate-spin" aria-hidden="true" /> Preparing reply
          </p>
        )}
        {text && streaming && <span className="sr-only" role="status">Reply in progress</span>}
      </div>
    </article>
  );
}

function UserText({ content }: { content: string }) {
  return <p className="ml-auto max-w-[90%] whitespace-pre-wrap wrap-break-word rounded-2xl bg-muted px-4 py-3 leading-7 sm:max-w-[82%]"><span className="sr-only">You: </span>{content}</p>;
}

export function ChatWorkspace() {
  const [recent, setRecent] = useState<Summary[]>([]);
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<PendingReply | null>(null);
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const selection = useRef<AbortController | null>(null);
  const request = useRef<AbortController | null>(null);
  const transcriptEnd = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const historyController = new AbortController();
    selection.current = controller;
    const id = new URL(window.location.href).searchParams.get("chat");
    if (id) {
      setSelectedId(id);
      setLoading(true);
      getConversation(id, controller.signal).then(setConversation).catch((error) => {
        if (!controller.signal.aborted) setNotice(errorText(error));
      }).finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    }
    recentConversations(historyController.signal).then((items) => {
      if (!historyController.signal.aborted) setRecent(items);
    }).catch((error) => {
      if (!historyController.signal.aborted) setNotice(errorText(error));
    });
    return () => {
      controller.abort();
      historyController.abort();
      selection.current?.abort();
      request.current?.abort();
    };
  }, []);

  const remoteReplyRunning = Boolean(conversation?.messages.some((message) => message.reply_status === "running"));
  useEffect(() => {
    if (!selectedId || pending || !remoteReplyRunning) return;
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      getConversation(selectedId, controller.signal).then((value) => {
        if (!controller.signal.aborted) setConversation(value);
      }).catch(() => undefined);
    }, 1750);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [selectedId, pending, remoteReplyRunning]);

  useEffect(() => {
    if (pending) transcriptEnd.current?.scrollIntoView({ block: "end" });
  }, [pending]);

  async function openConversation(id: string | null) {
    if (request.current) return;
    selection.current?.abort();
    const controller = new AbortController();
    selection.current = controller;
    writeAddress(id);
    setSelectedId(id);
    setConversation(null);
    setDraft("");
    setNotice("");
    setSidebarOpen(false);
    setLoading(Boolean(id));
    if (!id) {
      composer.current?.focus();
      return;
    }
    try {
      const value = await getConversation(id, controller.signal);
      if (!controller.signal.aborted) setConversation(value);
    } catch (error) {
      if (!controller.signal.aborted) setNotice(errorText(error));
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  async function reply(content?: string, retryId?: string) {
    if (request.current || loading || remoteReplyRunning) return;
    const controller = new AbortController();
    request.current = controller;
    setPending({ content, messageId: retryId, text: "" });
    setNotice("");
    if (content) setDraft("");

    let id = selectedId;
    let userMessageId: string | undefined;
    let assistantMessageId: string | undefined;
    let text = "";
    try {
      for await (const event of streamReply({ conversationId: id, content, retryId, signal: controller.signal })) {
        switch (event.type) {
          case "started":
            id = event.conversationId;
            userMessageId = event.messageId;
            setSelectedId(id);
            writeAddress(id);
            setPending({ messageId: userMessageId, content, text });
            break;
          case "delta":
            text += event.text;
            setPending({ messageId: userMessageId, content, text });
            break;
          case "failed":
            throw new Error(event.message);
          case "completed":
            assistantMessageId = event.messageId;
            break;
        }
        if (assistantMessageId) break;
      }
      if (!assistantMessageId) throw new Error("The reply stream ended early. Check the saved conversation and retry the message.");
    } catch (error) {
      if (!controller.signal.aborted) {
        setNotice(errorText(error));
        if (!userMessageId && content) setDraft((current) => current || content);
      }
    } finally {
      if (!controller.signal.aborted) {
        const [list, latest] = await Promise.allSettled([
          recentConversations(controller.signal),
          id ? getConversation(id, controller.signal) : Promise.resolve(null),
        ]);
        if (!controller.signal.aborted) {
          if (list.status === "fulfilled") setRecent(list.value);
          if (latest.status === "fulfilled" && latest.value) setConversation(latest.value);
          if (latest.status === "rejected" && id && userMessageId) {
            const conversationId = id;
            const messageId = userMessageId;
            const completedId = assistantMessageId;
            setNotice("The saved conversation could not be refreshed. Reopen it from history to sync the transcript.");
            setConversation((previous) => {
              const current = previous ?? {
                id: conversationId, title: (content ?? "Conversation").slice(0, 67), updated_at: new Date().toISOString(), messages: [],
              };
              const messages = current.messages.some((message) => message.id === messageId)
                ? current.messages
                : [...current.messages, { id: messageId, role: "user" as const, content: content ?? "", reply_status: null }];
              return {
                ...current,
                messages: messages.flatMap((message): Message[] => {
                  if (message.id !== messageId) return [message];
                  const user: Message = { ...message, reply_status: completedId ? "completed" : "failed" };
                  return completedId ? [user, { id: completedId, role: "assistant", content: text, reply_status: null }] : [user];
                }),
              };
            });
          }
          setPending(null);
        }
      }
      request.current = null;
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = draft.trim();
    if (content && (!selectedId || conversation)) void reply(content);
  }

  const messages = conversation?.messages ?? [];
  const busy = Boolean(pending || remoteReplyRunning || loading);
  const canCompose = !loading && (!selectedId || conversation !== null);

  return (
    <div className="grid h-dvh grid-cols-1 overflow-hidden md:grid-cols-[16.5rem_minmax(0,1fr)]">
      <aside className={cn("z-20 flex flex-col overflow-hidden border-r border-border bg-sidebar max-md:fixed max-md:inset-y-0 max-md:left-0 max-md:w-[min(19rem,85vw)]", !sidebarOpen && "max-md:hidden")} aria-label="Conversation history">
        <div className="flex items-center gap-3 px-5 pb-6 pt-6">
          <span className="grid size-9 place-items-center rounded-lg bg-primary text-primary-foreground"><MessageSquare className="size-4" aria-hidden="true" /></span>
          <span className="text-base font-semibold tracking-tight">GH Global Assistant</span>
          <Button size="icon" variant="ghost" className="ml-auto md:hidden" aria-label="Close history" onClick={() => setSidebarOpen(false)}><X /></Button>
        </div>
        <div className="px-4">
          <Button variant="outline" className="w-full justify-start" disabled={Boolean(pending)} onClick={() => void openConversation(null)}><Plus /> New chat</Button>
        </div>
        <nav className="mt-7 min-h-0 flex-1 overflow-auto px-3 pb-4" aria-label="Recent conversations">
          <h2 className="mb-2 px-2 text-sm font-medium text-muted-foreground">Recent conversations</h2>
          {recent.length === 0 && <p className="px-2 py-2 text-sm text-muted-foreground">Your saved chats will appear here.</p>}
          {recent.map((item) => (
            <Button key={item.id} variant="ghost" size="sm" className={cn("mb-1 w-full justify-start text-left", selectedId === item.id && "bg-surface text-primary")} aria-current={selectedId === item.id ? "page" : undefined} title={item.title} disabled={Boolean(pending)} onClick={() => void openConversation(item.id)}>
              <MessageSquare aria-hidden="true" /><span className="truncate">{item.title}</span>
            </Button>
          ))}
        </nav>
      </aside>
      {sidebarOpen && <button className="fixed inset-0 z-10 bg-foreground/25 md:hidden" aria-label="Dismiss history" onClick={() => setSidebarOpen(false)} />}

      <main className="flex min-h-0 min-w-0 flex-col bg-background">
        <header className="flex h-17 shrink-0 items-center gap-2.5 border-b border-border bg-surface px-4 sm:px-7">
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open history" aria-expanded={sidebarOpen} onClick={() => setSidebarOpen(true)}><PanelLeft /></Button>
          <h1 className="truncate text-base font-semibold tracking-tight">{conversation?.title ?? (selectedId ? "Conversation" : "New chat")}</h1>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto" aria-label="Transcript">
          <div className={cn("mx-auto flex min-h-full w-full max-w-3xl flex-col gap-5 px-4 py-8 sm:px-8", !messages.length && !pending && "justify-center")}>
            {!messages.length && !pending && (
              <div className="mx-auto w-full max-w-xl py-6">
                {loading ? <p className="text-muted-foreground" role="status">Opening conversation…</p> : (
                  <>
                    <div className="mb-5 grid size-11 place-items-center rounded-xl bg-muted text-primary"><MessageSquare className="size-5" aria-hidden="true" /></div>
                    <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">{selectedId ? "Conversation history" : "What are we working on?"}</h2>
                    {canCompose && <p className="mt-2 text-base text-muted-foreground">Send a message to begin.</p>}
                  </>
                )}
              </div>
            )}

            {messages.map((message) => message.role === "assistant" ? <ReplyText key={message.id} text={message.content} /> : (
              <div key={message.id} className="flex flex-col gap-4">
                <UserText content={message.content} />
                {pending?.messageId === message.id && <ReplyText text={pending.text} streaming />}
                {pending?.messageId !== message.id && message.reply_status === "running" && <ReplyText text="" streaming />}
                {pending?.messageId !== message.id && message.reply_status === "failed" && (
                  <div className="flex flex-wrap items-center gap-3 pl-1 text-sm text-danger">
                    <span>Reply interrupted</span>
                    <Button variant="outline" size="sm" disabled={busy} onClick={() => void reply(undefined, message.id)}><RotateCcw /> Retry reply</Button>
                  </div>
                )}
              </div>
            ))}
            {pending?.content && <><UserText content={pending.content} /><ReplyText text={pending.text} streaming /></>}
            <div ref={transcriptEnd} />
          </div>
        </div>

        <footer className="shrink-0 px-4 pb-5 pt-2 sm:px-8">
          <div className="mx-auto w-full max-w-3xl">
            {notice && <p role="alert" className="mb-3 flex items-start gap-2 rounded-lg bg-danger-surface px-3 py-2 text-sm text-danger"><CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />{notice}</p>}
            <form onSubmit={submit} className="rounded-2xl border border-border bg-surface p-2.5 shadow-[0_5px_16px_#182c4610]">
              <Textarea ref={composer} aria-label="Message" placeholder="Write a message…" maxLength={12000} rows={2} disabled={!canCompose} value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  if (!busy) event.currentTarget.form?.requestSubmit();
                }
              }} />
              <div className="mt-1 flex items-center justify-between gap-2 px-1">
                <span className="text-xs text-muted-foreground">Shift + Enter for a new line</span>
                <Button type="submit" size="sm" disabled={!draft.trim() || busy || !canCompose}><Send aria-hidden="true" /> Send</Button>
              </div>
            </form>
          </div>
        </footer>
      </main>
    </div>
  );
}
