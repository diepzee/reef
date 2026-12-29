/** Large files travel as binary multipart, without base64 expansion. */
import { openAsBlob } from "node:fs";
import { basename } from "node:path";

export async function uploadFile(
  server: string, token: string, path: string, fields: Record<string, unknown>,
  fetcher: typeof fetch = fetch,
) {
  const url = new URL(`/api/uploads/${encodeURIComponent(String(fields.space))}`, server);
  const form = new FormData();
  form.set("file", await openAsBlob(path, { type: String(fields.mime) }), basename(path));
  for (const name of ["description", "reason", "folder", "engram"]) {
    if (typeof fields[name] === "string") form.set(name, fields[name]);
  }
  for (const tag of (fields.tags as string[] | undefined) ?? []) form.append("tags", tag);
  let response: Response;
  try {
    response = await fetcher(url, {
      method: "POST", headers: { Authorization: `Bearer ${token}` },
      body: form, redirect: "error", signal: AbortSignal.timeout(300_000),
    });
  } catch {
    throw new Error("Upload did not complete. Check Reef before retrying.");
  }
  if (response.status !== 200) {
    const refusal = await response.json().catch(() => null);
    if (typeof refusal?.detail === "string")
      throw new Error(`${refusal.detail.slice(0, 500)} (HTTP ${response.status})`);
    throw new Error(`Upload refused (HTTP ${response.status}). Use Reef's Add files page or check the server version.`);
  }
  const data = await response.json();
  return {
    content: [{ type: "text", text: JSON.stringify(data) }],
    structured_content: data, meta: null, data, is_error: false,
  };
}
