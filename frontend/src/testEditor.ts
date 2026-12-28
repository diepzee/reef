/** The engram editor in tests: jsdom has no layout, and typing goes past the DOM. */

import { EditorView } from "@codemirror/view";
import { act, screen } from "@testing-library/react";

// The editor measures text, which jsdom cannot.
window.requestAnimationFrame ??= (call) => window.setTimeout(() => call(0), 0);
window.cancelAnimationFrame ??= (id) => window.clearTimeout(id);
Range.prototype.getClientRects ??= () => [] as unknown as DOMRectList;
Range.prototype.getBoundingClientRect ??= () => new DOMRect();

/** The editor of the body, once it has loaded. */
export async function bodyEditor(): Promise<EditorView> {
  return EditorView.findFromDOM(await screen.findByLabelText("Body"))!;
}

/** Replace the whole body. */
export async function writeBody(text: string): Promise<void> {
  const view = await bodyEditor();
  act(() => view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: text } }));
}
