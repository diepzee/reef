/**
 * RFC 4180 CSV parser/serializer, formula reference rewriter, and
 * Excel-compatible formula evaluator for `sheet` artifacts.
 *
 * Zero dependencies, no `eval`/`Function`, no URL or network functions, cycle
 * detection (`#CIRC!`), unknown functions (`#NAME?`), linear-time wildcards,
 * 50,000-cell grid cap, 32,767-char string cap, and whole-sheet step, depth
 * and wall-clock caps. Non-formula cells always display verbatim and are never
 * hidden by budget exhaustion. Computed results are display-only and never
 * written back into the CSV source.
 */

export type ExcelError =
  | "#DIV/0!"
  | "#VALUE!"
  | "#REF!"
  | "#NAME?"
  | "#N/A"
  | "#NUM!"
  | "#CIRC!"
  | "#CALC!";

export type CellValue =
  | { kind: "empty" }
  | { kind: "number"; value: number }
  | { kind: "string"; value: string }
  | { kind: "boolean"; value: boolean }
  | { kind: "error"; code: ExcelError };

export interface SheetEvalResult {
  tooLarge: boolean;
  rowCount: number;
  rows: string[][];
  colCount: number;
  values: CellValue[][];
  display: string[][];
}

export const MAX_GRID_CELLS = 50_000;
export const MAX_STRING_LENGTH = 32_767;
export const MAX_TOTAL_DISPLAY_CHARS = 2_000_000;

const MAX_TOTAL_OPS = 2_000_000;
/** How deep one formula may nest. */
const MAX_DEPTH = 128;
/** How deep an answer may go, over long sums and cells that refer to each other. */
const MAX_EVAL_DEPTH = 512;
const MAX_TIME_MS = 400;
const MAX_COL_INDEX = 16_383; // Excel XFD
const MAX_ROW_INDEX = 1_048_575;

const EXCEL_ERRORS: ReadonlySet<string> = new Set([
  "#DIV/0!",
  "#VALUE!",
  "#REF!",
  "#NAME?",
  "#N/A",
  "#NUM!",
  "#CIRC!",
  "#CALC!",
]);

/** Convert a 0-based column index to Excel column letters (0 -> "A", 26 -> "AA"). */
export function columnLetter(index: number): string {
  let n = index + 1;
  let out = "";
  while (n > 0) {
    const rem = (n - 1) % 26;
    out = String.fromCharCode(65 + rem) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

export interface AnchoredCellRef {
  row: number;
  col: number;
  absRow: boolean;
  absCol: boolean;
}

/** Parse an Excel A1 reference (preserving `$` anchor flags) to 0-based coordinates. */
export function parseAnchoredCellRef(raw: string): AnchoredCellRef | null {
  const m = /^(\$?)([A-Za-z]{1,3})(\$?)([1-9][0-9]*)$/.exec(raw);
  if (!m) return null;
  const letters = m[2]!.toUpperCase();
  let col = 0;
  for (let i = 0; i < letters.length; i += 1) {
    col = col * 26 + (letters.charCodeAt(i) - 64);
  }
  col -= 1;
  const row = Number.parseInt(m[4]!, 10) - 1;
  if (col < 0 || col > MAX_COL_INDEX || row < 0 || row > MAX_ROW_INDEX) return null;
  return { row, col, absCol: m[1] === "$", absRow: m[3] === "$" };
}

/** Parse an Excel A1 reference (with optional `$` anchors) to 0-based `{ row, col }`. */
export function parseCellRef(raw: string): { row: number; col: number } | null {
  const parsed = parseAnchoredCellRef(raw);
  return parsed ? { row: parsed.row, col: parsed.col } : null;
}

function formatAnchoredCellRef(ref: AnchoredCellRef): string {
  return `${ref.absCol ? "$" : ""}${columnLetter(ref.col)}${ref.absRow ? "$" : ""}${ref.row + 1}`;
}

/**
 * Rewrite cell references and ranges in a formula when a row or column is
 * removed, matching Excel: later references shift, ranges shrink, references
 * to a deleted cell or single-cell range become `#REF!`, `$` anchors stay,
 * and quoted strings, function names and numbers such as `1e5` are untouched.
 */
export function rewriteFormulaOnRemove(
  formula: string,
  axis: "row" | "col",
  removedIndex: number,
): string {
  if (!formula.startsWith("=")) return formula;
  const expr = formula.slice(1);
  const len = expr.length;
  let i = 0;
  let out = "=";

  function readIdent(start: number): [string, number] {
    let j = start + 1;
    while (
      j < len &&
      ((expr[j]! >= "A" && expr[j]! <= "Z") ||
        (expr[j]! >= "a" && expr[j]! <= "z") ||
        (expr[j]! >= "0" && expr[j]! <= "9") ||
        expr[j] === "$" ||
        expr[j] === "_" ||
        expr[j] === ".")
    ) {
      j += 1;
    }
    return [expr.slice(start, j), j];
  }

  function shiftSingle(ref: AnchoredCellRef): string {
    const coord = axis === "row" ? ref.row : ref.col;
    if (coord === removedIndex) return "#REF!";
    if (coord > removedIndex) {
      return formatAnchoredCellRef(
        axis === "row" ? { ...ref, row: ref.row - 1 } : { ...ref, col: ref.col - 1 },
      );
    }
    return formatAnchoredCellRef(ref);
  }

  function shiftRange(a: AnchoredCellRef, b: AnchoredCellRef): string {
    const ca = axis === "row" ? a.row : a.col;
    const cb = axis === "row" ? b.row : b.col;
    const lo = Math.min(ca, cb);
    const hi = Math.max(ca, cb);
    if (lo === removedIndex && hi === removedIndex) return "#REF!";

    let na = ca;
    let nb = cb;
    if (removedIndex < lo) {
      na = ca - 1;
      nb = cb - 1;
    } else if (removedIndex >= lo && removedIndex <= hi) {
      // Shrink the range by 1 at its upper bound while preserving endpoint order.
      if (ca >= cb) na = ca - 1;
      else nb = cb - 1;
    }
    const ra = axis === "row" ? { ...a, row: na } : { ...a, col: na };
    const rb = axis === "row" ? { ...b, row: nb } : { ...b, col: nb };
    return `${formatAnchoredCellRef(ra)}:${formatAnchoredCellRef(rb)}`;
  }

  while (i < len) {
    const ch = expr[i]!;
    // Quoted strings: copy verbatim.
    if (ch === '"') {
      let j = i + 1;
      while (j < len) {
        if (expr[j] === '"') {
          if (expr[j + 1] === '"') j += 2;
          else {
            j += 1;
            break;
          }
        } else {
          j += 1;
        }
      }
      out += expr.slice(i, j);
      i = j;
      continue;
    }

    // Error literals such as #REF!, #DIV/0!: copy verbatim.
    if (ch === "#") {
      let j = i + 1;
      while (j < len && /[A-Za-z0-9/!?]/.test(expr[j]!)) j += 1;
      out += expr.slice(i, j);
      i = j;
      continue;
    }

    // Numbers including scientific notation (e.g. 1e5, 2.5E-3): copy verbatim.
    if ((ch >= "0" && ch <= "9") || (ch === "." && i + 1 < len && expr[i + 1]! >= "0" && expr[i + 1]! <= "9")) {
      let j = i;
      while (j < len && expr[j]! >= "0" && expr[j]! <= "9") j += 1;
      if (j < len && expr[j] === ".") {
        j += 1;
        while (j < len && expr[j]! >= "0" && expr[j]! <= "9") j += 1;
      }
      if (j < len && (expr[j] === "e" || expr[j] === "E")) {
        const expStart = j;
        j += 1;
        if (j < len && (expr[j] === "+" || expr[j] === "-")) j += 1;
        const digitsStart = j;
        while (j < len && expr[j]! >= "0" && expr[j]! <= "9") j += 1;
        if (j === digitsStart) j = expStart;
      }
      out += expr.slice(i, j);
      i = j;
      continue;
    }

    // Identifiers, function names, cell references, and ranges.
    if ((ch >= "A" && ch <= "Z") || (ch >= "a" && ch <= "z") || ch === "$" || ch === "_") {
      const [ident, nextIdx] = readIdent(i);
      // Function call (e.g. LOG10(...)) -> never rewrite.
      if (expr[nextIdx] === "(") {
        out += ident;
        i = nextIdx;
        continue;
      }
      const ref1 = parseAnchoredCellRef(ident);
      if (ref1) {
        if (expr[nextIdx] === ":" && nextIdx + 1 < len) {
          const c2 = expr[nextIdx + 1]!;
          if ((c2 >= "A" && c2 <= "Z") || (c2 >= "a" && c2 <= "z") || c2 === "$") {
            const [ident2, after2] = readIdent(nextIdx + 1);
            const ref2 = expr[after2] !== "(" ? parseAnchoredCellRef(ident2) : null;
            if (ref2) {
              out += shiftRange(ref1, ref2);
              i = after2;
              continue;
            }
          }
        }
        out += shiftSingle(ref1);
        i = nextIdx;
        continue;
      }
      out += ident;
      i = nextIdx;
      continue;
    }

    out += ch;
    i += 1;
  }

  return out;
}

/** Parse RFC 4180 CSV into rows of raw strings. Formulas stay verbatim. */
export function parseCsv(text: string): string[][] {
  if (text.length === 0) return [[""]];
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let fieldStarted = false;
  let inQuotes = false;
  let i = 0;

  while (i < text.length) {
    const ch = text[i]!;
    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i += 2;
        } else {
          inQuotes = false;
          i += 1;
        }
      } else {
        field += ch;
        i += 1;
      }
      continue;
    }

    if (ch === '"' && field.length === 0 && !fieldStarted) {
      inQuotes = true;
      fieldStarted = true;
      i += 1;
    } else if (ch === ",") {
      row.push(field);
      field = "";
      fieldStarted = false;
      i += 1;
    } else if (ch === "\r" || ch === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
      fieldStarted = false;
      if (ch === "\r" && text[i + 1] === "\n") i += 2;
      else i += 1;
    } else {
      field += ch;
      fieldStarted = true;
      i += 1;
    }
  }

  if (fieldStarted || field.length > 0 || row.length > 0) {
    row.push(field);
    rows.push(row);
  }
  return rows.length > 0 ? rows : [[""]];
}

