/**
 * Unit tests for CSV parsing/serialization, TSV paste parsing, and the
 * Excel-compatible formula evaluator (`src/sheet.ts`).
 */

import { describe, expect, test } from "bun:test";

import {
  columnLetter,
  evaluateSheet,
  parseCellRef,
  parseCsv,
  parsePastedGrid,
  serializeCsv,
} from "./sheet";

function evalRows(rows: string[][]): string[][] {
  // Round-trip through CSV too so formula quoting is exercised every time.
  return evaluateSheet(parseCsv(serializeCsv(rows))).display;
}

describe("CSV and TSV helpers", () => {
  test("round-trips RFC 4180 CSV with quotes, commas, newlines, and verbatim formulas", () => {
    const rows = [
      ["Item", "Note", "Formula"],
      ["Rent, flat", 'He said "hi"', "=B2*12"],
      ["Line 1\nLine 2", "", '=IF(A2="x",1,2)'],
    ];
    const csv = serializeCsv(rows);
    expect(parseCsv(csv)).toEqual(rows);
    // Formulas stay untouched in serialized CSV, never replaced by computed results.
    expect(csv).toContain("=B2*12");
    expect(csv).toContain('"=IF(A2=""x"",1,2)"');
  });

  test("parses tab-separated clipboard blocks from spreadsheets", () => {
    const block = parsePastedGrid('Name\tCost\r\n"A\nB"\t=10+5\r\n');
    expect(block).toEqual([
      ["Name", "Cost"],
      ["A\nB", "=10+5"],
    ]);
  });

  test("maps column indices and cell references", () => {
    expect(columnLetter(0)).toBe("A");
    expect(columnLetter(25)).toBe("Z");
    expect(columnLetter(26)).toBe("AA");
    expect(columnLetter(51)).toBe("AZ");
    expect(columnLetter(52)).toBe("BA");
    expect(parseCellRef("A1")).toEqual({ row: 0, col: 0 });
    expect(parseCellRef("$C$12")).toEqual({ row: 11, col: 2 });
    expect(parseCellRef("AA2")).toEqual({ row: 1, col: 26 });
    expect(parseCellRef("A0")).toBeNull();
    expect(parseCellRef("notaref")).toBeNull();
  });
});

describe("Excel odd cases and exact semantics", () => {
  test("unary negation binds tighter than exponentiation: -2^2 is 4", () => {
    const out = evalRows([["=-2^2", "=0-2^2", "=-(2^2)", "=2^-2", "=2^3^2"]]);
    expect(out[0]).toEqual(["4", "-4", "-4", "0.25", "64"]);
  });

  test('string comparison is case-insensitive: "a"="A" is TRUE', () => {
    const out = evalRows([['="a"="A"', '="a"<>"A"', '="abc"="ABC"', '="a"<"B"']]);
    expect(out[0]).toEqual(["TRUE", "FALSE", "TRUE", "TRUE"]);
  });

  test("empty cells count as 0 in arithmetic and are skipped by AVERAGE", () => {
    const out = evalRows([
      ["10", "", "20"],
      ["=B1+5", "=B1*3", "=AVERAGE(A1:C1)", "=COUNT(A1:C1)", "=COUNTA(A1:C1)"],
    ]);
    expect(out[1]).toEqual(["5", "0", "15", "2", "2"]);
  });

  test("text in SUM ranges is skipped", () => {
    const out = evalRows([
      ["Header", "10", "note", "20"],
      ["=SUM(A1:D1)", "=AVERAGE(A1:D1)", "=MIN(A1:D1)", "=MAX(A1:D1)"],
    ]);
    expect(out[1]).toEqual(["30", "15", "10", "20"]);
  });

  test("dividing by zero gives #DIV/0!", () => {
    const out = evalRows([
      ["10", "0", ""],
      ["=A1/B1", "=A1/C1", "=MOD(5,0)", "=AVERAGE(C1:C1)"],
    ]);
    expect(out[1]).toEqual(["#DIV/0!", "#DIV/0!", "#DIV/0!", "#DIV/0!"]);
  });

  test("ROUND rounds halves away from zero", () => {
    const out = evalRows([
      [
        "=ROUND(2.5,0)",
        "=ROUND(-2.5,0)",
        "=ROUND(1.005,2)",
        "=ROUND(1250,-2)",
        "=ROUND(-1250,-2)",
        "=ROUNDUP(2.1,0)",
        "=ROUNDDOWN(2.9,0)",
      ],
    ]);
    expect(out[0]).toEqual(["3", "-3", "1.01", "1300", "-1300", "3", "2"]);
  });

  test("VLOOKUP without fourth argument matches approximately; FALSE matches exact", () => {
    const out = evalRows([
      ["Score", "Grade"],
      ["0", "F"],
      ["60", "D"],
      ["80", "B"],
      ["90", "A"],
      [
        "=VLOOKUP(75,A2:B5,2)",
        "=VLOOKUP(80,A2:B5,2)",
        "=VLOOKUP(-5,A2:B5,2)",
        "=VLOOKUP(75,A2:B5,2,FALSE)",
        "=VLOOKUP(60,A2:B5,2,FALSE)",
      ],
    ]);
    expect(out[5]).toEqual(["D", "B", "#N/A", "#N/A", "D"]);
  });
});

