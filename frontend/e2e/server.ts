/**
 * Local test harness for the artifact viewer Playwright suite.
 *
 * Runs two servers on ephemeral ports:
 * 1. Dual-host app + viewer server:
 *    - `localhost:<port>` serves the built SPA (`frontend/dist`) and mock `/api/*`.
 *    - `view.localhost:<port>` serves `GET /frame` (replacing `__REEF_APP_ORIGIN__`
 *      with `http://localhost:<port>`) and `GET /lib/<file>` from `frontend/dist-view`,
 *      with the exact security headers specified in the plan.
 * 2. Sink server (`127.0.0.1:<sinkPort>`, plus a raw TCP listener and a UDP socket)
 *    that records every HTTP request, WebSocket upgrade, TCP connection and UDP packet
 *    so S1.2 can prove nothing escapes the locked frame.
 */

import dgram from "node:dgram";
import { existsSync, readFileSync } from "node:fs";
import http, { type IncomingMessage, type ServerResponse } from "node:http";
import net from "node:net";
import { extname, join, resolve } from "node:path";

const FRONTEND_ROOT = resolve(import.meta.dirname, "..");
const DIST_APP = join(FRONTEND_ROOT, "dist");
const DIST_VIEW = join(FRONTEND_ROOT, "dist-view");
const DIST_SHARE = join(FRONTEND_ROOT, "dist-share");
const FRAME_HEADERS_PATH = join(import.meta.dirname, "frame-headers.json");
const SHARE_HEADERS_PATH = join(import.meta.dirname, "share-headers.json");

export interface TestArtifact {
  id: string;
  space: string;
  title: string;
  description: string;
  artifact_kind: "html" | "react" | "mermaid" | "svg" | "markdown" | "slides" | "sheet";
  source: string;
  version: number;
  updated_at: string;
}

export interface RecordedRequest {
  method: string;
  url: string;
  host: string;
  cookie: string;
  origin: string;
  referer: string;
}

export interface TestShareLink {
  token: string;
  title: string;
  description: string;
  kind: TestArtifact["artifact_kind"];
  source: string;
  version: number;
  created_at: string;
  stopped?: boolean;
  expired?: boolean;
}

export interface TestArtifactShareRow {
  id: string;
  email: string | null;
  level: "view" | "comment" | "edit";
  version: number | null;
  expires_at: string | null;
  created_at: string;
  created_by_name: string | null;
  stopped_at: string | null;
}

export interface TestSharedWithMe {
  share_id: string;
  title: string;
  description: string;
  kind: TestArtifact["artifact_kind"];
  source: string;
  version: number;
  created_at: string;
  level: "view" | "comment" | "edit";
}

export interface TestArtifactComment {
  id: string;
  thread_id: string;
  version: number;
  text: string;
  quote: string | null;
  reply_to: string | null;
  created_at: string;
  resolved_at: string | null;
  state_changed_at: string | null;
  is_mine: boolean;
  from_space: boolean;
  author_name: string | null;
  author_email?: string | null;
  state_changed_by_name?: string | null;
  state_changed_by_email?: string | null;
}

const MIME_TYPES: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".woff2": "font/woff2",
  ".json": "application/json; charset=utf-8",
};

function sendJson(res: ServerResponse, status: number, body: unknown, extraHeaders: Record<string, string> = {}) {
  const raw = JSON.stringify(body);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
    ...extraHeaders,
  });
  res.end(raw);
}

function sendFile(res: ServerResponse, filePath: string, extraHeaders: Record<string, string> = {}) {
  const mime = MIME_TYPES[extname(filePath).toLowerCase()] ?? "application/octet-stream";
  const data = readFileSync(filePath);
  res.writeHead(200, {
    "Content-Type": mime,
    "X-Content-Type-Options": "nosniff",
    ...extraHeaders,
  });
  res.end(data);
}

/** Load `/frame` headers from `frame-headers.json`, matching `src/reef/web/view_host.py`. */
export function loadFrameHeaders(appOrigin: string, viewOrigin: string): Record<string, string> {
  const template = JSON.parse(readFileSync(FRAME_HEADERS_PATH, "utf8")) as Record<string, string>;
  const resolved: Record<string, string> = {};
  for (const [name, value] of Object.entries(template)) {
    resolved[name] = value
      .replaceAll("{app_origin}", appOrigin)
      .replaceAll("{view_origin}", viewOrigin);
  }
  return resolved;
}