/**
 * Serialize rows of raw strings/formulas to RFC 4180 CSV.
 *
 * A single-column empty row is quoted as `""` so adding an empty row at the
 * end of a one-column sheet survives round-tripping through CSV.
 */
export function serializeCsv(rows: string[][]): string {
  return rows
    .map((row) => {
      if (row.length === 1 && row[0] === "" && rows.length > 1) {
        return '""';
      }
      return row
        .map((cell) => {
          if (/[",\r\n]/.test(cell)) {
            return `"${cell.replaceAll('"', '""')}"`;
          }
          return cell;
        })
        .join(",");
    })
    .join("\n");
}

/** Parse a tab-separated clipboard block (as copied from Excel / Sheets). */
export function parsePastedGrid(text: string): string[][] {
  const cleaned = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").replace(/\n$/, "");
  if (cleaned.length === 0) return [[""]];
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQuotes = false;
  let i = 0;
  while (i < cleaned.length) {
    const ch = cleaned[i]!;
    if (inQuotes) {
      if (ch === '"') {
        if (cleaned[i + 1] === '"') {
          field += '"';
          i += 2;
        } else {
          inQuotes = false;
          i += 1;
        }
      } else {
        field += ch;
        i += 1;
      }
      continue;
    }
    if (ch === '"' && field.length === 0) {
      inQuotes = true;
      i += 1;
    } else if (ch === "\t") {
      row.push(field);
      field = "";
      i += 1;
    } else if (ch === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
      i += 1;
    } else {
      field += ch;
      i += 1;
    }
  }
  row.push(field);
  rows.push(row);
  return rows;
}

// ---------------------------------------------------------------------------
// Formula lexer and recursive-descent parser
// ---------------------------------------------------------------------------

type TokenType =
  | "number"
  | "string"
  | "ident"
  | "error"
  | "op"
  | "lparen"
  | "rparen"
  | "comma"
  | "colon"
  | "percent"
  | "eof";

interface Token {
  type: TokenType;
  value: string;
}

function tokenize(expr: string): Token[] | null {
  const tokens: Token[] = [];
  let i = 0;
  const len = expr.length;

  while (i < len) {
    const ch = expr[i]!;
    if (ch === " " || ch === "\t" || ch === "\n" || ch === "\r") {
      i += 1;
      continue;
    }
    if (ch === '"') {
      let s = "";
      i += 1;
      let closed = false;
      while (i < len) {
        if (expr[i] === '"') {
          if (expr[i + 1] === '"') {
            s += '"';
            i += 2;
          } else {
            closed = true;
            i += 1;
            break;
          }
        } else {
          s += expr[i]!;
          i += 1;
        }
      }
      if (!closed) return null;
      tokens.push({ type: "string", value: s });
      continue;
    }
    if (ch === "#") {
      const start = i;
      i += 1;
      while (i < len && /[A-Za-z0-9/!?]/.test(expr[i]!)) i += 1;
      const upper = expr.slice(start, i).toUpperCase();
      if (EXCEL_ERRORS.has(upper)) {
        tokens.push({ type: "error", value: upper });
        continue;
      }
      return null;
    }
    if ((ch >= "0" && ch <= "9") || (ch === "." && i + 1 < len && expr[i + 1]! >= "0" && expr[i + 1]! <= "9")) {
      const start = i;
      while (i < len && expr[i]! >= "0" && expr[i]! <= "9") i += 1;
      if (i < len && expr[i] === ".") {
        i += 1;
        while (i < len && expr[i]! >= "0" && expr[i]! <= "9") i += 1;
      }
      if (i < len && (expr[i] === "e" || expr[i] === "E")) {
        const expStart = i;
        i += 1;
        if (i < len && (expr[i] === "+" || expr[i] === "-")) i += 1;
        const digitsStart = i;
        while (i < len && expr[i]! >= "0" && expr[i]! <= "9") i += 1;
        if (i === digitsStart) i = expStart;
      }
      tokens.push({ type: "number", value: expr.slice(start, i) });
      continue;
    }
    if ((ch >= "A" && ch <= "Z") || (ch >= "a" && ch <= "z") || ch === "$" || ch === "_") {
      const start = i;
      i += 1;
      while (
        i < len &&
        ((expr[i]! >= "A" && expr[i]! <= "Z") ||
          (expr[i]! >= "a" && expr[i]! <= "z") ||
          (expr[i]! >= "0" && expr[i]! <= "9") ||
          expr[i] === "$" ||
          expr[i] === "_" ||
          expr[i] === ".")
      ) {
        i += 1;
      }
      tokens.push({ type: "ident", value: expr.slice(start, i) });
      continue;
    }
    const two = expr.slice(i, i + 2);
    if (two === "<=" || two === ">=" || two === "<>") {
      tokens.push({ type: "op", value: two });
      i += 2;
      continue;
    }
    if (ch === "+" || ch === "-" || ch === "*" || ch === "/" || ch === "^" || ch === "&" || ch === "=" || ch === "<" || ch === ">") {
      tokens.push({ type: "op", value: ch });
      i += 1;
      continue;
    }
    if (ch === "(") {
      tokens.push({ type: "lparen", value: ch });
      i += 1;
      continue;
    }
    if (ch === ")") {
      tokens.push({ type: "rparen", value: ch });
      i += 1;
      continue;
    }
    if (ch === ",") {
      tokens.push({ type: "comma", value: ch });
      i += 1;
      continue;
    }
    if (ch === ":") {
      tokens.push({ type: "colon", value: ch });
      i += 1;
      continue;
    }
    if (ch === "%") {
      tokens.push({ type: "percent", value: ch });
      i += 1;
      continue;
    }
    return null;
  }

  tokens.push({ type: "eof", value: "" });
  return tokens;
}

type AstNode =
  | { type: "number"; value: number }
  | { type: "string"; value: string }
  | { type: "boolean"; value: boolean }
  | { type: "ref"; row: number; col: number }
  | { type: "range"; r1: number; c1: number; r2: number; c2: number }
  | { type: "error"; code: ExcelError }
  | { type: "unary"; op: "+" | "-" | "%"; arg: AstNode }
  | { type: "binary"; op: string; left: AstNode; right: AstNode }
  | { type: "call"; name: string; args: AstNode[] };

class Parser {
  private pos = 0;
  private depth = 0;

  constructor(private readonly tokens: Token[]) {}

  parse(): AstNode {
    const node = this.parseComparison();
    if (node.type === "error" && node.code === "#CALC!") return node;
    if (this.peek().type !== "eof") return { type: "error", code: "#VALUE!" };
    return node;
  }

  private peek(): Token {
    return this.tokens[this.pos] ?? { type: "eof", value: "" };
  }

  private next(): Token {
    const t = this.peek();
    if (this.pos < this.tokens.length - 1) this.pos += 1;
    return t;
  }

  private parseComparison(): AstNode {
    let left = this.parseConcat();
    while (
      this.peek().type === "op" &&
      (this.peek().value === "=" ||
        this.peek().value === "<>" ||
        this.peek().value === "<" ||
        this.peek().value === "<=" ||
        this.peek().value === ">" ||
        this.peek().value === ">=")
    ) {
      const op = this.next().value;
      const right = this.parseConcat();
      left = { type: "binary", op, left, right };
    }
    return left;
  }

  private parseConcat(): AstNode {
    let left = this.parseAdd();
    while (this.peek().type === "op" && this.peek().value === "&") {
      this.next();
      const right = this.parseAdd();
      left = { type: "binary", op: "&", left, right };
    }
    return left;
  }

  private parseAdd(): AstNode {
    let left = this.parseMul();
    while (this.peek().type === "op" && (this.peek().value === "+" || this.peek().value === "-")) {
      const op = this.next().value;
      const right = this.parseMul();
      left = { type: "binary", op, left, right };
    }
    return left;
  }

  private parseMul(): AstNode {
    let left = this.parsePower();
    while (this.peek().type === "op" && (this.peek().value === "*" || this.peek().value === "/")) {
      const op = this.next().value;
      const right = this.parsePower();
      left = { type: "binary", op, left, right };
    }
    return left;
  }

  /** Excel gives unary +/- higher precedence than `^`, so `-2^2` is `(-2)^2 = 4`. */
  private parsePower(): AstNode {
    let left = this.parsePercent();
    while (this.peek().type === "op" && this.peek().value === "^") {
      this.next();
      const right = this.parsePercent();
      left = { type: "binary", op: "^", left, right };
    }
    return left;
  }

  private parsePercent(): AstNode {
    let node = this.parseUnary();
    while (this.peek().type === "percent") {
      this.next();
      node = { type: "unary", op: "%", arg: node };
    }
    return node;
  }

  private parseUnary(): AstNode {
    if (this.depth > MAX_DEPTH) return { type: "error", code: "#CALC!" };
    if (this.peek().type === "op" && (this.peek().value === "+" || this.peek().value === "-")) {
      const op = this.next().value as "+" | "-";
      this.depth += 1;
      const arg = this.parseUnary();
      this.depth -= 1;
      return { type: "unary", op, arg };
    }
    return this.parsePrimary();
  }

  private parsePrimary(): AstNode {
    if (this.depth > MAX_DEPTH) return { type: "error", code: "#CALC!" };
    const tok = this.peek();

    if (tok.type === "error") {
      this.next();
      return { type: "error", code: tok.value as ExcelError };
    }

    if (tok.type === "number") {
      this.next();
      const n = Number(tok.value);
      return Number.isFinite(n) ? { type: "number", value: n } : { type: "error", code: "#NUM!" };
    }

    if (tok.type === "string") {
      this.next();
      return { type: "string", value: tok.value };
    }

    if (tok.type === "lparen") {
      this.next();
      this.depth += 1;
      const inner = this.parseComparison();
      this.depth -= 1;
      if (inner.type === "error" && inner.code === "#CALC!") return inner;
      if (this.peek().type !== "rparen") return { type: "error", code: "#VALUE!" };
      this.next();
      return inner;
    }

    if (tok.type === "ident") {
      this.next();
      const upper = tok.value.toUpperCase();
      if (this.peek().type === "lparen") {
        this.next();
        const args: AstNode[] = [];
        this.depth += 1;
        if (this.peek().type !== "rparen") {
          while (true) {
            args.push(this.parseComparison());
            if (this.peek().type === "comma") {
              this.next();
              continue;
            }
            break;
          }
        }
        this.depth -= 1;
        if (this.peek().type !== "rparen") return { type: "error", code: "#VALUE!" };
        this.next();
        return { type: "call", name: upper, args };
      }

      if (upper === "TRUE") return { type: "boolean", value: true };
      if (upper === "FALSE") return { type: "boolean", value: false };

      const ref = parseCellRef(tok.value);
      if (ref) {
        if (this.peek().type === "colon") {
          this.next();
          const endTok = this.peek();
          if (endTok.type !== "ident") return { type: "error", code: "#REF!" };
          this.next();
          const ref2 = parseCellRef(endTok.value);
          if (!ref2) return { type: "error", code: "#REF!" };
          return {
            type: "range",
            r1: Math.min(ref.row, ref2.row),
            c1: Math.min(ref.col, ref2.col),
            r2: Math.max(ref.row, ref2.row),
            c2: Math.max(ref.col, ref2.col),
          };
        }
        return { type: "ref", row: ref.row, col: ref.col };
      }

      return { type: "error", code: "#NAME?" };
    }

    return { type: "error", code: "#VALUE!" };
  }
}

// ---------------------------------------------------------------------------
// Evaluator helpers
// ---------------------------------------------------------------------------

function err(code: ExcelError): CellValue {
  return { kind: "error", code };
}

function num(value: number): CellValue {
  if (!Number.isFinite(value)) return err("#NUM!");
  return { kind: "number", value: Object.is(value, -0) ? 0 : value };
}

function strVal(value: string): CellValue {
  if (value.length > MAX_STRING_LENGTH) return err("#VALUE!");
  return { kind: "string", value };
}

/**
 * Parse a trimmed string as a spreadsheet numeric literal.
 *
 * A value with a leading zero (like `0470123456`, not `0` or `0.5`) or a
 * whole number of more than 15 digits is treated as text, not a number.
 */
function parseStrictNumber(trimmed: string): number | null {
  if (!/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?%?$/.test(trimmed)) return null;
  const unsigned = trimmed[0] === "+" || trimmed[0] === "-" ? trimmed.slice(1) : trimmed;
  // Leading zero before another digit (e.g. phone/postal code `0470123456`).
  if (/^0\d/.test(unsigned)) return null;
  // Whole number of more than 15 digits (e.g. account/card ID).
  if (/^\d{16,}$/.test(unsigned)) return null;
  const isPct = trimmed.endsWith("%");
  const parsed = Number(isPct ? trimmed.slice(0, -1) : trimmed);
  if (!Number.isFinite(parsed)) return null;
  return isPct ? parsed / 100 : parsed;
}

function parseLiteralCell(raw: string): CellValue {
  const trimmed = raw.trim();
  if (trimmed === "") return { kind: "empty" };
  const upper = trimmed.toUpperCase();
  if (upper === "TRUE") return { kind: "boolean", value: true };
  if (upper === "FALSE") return { kind: "boolean", value: false };
  const parsed = parseStrictNumber(trimmed);
  if (parsed !== null) return num(parsed);
  return { kind: "string", value: raw };
}

function toNumber(v: CellValue): number | ExcelError {
  if (v.kind === "error") return v.code;
  if (v.kind === "empty") return 0;
  if (v.kind === "number") return v.value;
  if (v.kind === "boolean") return v.value ? 1 : 0;
  const trimmed = v.value.trim();
  if (trimmed === "") return 0;
  const parsed = parseStrictNumber(trimmed);
  return parsed !== null ? parsed : "#VALUE!";
}

function toStringVal(v: CellValue): string | ExcelError {
  if (v.kind === "error") return v.code;
  if (v.kind === "empty") return "";
  if (v.kind === "string") return v.value;
  if (v.kind === "boolean") return v.value ? "TRUE" : "FALSE";
  return formatNumber(v.value);
}

function toBool(v: CellValue): boolean | ExcelError {
  if (v.kind === "error") return v.code;
  if (v.kind === "boolean") return v.value;
  if (v.kind === "empty") return false;
  if (v.kind === "number") return v.value !== 0;
  const u = v.value.trim().toUpperCase();
  if (u === "TRUE") return true;
  if (u === "FALSE") return false;
  return "#VALUE!";
}

/** Excel comparison order: empty coerces to peer type; strings are case-insensitive. */
function compareValues(a: CellValue, b: CellValue): number | ExcelError {
  if (a.kind === "error") return a.code;
  if (b.kind === "error") return b.code;

  let left = a;
  let right = b;
  if (left.kind === "empty" && right.kind === "empty") return 0;
  if (left.kind === "empty") {
    left =
      right.kind === "number"
        ? { kind: "number", value: 0 }
        : right.kind === "string"
          ? { kind: "string", value: "" }
          : { kind: "boolean", value: false };
  } else if (right.kind === "empty") {
    right =
      left.kind === "number"
        ? { kind: "number", value: 0 }
        : left.kind === "string"
          ? { kind: "string", value: "" }
          : { kind: "boolean", value: false };
  }

  if (left.kind === right.kind) {
    if (left.kind === "number" && right.kind === "number") {
      return left.value < right.value ? -1 : left.value > right.value ? 1 : 0;
    }
    if (left.kind === "string" && right.kind === "string") {
      const ls = left.value.toLowerCase();
      const rs = right.value.toLowerCase();
      return ls < rs ? -1 : ls > rs ? 1 : 0;
    }
    if (left.kind === "boolean" && right.kind === "boolean") {
      return left.value === right.value ? 0 : left.value ? 1 : -1;
    }
  }

  // Excel cross-type sort order: number < string < boolean.
  const rank = (v: CellValue) => (v.kind === "number" ? 0 : v.kind === "string" ? 1 : 2);
  return rank(left) - rank(right);
}

/** Excel ROUND: halves away from zero. */
function excelRound(x: number, digits: number): number {
  const d = Math.trunc(digits);
  const factor = Math.pow(10, Math.abs(d));
  const sign = x < 0 ? -1 : 1;
  const scaled = d >= 0 ? Math.abs(x) * factor : Math.abs(x) / factor;
  const rounded = Math.floor(scaled + 0.5 + 1e-12);
  const res = d >= 0 ? rounded / factor : rounded * factor;
  return res === 0 ? 0 : sign * res;
}

function excelRoundAway(x: number, digits: number, up: boolean): number {
  const d = Math.trunc(digits);
  const factor = Math.pow(10, Math.abs(d));
  const sign = x < 0 ? -1 : 1;
  const scaled = d >= 0 ? Math.abs(x) * factor : Math.abs(x) / factor;
  const rounded = up ? Math.ceil(scaled - 1e-12) : Math.floor(scaled + 1e-12);
  const res = d >= 0 ? rounded / factor : rounded * factor;
  return res === 0 ? 0 : sign * res;
}

/**
 * Linear-time Excel wildcard matcher (`*`, `?`, and escapes `~*`, `~?`, `~~`).
 *
 * Case-insensitive and counts every comparison against the whole-sheet step
 * budget so adversarial patterns like `*a*a*...*b` never backtrack or freeze.
 */
function matchWildcard(pattern: string, text: string, tick: (cost?: number) => boolean): boolean | "#CALC!" {
  // Compile pattern into flat atoms: { kind: "star" | "any" | "char", ch?: string }.
  const pLower = pattern.toLowerCase();
  const tLower = text.toLowerCase();
  const atoms: Array<{ kind: "star" | "any" | "char"; ch: string }> = [];
  for (let i = 0; i < pLower.length; i += 1) {
    if (!tick()) return "#CALC!";
    const ch = pLower[i]!;
    if (ch === "~" && i + 1 < pLower.length) {
      const next = pLower[i + 1]!;
      if (next === "*" || next === "?" || next === "~") {
        atoms.push({ kind: "char", ch: next });
        i += 1;
        continue;
      }
    }
    if (ch === "*") {
      if (atoms.length === 0 || atoms[atoms.length - 1]!.kind !== "star") {
        atoms.push({ kind: "star", ch: "*" });
      }
    } else if (ch === "?") {
      atoms.push({ kind: "any", ch: "?" });
    } else {
      atoms.push({ kind: "char", ch });
    }
  }

  let pi = 0;
  let ti = 0;
  let starPi = -1;
  let starTi = 0;

  while (ti < tLower.length) {
    if (!tick()) return "#CALC!";
    if (pi < atoms.length && (atoms[pi]!.kind === "any" || (atoms[pi]!.kind === "char" && atoms[pi]!.ch === tLower[ti]))) {
      pi += 1;
      ti += 1;
    } else if (pi < atoms.length && atoms[pi]!.kind === "star") {
      starPi = pi;
      starTi = ti;
      pi += 1;
    } else if (starPi !== -1) {
      pi = starPi + 1;
      starTi += 1;
      ti = starTi;
    } else {
      return false;
    }
  }

  while (pi < atoms.length && atoms[pi]!.kind === "star") {
    pi += 1;
  }
  return pi === atoms.length;
}

type CriteriaMatcher = (cell: CellValue) => boolean | "#CALC!";

/**
 * Compile a COUNTIF/SUMIF/AVERAGEIF criterion following Excel rules:
 * - An empty criterion cell means 0.
 * - Numeric criteria with `< <= > >= =` match only numbers.
 * - Text criteria compare only with text (wildcards `*`, `?`, `~*`, `~?`).
 * - Blanks match only `""`, `"="`, and `"<>something"`.
 */
function compileCriteria(
  rawCriteria: CellValue,
  tick: (cost?: number) => boolean,
): CriteriaMatcher {
  // An empty criterion cell in Excel means 0.
  const criteria: CellValue =
    rawCriteria.kind === "empty" ? { kind: "number", value: 0 } : rawCriteria;

  if (criteria.kind === "error") {
    return (cell) => cell.kind === "error" && cell.code === criteria.code;
  }
  if (criteria.kind === "number") {
    return (cell) => cell.kind === "number" && cell.value === criteria.value;
  }
  if (criteria.kind === "boolean") {
    return (cell) => cell.kind === "boolean" && cell.value === criteria.value;
  }

  const raw = criteria.value;
  if (raw === "") {
    return (cell) => cell.kind === "empty" || (cell.kind === "string" && cell.value === "");
  }

  const opMatch = /^(<=|>=|<>|=|<|>)(.*)$/s.exec(raw);
  if (opMatch) {
    const op = opMatch[1]!;
    const rest = opMatch[2]!;
    if (rest === "") {
      if (op === "=") return (cell) => cell.kind === "empty";
      if (op === "<>") return (cell) => cell.kind !== "empty";
      return () => false;
    }

    const trimmedRest = rest.trim();
    const numTarget = parseStrictNumber(trimmedRest);
    const upperRest = trimmedRest.toUpperCase();
    const boolTarget = upperRest === "TRUE" ? true : upperRest === "FALSE" ? false : null;

    if (numTarget !== null) {
      if (op === "<>") return (cell) => !(cell.kind === "number" && cell.value === numTarget);
      return (cell) => {
        if (cell.kind !== "number") return false;
        if (op === "=") return cell.value === numTarget;
        if (op === "<") return cell.value < numTarget;
        if (op === "<=") return cell.value <= numTarget;
        if (op === ">") return cell.value > numTarget;
        return cell.value >= numTarget;
      };
    }

    if (boolTarget !== null) {
      if (op === "<>") return (cell) => !(cell.kind === "boolean" && cell.value === boolTarget);
      return (cell) => {
        if (cell.kind !== "boolean") return false;
        const cmp = cell.value === boolTarget ? 0 : cell.value ? 1 : -1;
        if (op === "=") return cmp === 0;
        if (op === "<") return cmp < 0;
        if (op === "<=") return cmp <= 0;
        if (op === ">") return cmp > 0;
        return cmp >= 0;
      };
    }

    // Text target: compares only with text (except `<>text`, where blanks/numbers/booleans also count).
    const restLower = rest.toLowerCase();
    if (op === "=") {
      return (cell) => (cell.kind === "string" ? matchWildcard(rest, cell.value, tick) : false);
    }
    if (op === "<>") {
      return (cell) => {
        if (cell.kind !== "string") return cell.kind !== "error";
        const matched = matchWildcard(rest, cell.value, tick);
        return matched === "#CALC!" ? "#CALC!" : !matched;
      };
    }
    return (cell) => {
      if (cell.kind !== "string") return false;
      const cs = cell.value.toLowerCase();
      if (op === "<") return cs < restLower;
      if (op === "<=") return cs <= restLower;
      if (op === ">") return cs > restLower;
      return cs >= restLower;
    };
  }

  // Plain string criterion without leading operator.
  const trimmed = raw.trim();
  const numTarget = parseStrictNumber(trimmed);
  if (numTarget !== null) {
    return (cell) => cell.kind === "number" && cell.value === numTarget;
  }
  const upper = trimmed.toUpperCase();
  if (upper === "TRUE" || upper === "FALSE") {
    const b = upper === "TRUE";
    return (cell) => cell.kind === "boolean" && cell.value === b;
  }
  return (cell) => (cell.kind === "string" ? matchWildcard(raw, cell.value, tick) : false);
}

/** Format a computed number keeping 15 significant digits (matching Excel). */
export function formatNumber(n: number): string {
  if (!Number.isFinite(n)) return "#NUM!";
  if (Object.is(n, -0)) return "0";
  const rounded = Number(n.toPrecision(15));
  return String(rounded);
}

export function formatCellValue(value: CellValue): string {
  if (value.kind === "empty") return "";
  if (value.kind === "number") return formatNumber(value.value);
  if (value.kind === "string") return value.value;
  if (value.kind === "boolean") return value.value ? "TRUE" : "FALSE";
  return value.code;
}

/** Extract single-cell `ref` children from an AST node for iterative dependency priming. */
function collectDirectRefs(root: AstNode, out: Array<{ row: number; col: number }>): void {
  // A stack of its own: `=1+1+1…` nests as deep as the formula is long.
  const pending: AstNode[] = [root];
  while (pending.length > 0) {
    const node = pending.pop()!;
    if (node.type === "ref") out.push({ row: node.row, col: node.col });
    else if (node.type === "unary") pending.push(node.arg);
    else if (node.type === "binary") pending.push(node.right, node.left);
    else if (node.type === "call") {
      for (let i = node.args.length - 1; i >= 0; i -= 1) pending.push(node.args[i]!);
    }
  }
}

/** Evaluate every cell of a grid under shared whole-sheet caps and array caches. */
export function evaluateSheet(rawRows: string[][]): SheetEvalResult {
  let colCount = 1;
  for (let r = 0; r < rawRows.length; r += 1) {
    const len = rawRows[r]!.length;
    if (len > colCount) colCount = len;
  }

  const rowCount = rawRows.length;
  const totalCells = rowCount * colCount;
  if (totalCells > MAX_GRID_CELLS) {
    return {
      tooLarge: true,
      rowCount,
      colCount,
      rows: [],
      values: [],
      display: [],
    };
  }

  const rows: string[][] = new Array(rowCount);
  for (let r = 0; r < rowCount; r += 1) {
    const src = rawRows[r]!;
    const padded = new Array<string>(colCount);
    for (let c = 0; c < colCount; c += 1) {
      padded[c] = c < src.length ? src[c]! : "";
    }
    rows[r] = padded;
  }

  // Flat array caches indexed by `r * colCount + c` (no string-keyed Map overhead).
  const cache: Array<CellValue | undefined> = new Array(totalCells);
  const astCache: Array<AstNode | undefined> = new Array(totalCells);
  const visiting = new Uint8Array(totalCells);
  const startedAt = typeof performance !== "undefined" ? performance.now() : Date.now();
  let ops = 0;
  let budgetExceeded = false;

  function tick(cost = 1): boolean {
    ops += cost;
    if (ops > MAX_TOTAL_OPS) {
      budgetExceeded = true;
      return false;
    }
    if ((ops & 255) === 0) {
      const now = typeof performance !== "undefined" ? performance.now() : Date.now();
      if (now - startedAt > MAX_TIME_MS) {
        budgetExceeded = true;
        return false;
      }
    }
    return true;
  }

  function getAst(r: number, c: number, idx: number): AstNode {
    let ast = astCache[idx];
    if (!ast) {
      const raw = rows[r]![c]!;
      const tokens = tokenize(raw.slice(1));
      ast = tokens ? new Parser(tokens).parse() : { type: "error", code: "#VALUE!" };
      astCache[idx] = ast;
    }
    return ast;
  }

  /**
   * Iteratively prime long direct-reference chains (such as 200+ rows referring
   * to the row below) on an explicit heap stack so leaves are cached first and
   * deep chains never hit JS recursion or depth limits.
   */
  function primeDirectChain(startR: number, startC: number): void {
    const startIdx = startR * colCount + startC;
    if (cache[startIdx] !== undefined || budgetExceeded) return;
    if (!rows[startR]![startC]!.startsWith("=")) return;

    const stack: Array<{ r: number; c: number; expanded: boolean }> = [
      { r: startR, c: startC, expanded: false },
    ];
    const inStack = new Uint8Array(totalCells);
    inStack[startIdx] = 1;

    while (stack.length > 0 && !budgetExceeded) {
      if (!tick()) return;
      const top = stack[stack.length - 1]!;
      const idx = top.r * colCount + top.c;
      if (cache[idx] !== undefined) {
        inStack[idx] = 0;
        stack.pop();
        continue;
      }
      if (!top.expanded) {
        top.expanded = true;
        const ast = getAst(top.r, top.c, idx);
        const refs: Array<{ row: number; col: number }> = [];
        collectDirectRefs(ast, refs);
        for (let k = refs.length - 1; k >= 0; k -= 1) {
          const ref = refs[k]!;
          if (ref.row < 0 || ref.row >= rowCount || ref.col < 0 || ref.col >= colCount) continue;
          const rIdx = ref.row * colCount + ref.col;
          if (cache[rIdx] !== undefined || inStack[rIdx] === 1) continue;
          if (!rows[ref.row]![ref.col]!.startsWith("=")) continue;
          inStack[rIdx] = 1;
          stack.push({ r: ref.row, c: ref.col, expanded: false });
        }
      } else {
        stack.pop();
        inStack[idx] = 0;
        // All non-cyclic direct dependencies are now cached; evaluate at depth 0.
        evalCell(top.r, top.c, 0);
      }
    }
  }

  function evalCell(r: number, c: number, depth: number): CellValue {
    if (r < 0 || r >= rowCount || c < 0 || c >= colCount) {
      return { kind: "empty" };
    }
    const idx = r * colCount + c;
    const cached = cache[idx];
    if (cached !== undefined) return cached;

    // Non-formula cells are ALWAYS read and never hidden by the formula budget.
    const raw = rows[r]![c]!;
    if (!raw.startsWith("=")) {
      const literal = parseLiteralCell(raw);
      cache[idx] = literal;
      return literal;
    }

    if (budgetExceeded || !tick()) return err("#CALC!");
    if (depth > MAX_EVAL_DEPTH) return err("#CALC!");
    if (visiting[idx] === 1) return err("#CIRC!");

    visiting[idx] = 1;
    const ast = getAst(r, c, idx);
    const result = evalNode(ast, depth + 1);
    visiting[idx] = 0;

    // Never cache an answer cut off by depth or budget so later evaluation can still resolve it.
    if (!budgetExceeded && !(result.kind === "error" && result.code === "#CALC!")) {
      cache[idx] = result;
    }
    return result;
  }

  function toBounds(node: AstNode): { r1: number; c1: number; r2: number; c2: number } | null {
    if (node.type === "range") return node;
    if (node.type === "ref") return { r1: node.row, c1: node.col, r2: node.row, c2: node.col };
    return null;
  }

  function readRangeCells(
    r1: number,
    c1: number,
    r2: number,
    c2: number,
    depth: number,
  ): CellValue[] | ExcelError {
    const maxR = Math.min(r2, rowCount - 1);
    const maxC = Math.min(c2, colCount - 1);
    const out: CellValue[] = [];
    for (let r = r1; r <= maxR; r += 1) {
      for (let c = c1; c <= maxC; c += 1) {
        if (budgetExceeded || !tick()) return "#CALC!";
        out.push(evalCell(r, c, depth + 1));
      }
    }
    return out;
  }

  function collectRangeAndScalarNumbers(
    args: AstNode[],
    depth: number,
    skipEmptyScalar: boolean,
  ): number[] | ExcelError {
    const nums: number[] = [];
    for (const arg of args) {
      if (budgetExceeded || !tick()) return "#CALC!";
      if (arg.type === "range") {
        const cells = readRangeCells(arg.r1, arg.c1, arg.r2, arg.c2, depth);
        if (typeof cells === "string") return cells;
        for (const cell of cells) {
          if (cell.kind === "error") return cell.code;
          if (cell.kind === "number") nums.push(cell.value);
        }
      } else {
        const val = evalNode(arg, depth + 1);
        if (val.kind === "error") return val.code;
        if (val.kind === "empty") {
          if (!skipEmptyScalar) nums.push(0);
          continue;
        }
        if (arg.type === "ref") {
          if (val.kind === "number") nums.push(val.value);
          continue;
        }
        const n = toNumber(val);
        if (typeof n === "string") return n;
        nums.push(n);
      }
    }
    return nums;
  }

  function evalCall(name: string, args: AstNode[], depth: number): CellValue {
    if (budgetExceeded || !tick()) return err("#CALC!");

    switch (name) {
      case "SUM": {
        const nums = collectRangeAndScalarNumbers(args, depth, true);
        if (typeof nums === "string") return err(nums);
        let total = 0;
        for (const n of nums) total += n;
        return num(total);
      }
      case "AVERAGE": {
        const nums = collectRangeAndScalarNumbers(args, depth, true);
        if (typeof nums === "string") return err(nums);
        if (nums.length === 0) return err("#DIV/0!");
        let total = 0;
        for (const n of nums) total += n;
        return num(total / nums.length);
      }
      case "COUNT": {
        const nums = collectRangeAndScalarNumbers(args, depth, true);
        if (typeof nums === "string") return err(nums);
        return num(nums.length);
      }
      case "COUNTA": {
        let count = 0;
        for (const arg of args) {
          if (arg.type === "range") {
            const cells = readRangeCells(arg.r1, arg.c1, arg.r2, arg.c2, depth);
            if (typeof cells === "string") return err(cells);
            for (const c of cells) {
              if (c.kind !== "empty") count += 1;
            }
          } else {
            const v = evalNode(arg, depth + 1);
            if (v.kind !== "empty") count += 1;
          }
        }
        return num(count);
      }
      case "MIN": {
        const nums = collectRangeAndScalarNumbers(args, depth, true);
        if (typeof nums === "string") return err(nums);
        if (nums.length === 0) return num(0);
        let best = nums[0]!;
        for (let i = 1; i < nums.length; i += 1) {
          if (nums[i]! < best) best = nums[i]!;
        }
        return num(best);
      }
      case "MAX": {
        const nums = collectRangeAndScalarNumbers(args, depth, true);
        if (typeof nums === "string") return err(nums);
        if (nums.length === 0) return num(0);
        let best = nums[0]!;
        for (let i = 1; i < nums.length; i += 1) {
          if (nums[i]! > best) best = nums[i]!;
        }
        return num(best);
      }
      case "MEDIAN": {
        const nums = collectRangeAndScalarNumbers(args, depth, true);
        if (typeof nums === "string") return err(nums);
        if (nums.length === 0) return err("#NUM!");
        nums.sort((a, b) => a - b);
        const mid = Math.floor(nums.length / 2);
        return num(nums.length % 2 === 1 ? nums[mid]! : (nums[mid - 1]! + nums[mid]!) / 2);
      }
      case "PRODUCT": {
        const nums = collectRangeAndScalarNumbers(args, depth, true);
        if (typeof nums === "string") return err(nums);
        if (nums.length === 0) return num(0);
        let prod = 1;
        for (const n of nums) prod *= n;
        return num(prod);
      }
      case "IF": {
        if (args.length < 2 || args.length > 3) return err("#VALUE!");
        const cond = toBool(evalNode(args[0]!, depth + 1));
        if (typeof cond === "string") return err(cond);
        if (cond) return evalNode(args[1]!, depth + 1);
        return args[2] ? evalNode(args[2], depth + 1) : { kind: "boolean", value: false };
      }
      case "IFERROR": {
        if (args.length !== 2) return err("#VALUE!");
        const primary = evalNode(args[0]!, depth + 1);
        if (budgetExceeded) return err("#CALC!");
        if (primary.kind === "error" && primary.code !== "#CIRC!" && primary.code !== "#CALC!") {
          return evalNode(args[1]!, depth + 1);
        }
        return primary;
      }
      case "AND":
      case "OR": {
        if (args.length === 0) return err("#VALUE!");
        let found = false;
        let acc = name === "AND";
        for (const arg of args) {
          if (arg.type === "range") {
            const cells = readRangeCells(arg.r1, arg.c1, arg.r2, arg.c2, depth);
            if (typeof cells === "string") return err(cells);
            for (const c of cells) {
              if (c.kind === "error") return c;
              if (c.kind === "boolean" || c.kind === "number") {
                found = true;
                const b = c.kind === "boolean" ? c.value : c.value !== 0;
                acc = name === "AND" ? acc && b : acc || b;
              }
            }
          } else {
            const b = toBool(evalNode(arg, depth + 1));
            if (typeof b === "string") return err(b);
            found = true;
            acc = name === "AND" ? acc && b : acc || b;
          }
        }
        return found ? { kind: "boolean", value: acc } : err("#VALUE!");
      }
      case "NOT": {
        if (args.length !== 1) return err("#VALUE!");
        const b = toBool(evalNode(args[0]!, depth + 1));
        return typeof b === "string" ? err(b) : { kind: "boolean", value: !b };
      }
      case "COUNTIF": {
        if (args.length !== 2) return err("#VALUE!");
        const bounds = toBounds(args[0]!);
        if (!bounds) return err("#VALUE!");
        const crit = evalNode(args[1]!, depth + 1);
        const matcher = compileCriteria(crit, tick);
        const maxR = Math.min(bounds.r2, rowCount - 1);
        const maxC = Math.min(bounds.c2, colCount - 1);
        let count = 0;
        let visitedInside = 0;
        if (bounds.r1 <= maxR && bounds.c1 <= maxC) {
          for (let r = bounds.r1; r <= maxR; r += 1) {
            for (let c = bounds.c1; c <= maxC; c += 1) {
              if (budgetExceeded || !tick()) return err("#CALC!");
              visitedInside += 1;
              const matched = matcher(evalCell(r, c, depth + 1));
              if (matched === "#CALC!") return err("#CALC!");
              if (matched) count += 1;
            }
          }
        }
        // Account for blank cells of the range lying outside the filled grid in O(1).
        const totalInRange = (bounds.r2 - bounds.r1 + 1) * (bounds.c2 - bounds.c1 + 1);
        const outsideCount = totalInRange - visitedInside;
        if (outsideCount > 0) {
          const blankMatch = matcher({ kind: "empty" });
          if (blankMatch === "#CALC!") return err("#CALC!");
          if (blankMatch) count += outsideCount;
        }
        return num(count);
      }
      case "SUMIF":
      case "AVERAGEIF": {
        if (args.length < 2 || args.length > 3) return err("#VALUE!");
        const r = toBounds(args[0]!);
        if (!r) return err("#VALUE!");
        const sumAnchor = args[2] ? toBounds(args[2]) : r;
        if (!sumAnchor) return err("#VALUE!");
        const crit = evalNode(args[1]!, depth + 1);
        const matcher = compileCriteria(crit, tick);
        const blankMatches = matcher({ kind: "empty" });
        if (blankMatches === "#CALC!") return err("#CALC!");

        // Scan up to the filled extent of either criteria or sum range.
        const spanR = r.r2 - r.r1;
        const spanC = r.c2 - r.c1;
        const maxOffsetR = Math.min(
          spanR,
          Math.max(rowCount - 1 - r.r1, rowCount - 1 - sumAnchor.r1),
        );
        const maxOffsetC = Math.min(
          spanC,
          Math.max(colCount - 1 - r.c1, colCount - 1 - sumAnchor.c1),
        );
        let total = 0;
        let count = 0;
        for (let dr = 0; dr <= maxOffsetR; dr += 1) {
          for (let dc = 0; dc <= maxOffsetC; dc += 1) {
            if (budgetExceeded || !tick()) return err("#CALC!");
            const cr = r.r1 + dr;
            const cc = r.c1 + dc;
            const matched =
              cr < rowCount && cc < colCount
                ? matcher(evalCell(cr, cc, depth + 1))
                : blankMatches;
            if (matched === "#CALC!") return err("#CALC!");
            if (matched) {
              const sr = sumAnchor.r1 + dr;
              const sc = sumAnchor.c1 + dc;
              if (sr >= rowCount || sc >= colCount) continue;
              const target = evalCell(sr, sc, depth + 1);
              if (target.kind === "error") return target;
              if (target.kind === "number") {
                total += target.value;
                count += 1;
              }
            }
          }
        }
        if (name === "AVERAGEIF") {
          return count === 0 ? err("#DIV/0!") : num(total / count);
        }
        return num(total);
      }
      case "ROUND":
      case "ROUNDUP":
      case "ROUNDDOWN": {
        if (args.length !== 2) return err("#VALUE!");
        const x = toNumber(evalNode(args[0]!, depth + 1));
        if (typeof x === "string") return err(x);
        const d = toNumber(evalNode(args[1]!, depth + 1));
        if (typeof d === "string") return err(d);
        if (name === "ROUND") return num(excelRound(x, d));
        return num(excelRoundAway(x, d, name === "ROUNDUP"));
      }
      case "ABS": {
        if (args.length !== 1) return err("#VALUE!");
        const x = toNumber(evalNode(args[0]!, depth + 1));
        return typeof x === "string" ? err(x) : num(Math.abs(x));
      }
      case "INT": {
        if (args.length !== 1) return err("#VALUE!");
        const x = toNumber(evalNode(args[0]!, depth + 1));
        return typeof x === "string" ? err(x) : num(Math.floor(x));
      }
      case "MOD": {
        if (args.length !== 2) return err("#VALUE!");
        const n = toNumber(evalNode(args[0]!, depth + 1));
        if (typeof n === "string") return err(n);
        const d = toNumber(evalNode(args[1]!, depth + 1));
        if (typeof d === "string") return err(d);
        if (d === 0) return err("#DIV/0!");
        return num(n - d * Math.floor(n / d));
      }
      case "SQRT": {
        if (args.length !== 1) return err("#VALUE!");
        const x = toNumber(evalNode(args[0]!, depth + 1));
        if (typeof x === "string") return err(x);
        return x < 0 ? err("#NUM!") : num(Math.sqrt(x));
      }
      case "POWER": {
        if (args.length !== 2) return err("#VALUE!");
        const base = toNumber(evalNode(args[0]!, depth + 1));
        if (typeof base === "string") return err(base);
        const exp = toNumber(evalNode(args[1]!, depth + 1));
        if (typeof exp === "string") return err(exp);
        return num(Math.pow(base, exp));
      }
      case "VLOOKUP": {
        if (args.length < 3 || args.length > 4) return err("#VALUE!");
        const lookup = evalNode(args[0]!, depth + 1);
        if (lookup.kind === "error") return lookup;
        const tbl = toBounds(args[1]!);
        if (!tbl) return err("#VALUE!");
        const colIdxNum = toNumber(evalNode(args[2]!, depth + 1));
        if (typeof colIdxNum === "string") return err(colIdxNum);
        const colIdx = Math.trunc(colIdxNum);
        if (colIdx < 1) return err("#VALUE!");
        if (colIdx > tbl.c2 - tbl.c1 + 1) return err("#REF!");
        let approx = true;
        if (args[3]) {
          const rl = toBool(evalNode(args[3], depth + 1));
          if (typeof rl === "string") return err(rl);
          approx = rl;
        }
        const maxR = Math.min(tbl.r2, rowCount - 1);
        if (!approx) {
          for (let r = tbl.r1; r <= maxR; r += 1) {
            if (budgetExceeded || !tick()) return err("#CALC!");
            const keyCell = evalCell(r, tbl.c1, depth + 1);
            if (keyCell.kind !== "error" && compareValues(keyCell, lookup) === 0) {
              return evalCell(r, tbl.c1 + colIdx - 1, depth + 1);
            }
          }
          return err("#N/A");
        }
        const target =
          lookup.kind === "empty" ? ({ kind: "number", value: 0 } as const) : lookup;
        let bestRow = -1;
        for (let r = tbl.r1; r <= maxR; r += 1) {
          if (budgetExceeded || !tick()) return err("#CALC!");
          const keyCell = evalCell(r, tbl.c1, depth + 1);
          if (keyCell.kind === "error" || keyCell.kind === "empty") continue;
          if (keyCell.kind !== target.kind) continue;
          const cmp = compareValues(keyCell, target);
          if (typeof cmp !== "number") continue;
          if (cmp <= 0) bestRow = r;
          else break;
        }
        return bestRow >= 0 ? evalCell(bestRow, tbl.c1 + colIdx - 1, depth + 1) : err("#N/A");
      }
      case "MATCH": {
        if (args.length < 2 || args.length > 3) return err("#VALUE!");
        const rng = toBounds(args[1]!);
        if (!rng) return err("#VALUE!");
        const lookup = evalNode(args[0]!, depth + 1);
        if (lookup.kind === "error") return lookup;
        const isRow = rng.r1 === rng.r2;
        const isCol = rng.c1 === rng.c2;
        if (!isRow && !isCol) return err("#N/A");
        let matchType = 1;
        if (args[2]) {
          const mt = toNumber(evalNode(args[2], depth + 1));
          if (typeof mt === "string") return err(mt);
          matchType = Math.trunc(mt);
        }
        const cells = readRangeCells(rng.r1, rng.c1, rng.r2, rng.c2, depth);
        if (typeof cells === "string") return err(cells);
        if (matchType === 0) {
          for (let i = 0; i < cells.length; i += 1) {
            if (cells[i]!.kind !== "error" && compareValues(cells[i]!, lookup) === 0) {
              return num(i + 1);
            }
          }
          return err("#N/A");
        }
        let best = -1;
        for (let i = 0; i < cells.length; i += 1) {
          const c = cells[i]!;
          if (c.kind !== lookup.kind) continue;
          const cmp = compareValues(c, lookup);
          if (typeof cmp !== "number") continue;
          if (matchType > 0) {
            if (cmp <= 0) best = i;
            else break;
          } else {
            if (cmp >= 0) best = i;
            else break;
          }
        }
        return best >= 0 ? num(best + 1) : err("#N/A");
      }
      case "INDEX": {
        if (args.length < 2 || args.length > 3) return err("#VALUE!");
        const rng = toBounds(args[0]!);
        if (!rng) return err("#VALUE!");
        const firstNum = toNumber(evalNode(args[1]!, depth + 1));
        if (typeof firstNum === "string") return err(firstNum);
        let r: number;
        let c: number;
        if (args.length === 2 && rng.r1 === rng.r2) {
          // One-row range with a single index selects the column (Excel behavior).
          r = rng.r1;
          c = rng.c1 + Math.trunc(firstNum) - 1;
        } else {
          const colNum = args[2] ? toNumber(evalNode(args[2], depth + 1)) : 1;
          if (typeof colNum === "string") return err(colNum);
          r = rng.r1 + Math.trunc(firstNum) - 1;
          c = rng.c1 + Math.trunc(colNum) - 1;
        }
        if (r < rng.r1 || r > rng.r2 || c < rng.c1 || c > rng.c2) return err("#REF!");
        return evalCell(r, c, depth + 1);
      }
      case "LEN": {
        if (args.length !== 1) return err("#VALUE!");
        const v = evalNode(args[0]!, depth + 1);
        if (v.kind === "error") return v;
        return num((toStringVal(v) as string).length);
      }
      case "LOWER": {
        if (args.length !== 1) return err("#VALUE!");
        const v = evalNode(args[0]!, depth + 1);
        if (v.kind === "error") return v;
        return strVal((toStringVal(v) as string).toLowerCase());
      }
      case "UPPER": {
        if (args.length !== 1) return err("#VALUE!");
        const v = evalNode(args[0]!, depth + 1);
        if (v.kind === "error") return v;
        return strVal((toStringVal(v) as string).toUpperCase());
      }
      case "TRIM": {
        if (args.length !== 1) return err("#VALUE!");
        const v = evalNode(args[0]!, depth + 1);
        if (v.kind === "error") return v;
        return strVal((toStringVal(v) as string).trim().replace(/ +/g, " "));
      }
      case "LEFT":
      case "RIGHT": {
        if (args.length < 1 || args.length > 2) return err("#VALUE!");
        const v = evalNode(args[0]!, depth + 1);
        if (v.kind === "error") return v;
        const s = toStringVal(v) as string;
        const count = args[1] ? toNumber(evalNode(args[1], depth + 1)) : 1;
        if (typeof count === "string") return err(count);
        const n = Math.trunc(count);
        if (n < 0) return err("#VALUE!");
        return strVal(name === "LEFT" ? s.slice(0, n) : n === 0 ? "" : s.slice(-n));
      }
      case "MID": {
        if (args.length !== 3) return err("#VALUE!");
        const v = evalNode(args[0]!, depth + 1);
        if (v.kind === "error") return v;
        const s = toStringVal(v) as string;
        const start = toNumber(evalNode(args[1]!, depth + 1));
        if (typeof start === "string") return err(start);
        const count = toNumber(evalNode(args[2]!, depth + 1));
        if (typeof count === "string") return err(count);
        const st = Math.trunc(start);
        const ct = Math.trunc(count);
        if (st < 1 || ct < 0) return err("#VALUE!");
        return strVal(s.slice(st - 1, st - 1 + ct));
      }
      case "CONCAT":
      case "CONCATENATE": {
        let out = "";
        for (const arg of args) {
          if (arg.type === "range" && name === "CONCAT") {
            const cells = readRangeCells(arg.r1, arg.c1, arg.r2, arg.c2, depth);
            if (typeof cells === "string") return err(cells);
            for (const c of cells) {
              if (c.kind === "error") return c;
              const piece = toStringVal(c) as string;
              if (out.length + piece.length > MAX_STRING_LENGTH) return err("#VALUE!");
              out += piece;
            }
          } else {
            const v = evalNode(arg, depth + 1);
            if (v.kind === "error") return v;
            const piece = toStringVal(v) as string;
            if (out.length + piece.length > MAX_STRING_LENGTH) return err("#VALUE!");
            out += piece;
          }
        }
        return strVal(out);
      }
      default:
        return err("#NAME?");
    }
  }

  function evalNode(node: AstNode, depth: number): CellValue {
    if (budgetExceeded || !tick()) return err("#CALC!");
    if (depth > MAX_EVAL_DEPTH) return err("#CALC!");

    switch (node.type) {
      case "number":
        return num(node.value);
      case "string":
        return strVal(node.value);
      case "boolean":
        return { kind: "boolean", value: node.value };
      case "error":
        return err(node.code);
      case "ref":
        return evalCell(node.row, node.col, depth + 1);
      case "range":
        return err("#VALUE!");
      case "unary": {
        const inner = evalNode(node.arg, depth + 1);
        const n = toNumber(inner);
        if (typeof n === "string") return err(n);
        if (node.op === "+") return num(n);
        if (node.op === "-") return num(-n);
        return num(n / 100);
      }
      case "binary": {
        const l = evalNode(node.left, depth + 1);
        if (l.kind === "error") return l;
        const r = evalNode(node.right, depth + 1);
        if (r.kind === "error") return r;

        if (node.op === "&") {
          const ls = toStringVal(l) as string;
          const rs = toStringVal(r) as string;
          if (ls.length + rs.length > MAX_STRING_LENGTH) return err("#VALUE!");
          return strVal(ls + rs);
        }
        if (
          node.op === "=" ||
          node.op === "<>" ||
          node.op === "<" ||
          node.op === "<=" ||
          node.op === ">" ||
          node.op === ">="
        ) {
          const cmp = compareValues(l, r);
          if (typeof cmp !== "number") return err(cmp);
          if (node.op === "=") return { kind: "boolean", value: cmp === 0 };
          if (node.op === "<>") return { kind: "boolean", value: cmp !== 0 };
          if (node.op === "<") return { kind: "boolean", value: cmp < 0 };
          if (node.op === "<=") return { kind: "boolean", value: cmp <= 0 };
          if (node.op === ">") return { kind: "boolean", value: cmp > 0 };
          return { kind: "boolean", value: cmp >= 0 };
        }

        const ln = toNumber(l);
        if (typeof ln === "string") return err(ln);
        const rn = toNumber(r);
        if (typeof rn === "string") return err(rn);
        if (node.op === "+") return num(ln + rn);
        if (node.op === "-") return num(ln - rn);
        if (node.op === "*") return num(ln * rn);
        if (node.op === "/") return rn === 0 ? err("#DIV/0!") : num(ln / rn);
        if (node.op === "^") return num(Math.pow(ln, rn));
        return err("#VALUE!");
      }
      case "call":
        return evalCall(node.name, node.args, depth + 1);
    }
  }

  const values: CellValue[][] = new Array(rowCount);
  const display: string[][] = new Array(rowCount);
  let totalDisplayChars = 0;

  for (let r = 0; r < rowCount; r += 1) {
    const valRow = new Array<CellValue>(colCount);
    const dispRow = new Array<string>(colCount);
    for (let c = 0; c < colCount; c += 1) {
      const raw = rows[r]![c]!;
      if (!raw.startsWith("=")) {
        // Non-formula cells always display verbatim and are never hidden by caps.
        const val = evalCell(r, c, 0);
        valRow[c] = val;
        dispRow[c] = raw;
        continue;
      }

      if (totalDisplayChars > MAX_TOTAL_DISPLAY_CHARS) {
        valRow[c] = err("#CALC!");
        dispRow[c] = "#CALC!";
        continue;
      }

      primeDirectChain(r, c);
      const val = evalCell(r, c, 0);
      const formatted = formatCellValue(val);
      if (totalDisplayChars + formatted.length > MAX_TOTAL_DISPLAY_CHARS) {
        valRow[c] = err("#CALC!");
        dispRow[c] = "#CALC!";
      } else {
        totalDisplayChars += formatted.length;
        valRow[c] = val;
        dispRow[c] = formatted;
      }
    }
    values[r] = valRow;
    display[r] = dispRow;
  }

  return { tooLarge: false, rowCount, rows, colCount, values, display };
}
