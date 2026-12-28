/**
 * A Markdown editor that looks like the reading page while you type.
 *
 * The document is the Markdown text itself, never a format of its own that is
 * converted back, so what nobody touches is saved exactly as it was. What the
 * reader sees is decoration on top: marks such as `**` are hidden, and show
 * only where the cursor is. Images and tables are drawn by `renderMarkdown`,
 * so they follow the same safety rules as the reading page.
 *
 * Loaded on demand by `BodyEditor`: people who only read never download it.
 */

import { autocompletion, startCompletion, type Completion, type CompletionContext } from "@codemirror/autocomplete";
import { defaultKeymap, history, historyKeymap, invertedEffects } from "@codemirror/commands";
import { defineLanguageFacet, ensureSyntaxTree, Language, languageDataProp, syntaxTree } from "@codemirror/language";
import {
  EditorSelection, EditorState, StateEffect, StateField, type Extension, type Range,
} from "@codemirror/state";
import {
  Decoration, EditorView, keymap, placeholder, ViewPlugin, WidgetType, type DecorationSet, type ViewUpdate,
} from "@codemirror/view";
import { GFM, parser, type MarkdownConfig } from "@lezer/markdown";

import { onlyWindowsEndings } from "./lineEndings";
import { parseWikiLink, renderMarkdown } from "./markdown";

/** An engram that a link can point to. */
export interface LinkOffer {
  space: string;
  path: string;
  title: string;
}

export type EditorAction = "heading" | "bold" | "italic" | "list" | "checklist" | "link";

/**
 * Where the reader was: how far a heading was from the top of the window. The
 * first heading is 0, and -1 is the start of the text.
 */
export interface ReadingPlace {
  heading: number;
  top: number;
}

export interface LiveEditor {
  view: EditorView;
  run: (action: EditorAction) => void;
  /** Put a heading where it was on the reading page. */
  goTo: (place: ReadingPlace) => void;
}

/* --- the language ---------------------------------------------------------- */

const WIKI_LINK = /^\[\[([^[\]\n]+)\]\]/;

const ADDRESS = /^<(?:[a-z][a-z0-9+.-]{1,31}:[^\s<>]*|[^\s<>@]+@[^\s<>@]+)>/i;

/** `[[links]]`, and HTML as plain text, as the reading page has them. */
const reefMarkdown: MarkdownConfig = {
  defineNodes: ["WikiLink"],
  parseInline: [{
    name: "WikiLink",
    before: "Link",
    parse(cx, next, pos) {
      if (next !== 91 || cx.char(pos + 1) !== 91) return -1;
      const found = WIKI_LINK.exec(cx.slice(pos, cx.end));
      return found ? cx.addElement(cx.elt("WikiLink", pos, pos + found[0].length)) : -1;
    },
  }, {
    // `<https://…>`: the parser takes it for a kind of HTML, which is gone.
    name: "Address",
    before: "Link",
    parse(cx, next, pos) {
      const found = next === 60 ? ADDRESS.exec(cx.slice(pos, cx.end)) : null;
      if (!found) return -1;
      const to = pos + found[0].length;
      return cx.addElement(cx.elt("Autolink", pos, to, [
        cx.elt("LinkMark", pos, pos + 1), cx.elt("URL", pos + 1, to - 1), cx.elt("LinkMark", to - 1, to),
      ]));
    },
  }],
  remove: ["HTMLBlock", "HTMLTag"],
};

const languageData = defineLanguageFacet();
const markdown = new Language(
  languageData,
  parser.configure([GFM, reefMarkdown, {
    props: [languageDataProp.add((type) => (type.isTop ? languageData : undefined))],
  }]),
  [],
  "markdown",
);

const treeOf = (state: EditorState) => ensureSyntaxTree(state, state.doc.length, 100) ?? syntaxTree(state);

/* --- where the marks show -------------------------------------------------- */

const begin = StateEffect.define<null>();

/**
 * Whether somebody has been in the text. Until then no marks show. It stays
 * true: hiding marks when the focus leaves would move the page under a click.
 */
const begun = StateField.define<boolean>({
  create: () => false,
  update: (value, change) => value || change.effects.some((effect) => effect.is(begin)),
});