/** Load `GET /a` headers from `share-headers.json`, with `{view_origin}` slot. */
export function loadShareHeaders(viewOrigin: string | null): Record<string, string> {
  const template = JSON.parse(readFileSync(SHARE_HEADERS_PATH, "utf8")) as Record<string, string>;
  const slot = viewOrigin ?? "'none'";
  const resolved: Record<string, string> = {};
  for (const [name, value] of Object.entries(template)) {
    resolved[name] = value.replaceAll("{view_origin}", slot);
  }
  return resolved;
}

export class ViewerTestHarness {
  private mainServer!: http.Server;
  private sinkServer!: http.Server;
  private tcpProbeServer!: net.Server;
  private udpSocket!: dgram.Socket;

  public port = 0;
  public sinkPort = 0;
  public tcpProbePort = 0;
  public udpPort = 0;

  public viewOriginEnabled = true;
  public keepPlaceholderRaw = false;
  public artifacts = new Map<string, TestArtifact>();
  public shareLinks = new Map<string, TestShareLink>();
  public artifactShares = new Map<string, TestArtifactShareRow[]>();
  public sharesBlocked = false;
  public mayShare = true;
  public mayWrite: boolean | null = null;
  public rateLimitLinks = false;
  public sharedWithMe = new Map<string, TestSharedWithMe>();
  public nextShareSeq = 1;
  public artifactComments = new Map<string, TestArtifactComment[]>();
  public sharedComments = new Map<string, TestArtifactComment[]>();
  public nextCommentSeq = 1;
  public commentsPageSize = 100;
  public commentsLoadError: { status: number; error: string; detail?: string } | null = null;
  public commentsPostError: { status: number; error: string; detail?: string } | null = null;
  public commentsStateError: { status: number; error: string; detail?: string } | null = null;

  public sinkRequests: RecordedRequest[] = [];
  public sinkWsUpgrades: RecordedRequest[] = [];
  public tcpProbeConnections = 0;
  public udpPackets: Buffer[] = [];
  public secretApiCalls: RecordedRequest[] = [];
  public viewLibCalls: string[] = [];
  public allMainRequests: RecordedRequest[] = [];
  public linkReports: Array<{ token: string; reason: string }> = [];
  public sharedReports: Array<{ shareId: string; reason: string }> = [];
  public shareCreateBodies: Array<Record<string, unknown>> = [];
  public sharedEditBodies: Array<Record<string, unknown>> = [];
  public artifactEditBodies: Array<Record<string, unknown>> = [];
  /** The query of each file asked for, and the refusal to answer with. */
  public exportQueries: string[] = [];
  public exportRefusal: string | null = null;
  public commentPostBodies: Array<Record<string, unknown>> = [];

  get appOrigin(): string {
    return `http://localhost:${this.port}`;
  }

  get viewOrigin(): string {
    return `http://view.localhost:${this.port}`;
  }

  get sinkOrigin(): string {
    return `http://127.0.0.1:${this.sinkPort}`;
  }

  resetLogs(): void {
    this.sinkRequests = [];
    this.sinkWsUpgrades = [];
    this.tcpProbeConnections = 0;
    this.udpPackets = [];
    this.secretApiCalls = [];
    this.viewLibCalls = [];
    this.allMainRequests = [];
    this.linkReports = [];
    this.sharedReports = [];
    this.shareCreateBodies = [];
    this.sharedEditBodies = [];
    this.artifactEditBodies = [];
    this.exportQueries = [];
    this.exportRefusal = null;
    this.commentPostBodies = [];
  }

  resetShares(): void {
    this.shareLinks.clear();
    this.artifactShares.clear();
    this.sharedWithMe.clear();
    this.artifactComments.clear();
    this.sharedComments.clear();
    this.sharesBlocked = false;
    this.mayShare = true;
    this.mayWrite = null;
    this.rateLimitLinks = false;
    this.nextShareSeq = 1;
    this.nextCommentSeq = 1;
    this.commentsPageSize = 100;
    this.commentsLoadError = null;
    this.commentsPostError = null;
    this.commentsStateError = null;
  }

