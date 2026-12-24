/**
 * RFC 4180 CSV parser/serializer and Excel-compatible formula evaluator for
 * `sheet` artifacts.
 *
 * Zero dependencies, no `eval`/`Function`, no URL or network functions, cycle
 * detection (`#CIRC!`), unknown functions (`#NAME?`), and whole-sheet step,
 * depth and wall-clock caps so a 100,000-character sheet full of formulas over
 * large ranges never hangs the browser tab. Computed results are display-only
 * and never written back into the CSV source.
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
  rows: string[][];
  colCount: number;
  values: CellValue[][];
  display: string[][];
}

const MAX_TOTAL_OPS = 150_000;
const MAX_DEPTH = 64;
const MAX_TIME_MS = 250;
const MAX_COL_INDEX = 16_383; // Excel XFD
const MAX_ROW_INDEX = 1_048_575;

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

/** Parse an Excel A1 reference (with optional `$` anchors) to 0-based `{ row, col }`. */
export function parseCellRef(raw: string): { row: number; col: number } | null {
  const m = /^\$?([A-Za-z]{1,3})\$?([1-9][0-9]*)$/.exec(raw);
  if (!m) return null;
  const letters = m[1]!.toUpperCase();
  let col = 0;
  for (let i = 0; i < letters.length; i += 1) {
    col = col * 26 + (letters.charCodeAt(i) - 64);
  }
  col -= 1;
  const row = Number.parseInt(m[2]!, 10) - 1;
  if (col < 0 || col > MAX_COL_INDEX || row < 0 || row > MAX_ROW_INDEX) return null;
  return { row, col };
}

/** Parse RFC 4180 CSV into rows of raw strings. Formulas stay verbatim. */
export function parseCsv(text: string): string[][] {
  if (text.length === 0) return [[""]];
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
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

    if (ch === '"' && field.length === 0) {
      inQuotes = true;
      i += 1;
    } else if (ch === ",") {
      row.push(field);
      field = "";
      i += 1;
    } else if (ch === "\r" || ch === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
      if (ch === "\r" && text[i + 1] === "\n") i += 2;
      else i += 1;
    } else {
      field += ch;
      i += 1;
    }
  }

  if (field.length > 0 || row.length > 0) {
    row.push(field);
    rows.push(row);
  }
  return rows.length > 0 ? rows : [[""]];
}

