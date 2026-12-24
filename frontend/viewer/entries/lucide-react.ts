import * as LucideReact from "lucide-react";

const libs = ((window as unknown as { __reefLibs?: Record<string, unknown> }).__reefLibs ??= {});
/** Names a missing icon, such as a brand's, where React would only fail. */
libs["lucide-react"] = new Proxy(
  { __esModule: true, ...LucideReact, default: LucideReact } as Record<string | symbol, unknown>,
  {
    get(icons, name) {
      if (typeof name === "string" && /^[A-Z]/.test(name) && !(name in icons)) {
        throw new Error(`lucide-react has no icon "${name}". Choose another one.`);
      }
      return icons[name];
    },
  },
);