/** Whether the cursor or the selection touches a range. */
const touches = (state: EditorState, from: number, to: number) =>
  state.field(begun) && state.selection.ranges.some((range) => range.from <= to && range.to >= from);

/* --- what is drawn --------------------------------------------------------- */

/** Something that `renderMarkdown` draws: an image, or a whole table. */
class Drawn extends WidgetType {
  constructor(readonly source: string, readonly space: string, readonly block: boolean) {
    super();
  }

  override eq(other: Drawn) {
    return other.source === this.source && other.space === this.space;
  }

  override toDOM(view: EditorView) {
    const holder: HTMLElement = document.createElement(this.block ? "div" : "span");
    holder.className = this.block ? "live-table" : "live-image";
    // Safe: renderMarkdown always runs its output through DOMPurify.
    holder.innerHTML = renderMarkdown(this.source, this.space);
    const paragraph = holder.querySelector(":scope > p");
    if (paragraph) paragraph.replaceWith(...paragraph.childNodes);
    // An image has no height until it has arrived.
    holder.addEventListener("load", () => view.requestMeasure(), true);
    holder.addEventListener("mousedown", (event) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey) return;
      event.preventDefault();
      view.focus();
      view.dispatch({ selection: { anchor: view.posAtDOM(holder) } });
    });
    // A link in a table opens in a new tab, so the draft stays. A click with
    // the mouse is for editing; the keyboard has no other use for a link.
    for (const anchor of holder.querySelectorAll("a")) anchor.target = "_blank";
    holder.addEventListener("click", (event) => {
      const anchor = (event.target as Element).closest("a");
      if (!anchor) return;
      event.preventDefault();
      if (event.metaKey || event.ctrlKey || event.detail === 0) window.open(anchor.href, "_blank", "noopener");
    });
    return holder;
  }

  override ignoreEvent() {
    return true;
  }
}

class Checkbox extends WidgetType {
  constructor(readonly checked: boolean, readonly label: string) {
    super();
  }

  override eq(other: Checkbox) {
    return other.checked === this.checked && other.label === this.label;
  }

  override toDOM(view: EditorView) {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.className = "task-box";
    this.updateDOM(box);
    box.addEventListener("mousedown", (event) => event.preventDefault());
    box.addEventListener("click", (event) => {
      const at = view.posAtDOM(box);
      const mark = view.state.sliceDoc(at, at + 3);
      if (!/^\[[ xX]\]$/.test(mark)) return event.preventDefault();
      view.dispatch({ changes: { from: at + 1, to: at + 2, insert: mark === "[ ]" ? "x" : " " } });
    });
    return box;
  }

  /** Change the box in place, so it keeps the focus. */
  override updateDOM(box: HTMLElement) {
    (box as HTMLInputElement).checked = this.checked;
    box.setAttribute("aria-label", this.label || "Checkbox");
    return true;
  }

  override ignoreEvent() {
    return true;
  }
}

/** A few characters that stand for others, such as a bullet for a dash. */
class Sign extends WidgetType {
  constructor(readonly text: string, readonly className: string) {
    super();
  }

  override eq(other: Sign) {
    return other.text === this.text && other.className === this.className;
  }

  override toDOM() {
    const sign = document.createElement("span");
    sign.className = this.className;
    sign.textContent = this.text;
    return sign;
  }

  override ignoreEvent() {
    return false;
  }
}

const hidden = Decoration.replace({});

/** Tables. They replace whole lines, which only a state field may do. */
function drawTables(state: EditorState, space: string): DecorationSet {
  const drawn: Range<Decoration>[] = [];
  treeOf(state).iterate({
    enter(node) {
      if (node.name === "Table") {
        const from = state.doc.lineAt(node.from).from;
        const to = state.doc.lineAt(node.to).to;
        if (!touches(state, from, to)) {
          drawn.push(Decoration.replace({
            widget: new Drawn(state.sliceDoc(from, to), space, true), block: true,
          }).range(from, to));
        }
      }
      // A table in a list or a quote keeps its marks, so it stays text.
      return node.name === "Document";
    },
  });
  return Decoration.set(drawn);
}

