/**
 * Plain grid editor for `sheet` artifacts.
 *
 * Each cell shows its computed result at rest and its raw formula while edited;
 * a formula bar at the top shows and edits the active cell's raw text too.
 * Supports adding/removing rows and columns (rewriting formulas like Excel),
 * real focus movement on Enter/Escape, and pasting a rectangular block from a
 * spreadsheet. Sheets above 50,000 padded cells fall back to editing raw CSV.
 * Only raw cell strings/formulas are serialized to CSV; computed results are
 * never written to the source.
 */

import { useMemo, useRef, useState, type ClipboardEvent, type KeyboardEvent } from "react";

import {
  columnLetter,
  evaluateSheet,
  parseCsv,
  parsePastedGrid,
  rewriteFormulaOnRemove,
  serializeCsv,
} from "../sheet";

export function SheetEditor({
  source,
  onChange,
}: {
  source: string;
  onChange: (nextCsv: string) => void;
}) {
  const sheet = useMemo(() => evaluateSheet(parseCsv(source)), [source]);
  const [active, setActive] = useState<{ r: number; c: number }>({ r: 0, c: 0 });
  const [editingCell, setEditingCell] = useState<{ r: number; c: number } | null>(null);
  const cellRefs = useRef<Map<string, HTMLInputElement>>(new Map());

  if (sheet.tooLarge) {
    return (
      <div className="sheet-editor">
        <p className="disclosure">
          This sheet is too large to edit as a grid. Edit the CSV text below.
        </p>
        <textarea
          aria-label="Sheet CSV source"
          className="shared-source-input"
          rows={16}
          value={source}
          onChange={(event) => onChange(event.target.value)}
          spellCheck={false}
        />
      </div>
    );
  }

  const safeR = Math.min(active.r, sheet.rows.length - 1);
  const safeC = Math.min(active.c, sheet.colCount - 1);
  const activeRaw = sheet.rows[safeR]?.[safeC] ?? "";

  function commit(nextRows: string[][]) {
    onChange(serializeCsv(nextRows));
  }

  function focusCell(r: number, c: number) {
    const target = cellRefs.current.get(`${r},${c}`);
    if (target) {
      target.focus();
    } else {
      setActive({ r, c });
      setEditingCell({ r, c });
    }
  }

  function updateCell(r: number, c: number, value: string) {
    const next = sheet.rows.map((row, ri) =>
      ri === r ? row.map((cell, ci) => (ci === c ? value : cell)) : row.slice(),
    );
    commit(next);
  }

  function addRow() {
    const next = [...sheet.rows.map((r) => r.slice()), Array<string>(sheet.colCount).fill("")];
    commit(next);
  }

  function removeRow() {
    if (sheet.rows.length <= 1) return;
    const next = sheet.rows
      .filter((_, ri) => ri !== safeR)
      .map((row) => row.map((cell) => rewriteFormulaOnRemove(cell, "row", safeR)));
    setActive({ r: Math.min(safeR, next.length - 1), c: safeC });
    commit(next);
  }

  function addColumn() {
    const next = sheet.rows.map((r) => [...r, ""]);
    commit(next);
  }

  function removeColumn() {
    if (sheet.colCount <= 1) return;
    const next = sheet.rows.map((row) =>
      row
        .filter((_, ci) => ci !== safeC)
        .map((cell) => rewriteFormulaOnRemove(cell, "col", safeC)),
    );
    setActive({ r: safeR, c: Math.min(safeC, sheet.colCount - 2) });
    commit(next);
  }

  function handlePaste(event: ClipboardEvent<HTMLInputElement>, startR: number, startC: number) {
    const text = event.clipboardData?.getData("text/plain") ?? "";
    if (!text.includes("\t") && !text.includes("\n")) return;
    event.preventDefault();
    const block = parsePastedGrid(text);
    let blockCols = 1;
    for (let i = 0; i < block.length; i += 1) {
      if (block[i]!.length > blockCols) blockCols = block[i]!.length;
    }
    const neededRows = Math.max(sheet.rows.length, startR + block.length);
    const neededCols = Math.max(sheet.colCount, startC + blockCols);

    const next: string[][] = [];
    for (let r = 0; r < neededRows; r += 1) {
      const existing = sheet.rows[r] ?? [];
      const row = Array.from({ length: neededCols }, (_, c) => existing[c] ?? "");
      next.push(row);
    }
    for (let br = 0; br < block.length; br += 1) {
      const pastedRow = block[br]!;
      for (let bc = 0; bc < pastedRow.length; bc += 1) {
        next[startR + br]![startC + bc] = pastedRow[bc]!;
      }
    }
    commit(next);
  }

  function handleCellKeyDown(event: KeyboardEvent<HTMLInputElement>, r: number, c: number) {
    if (event.key === "Enter") {
      event.preventDefault();
      if (r < sheet.rows.length - 1) {
        focusCell(r + 1, c);
      }
      // On the last row: stay in the cell, still editing.
    } else if (event.key === "Escape") {
      event.preventDefault();
      setEditingCell(null);
      event.currentTarget.blur();
    }
  }

  function handleFormulaBarKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") {
      event.preventDefault();
      const targetR = Math.min(sheet.rows.length - 1, safeR + 1);
      focusCell(targetR, safeC);
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.currentTarget.blur();
    }
  }

  return (
    <div className="sheet-editor">
      <div className="sheet-editor-bar">
        <span className="sheet-addr" aria-label="Selected cell">
          {columnLetter(safeC)}
          {safeR + 1}
        </span>
        <input
          type="text"
          className="sheet-formula-input"
          aria-label="Formula or value"
          value={activeRaw}
          onChange={(event) => updateCell(safeR, safeC, event.target.value)}
          onPaste={(event) => handlePaste(event, safeR, safeC)}
          onKeyDown={handleFormulaBarKeyDown}
          spellCheck={false}
        />
        <div className="sheet-editor-controls">
          <button type="button" onClick={addRow}>
            Add row
          </button>
          <button type="button" disabled={sheet.rows.length <= 1} onClick={removeRow}>
            Remove row
          </button>
          <button type="button" onClick={addColumn}>
            Add column
          </button>
          <button type="button" disabled={sheet.colCount <= 1} onClick={removeColumn}>
            Remove column
          </button>
        </div>
      </div>

      <div className="artifact-sheet-scroll">
        <table className="artifact-sheet artifact-sheet-editable">
          <thead>
            <tr>
              <th className="sheet-corner" aria-label="Row" />
              {Array.from({ length: sheet.colCount }, (_, c) => (
                <th key={c} scope="col" className="sheet-col-head">
                  {columnLetter(c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sheet.rows.map((row, r) => (
              <tr key={r}>
                <th scope="row" className="sheet-row-head">
                  {r + 1}
                </th>
                {row.map((raw, c) => {
                  const isFocused = editingCell?.r === r && editingCell?.c === c;
                  const isActive = safeR === r && safeC === c;
                  const value = sheet.values[r]![c]!;
                  const shown = isFocused ? raw : (sheet.display[r]![c] ?? "");
                  const cellName = `${columnLetter(c)}${r + 1}`;
                  const cellKey = `${r},${c}`;
                  const kindClass =
                    !isFocused && value.kind === "number"
                      ? "sheet-cell-num"
                      : !isFocused && value.kind === "error"
                        ? "sheet-cell-err"
                        : "";
                  return (
                    <td
                      key={c}
                      className={`sheet-cell sheet-cell-edit ${isActive ? "sheet-cell-active" : ""}`}
                    >
                      <input
                        ref={(el) => {
                          if (el) cellRefs.current.set(cellKey, el);
                          else cellRefs.current.delete(cellKey);
                        }}
                        type="text"
                        aria-label={`Cell ${cellName}`}
                        className={`sheet-cell-input ${kindClass}`}
                        value={shown}
                        onFocus={() => {
                          setActive({ r, c });
                          setEditingCell({ r, c });
                        }}
                        onBlur={() => {
                          setEditingCell((cur) => (cur?.r === r && cur?.c === c ? null : cur));
                        }}
                        onChange={(event) => updateCell(r, c, event.target.value)}
                        onPaste={(event) => handlePaste(event, r, c)}
                        onKeyDown={(event) => handleCellKeyDown(event, r, c)}
                        spellCheck={false}
                      />
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
