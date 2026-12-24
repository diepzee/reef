import * as LucideReact from "lucide-react";

const libs = ((window as unknown as { __reefLibs?: Record<string, unknown> }).__reefLibs ??= {});
libs["lucide-react"] = { __esModule: true, ...LucideReact, default: LucideReact };