const tables = (space: string) =>
  StateField.define<DecorationSet>({
    create: (state) => drawTables(state, space),
    update: (_, change) => drawTables(change.state, space),
    provide: (field) => EditorView.decorations.from(field),
  });

const STYLED: Record<string, string> = {
  StrongEmphasis: "live-strong", Emphasis: "live-em", InlineCode: "live-code", Strikethrough: "live-strike",
};

/** Everything but tables, for the part of the text that is on screen. */
function drawMarks(view: EditorView, space: string): DecorationSet {
  const { state } = view;
  const { doc } = state;
  const drawn: Range<Decoration>[] = [];
  /** Lines of list items: how deep, by where the line starts. */
  const lists = new Map<number, number>();
  const code = new Set<number>();

  const add = (decoration: Decoration, from: number, to = from) => drawn.push(decoration.range(from, to));
  const style = (name: string, from: number, to: number) => {
    if (to > from) add(Decoration.mark({ class: name }), from, to);
  };
  const line = (name: string, at: number) => add(Decoration.line({ class: name }), doc.lineAt(at).from);
  /** Hide a mark, or show it quietly where the cursor is. */
  const mark = (from: number, to: number, shown: boolean) => {
    if (shown) style("live-mark", from, to);
    else if (to > from && !doc.sliceString(from, to).includes("\n")) add(hidden, from, to);
  };
  const lineTouched = (at: number) => touches(state, doc.lineAt(at).from, doc.lineAt(at).to);
  /** Hide the space after a mark with the mark. */
  const withSpace = (to: number) => (doc.sliceString(to, to + 1) === " " ? to + 1 : to);

  for (const { from: start, to: end } of view.visibleRanges) {
    /** Call something for each line of a node that is on screen. */
    const eachLine = (from: number, to: number, call: (from: number) => void) => {
      let at = doc.lineAt(Math.max(from, start));
      while (at.from <= Math.min(to, end)) {
        call(at.from);
        if (at.number === doc.lines) break;
        at = doc.line(at.number + 1);
      }
    };

    treeOf(state).iterate({
      from: start,
      to: end,
      enter(node) {
        const { name, from, to } = node;
        if (name === "Table") {
          eachLine(from, to, (at) => { line("live-source", at); code.add(at); });
          return false;
        }
        const heading = /^(?:ATX|Setext)Heading(\d)$/.exec(name);
        if (heading) eachLine(from, to, (at) => line(`live-h live-h${heading[1]}`, at));
        if (STYLED[name]) style(STYLED[name], from, to);

        switch (name) {
          case "HeaderMark":
            // The line under a heading has to stay, or there would be an empty one.
            if (node.node.parent?.name.startsWith("Setext")) style("live-mark", from, to);
            else mark(from, withSpace(to), lineTouched(from));
            break;
          case "EmphasisMark":
          case "CodeMark":
          case "StrikethroughMark": {
            const parent = node.node.parent!;
            if (parent.name !== "FencedCode") mark(from, to, touches(state, parent.from, parent.to));
            break;
          }
          case "Escape":
            mark(from, from + 1, touches(state, from, to));
            break;
          case "FencedCode":
          case "CodeBlock": {
            const shown = touches(state, from, to);
            const fences = new Set(node.node.getChildren("CodeMark").map((each) => doc.lineAt(each.from).from));
            eachLine(from, to, (at) => {
              code.add(at);
              const { to: until } = doc.lineAt(at);
              line(fences.has(at) ? "live-pre live-fence" : "live-pre", at);
              if (fences.has(at)) mark(at, until, shown);
            });
            return false;
          }
          case "Blockquote":
            eachLine(from, to, (at) => line("live-quote", at));
            break;
          case "QuoteMark":
            mark(from, withSpace(to), lineTouched(from));
            break;
          case "HorizontalRule":
            if (!lineTouched(from)) add(Decoration.replace({ widget: new Sign("", "live-rule") }), from, to);
            break;
          case "ListItem": {
            let depth = 0;
            for (let up = node.node.parent; up; up = up.parent) if (/List$/.test(up.name)) depth += 1;
            eachLine(from, to, (at) => lists.set(at, depth));
            break;
          }
          case "ListMark": {
            const item = node.node.parent!;
            if (item.getChild("Task")) mark(from, withSpace(to), false);
            else if (item.parent?.name === "OrderedList") style("live-number", from, withSpace(to));
            else if (touches(state, from, to)) style("live-number", from, withSpace(to));
            else {
              const sign = lists.get(doc.lineAt(from).from) === 1 ? "•" : "◦";
              add(Decoration.replace({ widget: new Sign(sign, "live-bullet") }), from, withSpace(to));
            }
            break;
          }
          case "TaskMarker": {
            const checked = /x/i.test(doc.sliceString(from, to));
            const label = doc.sliceString(to, doc.lineAt(from).to).trim();
            add(Decoration.replace({ widget: new Checkbox(checked, label) }), from, withSpace(to));
            break;
          }
          case "Image": {
            const source = doc.sliceString(from, to);
            if (touches(state, from, to) || source.includes("\n")) style("live-mark", from, to);
            else add(Decoration.replace({ widget: new Drawn(source, space, false) }), from, to);
            return false;
          }
          case "Link": {
            const url = node.node.getChild("URL");
            const [open, close] = node.node.getChildren("LinkMark");
            // Without an address it is `[text][name]`, or no link at all.
            if (!url || !open || !close) return undefined;
            const shown = touches(state, from, to);
            mark(from, open.to, shown);
            const address = doc.sliceString(url.from, url.to);
            const inside = /^artifact\//i.test(address);
            add(Decoration.mark({
              class: inside ? "live-wiki" : "live-link",
              attributes: { title: address, "data-link": doc.sliceString(from, to) },
            }), open.to, Math.max(close.from, open.to + 1));
            mark(close.from, to, shown);
            break;
          }
          case "Autolink":
            mark(from, from + 1, touches(state, from, to));
            mark(to - 1, to, touches(state, from, to));
            break;
          case "URL":
            if (!/^(?:Link|Image|LinkReference)$/.test(node.node.parent?.name ?? "")) {
              const address = doc.sliceString(from, to);
              add(Decoration.mark({ class: "live-link", attributes: { "data-link": address } }), from, to);
            }
            break;
          case "WikiLink": {
            const source = doc.sliceString(from, to);
            const inner = source.slice(2, -2);
            const link = parseWikiLink(inner, space);
            // The reading page leaves this as it is written, too.
            if (!link) break;
            const attributes = { title: link.title, "data-link": source };
            if (touches(state, from, to)) {
              add(Decoration.mark({ class: "live-wiki live-open", attributes }), from, to);
              break;
            }
            add(Decoration.replace({ widget: new WikiName(link.label, link.otherSpace, attributes) }), from, to);
            break;
          }
        }
        return undefined;
      },
    });

    eachLine(start, end, (at) => {
      if (code.has(at)) return;
      const { text } = doc.lineAt(at);
      if (!text.trim()) line("live-gap", at);
      const depth = lists.get(at);
      if (depth) {
        add(Decoration.line({ class: "live-item", attributes: { style: `--depth:${depth}` } }), at);
        const indent = /^[ \t]*/.exec(text)![0].length;
        if (indent && indent < text.length) mark(at, at + indent, touches(state, at, at + indent - 1));
      }
    });
  }
  return Decoration.set(drawn, true);
}

