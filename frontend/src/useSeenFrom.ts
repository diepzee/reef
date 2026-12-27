import { useEffect } from "react";

/**
 * Keep `--seen-from` at the number of pixels the page has slid under the top of
 * the screen. A phone does that when its keyboard opens, and takes everything
 * that sticks to the top along with it.
 */
export function useSeenFrom(): void {
  useEffect(() => {
    const seen = window.visualViewport;
    if (!seen) return;
    const root = document.documentElement.style;
    const follow = () => root.setProperty("--seen-from", `${Math.max(0, Math.round(seen.offsetTop))}px`);
    follow();
    seen.addEventListener("scroll", follow);
    seen.addEventListener("resize", follow);
    return () => {
      seen.removeEventListener("scroll", follow);
      seen.removeEventListener("resize", follow);
      root.removeProperty("--seen-from");
    };
  }, []);
}