describe("cycles, unknown functions, and core library", () => {
  test("cycles show #CIRC! and never break unrelated cells", () => {
    const out = evalRows([
      ["=B1", "=A1", "=1+2"],
      ["=A2", "", "=SUM(C1,10)"],
    ]);
    expect(out[0]).toEqual(["#CIRC!", "#CIRC!", "3"]);
    expect(out[1]).toEqual(["#CIRC!", "", "13"]);
  });

  test("unknown and network functions show #NAME? without breaking the rest of the sheet", () => {
    const out = evalRows([
      [
        "=UNKNOWNFN(1)",
        '=WEBSERVICE("https://evil.example")',
        '=IMPORTDATA("https://evil.example")',
        '=HYPERLINK("javascript:alert(1)")',
        "=2+3",
      ],
    ]);
    expect(out[0]).toEqual(["#NAME?", "#NAME?", "#NAME?", "#NAME?", "5"]);
  });

  test("core logic, lookup, math, and text functions work cleanly", () => {
    const out = evalRows([
      ["Apple", "10", "yes"],
      ["Apricot", "20", "no"],
      ["Banana", "30", "yes"],
      ['=SUMIF(C1:C3,"yes",B1:B3)', '=COUNTIF(A1:A3,"Ap*")', '=AVERAGEIF(C1:C3,"yes",B1:B3)'],
      ['=IF(B2>15,"big","small")', '=IFERROR(1/0,"safe")', "=AND(TRUE,1)", "=OR(FALSE,0)", "=NOT(FALSE)"],
      [
        '=LEN("#hello")',
        '=UPPER("ab")',
        '=LOWER("AB")',
        '=TRIM("  a   b  ")',
        '=LEFT("reef",2)',
        '=RIGHT("reef",2)',
        '=MID("reef",2,2)',
        '=CONCAT(A1,"-",B1)',
      ],
      [
        "=INDEX(A1:B3,2,1)",
        "=MATCH(20,B1:B3,0)",
        "=MEDIAN(B1:B3)",
        "=PRODUCT(B1:B2)",
        "=ABS(-7)",
        "=INT(-2.3)",
        "=SQRT(9)",
        "=POWER(2,5)",
      ],
    ]);
    expect(out[3]!.slice(0, 3)).toEqual(["40", "2", "20"]);
    expect(out[4]!.slice(0, 5)).toEqual(["big", "safe", "TRUE", "FALSE", "TRUE"]);
    expect(out[5]).toEqual(["6", "AB", "ab", "a b", "re", "ef", "ee", "Apple-10"]);
    expect(out[6]).toEqual(["Apricot", "2", "20", "200", "7", "-3", "3", "32"]);
  });

  test("HTML and script cells stay plain text", () => {
    const out = evalRows([
      ["<script>alert(1)</script>", "<img src=x onerror=alert(1)>", '=CONCAT("<b>",A1,"</b>")'],
    ]);
    expect(out[0]).toEqual([
      "<script>alert(1)</script>",
      "<img src=x onerror=alert(1)>",
      "<b><script>alert(1)</script></b>",
    ]);
  });
});

describe("whole-sheet safety caps", () => {
  test("100,000-character sheet full of formulas over large ranges finishes fast without hanging", () => {
    // 10 columns x 350 rows of formulas over the entire grid (>100,000 chars).
    const rows: string[][] = [];
    rows.push(Array.from({ length: 10 }, (_, c) => String(c + 1)));
    for (let r = 1; r < 350; r += 1) {
      rows.push(
        Array.from({ length: 10 }, () => "=SUM(A1:J350)+AVERAGE(A1:J350)"),
      );
    }
    const csv = serializeCsv(rows);
    expect(csv.length).toBeGreaterThan(100_000);

    const t0 = performance.now();
    const res = evaluateSheet(parseCsv(csv));
    const elapsed = performance.now() - t0;

    expect(elapsed).toBeLessThan(600);
    // Once the whole-sheet cap trips, remaining cells stop cleanly with #CALC!.
    const flat = res.display.flat();
    expect(flat.some((v) => v === "#CALC!")).toBe(true);
  });

  test("100,000-character sheet full of non-cyclic formulas over large ranges finishes fast without hanging", () => {
    // 10 columns x 500 rows: cols A-E are numbers, cols F-J are formulas over A1:E500 (>100,000 chars, zero cycles).
    const rows: string[][] = [];
    for (let r = 0; r < 500; r += 1) {
      const row: string[] = [];
      for (let c = 0; c < 5; c += 1) row.push(String(r + c + 1));
      for (let c = 0; c < 5; c += 1) row.push("=SUM(A1:E500)+AVERAGE(A1:E500)+COUNT(A1:E500)");
      rows.push(row);
    }
    const csv = serializeCsv(rows);
    expect(csv.length).toBeGreaterThan(100_000);

    const t0 = performance.now();
    const res = evaluateSheet(parseCsv(csv));
    const elapsed = performance.now() - t0;

    expect(elapsed).toBeLessThan(600);
    // First formula cells evaluate accurately; once the whole-sheet cap trips, remaining cells stop with #CALC!.
    expect(Number(res.display[0]![5])).toBeGreaterThan(0);
    expect(res.display.flat().some((v) => v === "#CALC!")).toBe(true);
  });

  test("deep formula chain hits depth cap cleanly without stack overflow", () => {
    // Reverse chain so A1 forces >64 nested evaluations before hitting the base cell.
    const cols = 80;
    const row: string[] = [];
    for (let c = 0; c < cols - 1; c += 1) {
      row.push(`=${columnLetter(c + 1)}1+1`);
    }
    row.push("1");
    const res = evaluateSheet([row]);
    expect(res.display[0]![0]).toBe("#CALC!");
    expect(res.display[0]![cols - 1]).toBe("1");
  });
});