/** The name of a linked engram, as the reading page shows it. */
class WikiName extends WidgetType {
  constructor(readonly label: string, readonly space: string | null, readonly attributes: Record<string, string>) {
    super();
  }

  override eq(other: WikiName) {
    return other.attributes["data-link"] === this.attributes["data-link"] && other.space === this.space;
  }

  override toDOM() {
    const name = document.createElement("span");
    name.className = "live-wiki";
    for (const [key, value] of Object.entries(this.attributes)) name.setAttribute(key, value);
    if (this.space) {
      const space = document.createElement("span");
      space.className = "wikilink-space";
      space.textContent = this.space;
      name.append(space, " ");
    }
    name.append(this.label);
    return name;
  }

  override ignoreEvent() {
    return false;
  }
}

/**
 * The marks of checklist items, which stay hidden. The cursor steps over each
 * in one go, and Backspace takes one away as a whole.
 */
const wholeMarks = EditorView.atomicRanges.of((view) => {
  const { state } = view;
  const found: Range<Decoration>[] = [];
  for (const { from, to } of view.visibleRanges) {
    treeOf(state).iterate({
      from,
      to,
      enter(node) {
        const list = node.name === "TaskMarker" ? node.node.parent?.parent?.getChild("ListMark") : null;
        if (list) found.push(hidden.range(list.from, Math.min(node.to + 1, state.doc.lineAt(node.to).to)));
      },
    });
  }
  return Decoration.set(found, true);
});

