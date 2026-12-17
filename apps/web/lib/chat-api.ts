export type Summary = { id: string; title: string; updated_at: string };
export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  reply_status: "running" | "failed" | "completed" | null;
};
export type Conversation = Summary & { messages: Message[] };

type ReplyEvent =
  | { type: "started"; conversationId: string; messageId: string }
  | { type: "delta"; text: string }
  | { type: "completed"; messageId: string }
  | { type: "failed"; message: string };

async function request(path: string, init: RequestInit = {}) {
  const response = await fetch("/api/conversations" + path, { cache: "no-store", ...init });
  if (!response.ok) {
    const body: { detail?: unknown } | null = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : "The chat request failed. Try again.");
  }
  return response;
}

export async function recentConversations(signal?: AbortSignal): Promise<Summary[]> {
  return (await request("", { signal })).json();
}

export async function getConversation(id: string, signal?: AbortSignal): Promise<Conversation> {
  return (await request("/" + encodeURIComponent(id), { signal })).json();
}

function parseEvent(block: string): ReplyEvent | undefined {
  const lines = block.split(/\r?\n/);
  const type = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
  const data = lines.filter((line) => line.startsWith("data:")).map((line) => line.slice(5).replace(/^ /, "")).join("\n");
  if (!type || !data) return;
  const payload = JSON.parse(data);
  switch (type) {
    case "started": return { type, conversationId: payload.conversation_id, messageId: payload.user_message_id };
    case "delta": return { type, text: payload.text };
    case "completed": return { type, messageId: payload.assistant_message_id };
    case "failed": return { type, message: payload.message };
  }
}

export async function* streamReply({ conversationId, content, retryId, signal }: {
  conversationId: string | null;
  content?: string;
  retryId?: string;
  signal: AbortSignal;
}): AsyncGenerator<ReplyEvent> {
  const messagesPath = conversationId ? "/" + encodeURIComponent(conversationId) + "/messages" : "";
  const path = retryId ? messagesPath + "/" + encodeURIComponent(retryId) + "/retry" : messagesPath;
  const response = await request(path, {
    method: "POST",
    headers: { Accept: "text/event-stream", ...(retryId ? {} : { "Content-Type": "application/json" }) },
    body: retryId ? undefined : JSON.stringify({ content }),
    signal,
  });
  if (!response.body || !response.headers.get("content-type")?.startsWith("text/event-stream")) {
    throw new Error("The backend did not send a reply stream.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const chunk = await reader.read();
      buffer += decoder.decode(chunk.value, { stream: !chunk.done });
      let separator = /\r?\n\r?\n/.exec(buffer);
      while (separator) {
        const event = parseEvent(buffer.slice(0, separator.index));
        buffer = buffer.slice(separator.index + separator[0].length);
        if (event) yield event;
        separator = /\r?\n\r?\n/.exec(buffer);
      }
      if (chunk.done) return;
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
