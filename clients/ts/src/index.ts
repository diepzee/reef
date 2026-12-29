#!/usr/bin/env node
/** reef — thin authenticated client over the remote MCP endpoint. */
import { Help, jsonSource } from "./tools.js";
import { resetTestAccount } from "./reset.js";
import { uploadFile } from "./upload.js";
import { join } from "node:path";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { UnauthorizedError } from "@modelcontextprotocol/sdk/client/auth.js";
import { parseArgs, UsageError, USAGE } from "./args.js";
import { CliOAuthProvider, StateFile, configDir } from "./auth.js";
import { packageVersion } from "./version.js";

function printJson(value: unknown, compact: boolean): void {
  console.log(JSON.stringify(value, null, compact ? undefined : 2));
}

async function connect(url: string, provider: CliOAuthProvider | string): Promise<Client> {
  const client = new Client({ name: "reef-cli-node", version: packageVersion() });
  const options =
    typeof provider === "string"
      ? { requestInit: { headers: { Authorization: `Bearer ${provider}` } } }
      : { authProvider: provider };
  const attempt = async () => {
    const transport = new StreamableHTTPClientTransport(new URL(url), options);
    await client.connect(transport);
    return transport;
  };
  try {
    await attempt();
  } catch (error) {
    if (error instanceof UnauthorizedError && typeof provider !== "string") {
      const code = await provider.waitForCode();
      const transport = new StreamableHTTPClientTransport(new URL(url), options);
      await transport.finishAuth(code);
      provider.close();
      await client.connect(new StreamableHTTPClientTransport(new URL(url), options));
    } else {
      throw error;
    }
  }
  return client;
}

async function main(): Promise<number> {
  const parsed = parseArgs(process.argv.slice(2), process.env);
  const store = new StateFile(join(configDir(process.env), "oauth-node.json"));

  if (parsed.command.kind === "logout") {
    const removed = store.delete(parsed.url);
    printJson({ logged_out: removed, url: parsed.url }, parsed.compact);
    return 0;
  }

  const oauth = new CliOAuthProvider(parsed.url, store);
  const { command } = parsed;
  if (command.kind === "token") {
    const cached = await oauth.cachedToken(command.refreshWithin);
    if ("error" in cached) {
      console.error(JSON.stringify(cached));
      return 1;
    }
    console.log(cached.token);
    return 0;
  }
  const args = command.kind === "call" ? jsonSource(command.args) : {};
  if (typeof args !== "object" || args === null || Array.isArray(args))
    throw new UsageError("call arguments must be a JSON object");

  const token = command.kind === "login" ? undefined : process.env.REEF_ACCESS_TOKEN;
  let client: Client | undefined;
  try {
    if (command.kind === "reset-test-account" || command.kind === "upload") {
      let bearer = token;
      if (!bearer) {
        const cached = await oauth.cachedToken(60);
        if ("token" in cached) bearer = cached.token;
        else if (cached.error === "not_signed_in") {
          await oauth.listen();
          client = await connect(parsed.url, oauth);
          bearer = oauth.tokens()?.access_token;
        }
      }
      const result = bearer
        ? command.kind === "upload"
          ? await uploadFile(parsed.url, bearer, command.file, command.fields)
          : await resetTestAccount(parsed.url, bearer, command.timeout)
        : { error: "server_error" };
      printJson(result, parsed.compact);
      return "error" in result ? 1 : 0;
    }
    if (!token) await oauth.listen();
    client = await connect(parsed.url, token || oauth);
    if (command.kind === "login") {
      await client.ping();
      printJson({ logged_in: true, url: parsed.url }, parsed.compact);
    } else if (command.kind === "tools") {
      const first = await client.listTools();
      let cursor = first.nextCursor;
      while (cursor) {
        const page = await client.listTools({ cursor });
        first.tools.push(...page.tools);
        cursor = page.nextCursor;
      }
      delete first.nextCursor;
      printJson(first, parsed.compact);
    } else {
      const result = await client.callTool({
        name: command.tool,
        arguments: args as Record<string, unknown>,
      });
      const structured = result.structuredContent as Record<string, unknown> | undefined;
      const meta = result._meta as { fastmcp?: { wrap_result?: boolean } } | undefined;
      const data = meta?.fastmcp?.wrap_result ? structured?.result : structured;
      // Preserve the raw SDK envelope for existing "call" scripts.
      printJson(
        command.named
          ? {
              content: result.content,
              structured_content: structured ?? null,
              meta: meta ?? null,
              data: data ?? null,
              is_error: Boolean(result.isError),
            }
          : result,
        parsed.compact,
      );
      if (result.isError || (data && typeof data === "object" && "error" in data)) return 1;
    }
    return 0;
  } finally {
    oauth.close();
    await client?.close();
  }
}

main().then(
  (status) => process.exit(status),
  (error) => {
    if (error instanceof Help) {
      console.log(error.message);
      process.exit(0);
    }
    if (error instanceof UsageError) {
      console.error(error.message || USAGE);
      process.exit(2);
    }
    console.error(`reef: ${error instanceof Error ? error.message : String(error)}`);
    process.exit(1);
  },
);
