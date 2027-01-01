import { expect, test } from "bun:test";
import { activationReturnPath, ENTRY_TOKENS, entryAssistant, entryPath, readEntry } from "./activationEntry";
import { loginUrl } from "./loginUrl";

test("only one fixed token is an entry; missing is direct and malformed is unknown", () => {
  expect(readEntry("")).toBeNull();
  for (const token of ENTRY_TOKENS) expect(readEntry(`?entry=${token}`)).toBe(token);
  for (const query of ["?entry=", "?entry=expired-trip-link", "?entry=home&entry=home", "?entry=home&entry=secret", "?entry=Guide-Claude", "?entry=%2F%2Fevil.test"]) {
    expect(readEntry(query)).toBe("unknown");
    expect(entryPath(readEntry(query))).toBe("/connect");
  }
});

test("workflow URLs contain only the fixed hint", () => {
  expect(entryPath("guide-pdf")).toBe("/add?entry=guide-pdf");
  expect(entryPath("guide-chatgpt")).toBe("/connect?entry=guide-chatgpt");
  expect(entryPath("example-trip")).toBe("/example-trip?entry=example-trip");
  expect(entryAssistant("directory-chatgpt")).toBe("ChatGPT");
  expect(entryAssistant("directory-claude")).toBe("Claude");
  expect(entryAssistant("directory-mcp")).toBe("Other MCP client");
  expect(entryAssistant("compare-native-memory")).toBeUndefined();
});

test("activation login and ended-session returns drop arbitrary metadata", () => {
  for (const pathname of ["/app", "/app/", "/app/connect", "/app/add", "/app/example-trip"]) {
    const location = { pathname, search: "?entry=guide-pdf&filename=private.pdf&token=secret", hash: "#text=secret" };
    expect(activationReturnPath(location)).toBe(`${pathname}?entry=guide-pdf`);
    const login = new URL(loginUrl(location), "https://reef.test");
    expect(login.searchParams.get("return_to")).toBe(`${pathname}?entry=guide-pdf`);
    expect(login.href).not.toContain("secret");
  }
  expect(activationReturnPath({ pathname: "/app/connect", search: "?entry=secret&entry=home" })).toBe("/app/connect?entry=unknown");
});