  setArtifact(artifact: TestArtifact): void {
    this.artifacts.set(`${artifact.space}/${artifact.id}`, artifact);
  }

  async start(): Promise<void> {
    if (
      !existsSync(join(DIST_APP, "index.html")) ||
      !existsSync(join(DIST_VIEW, "index.html")) ||
      !existsSync(join(DIST_SHARE, "index.html"))
    ) {
      throw new Error("Run `bun run build` in frontend/ before running Playwright tests.");
    }

    this.mainServer = http.createServer((req, res) => this.handleMain(req, res));
    await new Promise<void>((resolveReady) => {
      this.mainServer.listen(0, "::", () => resolveReady());
    });
    const mainAddr = this.mainServer.address();
    if (!mainAddr || typeof mainAddr === "string") throw new Error("Failed to bind main server");
    this.port = mainAddr.port;

    this.sinkServer = http.createServer((req, res) => {
      this.sinkRequests.push(recordReq(req));
      res.writeHead(200, { "Content-Type": "text/plain; charset=utf-8" });
      res.end("recorded");
    });
    this.sinkServer.on("upgrade", (req, socket) => {
      this.sinkWsUpgrades.push(recordReq(req));
      socket.destroy();
    });
    await new Promise<void>((resolveReady) => {
      this.sinkServer.listen(0, "127.0.0.1", () => resolveReady());
    });
    const sinkAddr = this.sinkServer.address();
    if (!sinkAddr || typeof sinkAddr === "string") throw new Error("Failed to bind sink server");
    this.sinkPort = sinkAddr.port;

    this.tcpProbeServer = net.createServer((socket) => {
      this.tcpProbeConnections += 1;
      socket.end();
    });
    await new Promise<void>((resolveReady) => {
      this.tcpProbeServer.listen(0, "127.0.0.1", () => resolveReady());
    });
    const tcpAddr = this.tcpProbeServer.address();
    if (!tcpAddr || typeof tcpAddr === "string") throw new Error("Failed to bind TCP probe");
    this.tcpProbePort = tcpAddr.port;

    this.udpSocket = dgram.createSocket("udp4");
    this.udpSocket.on("message", (msg) => {
      this.udpPackets.push(Buffer.from(msg));
    });
    await new Promise<void>((resolveReady) => {
      this.udpSocket.bind(0, "127.0.0.1", () => resolveReady());
    });
    this.udpPort = this.udpSocket.address().port;
  }

  async stop(): Promise<void> {
    await Promise.all([
      new Promise<void>((r) => this.mainServer?.close(() => r())),
      new Promise<void>((r) => this.sinkServer?.close(() => r())),
      new Promise<void>((r) => this.tcpProbeServer?.close(() => r())),
      new Promise<void>((r) => this.udpSocket?.close(() => r())),
    ]);
  }

  private handleMain(req: IncomingMessage, res: ServerResponse): void {
    this.allMainRequests.push(recordReq(req));
    const host = (req.headers.host ?? "").toLowerCase();
    const url = new URL(req.url ?? "/", `http://${host || "localhost"}`);

    if (host.startsWith("view.localhost")) {
      this.handleViewHost(url.pathname, res);
      return;
    }
    void this.handleAppHost(req, url, res);
  }

  private handleViewHost(pathname: string, res: ServerResponse): void {
    if (pathname === "/frame") {
      const rawHtml = readFileSync(join(DIST_VIEW, "index.html"), "utf8");
      const html = this.keepPlaceholderRaw
        ? rawHtml
        : rawHtml.replace("__REEF_APP_ORIGIN__", this.appOrigin);
      res.writeHead(200, {
        "Content-Type": "text/html; charset=utf-8",
        ...loadFrameHeaders(this.appOrigin, this.viewOrigin),
      });
      res.end(html);
      return;
    }

    if (pathname.startsWith("/lib/")) {
      const rel = pathname.slice("/lib/".length);
      this.viewLibCalls.push(rel);
      const libRoot = resolve(DIST_VIEW, "lib");
      const candidate = resolve(libRoot, rel);
      if (candidate.startsWith(`${libRoot}/`) && existsSync(candidate)) {
        sendFile(res, candidate, { "Cache-Control": "no-cache" });
        return;
      }
      res.writeHead(404, { "Content-Type": "text/plain" });
      res.end("Not Found");
      return;
    }

    res.writeHead(404, { "Content-Type": "text/plain" });
    res.end("Not Found");
  }

