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

  test("round-trips a one-column sheet with a trailing empty row (Add row)", () => {
    const rows = [["Header"], [""]];
    const csv = serializeCsv(rows);
    expect(parseCsv(csv)).toEqual(rows);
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

  test("INDEX on a one-row range with one index selects the column", () => {
    const out = evalRows([
      ["alpha", "beta", "gamma"],
      ["=INDEX(A1:C1,2)", "=INDEX(A1:C1,3)", "=INDEX(A1:C1,4)"],
    ]);
    expect(out[1]).toEqual(["beta", "gamma", "#REF!"]);
  });

  test("evaluator reads literal #REF! in formulas as #REF! error", () => {
    const out = evalRows([["=#REF!", "=#REF!+1", "=SUM(#REF!,1)", '=IFERROR(#REF!,"ok")']]);
    expect(out[0]).toEqual(["#REF!", "#REF!", "#REF!", "ok"]);
  });
});

describe("review fixes — points 2, 4, 5, 6, 7", () => {
  test("Point 2: rewriteFormulaOnRemove shifts refs, shrinks ranges, creates #REF!, keeps $, ignores strings/functions/1e5", async () => {
    const mod = (await import("./sheet")) as Record<string, unknown>;
    expect(typeof mod.rewriteFormulaOnRemove).toBe("function");
    const rewrite = mod.rewriteFormulaOnRemove as (
      formula: string,
      axis: "row" | "col",
      removedIndex: number,
    ) => string;

    // Removing row 2 (index 1):
    expect(rewrite("=A1+A2+A3+$A$4", "row", 1)).toBe("=A1+#REF!+A2+$A$3");
    expect(rewrite("=SUM(A2:A5)", "row", 1)).toBe("=SUM(A2:A4)");
    expect(rewrite("=SUM(A3:A5)", "row", 1)).toBe("=SUM(A2:A4)");
    expect(rewrite("=SUM(A2:A2)", "row", 1)).toBe("=SUM(#REF!)");
    expect(rewrite('=CONCAT("A3",LOG10(1e5),A3)', "row", 1)).toBe('=CONCAT("A3",LOG10(1e5),A2)');

    // Removing column B (index 1):
    expect(rewrite("=A1+B1+C1+$D$1", "col", 1)).toBe("=A1+#REF!+B1+$C$1");
    expect(rewrite("=SUM(B1:D1)", "col", 1)).toBe("=SUM(B1:C1)");
    expect(rewrite("=SUM(B1:B1)", "col", 1)).toBe("=SUM(#REF!)");
  });

  test("Point 4: linear wildcard matching supports ~* and ~? and does not backtrack exponentially", () => {
    const evil = "a".repeat(3000);
    const pattern = "*a".repeat(25) + "b";
    const t0 = performance.now();
    const out = evalRows([
      [evil, "foo*bar", "foo?bar", "fooXbar"],
      [
        `=COUNTIF(A1:A1,"${pattern}")`,
        '=COUNTIF(B1:D1,"foo~*bar")',
        '=COUNTIF(B1:D1,"foo~?bar")',
        '=COUNTIF(B1:D1,"foo?bar")',
      ],
    ]);
    expect(performance.now() - t0).toBeLessThan(250);
    expect(out[1]).toEqual(["0", "1", "1", "3"]);
  });

  test("Point 4: padded grid above 50,000 cells reports tooLarge without allocating huge arrays", () => {
    // 100 rows where row 0 has 600 columns -> 60,000 padded cells > 50,000 cap.
    const rows: string[][] = [Array.from({ length: 600 }, () => "1")];
    for (let r = 1; r < 100; r += 1) rows.push(["x"]);
    const res = evaluateSheet(rows) as unknown as { tooLarge?: boolean; rows: string[][] };
    expect(res.tooLarge).toBe(true);
    expect(res.rows.length).toBe(0);
  });

  test("Point 4: repeated string doubling caps at 32,767 characters with #VALUE!", () => {
    const rows: string[][] = [["aaaaaaaaaa"]];
    for (let r = 1; r <= 20; r += 1) {
      rows.push([`=A${r}&A${r}`]);
    }
    const out = evaluateSheet(rows).display;
    // 10 * 2^11 = 20,480 <= 32,767; 10 * 2^12 = 40,960 > 32,767 -> #VALUE!
    expect(out[11]![0]!.length).toBe(20480);
    expect(out[12]![0]).toBe("#VALUE!");
    expect(out[20]![0]).toBe("#VALUE!");
  });

  test("Point 5: COUNTIF, SUMIF, AVERAGEIF follow Excel type, blank, 1-cell range, and outside-grid rules", () => {
    const out = evalRows([
      ["10", "100"],
      ["20", "200"],
      ["abc", "300"],
      ["", "400"],
      ["0", "500"],
      // Row 6 (index 5):
      [
        '=COUNTIF(A1:A5,">0")', // only numeric > 0: 10, 20 -> 2 (not "abc", not "")
        '=COUNTIF(A1:A5,"<z")', // text only: "abc" -> 1 (not numbers, not "")
        '=COUNTIF(A1:A5,"")', // blank only -> 1
        '=COUNTIF(A1:A5,"=")', // blank only -> 1
        '=COUNTIF(A1:A5,"<>10")', // everything != 10 including blank & text -> 4
        '=COUNTIF(A1:A5,C1)', // empty criterion cell C1 means 0 -> matches A5 (0) -> 1
        '=SUMIF(A1:A5,">5",B1)', // 1-cell sum_range B1 expands to B1:B5 -> 100+200 = 300
        '=AVERAGEIF(A1:A5,">5",B1)', // 1-cell average_range -> 150
        '=COUNTIF(A1,">5")', // single-cell range -> 1
        '=COUNTIF(A1:A10,"")', // A4 (inside) + A6..A10? wait row 6 has formula, so check col D!
      ],
      [
        '=COUNTIF(K1:K10,"")', // 10 blank cells outside the filled grid -> 10
        '=COUNTIF(K1:K10,"<>x")', // 10 blank cells outside the filled grid match <>x -> 10
        '=COUNTIF(K1:K10,"=")', // 10 blank cells outside the filled grid match = -> 10
      ],
    ]);
    expect(out[5]!.slice(0, 9)).toEqual(["2", "1", "1", "1", "4", "1", "300", "150", "1"]);
    expect(out[6]!.slice(0, 3)).toEqual(["10", "10", "10"]);
  });

  test("Point 6: non-formula cells show verbatim; leading-zero and >15-digit ints are text; computed numbers keep 15 sig digits", () => {
    const out = evalRows([
      ["5412345678901", "0470123456", "10%", "1234567890123456", "0.5"],
      [
        "=A1+1", // 5412345678902 (13 digits, keeps 15 sig digits!)
        "=SUM(A1:E1)", // skips B1 (leading zero text) and D1 (>15-digit text): 5412345678901 + 0.1 + 0.5
        "=COUNT(A1:E1)", // only A1, C1, E1 are numbers -> 3
        '=LEN(B1)', // preserves leading zero -> 10
        '=B1="0470123456"', // text -> TRUE
        '=D1="1234567890123456"', // text -> TRUE
        "=123456789012340+5", // 15 significant digits -> 123456789012345
      ],
    ]);
    expect(out[0]!.slice(0, 5)).toEqual([
      "5412345678901",
      "0470123456",
      "10%",
      "1234567890123456",
      "0.5",
    ]);
    expect(out[1]).toEqual([
      "5412345678902",
      "5412345678901.6",
      "3",
      "10",
      "TRUE",
      "TRUE",
      "123456789012345",
    ]);
  });

  test("Point 7: budget never hides non-formula cells, and a 250-row downward chain evaluates cleanly", () => {
    // 250 rows where A1 = =A2+1, ..., A249 = =A250+1, A250 = 1.
    const chain: string[][] = [];
    for (let r = 0; r < 249; r += 1) {
      chain.push([`=A${r + 2}+1`]);
    }
    chain.push(["1"]);
    const chainRes = evaluateSheet(chain);
    expect(chainRes.display[0]![0]).toBe("250");
    expect(chainRes.display[249]![0]).toBe("1");

    // Exhaust budget with heavy formulas, then verify a trailing literal cell is NOT hidden.
    const big: string[][] = [];
    for (let r = 0; r < 500; r += 1) {
      const row: string[] = [];
      for (let c = 0; c < 5; c += 1) row.push(String(r + c + 1));
      for (let c = 0; c < 5; c += 1) row.push("=SUM(A1:E500)+AVERAGE(A1:E500)+COUNT(A1:E500)");
      big.push(row);
    }
    big.push(["KEEP_ME_VISIBLE", "", "", "", "", "", "", "", "", ""]);
    const bigRes = evaluateSheet(big);
    expect(bigRes.display[500]![0]).toBe("KEEP_ME_VISIBLE");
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

  test("deeply nested expression hits depth cap cleanly without stack overflow", () => {
    const deep = "=" + "(".repeat(200) + "1" + ")".repeat(200);
    const res = evaluateSheet([[deep]]);
    expect(res.display[0]![0]).toBe("#CALC!");
  });
});

test("a formula as long as a sheet may be never overflows the stack", () => {
  for (const operator of ["+1", "&1", "=1", "^1", "%"]) {
    const shown = evaluateSheet(parseCsv(`=1${operator.repeat(49_000)},still here`)).display[0]!;
    expect(shown).toEqual(["#CALC!", "still here"]);
  }
  expect(evaluateSheet(parseCsv(`=1${"+1".repeat(300)}`)).display[0]).toEqual(["301"]);
});