const marks = (space: string) =>
  ViewPlugin.fromClass(class {
    decorations: DecorationSet;
    constructor(view: EditorView) {
      this.decorations = drawMarks(view, space);
    }
    update(update: ViewUpdate) {
      if (
        update.docChanged || update.viewportChanged || update.selectionSet ||
        update.startState.field(begun) !== update.state.field(begun) ||
        syntaxTree(update.startState) !== syntaxTree(update.state)
      ) {
        this.decorations = drawMarks(update.view, space);
      }
    }
  }, { decorations: (plugin) => plugin.decorations });

/** Follow a link with Ctrl or Cmd, in a new tab, so the draft stays. */
const follow = (space: string) =>
  EditorView.domEventHandlers({
    mousedown(event) {
      if (event.button !== 0 || !(event.metaKey || event.ctrlKey)) return false;
      const source = (event.target as Element).closest("[data-link]")?.getAttribute("data-link");
      if (!source) return false;
      // The reading page decides where it goes, and what is no link at all.
      const holder = document.createElement("div");
      holder.innerHTML = renderMarkdown(source, space);
      const href = holder.querySelector("a")?.getAttribute("href");
      if (!href) return false;
      event.preventDefault();
      window.open(href, "_blank", "noopener");
      return true;
    },
  });

/* --- links to engrams ------------------------------------------------------ */

/** Write a link to an engram, or null when its path cannot be written as one. */
export function writeLink(offer: LinkOffer, space: string): string | null {
  const target = offer.space === space ? offer.path : `${offer.space}:${offer.path}`;
  if (/[[\]\n|]/.test(target)) return null;
  return parseWikiLink(target, space)?.title === `${offer.space}:${offer.path}` ? target : null;
}

const suggest = (space: string, offers: () => LinkOffer[]) => (context: CompletionContext) => {
  const typed = context.matchBefore(/\[\[[^[\]\n|#]*/);
  if (!typed) return null;
  return {
    from: typed.from + 2,
    options: offers().flatMap((offer): Completion[] => {
      const target = writeLink(offer, space);
      if (!target) return [];
      return [{
        label: offer.title || offer.path,
        detail: offer.space,
        apply(view, _, from, to) {
          // What is left of the link that was here goes, but its name stays.
          const line = view.state.doc.lineAt(to);
          const [rest = "", end = ""] = /^[^[\]|]*(\]\]|\|[^[\]]*\]\])/.exec(line.text.slice(to - line.from)) ?? [];
          const insert = `${target}${end || "]]"}`;
          view.dispatch({ changes: { from, to: to + rest.length, insert }, selection: { anchor: from + insert.length } });
        },
      }];
    }),
  };
};

/* --- the toolbar and the keys ---------------------------------------------- */

/**
 * Whether a piece of text is bold (`**`) or italic (`*`) by the asterisks on
 * both sides of it: three of them are both.
 */
function hasSign(state: EditorState, from: number, to: number, sign: string): boolean {
  const before = /\**$/.exec(state.sliceDoc(from - 3, from))![0].length;
  const after = /^\**/.exec(state.sliceDoc(to, to + 3))![0].length;
  const both = Math.min(before, after);
  return sign === "**" ? both >= 2 : both % 2 === 1;
}

/** Put marks around the selection, or take them away. Marks next to a space do not count. */
function wrap(view: EditorView, sign: string): boolean {
  const size = sign.length;
  view.dispatch(view.state.changeByRange((range) => {
    const chosen = view.state.sliceDoc(range.from, range.to);
    const blank = !chosen.trim();
    const from = blank ? range.from : range.from + chosen.length - chosen.trimStart().length;
    const to = blank ? range.to : range.to - chosen.length + chosen.trimEnd().length;
    if (hasSign(view.state, from, to, sign)) {
      return {
        changes: [{ from: from - size, to: from }, { from: to, to: to + size }],
        range: EditorSelection.range(from - size, to - size),
      };
    }
    return {
      changes: [{ from, insert: sign }, { from: to, insert: sign }],
      range: EditorSelection.range(from + size, to + size),
    };
  }));
  return true;
}

