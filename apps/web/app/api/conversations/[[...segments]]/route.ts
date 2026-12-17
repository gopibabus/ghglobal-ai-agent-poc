export const runtime = "nodejs";
export const dynamic = "force-dynamic";

async function proxy(request: Request) {
  const url = new URL(new URL(request.url).pathname, process.env.CHAT_API_URL ?? "http://127.0.0.1:8000");
  const contentType = request.headers.get("content-type");
  try {
    const response = await fetch(url, {
      method: request.method,
      headers: contentType ? { "Content-Type": contentType } : undefined,
      body: request.method === "POST" ? await request.text() : undefined,
      signal: request.signal,
      cache: "no-store",
    });
    return new Response(response.body, {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("content-type") ?? "application/json",
        "Cache-Control": "no-store, no-transform",
        "X-Accel-Buffering": "no",
      },
    });
  } catch {
    return Response.json({ detail: "The chat backend is unavailable. Check that FastAPI is running." }, { status: 502 });
  }
}

export { proxy as GET, proxy as POST };
