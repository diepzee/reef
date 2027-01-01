import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";
const preview = { token: "consent", text: "Launch on 8 May.", effect: "The original becomes a pointer.", recipient: "bob@example.test", destination: "team", path: "launch.md", members: [{ name: "Alice", email: "alice@example.test" }], access: "All current and future notes are shared.", original_moves: true };
let reject = false;
const send = mock(async (_method: string, _path: string, body: any) => {
  if (reject) throw new Error("offline");
  return body.confirm ? { email: body.email, link: "/app/invited/space/note/note?entry=invitation", message: "Sign in with bob@example.test" } : preview;
});
mock.module("../api", () => ({ ...wholeApi, apiGet: async () => ({ spaces: ["team"] }), apiSend: send }));
const { NoteInvitation } = await import("./NoteInvitation");
beforeEach(() => { reject = false; send.mockClear(); });
afterEach(cleanup);
async function start() {
  render(<MemoryRouter><NoteInvitation note={{ space: "personal", path: "launch.md" }} /></MemoryRouter>);
  fireEvent.click(screen.getByText("Invite a colleague from this note"));
  await waitFor(() => expect((screen.getByLabelText("Destination shared space") as HTMLSelectElement).value).toBe("team"));
  fireEvent.change(screen.getByLabelText("Recipient email"), { target: { value: "bob@example.test" } });
}
test("cancel before and after the exact preview never confirms", async () => {
  await start(); fireEvent.click(screen.getByText("Cancel")); expect(send).toHaveBeenCalledTimes(0);
  cleanup(); await start(); fireEvent.click(screen.getByText("Review sharing"));
  await screen.findByText("Exact text to share");
  for (const text of [preview.text, preview.effect, preview.access]) expect(screen.getByText(text)).toBeTruthy();
  fireEvent.click(screen.getByText("Cancel")); expect(send).toHaveBeenCalledTimes(1);
  expect(send.mock.calls[0]![2].confirm).toBeUndefined();
});
test("passage confirmation and retry preserve every choice", async () => {
  await start();
  fireEvent.change(screen.getByLabelText("Material to share"), { target: { value: "passage" } });
  fireEvent.change(screen.getByLabelText("Exact passage from the source"), { target: { value: preview.text } });
  fireEvent.change(screen.getByLabelText("New shared note path"), { target: { value: "selected.md" } });
  fireEvent.click(screen.getByText("Review sharing")); await screen.findByText("Exact text to share");
  const original = send.mock.calls[0]![2];
  expect(original).toMatchObject({ section: preview.text, to_path: "selected.md", email: "bob@example.test" });
  reject = true; fireEvent.click(screen.getByText("Confirm sharing and invitation")); await screen.findByRole("alert");
  reject = false; fireEvent.click(screen.getByText("Confirm sharing and invitation")); await screen.findByText(/Access is ready/);
  expect(send.mock.calls[1]![2]).toEqual({ ...original, confirm: "consent" });
  expect(send.mock.calls[2]![2]).toEqual(send.mock.calls[1]![2]);
});