const LEAD = /^(\s*)(#{1,6} |[-*+] \[[ xX]\] |[-*+] |\d+[.)] )?/;

/** Start the selected lines with a mark, or take it away where they all have it. */
function startLines(view: EditorView, sign: string, has: RegExp) {
  const { doc, selection } = view.state;
  const first = doc.lineAt(selection.main.from).number;
  const last = doc.lineAt(selection.main.to).number;
  const lines = Array.from({ length: last - first + 1 }, (_, at) => doc.line(first + at))
    .filter((each) => first === last || each.text.trim());
  const found = lines.map((each) => LEAD.exec(each.text)!);
  const off = found.every((lead) => has.test(lead[2] ?? ""));
  const changes = view.state.changes(lines.map((each, at) => {
    const [whole, indent] = found[at]! as unknown as [string, string];
    return { from: each.from + indent.length, to: each.from + whole.length, insert: off ? "" : sign };
  }));
  // Behind the new mark, where the typing goes on.
  view.dispatch({ changes, selection: selection.map(changes, 1) });
}

/** Go on with a list on the next line, and leave it on an empty item. */
function continueList(view: EditorView): boolean {
  const { main } = view.state.selection;
  const line = view.state.doc.lineAt(main.head);
  const lead = /^(\s*)(?:([-*+] )(\[[ xX]\] )?|(\d+)([.)] ))/.exec(line.text);
  if (!main.empty || !lead || main.head < line.from + lead[0].length) return false;
  for (let node = syntaxTree(view.state).resolveInner(line.from + lead[1]!.length, 1); ; node = node.parent!) {
    if (/Code/.test(node.name)) return false;
    if (!node.parent) break;
  }
  if (!line.text.slice(lead[0].length).trim()) {
    view.dispatch({ changes: { from: line.from, to: line.to } });
    return true;
  }
  const sign = lead[4] ? `${Number(lead[4]) + 1}${lead[5]}` : `${lead[2]}${lead[3] ? "[ ] " : ""}`;
  view.dispatch(view.state.replaceSelection(`\n${lead[1]}${sign}`), { scrollIntoView: true });
  return true;
}

const ACTIONS: Record<EditorAction, (view: EditorView) => void> = {
  heading: (view) => startLines(view, "## ", /^#/),
  bold: (view) => wrap(view, "**"),
  italic: (view) => wrap(view, "*"),
  list: (view) => startLines(view, "- ", /^[-*+] $/),
  checklist: (view) => startLines(view, "- [ ] ", /\[/),
  link: (view) => {
    const { from, to } = view.state.selection.main;
    const chosen = view.state.sliceDoc(from, to);
    // Selected words become the name of the link; what cannot be one stays as it is.
    const name = chosen.trim() && !/[[\]|\n]/.test(chosen) ? `|${chosen}]]` : "";
    const at = name ? from : to;
    view.dispatch({ changes: { from: at, to, insert: `[[${name}` }, selection: { anchor: at + 2 } });
    startCompletion(view);
  },
};

/** Where a heading starts, by its number among those that stand on their own. */
function headingAt(state: EditorState, number: number): number | null {
  if (number < 0) return 0;
  let left = number;
  for (let node = treeOf(state).topNode.firstChild; node; node = node.nextSibling) {
    if (/Heading\d$/.test(node.name) && left-- === 0) return node.from;
  }
  return null;
}

export interface LiveEditorOptions {
  parent: HTMLElement;
  body: string;
  space: string;
  label: string;
  describedBy?: string;
  /** The engrams a link can point to, asked again each time. */
  offers: () => LinkOffer[];
  /** How much of the top of the window has something over it. */
  covered: () => number;
  onChange: (body: string) => void;
}

/* --- line endings ---------------------------------------------------------- */

const windows = Decoration.mark({});

/**
 * Which line endings were Windows ones (`\r\n`), as ranges over the `\n` that
 * stands for each while editing. They go back in when the text is saved, so a
 * change to one line leaves the others as they were.
 */
const windowsEndings = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(value, change) {
    const back = change.effects.filter((effect) => effect.is(bringBack)).map(({ value: at }) => windows.range(at, at + 1));
    return value.map(change.changes).update({ add: back, sort: true });
  },
});

