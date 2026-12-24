/**
 * Read-only table view for `sheet` artifacts: row numbers, column letters, and
 * evaluated formula results rendered strictly as plain text (never HTML).
 */

import { useMemo } from "react";

import { columnLetter, evaluateSheet, parseCsv } from "../sheet";

export function SheetPreview({ source }: { source: string }) {
  const sheet = useMemo(() => evaluateSheet(parseCsv(source)), [source]);

  if (sheet.tooLarge) {
    return (
      <p className="disclosure">
        This sheet is too large to show as a table. Open the Source tab to read or copy it.
      </p>
    );
  }

  return (
    <div className="artifact-sheet-scroll" tabIndex={0}>
      <table className="artifact-sheet">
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
                const value = sheet.values[r]![c]!;
                const shown = sheet.display[r]![c] ?? "";
                const kindClass =
                  value.kind === "number"
                    ? "sheet-cell-num"
                    : value.kind === "error"
                      ? "sheet-cell-err"
                      : "";
                return (
                  <td
                    key={c}
                    className={`sheet-cell ${kindClass}`}
                    title={raw.startsWith("=") ? raw : undefined}
                  >
                    {shown}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
