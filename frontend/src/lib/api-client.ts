import { config } from "./config";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

// Each browser gets its own private workspace: a random id generated once
// and kept in localStorage, sent with every request so the backend can keep
// one visitor's uploads separate from everyone else's - no login needed.
const VISITOR_ID_KEY = "contract-ai-visitor-id";

export function getVisitorId(): string {
  if (typeof window === "undefined") return "";
  let id = window.localStorage.getItem(VISITOR_ID_KEY);
  if (!id) {
    id = crypto.randomUUID();
    window.localStorage.setItem(VISITOR_ID_KEY, id);
  }
  // Also mirrored into a cookie (1 year, readable by server components via
  // next/headers) so a server-rendered page can identify the same visitor
  // that localStorage already knows about - localStorage alone is invisible
  // to server-side code entirely. Refreshed on every call, not just when
  // the id is first generated, so an existing visitor from before this
  // cookie mirroring existed still gets one on their very next request.
  document.cookie = `${VISITOR_ID_KEY}=${id}; path=/; max-age=31536000; SameSite=Lax`;
  return id;
}

function withVisitorHeader(init: RequestInit): RequestInit {
  const headers = new Headers(init.headers);
  // A server component (see contracts/[id]/page.tsx and friends) reads the
  // visitor cookie itself and passes it in explicitly, since it has no
  // access to localStorage at all; that value is kept as-is here rather
  // than being overwritten by the client-side (empty, on the server) one.
  if (!headers.has("X-Visitor-Id")) {
    headers.set("X-Visitor-Id", getVisitorId());
  }
  return { ...init, headers };
}

async function request<T>(path: string, init: RequestInit): Promise<T>{
  const res = await fetch(`${config.apiBaseUrl}${path}`, withVisitorHeader(init));

  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body?.detail;

    const message =
      typeof detail === "string"
        ? detail
        : typeof detail?.message === "string"
          ? detail.message
          : res.statusText;

    throw new ApiError(message, res.status);
  }

  // A 204 carries no body to parse.
  if (res.status === 204) {
    return undefined as T;
  }

  return res.json();
}

export function get<T>(path: string, init: RequestInit = {}): Promise<T> {
  return request<T>(path, {
    method: "GET",
    ...init,
  });
}
// For binary responses (PDF exports, etc.) that aren't JSON - request()
// always parses .json(), which would fail on a real PDF's raw bytes.
export async function getBlob(path: string): Promise<{ blob: Blob; filename: string | null }> {
  const res = await fetch(`${config.apiBaseUrl}${path}`, withVisitorHeader({}));
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const message = typeof body?.detail === "string" ? body.detail : res.statusText;
    throw new ApiError(message, res.status);
  }
  const disposition = res.headers.get("Content-Disposition");
  const filenameMatch = disposition?.match(/filename="(.+)"/);
  return { blob: await res.blob(), filename: filenameMatch ? filenameMatch[1] : null };
}

export function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function patch<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function del<T>(path: string): Promise<T> {
  return request<T>(path, {
    method: "DELETE",
  });
}

export function postFile<T>(
  path: string,
  file: File,
  fieldName = "file"
): Promise<T> {
  const formData = new FormData();
  formData.append(fieldName, file);

  return request<T>(path, {
    method: "POST",
    body: formData,
  });
}

export function uploadFile<T>(
  path: string,
  file: File,
  onProgress: (percent: number) => void,
  fieldName = "file"
): Promise<T> {
  return new Promise((resolve, reject) => {
    const formData = new FormData();
    formData.append(fieldName, file);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${config.apiBaseUrl}${path}`);
    xhr.setRequestHeader("X-Visitor-Id", getVisitorId());

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };

    xhr.onload = () => {
      const body = JSON.parse(xhr.responseText || "null");

      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(body as T);
        return;
      }

      const detail = body?.detail;
      const message =
        typeof detail === "string"
          ? detail
          : typeof detail?.message === "string"
            ? detail.message
            : xhr.statusText || "Upload failed";

      reject(new ApiError(message, xhr.status));
    };

    xhr.onerror = () => {
      reject(new ApiError("Network error — check your connection", 0));
    };

    xhr.send(formData);
  });
}