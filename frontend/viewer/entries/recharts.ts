import * as Recharts from "recharts";

const libs = ((window as unknown as { __reefLibs?: Record<string, unknown> }).__reefLibs ??= {});
libs["recharts"] = { __esModule: true, ...Recharts, default: Recharts };