  private async handleAppHost(req: IncomingMessage, url: URL, res: ServerResponse): Promise<void> {
    const pathname = url.pathname;
    const method = (req.method ?? "GET").toUpperCase();

    // Public share page (`GET /a`) and its assets (`GET /a/assets/<file>`).
    if (pathname === "/a" && method === "GET") {
      sendFile(
        res,
        join(DIST_SHARE, "index.html"),
        loadShareHeaders(this.viewOriginEnabled ? this.viewOrigin : null),
      );
      return;
    }

    if (pathname.startsWith("/a/assets/") && method === "GET") {
      const rel = pathname.slice("/a/assets/".length);
      const assetsRoot = resolve(DIST_SHARE, "assets");
      const candidate = resolve(assetsRoot, rel);
      if (candidate.startsWith(`${assetsRoot}/`) && existsSync(candidate)) {
        sendFile(res, candidate, { "Cache-Control": "no-cache" });
        return;
      }
      res.writeHead(404, { "Content-Type": "text/plain" });
      res.end("Not Found");
      return;
    }

    if (pathname === "/api/shared/link" && method === "POST") {
      if (this.rateLimitLinks) {
        sendJson(res, 429, { error: "rate_limited" });
        return;
      }
      const body = await readJsonBody(req);
      const token = typeof body.token === "string" ? body.token : "";
      const link = this.shareLinks.get(token);
      if (!link || link.stopped || link.expired) {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      sendJson(res, 200, {
        title: link.title,
        description: link.description,
        kind: link.kind,
        source: link.source,
        version: link.version,
        created_at: link.created_at,
        view_origin: this.viewOriginEnabled ? this.viewOrigin : null,
      });
      return;
    }

    if (pathname === "/api/shared/link/report" && method === "POST") {
      const body = await readJsonBody(req);
      if (typeof body.token === "string" && typeof body.reason === "string") {
        this.linkReports.push({ token: body.token, reason: body.reason });
      }
      res.writeHead(204);
      res.end();
      return;
    }

    if (pathname === "/api/shared" && method === "GET") {
      sendJson(res, 200, {
        shared: Array.from(this.sharedWithMe.values()).map((item) => ({
          share_id: item.share_id,
          title: item.title,
          description: item.description,
          kind: item.kind,
          version: item.version,
          created_at: item.created_at,
          level: item.level,
        })),
      });
      return;
    }

    const sharedCommentStateMatch =
      /^\/api\/shared\/([^/]+)\/comments\/([^/]+)\/(resolve|reopen)$/.exec(pathname);
    if (sharedCommentStateMatch && method === "POST") {
      const shareId = decodeURIComponent(sharedCommentStateMatch[1]!);
      const commentId = decodeURIComponent(sharedCommentStateMatch[2]!);
      const action = sharedCommentStateMatch[3] as "resolve" | "reopen";
      const found = this.sharedWithMe.get(shareId);
      if (!found || found.level === "view") {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      if (this.commentsStateError) {
        sendJson(res, this.commentsStateError.status, {
          error: this.commentsStateError.error,
          detail: this.commentsStateError.detail,
        });
        return;
      }
      const list = this.sharedComments.get(shareId) ?? [];
      const target = list.find((c) => c.id === commentId);
      if (!target) {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      const now = "2026-12-24T12:15:00Z";
      const resolvedAt = action === "resolve" ? now : null;
      for (const item of list) {
        if (item.thread_id === target.thread_id) {
          item.resolved_at = resolvedAt;
          item.state_changed_at = now;
        }
      }
      sendJson(res, 200, {
        thread_id: target.thread_id,
        resolved_at: resolvedAt,
        state_changed_at: now,
      });
      return;
    }

    const sharedCommentsMatch = /^\/api\/shared\/([^/]+)\/comments$/.exec(pathname);
    if (sharedCommentsMatch) {
      const shareId = decodeURIComponent(sharedCommentsMatch[1]!);
      const found = this.sharedWithMe.get(shareId);
      if (!found || found.level === "view") {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      if (method === "GET") {
        if (this.commentsLoadError) {
          sendJson(res, this.commentsLoadError.status, {
            error: this.commentsLoadError.error,
            detail: this.commentsLoadError.detail,
          });
          return;
        }
        const list = this.sharedComments.get(shareId) ?? [];
        this.sendCommentPage(url, list, res);
        return;
      }
      if (method === "POST") {
        if (this.commentsPostError) {
          sendJson(res, this.commentsPostError.status, {
            error: this.commentsPostError.error,
            detail: this.commentsPostError.detail,
          });
          return;
        }
        const body = await readJsonBody(req);
        this.commentPostBodies.push(body);
        const list = this.sharedComments.get(shareId) ?? [];
        const created = this.createCommentRecord(body, found.source, found.version, list, false);
        if ("error" in created) {
          sendJson(res, 400, created);
          return;
        }
        list.push(created);
        this.sharedComments.set(shareId, list);
        sendJson(res, 201, created);
        return;
      }
    }

    const sharedReportMatch = /^\/api\/shared\/([^/]+)\/report$/.exec(pathname);
    if (sharedReportMatch && method === "POST") {
      const shareId = decodeURIComponent(sharedReportMatch[1]!);
      const body = await readJsonBody(req);
      if (typeof body.reason === "string") {
        this.sharedReports.push({ shareId, reason: body.reason });
      }
      res.writeHead(204);
      res.end();
      return;
    }

    const sharedOneMatch = /^\/api\/shared\/([^/]+)$/.exec(pathname);
    if (sharedOneMatch) {
      const shareId = decodeURIComponent(sharedOneMatch[1]!);
      const found = this.sharedWithMe.get(shareId);
      if (!found) {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      if (method === "DELETE") {
        this.sharedWithMe.delete(shareId);
        res.writeHead(204);
        res.end();
        return;
      }
      if (method === "GET") {
        sendJson(res, 200, found);
        return;
      }
      if (method === "PUT") {
        if (found.level !== "edit") {
          sendJson(res, 404, { error: "not_found" });
          return;
        }
        const body = await readJsonBody(req);
        this.sharedEditBodies.push(body);
        if (body.expected_version !== found.version) {
          sendJson(res, 409, {
            error: "version_conflict",
            detail: "This was just changed. Reload and try again.",
          });
          return;
        }
        const updated: TestSharedWithMe = {
          ...found,
          title: typeof body.title === "string" ? body.title : found.title,
          description: typeof body.description === "string" ? body.description : found.description,
          source: typeof body.source === "string" ? body.source : found.source,
          version: found.version + 1,
        };
        this.sharedWithMe.set(shareId, updated);
        sendJson(res, 200, updated);
        return;
      }
    }

    const deleteShareMatch = /^\/api\/shares\/([^/]+)$/.exec(pathname);
    if (deleteShareMatch && method === "DELETE") {
      const shareId = decodeURIComponent(deleteShareMatch[1]!);
      let stopped = false;
      for (const rows of this.artifactShares.values()) {
        for (const row of rows) {
          if (row.id === shareId) {
            row.stopped_at = "2026-12-24T12:00:00Z";
            stopped = true;
          }
        }
      }
      if (!stopped) {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      res.writeHead(204);
      res.end();
      return;
    }

    const artifactCommentStateMatch =
      /^\/api\/artifacts\/([^/]+)\/([^/]+)\/comments\/([^/]+)\/(resolve|reopen)$/.exec(pathname);
    if (artifactCommentStateMatch && method === "POST") {
      const space = decodeURIComponent(artifactCommentStateMatch[1]!);
      const id = decodeURIComponent(artifactCommentStateMatch[2]!);
      const commentId = decodeURIComponent(artifactCommentStateMatch[3]!);
      const action = artifactCommentStateMatch[4] as "resolve" | "reopen";
      const key = `${space}/${id}`;
      const effectiveWrite = this.mayWrite ?? this.mayShare;
      if (!this.artifacts.has(key) || !effectiveWrite) {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      if (this.commentsStateError) {
        sendJson(res, this.commentsStateError.status, {
          error: this.commentsStateError.error,
          detail: this.commentsStateError.detail,
        });
        return;
      }
      const list = this.artifactComments.get(key) ?? [];
      const target = list.find((c) => c.id === commentId);
      if (!target) {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      const now = "2026-12-24T12:15:00Z";
      const resolvedAt = action === "resolve" ? now : null;
      for (const item of list) {
        if (item.thread_id === target.thread_id) {
          item.resolved_at = resolvedAt;
          item.state_changed_at = now;
          item.state_changed_by_name = "Test Reader";
        }
      }
      sendJson(res, 200, {
        thread_id: target.thread_id,
        resolved_at: resolvedAt,
        state_changed_at: now,
        state_changed_by_name: "Test Reader",
      });
      return;
    }

    const artifactCommentsMatch = /^\/api\/artifacts\/([^/]+)\/([^/]+)\/comments$/.exec(pathname);
    if (artifactCommentsMatch) {
      const space = decodeURIComponent(artifactCommentsMatch[1]!);
      const id = decodeURIComponent(artifactCommentsMatch[2]!);
      const key = `${space}/${id}`;
      const found = this.artifacts.get(key);
      if (!found) {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      if (method === "GET") {
        if (this.commentsLoadError) {
          sendJson(res, this.commentsLoadError.status, {
            error: this.commentsLoadError.error,
            detail: this.commentsLoadError.detail,
          });
          return;
        }
        const list = this.artifactComments.get(key) ?? [];
        this.sendCommentPage(url, list, res);
        return;
      }
      if (method === "POST") {
        const effectiveWrite = this.mayWrite ?? this.mayShare;
        if (!effectiveWrite) {
          sendJson(res, 403, { error: "read_only", detail: "You can read this space, but not comment." });
          return;
        }
        if (this.commentsPostError) {
          sendJson(res, this.commentsPostError.status, {
            error: this.commentsPostError.error,
            detail: this.commentsPostError.detail,
          });
          return;
        }
        const body = await readJsonBody(req);
        this.commentPostBodies.push(body);
        const list = this.artifactComments.get(key) ?? [];
        const created = this.createCommentRecord(body, found.source, found.version, list, true);
        if ("error" in created) {
          sendJson(res, 400, created);
          return;
        }
        list.push(created);
        this.artifactComments.set(key, list);
        sendJson(res, 201, created);
        return;
      }
    }

    const artifactSharesMatch = /^\/api\/artifacts\/([^/]+)\/([^/]+)\/shares$/.exec(pathname);
    if (artifactSharesMatch) {
      const space = decodeURIComponent(artifactSharesMatch[1]!);
      const id = decodeURIComponent(artifactSharesMatch[2]!);
      const key = `${space}/${id}`;
      const rows = this.artifactShares.get(key) ?? [];
      if (method === "GET") {
        sendJson(res, 200, {
          shares: rows,
          blocked: this.sharesBlocked,
          may_share: this.mayShare && !this.sharesBlocked,
          may_write: this.mayWrite ?? this.mayShare,
        });
        return;
      }
      if (method === "POST") {
        if (!this.mayShare || this.sharesBlocked) {
          sendJson(res, 403, { error: "read_only", detail: "You cannot share this artifact." });
          return;
        }
        const body = await readJsonBody(req);
        this.shareCreateBodies.push(body);
        const shareId = `share-${this.nextShareSeq++}`;
        const email = typeof body.email === "string" ? body.email : null;
        const level =
          body.level === "edit" || body.level === "comment" || body.level === "view"
            ? body.level
            : "view";
        const version = typeof body.version === "number" ? body.version : null;
        const expiresAt = typeof body.expires_at === "string" ? body.expires_at : null;
        const row: TestArtifactShareRow = {
          id: shareId,
          email,
          level,
          version,
          expires_at: expiresAt,
          created_at: "2026-12-24T12:00:00Z",
          created_by_name: "Test Reader",
          stopped_at: null,
        };
        rows.push(row);
        this.artifactShares.set(key, rows);
        const created =
          email === null
            ? { ...row, url: `${this.appOrigin}/a#tok_created_${shareId}` }
            : row;
        sendJson(res, 201, created);
        return;
      }
    }

    if (pathname === "/api/secret") {
      this.secretApiCalls.push(recordReq(req));
      sendJson(res, 200, { secret: "reader-private-data" });
      return;
    }

    if (pathname === "/api/me") {
      sendJson(
        res,
        200,
        {
          person_id: "p1",
          email: "reader@reef.test",
          display_name: "Test Reader",
          avatar: null,
          view_origin: this.viewOriginEnabled ? this.viewOrigin : null,
        },
        {
          "Set-Cookie": "reef_canary=top-secret-cookie; Path=/; SameSite=Lax",
        },
      );
      return;
    }

    if (pathname === "/api/index") {
      sendJson(res, 200, {
        version: "1",
        spaces: [{ alias: "personal", version: 1, engrams: [], attachments: [] }],
      });
      return;
    }

    if (pathname === "/api/appearance") {
      sendJson(res, 200, { spaces: {} });
      return;
    }

    if (pathname === "/api/release-notes") {
      sendJson(res, 200, { entries: [], unread: false });
      return;
    }

    if (pathname === "/api/artifacts") {
      sendJson(res, 200, {
        artifacts: Array.from(this.artifacts.values()).map((a) => ({
          space: a.space,
          artifact: a.id,
          artifact_kind: a.artifact_kind,
          title: a.title,
          description: a.description,
          version: a.version,
          updated_at: a.updated_at,
        })),
      });
      return;
    }

    const versionMatch = /^\/api\/artifacts\/([^/]+)\/([^/]+)\/versions$/.exec(pathname);
    if (versionMatch) {
      const space = decodeURIComponent(versionMatch[1]!);
      const id = decodeURIComponent(versionMatch[2]!);
      const found = this.artifacts.get(`${space}/${id}`);
      if (!found) {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      sendJson(res, 200, {
        versions: [
          {
            number: found.version,
            message: "Initial",
            author: "Test Reader",
            created_at: found.updated_at,
          },
        ],
      });
      return;
    }

    const exportMatch =
      /^\/api\/(?:artifacts\/([^/]+)\/([^/]+)|shared\/([^/]+))\/export$/.exec(pathname);
    if (exportMatch) {
      this.exportQueries.push(url.search);
      if (this.exportRefusal) {
        sendJson(res, 400, { error: this.exportRefusal });
        return;
      }
      const format = url.searchParams.get("format") ?? "";
      const extension = format === "source" ? "txt" : format;
      res.writeHead(200, {
        "Content-Type": "application/octet-stream",
        "Content-Disposition": `attachment; filename="artifact-v7.${extension}"`,
      });
      res.end("file");
      return;
    }

    const artifactMatch = /^\/api\/artifacts\/([^/]+)\/([^/]+)$/.exec(pathname);
    if (artifactMatch) {
      const space = decodeURIComponent(artifactMatch[1]!);
      const id = decodeURIComponent(artifactMatch[2]!);
      const key = `${space}/${id}`;
      const found = this.artifacts.get(key);
      if (!found) {
        sendJson(res, 404, { error: "not_found" });
        return;
      }
      if (method === "PUT") {
        if (!(this.mayWrite ?? this.mayShare)) {
          sendJson(res, 403, { error: "read_only", detail: "You can read this space, but not change it." });
          return;
        }
        const body = await readJsonBody(req);
        this.artifactEditBodies.push(body);
        if (body.expected_version !== found.version) {
          sendJson(res, 409, {
            error: "version_conflict",
            detail: "This was just changed. Reload and try again.",
          });
          return;
        }
        const updated: TestArtifact = {
          ...found,
          title: typeof body.title === "string" ? body.title : found.title,
          description: typeof body.description === "string" ? body.description : found.description,
          source: typeof body.source === "string" ? body.source : found.source,
          version: found.version + 1,
          updated_at: "2026-12-24T12:30:00Z",
        };
        this.artifacts.set(key, updated);
        sendJson(res, 200, {
          title: updated.title,
          description: updated.description,
          kind: updated.artifact_kind,
          source: updated.source,
          version: updated.version,
          created_at: updated.updated_at,
        });
        return;
      }
      sendJson(res, 200, {
        title: found.title,
        description: found.description,
        artifact_kind: found.artifact_kind,
        source: found.source,
        version: found.version,
        updated_at: found.updated_at,
      });
      return;
    }

    // Serve the built SPA under /app
    if (pathname === "/app" || pathname.startsWith("/app/")) {
      const rel = pathname.replace(/^\/app\/?/, "");
      const distRoot = resolve(DIST_APP);
      if (rel) {
        const candidate = resolve(distRoot, rel);
        if (candidate.startsWith(`${distRoot}/`) && existsSync(candidate)) {
          sendFile(res, candidate, { "Cache-Control": "no-cache" });
          return;
        }
      }
      sendFile(res, join(distRoot, "index.html"), { "Cache-Control": "no-cache" });
      return;
    }

    // Standalone hostile embedder helper for S1.3 wrong-origin viewer check.
    if (pathname === "/wrong-origin-host") {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end(`<!doctype html><html><body>
        <iframe id="v" src="${this.viewOrigin}/frame" sandbox="allow-scripts allow-forms"></iframe>
        <script>
          window.addEventListener("message", function(e) { window.__got = e.data; });
          setTimeout(function() {
            document.getElementById("v").contentWindow.postMessage(
              { type: "reef:show", kind: "html", source: "<h1 id=pwn>pwn</h1>", theme: "light" },
              "*"
            );
          }, 200);
        </script>
      </body></html>`);
      return;
    }

    res.writeHead(404, { "Content-Type": "text/plain" });
    res.end("Not Found");
  }

  private sendCommentPage(url: URL, list: TestArtifactComment[], res: ServerResponse): void {
    const afterParam = url.searchParams.get("after");
    let offset = 0;
    if (afterParam !== null) {
      if (!/^\d+$/.test(afterParam)) {
        sendJson(res, 400, { error: "invalid_cursor", detail: "Invalid cursor." });
        return;
      }
      offset = Number.parseInt(afterParam, 10);
    }
    const page = list.slice(offset, offset + this.commentsPageSize);
    const nextOffset = offset + page.length;
    const remaining = Math.max(0, list.length - nextOffset);
    sendJson(res, 200, {
      comments: page,
      next: remaining > 0 ? String(nextOffset) : null,
      remaining,
    });
  }

  private createCommentRecord(
    body: Record<string, unknown>,
    source: string,
    currentVersion: number,
    existing: TestArtifactComment[],
    fromSpace: boolean,
  ): TestArtifactComment | { error: string; detail: string } {
    const text = typeof body.text === "string" ? body.text.trim() : "";
    if (!text || text.length > 2000) {
      return { error: "invalid_comment", detail: "Comment text must be between 1 and 2,000 characters." };
    }
    const quote = typeof body.quote === "string" ? body.quote : null;
    if (quote !== null && (quote.length > 2000 || !source.includes(quote))) {
      return { error: "invalid_quote", detail: "Quoted passage was not found in this version." };
    }
    const replyTo = typeof body.reply_to === "string" ? body.reply_to : null;
    let threadId = "";
    let version = typeof body.version === "number" ? body.version : currentVersion;
    let resolvedAt: string | null = null;
    if (replyTo) {
      const parent = existing.find((c) => c.id === replyTo);
      if (!parent) {
        return { error: "not_found", detail: "Comment not found." };
      }
      threadId = parent.thread_id;
      version = parent.version;
      resolvedAt = parent.resolved_at;
    }
    const id = `cm-${this.nextCommentSeq++}`;
    if (!threadId) threadId = id;
    return {
      id,
      thread_id: threadId,
      version,
      text,
      quote,
      reply_to: replyTo,
      created_at: "2026-12-24T12:10:00Z",
      resolved_at: resolvedAt,
      state_changed_at: null,
      is_mine: true,
      from_space: fromSpace,
      author_name: "Test Reader",
    };
  }
}

function readJsonBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  return new Promise((resolveBody) => {
    const chunks: Buffer[] = [];
    req.on("data", (chunk) => chunks.push(Buffer.from(chunk)));
    req.on("end", () => {
      try {
        const parsed = JSON.parse(Buffer.concat(chunks).toString("utf8"));
        resolveBody(parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : {});
      } catch {
        resolveBody({});
      }
    });
  });
}

function recordReq(req: IncomingMessage): RecordedRequest {
  return {
    method: req.method ?? "GET",
    url: req.url ?? "/",
    host: String(req.headers.host ?? ""),
    cookie: String(req.headers.cookie ?? ""),
    origin: String(req.headers.origin ?? ""),
    referer: String(req.headers.referer ?? ""),
  };
}
