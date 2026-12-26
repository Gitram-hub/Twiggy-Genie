// Vite can select another port when the backend's allowed origin is occupied.
const alternatePort = import.meta.env.DEV && window.location.port !== "5173";
const base =
  import.meta.env.VITE_API_URL ||
  (alternatePort ? "" : "http://localhost:8000");
export const key = "twiggy-account-token";
export function client(token, expire) {
  return async (path, method = "GET", body, signal, onEvent) => {
    const timeout = AbortSignal.timeout(onEvent ? 180000 : 25000);
    try {
      const res = await fetch(base + "/api/" + path, {
        method,
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
        headers: {
          ...(token && { Authorization: "Bearer " + token }),
          ...(body && { "Content-Type": "application/json" }),
        },
        body: JSON.stringify(body),
      });
      if (res.status === 401 && token) {
        expire();
        throw Error("Session expired");
      }
      if (res.status === 429) {
        const seconds = Number(res.headers.get("Retry-After"));
        throw Error(
          seconds > 0
            ? `Too many requests. Retry in ${seconds} seconds.`
            : "Too many requests. Please wait before trying again.",
        );
      }
      if (onEvent && res.ok) return await events(res, onEvent);
      const data = await res.json().catch(() => null);
      if (!res.ok || !data || data.code || data.detail) {
        const detail = data?.detail;
        throw Error(
          (Array.isArray(detail)
            ? detail.map((d) => d.msg).join(", ")
            : detail) ||
            data?.message ||
            "Service unavailable. Please try again later.",
        );
      }
      return data;
    } catch (e) {
      if (timeout.aborted)
        throw Error(
          "Request timed out. Check your cart and orders before trying again.",
        );
      if (e instanceof TypeError)
        throw Error(
          "Connection lost. Check your network and the Twiggy service.",
        );
      throw e;
    }
  };
}
async function events(response, receive) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) throw Error("Stream interrupted.");
      const frames = (pending + value).split(/\r?\n\r?\n/);
      pending = frames.pop();
      for (const frame of frames) {
        const type = frame.match(/^event: (.+)$/m)?.[1];
        if (!type) continue;
        const data = JSON.parse(frame.match(/^data: (.+)$/m)[1]);
        if (type === "error") throw Error(data.message);
        receive(type, data);
        if (
          type === "result" ||
          (type === "order" &&
            ["DELIVERED", "CANCELLED"].includes(data.status) &&
            response.url.endsWith("/stream"))
        )
          return;
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}