/** Serialize rows of raw strings/formulas to RFC 4180 CSV. */
export function serializeCsv(rows: string[][]): string {
  return rows
    .map((row) =>
      row
        .map((cell) => {
          if (/[",\r\n]/.test(cell)) {
            return `"${cell.replaceAll('"', '""')}"`;
          }
          return cell;
        })
        .join(","),
    )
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
    if ((ch >= "0" && ch <= "9") || (ch === "." && i + 1 < len && expr[i + 1]! >= "0" && expr[i + 1]! <= "9")) {
      let start = i;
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
// Evaluator
// ---------------------------------------------------------------------------

function err(code: ExcelError): CellValue {
  return { kind: "error", code };
}

function num(value: number): CellValue {
  if (!Number.isFinite(value)) return err("#NUM!");
  return { kind: "number", value: Object.is(value, -0) ? 0 : value };
}

function parseLiteralCell(raw: string): CellValue {
  const trimmed = raw.trim();
  if (trimmed === "") return { kind: "empty" };
  const upper = trimmed.toUpperCase();
  if (upper === "TRUE") return { kind: "boolean", value: true };
  if (upper === "FALSE") return { kind: "boolean", value: false };
  if (/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?%?$/.test(trimmed)) {
    const isPct = trimmed.endsWith("%");
    const parsed = Number(isPct ? trimmed.slice(0, -1) : trimmed);
    if (Number.isFinite(parsed)) {
      return num(isPct ? parsed / 100 : parsed);
    }
  }
  return { kind: "string", value: raw };
}

function toNumber(v: CellValue): number | ExcelError {
  if (v.kind === "error") return v.code;
  if (v.kind === "empty") return 0;
  if (v.kind === "number") return v.value;
  if (v.kind === "boolean") return v.value ? 1 : 0;
  const trimmed = v.value.trim();
  if (trimmed === "") return 0;
  if (/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?%?$/.test(trimmed)) {
    const isPct = trimmed.endsWith("%");
    const parsed = Number(isPct ? trimmed.slice(0, -1) : trimmed);
    if (Number.isFinite(parsed)) return isPct ? parsed / 100 : parsed;
  }
  return "#VALUE!";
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

function matchesCriteria(cell: CellValue, criteria: CellValue): boolean {
  if (criteria.kind === "error") return cell.kind === "error" && cell.code === criteria.code;
  if (cell.kind === "error") return false;
  if (criteria.kind === "string") {
    const raw = criteria.value;
    const opMatch = /^(<=|>=|<>|=|<|>)(.*)$/.exec(raw);
    if (opMatch) {
      const op = opMatch[1]!;
      const rest = opMatch[2]!;
      const target = rest === "" ? ({ kind: "empty" } as const) : parseLiteralCell(rest);
      const cmp = compareValues(cell, target);
      if (typeof cmp !== "number") return false;
      if (op === "=") return cmp === 0;
      if (op === "<>") return cmp !== 0;
      if (op === "<") return cmp < 0;
      if (op === "<=") return cmp <= 0;
      if (op === ">") return cmp > 0;
      if (op === ">=") return cmp >= 0;
    }
    if (raw.includes("*") || raw.includes("?")) {
      const s = cell.kind === "string" ? cell.value : cell.kind === "empty" ? "" : formatCellValue(cell);
      const regex = new RegExp(
        "^" +
          raw
            .replace(/[.+^${}()|[\]\\]/g, "\\$&")
            .replaceAll("*", ".*")
            .replaceAll("?", ".") +
          "$",
        "i",
      );
      return regex.test(s);
    }
  }
  const cmp = compareValues(cell, criteria);
  return cmp === 0;
}

export function formatNumber(n: number): string {
  if (!Number.isFinite(n)) return "#NUM!";
  if (Object.is(n, -0)) return "0";
  // Clean floating-point noise such as 0.1 + 0.2 = 0.30000000000000004.
  const rounded = Number(n.toPrecision(12));
  return String(rounded);
}

export function formatCellValue(value: CellValue): string {
  if (value.kind === "empty") return "";
  if (value.kind === "number") return formatNumber(value.value);
  if (value.kind === "string") return value.value;
  if (value.kind === "boolean") return value.value ? "TRUE" : "FALSE";
  return value.code;
}

/** Evaluate every cell of a grid under shared whole-sheet ops, depth and time caps. */
export function evaluateSheet(rawRows: string[][]): SheetEvalResult {
  const colCount = Math.max(1, ...rawRows.map((r) => r.length));
  const rows = rawRows.map((r) => {
    const padded = r.slice();
    while (padded.length < colCount) padded.push("");
    return padded;
  });

  const rowCount = rows.length;
  const cache = new Map<string, CellValue>();
  const astCache = new Map<string, AstNode>();
  const visiting = new Set<string>();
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

  function cellKey(r: number, c: number): string {
    return `${r},${c}`;
  }

  function evalCell(r: number, c: number, depth: number): CellValue {
    if (budgetExceeded || !tick()) return err("#CALC!");
    if (depth > MAX_DEPTH) return err("#CALC!");
    if (r < 0 || r >= rowCount || c < 0 || c >= colCount) {
      return { kind: "empty" };
    }
    const key = cellKey(r, c);
    const cached = cache.get(key);
    if (cached) return cached;
    if (visiting.has(key)) return err("#CIRC!");

    const raw = rows[r]![c] ?? "";
    if (!raw.startsWith("=")) {
      const literal = parseLiteralCell(raw);
      cache.set(key, literal);
      return literal;
    }

    visiting.add(key);
    let ast = astCache.get(key);
    if (!ast) {
      const tokens = tokenize(raw.slice(1));
      ast = tokens ? new Parser(tokens).parse() : { type: "error", code: "#VALUE!" };
      astCache.set(key, ast);
    }
    const result = evalNode(ast, depth + 1);
    visiting.delete(key);
    if (!budgetExceeded) {
      cache.set(key, result);
    }
    return result;
  }

  function readRangeCells(
    r1: number,
    c1: number,
    r2: number,
    c2: number,
    depth: number,
  ): CellValue[] | ExcelError {
    // Clamp to populated sheet bounds so e.g. A1:A100000 scans only real rows.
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
          // Excel skips empty cells, strings and booleans inside ranges for SUM/AVERAGE/etc.
        }
      } else {
        const val = evalNode(arg, depth + 1);
        if (val.kind === "error") return val.code;
        if (val.kind === "empty") {
          if (!skipEmptyScalar) nums.push(0);
          continue;
        }
        // Single cell reference to text in SUM/AVERAGE skips text, direct literal coerces.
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
        if (args.length !== 2 || args[0]!.type !== "range") return err("#VALUE!");
        const cells = readRangeCells(args[0]!.r1, args[0]!.c1, args[0]!.r2, args[0]!.c2, depth);
        if (typeof cells === "string") return err(cells);
        const crit = evalNode(args[1]!, depth + 1);
        let count = 0;
        for (const c of cells) {
          if (matchesCriteria(c, crit)) count += 1;
        }
        return num(count);
      }
      case "SUMIF":
      case "AVERAGEIF": {
        if (args.length < 2 || args.length > 3 || args[0]!.type !== "range") return err("#VALUE!");
        const r = args[0]!;
        const sumRange = args[2] && args[2].type === "range" ? args[2] : r;
        const crit = evalNode(args[1]!, depth + 1);
        const maxR = Math.min(r.r2, rowCount - 1);
        const maxC = Math.min(r.c2, colCount - 1);
        let total = 0;
        let count = 0;
        for (let rr = r.r1; rr <= maxR; rr += 1) {
          for (let cc = r.c1; cc <= maxC; cc += 1) {
            if (budgetExceeded || !tick()) return err("#CALC!");
            const cell = evalCell(rr, cc, depth + 1);
            if (matchesCriteria(cell, crit)) {
              const sr = sumRange.r1 + (rr - r.r1);
              const sc = sumRange.c1 + (cc - r.c1);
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
        if (args[1]!.type !== "range") return err("#VALUE!");
        const tbl = args[1]!;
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
        // Approximate match (sorted ascending): last row of same type with key <= lookup.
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
        if (args.length < 2 || args.length > 3 || args[1]!.type !== "range") return err("#VALUE!");
        const lookup = evalNode(args[0]!, depth + 1);
        if (lookup.kind === "error") return lookup;
        const rng = args[1]!;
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
        if (args.length < 2 || args.length > 3 || args[0]!.type !== "range") return err("#VALUE!");
        const rng = args[0]!;
        const rowNum = toNumber(evalNode(args[1]!, depth + 1));
        if (typeof rowNum === "string") return err(rowNum);
        const colNum = args[2] ? toNumber(evalNode(args[2], depth + 1)) : 1;
        if (typeof colNum === "string") return err(colNum);
        const r = rng.r1 + Math.trunc(rowNum) - 1;
        const c = rng.c1 + Math.trunc(colNum) - 1;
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
        const s = toStringVal(v);
        return { kind: "string", value: (s as string).toLowerCase() };
      }
      case "UPPER": {
        if (args.length !== 1) return err("#VALUE!");
        const v = evalNode(args[0]!, depth + 1);
        if (v.kind === "error") return v;
        const s = toStringVal(v);
        return { kind: "string", value: (s as string).toUpperCase() };
      }
      case "TRIM": {
        if (args.length !== 1) return err("#VALUE!");
        const v = evalNode(args[0]!, depth + 1);
        if (v.kind === "error") return v;
        const s = toStringVal(v);
        return { kind: "string", value: (s as string).trim().replace(/ +/g, " ") };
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
        return {
          kind: "string",
          value: name === "LEFT" ? s.slice(0, n) : n === 0 ? "" : s.slice(-n),
        };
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
        return { kind: "string", value: s.slice(st - 1, st - 1 + ct) };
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
              out += toStringVal(c);
            }
          } else {
            const v = evalNode(arg, depth + 1);
            if (v.kind === "error") return v;
            out += toStringVal(v);
          }
        }
        return { kind: "string", value: out };
      }
      default:
        return err("#NAME?");
    }
  }

  function evalNode(node: AstNode, depth: number): CellValue {
    if (budgetExceeded || !tick()) return err("#CALC!");
    if (depth > MAX_DEPTH) return err("#CALC!");

    switch (node.type) {
      case "number":
        return num(node.value);
      case "string":
        return { kind: "string", value: node.value };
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
          return { kind: "string", value: `${toStringVal(l)}${toStringVal(r)}` };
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

  const values: CellValue[][] = [];
  const display: string[][] = [];
  for (let r = 0; r < rowCount; r += 1) {
    const valRow: CellValue[] = [];
    const dispRow: string[] = [];
    for (let c = 0; c < colCount; c += 1) {
      const val = evalCell(r, c, 0);
      valRow.push(val);
      dispRow.push(formatCellValue(val));
    }
    values.push(valRow);
    display.push(dispRow);
  }

  return { rows, colCount, values, display };
}
