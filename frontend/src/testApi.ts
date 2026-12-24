/**
 * Everything `src/api.ts` exports, as the base of every mock of it.
 *
 * `mock.module` replaces a module for the entire `bun test` run. A mock that
 * misses an export becomes the module some other file's view imports, and that
 * file then fails at import time ("Export named 'saveBlob' not found"),
 * depending on the order the files run in. Spread this first:
 *
 *     mock.module("../api", () => ({ ...wholeApi, apiGet: ... }));
 *
 * The copy is taken before any mock, since imports run first.
 */

import * as api from "./api";

export const wholeApi = { ...api };
