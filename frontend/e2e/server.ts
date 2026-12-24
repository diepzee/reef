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

export interface TestArtifact {
  id: string;
  space: string;
  title: string;
  description: string;
  artifact_kind: "html" | "react" | "mermaid" | "svg" | "markdown";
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

/** Build the exact `/frame` CSP header specified in docs/plans/2026-12-24-artifact-parity.md. */
export function framePolicyHeader(appOrigin: string, viewOrigin: string): string {
  return [
    "default-src 'none'",
    `script-src 'unsafe-inline' 'unsafe-eval' blob: ${viewOrigin}/lib/ https://cdnjs.cloudflare.com https://cdn.jsdelivr.net`,
    "style-src 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
    "font-src data: https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
    "img-src data: blob:",
    "media-src data: blob:",
    "connect-src 'none'",
    "frame-src 'none'",
    "form-action 'none'",
    "base-uri 'none'",
    `frame-ancestors ${appOrigin}`,
  ].join("; ");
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

  public sinkRequests: RecordedRequest[] = [];
  public sinkWsUpgrades: RecordedRequest[] = [];
  public tcpProbeConnections = 0;
  public udpPackets: Buffer[] = [];
  public secretApiCalls: RecordedRequest[] = [];
  public viewLibCalls: string[] = [];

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
  }

  setArtifact(artifact: TestArtifact): void {
    this.artifacts.set(`${artifact.space}/${artifact.id}`, artifact);
  }

  async start(): Promise<void> {
    if (!existsSync(join(DIST_APP, "index.html")) || !existsSync(join(DIST_VIEW, "index.html"))) {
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
    const host = (req.headers.host ?? "").toLowerCase();
    const url = new URL(req.url ?? "/", `http://${host || "localhost"}`);

    if (host.startsWith("view.localhost")) {
      this.handleViewHost(url.pathname, res);
      return;
    }
    this.handleAppHost(req, url, res);
  }

  private handleViewHost(pathname: string, res: ServerResponse): void {
    if (pathname === "/frame") {
      const rawHtml = readFileSync(join(DIST_VIEW, "index.html"), "utf8");
      const html = this.keepPlaceholderRaw
        ? rawHtml
        : rawHtml.replace("__REEF_APP_ORIGIN__", this.appOrigin);
      res.writeHead(200, {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-cache",
        "Content-Security-Policy": framePolicyHeader(this.appOrigin, this.viewOrigin),
        "Origin-Agent-Cluster": "?1",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy":
          "camera=(), microphone=(), geolocation=(), clipboard-read=(), payment=()",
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

  private handleAppHost(req: IncomingMessage, url: URL, res: ServerResponse): void {
    const pathname = url.pathname;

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

    const artifactMatch = /^\/api\/artifacts\/([^/]+)\/([^/]+)$/.exec(pathname);
    if (artifactMatch) {
      const space = decodeURIComponent(artifactMatch[1]!);
      const id = decodeURIComponent(artifactMatch[2]!);
      const found = this.artifacts.get(`${space}/${id}`);
      if (!found) {
        sendJson(res, 404, { error: "not_found" });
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
        <iframe id="v" src="${this.viewOrigin}/frame" sandbox="allow-scripts"></iframe>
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
}

function recordReq(req: IncomingMessage): RecordedRequest {
  return {
    method: req.method ?? "GET",
    url: req.url ?? "/",
    host: String(req.headers.host ?? ""),
    cookie: String(req.headers.cookie ?? ""),
    origin: String(req.headers.origin ?? ""),
  };
}