/** Where undo has to make an ending a Windows one again. */
const bringBack = StateEffect.define<number>({ map: (at, change) => change.mapPos(at) });

const undoEndings = invertedEffects.of((change) => {
  const lost: StateEffect<number>[] = [];
  change.changes.iterChangedRanges((from, to) => {
    change.startState.field(windowsEndings).between(from, to, (at, end) => {
      if (at >= from && end <= to) lost.push(bringBack.of(at));
    });
  });
  return lost;
});

function endingsOf(body: string): DecorationSet {
  const found: Range<Decoration>[] = [];
  for (const { index } of body.matchAll(/\r\n/g)) {
    // Each ending before this one is a character shorter by now.
    const at = index - found.length;
    found.push(windows.range(at, at + 1));
  }
  return Decoration.set(found);
}

/** The text as it is saved. */
function textOf(state: EditorState, allWindows: boolean): string {
  const text = state.doc.sliceString(0, state.doc.length, "\n");
  if (allWindows) return text.replaceAll("\n", "\r\n");
  let saved = "";
  let from = 0;
  for (const each = state.field(windowsEndings).iter(); each.value; each.next()) {
    saved += `${text.slice(from, each.from)}\r`;
    from = each.from;
  }
  return saved + text.slice(from);
}

export function createLiveEditor({
  parent, body, space, label, describedBy, offers, covered, onChange,
}: LiveEditorOptions): LiveEditor {
  // Where all are Windows ones, new lines get them too.
  const allWindows = onlyWindowsEndings(body);
  const extensions: Extension[] = [
    EditorState.lineSeparator.of("\n"),
    windowsEndings.init(() => endingsOf(body)),
    undoEndings,
    EditorView.clipboardInputFilter.of((text) => text.replace(/\r\n?/g, "\n")),
    markdown,
    begun,
    EditorView.focusChangeEffect.of((_, focusing) => (focusing ? begin.of(null) : null)),
    tables(space),
    marks(space),
    wholeMarks,
    EditorView.scrollMargins.of(() => ({ top: covered() + 8 })),
    follow(space),
    history(),
    EditorView.lineWrapping,
    placeholder("Write something…"),
    autocompletion({ override: [suggest(space, offers)], icons: false }),
    keymap.of([
      { key: "Mod-b", run: (view) => wrap(view, "**") },
      { key: "Mod-i", run: (view) => wrap(view, "*") },
      { key: "Enter", run: continueList },
      ...historyKeymap,
      // Tab is not among these: it goes to the next field, as everywhere.
      ...defaultKeymap,
    ]),
    EditorView.contentAttributes.of({
      "aria-label": label,
      ...(describedBy ? { "aria-describedby": describedBy } : {}),
      // Prose, not code: let phones correct and capitalise.
      spellcheck: "true",
      autocorrect: "on",
      autocapitalize: "sentences",
    }),
    EditorView.updateListener.of((update) => {
      if (update.docChanged) onChange(textOf(update.state, allWindows));
    }),
  ];
  const view = new EditorView({ parent, state: EditorState.create({ doc: body.replaceAll("\r\n", "\n"), extensions }) });
  return {
    view,
    run(action) {
      view.focus();
      ACTIONS[action](view);
    },
    goTo({ heading, top }) {
      const at = headingAt(view.state, heading);
      if (at === null) return;
      view.dispatch({ effects: EditorView.scrollIntoView(at, { y: "start" }) });
      // The editor guesses the height of what it has not drawn yet, so it takes
      // a few frames before the heading is where it belongs.
      let frames = 6;
      const settle = () => {
        const now = view.coordsAtPos(at)?.top;
        if (now !== undefined) window.scrollBy(0, now - top);
        if (--frames > 0) requestAnimationFrame(settle);
      };
      requestAnimationFrame(settle);
    },
  };
}
