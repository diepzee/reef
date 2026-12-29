# Reef Web App Style Guide

Settled with Wouter across Rounds 1–5 (RUG-59). This document is the single design reference for `frontend/`.

## Brand & Mark

- **Direction:** Precision Grid (Option B) — dense, sharp, technical SaaS inspired by engineering tools like Vercel and Stripe. *Chosen so Reef feels like a serious workspace for structured memory, never playful or cartoony.*
- **Mark:** **Single Fold (3C)** — strict graph of 10 circular nodes and 13 straight lines forming two linked hemispheres with one internal fold per side. *Keeps the reef/brain/graph idea while staying iconic and sharp down to 14px.*
- **Mark accent:** The right hemisphere (6 lines, 5 nodes) is Reef Coral (`--accent`: `#c4452b` light, `#f27457` dark). The left hemisphere and the bridge between the two stay in ink. Where only one colour is possible (mask icons, Safari pinned tab, print, or a mark that sits in coloured text), use the one-colour version: the same shape, all in that one colour. *Reef and seveneight share one family rule: the accent sits on one structural part of the mark. A whole half stays crisp at 16px; a single line or node does not.*
- **Copy tone:** Plain, direct engineering prose (ISO 24495-1). Drop playful taglines and marine/organism taxonomy labels where they do not help the user act. *Every word on screen should clarify what the user can do next.*
- **Space identity:** Spaces are distinguished by name, engram count, access state, and graph links rather than illustrated sea creatures. *Removes visual noise and keeps the workspace scannable as spaces grow.*

## Tokens

### Colour — Light Mode (Precision Grid · Reef Coral)

| Token | Value | Contrast | Role & Reason |
|---|---|---|---|
| `--ground` | `#fafafa` | — | Subtle cool-neutral canvas for sidebar rail, toolbars, and dot-grid stage so white panels separate cleanly. |
| `--panel` | `#ffffff` | — | Primary reading and editing surface for maximum legibility. |
| `--subtle` | `#f4f4f5` | — | Quiet hover fill and inset surfaces without adding extra borders. |
| `--hairline` | `#e5e5e5` | — | Primary 1px structural divider that creates Precision Grid's crisp architecture. |
| `--hairline-strong` | `#d4d4d4` | — | Control borders and dot-grid markers that need clear edges. |
| `--ink` | `#0a0a0a` | 19.8:1 on `#fff` (AAA) | Primary text and headings for stark, unmistakable hierarchy. |
| `--ink-secondary` | `#404040` | 10.4:1 on `#fff` (AAA) | Body prose and secondary labels so long notes stay comfortable to read. |
| `--muted` | `#666666` | 5.5:1 on `#fafafa` (AA) | Timestamps, counts, and helper copy tuned to pass WCAG AA everywhere. |
| `--faint` | `#737373` | 4.7:1 on `#fff` (AA) | De-emphasized metadata while still remaining readable. |
| `--primary` | `#171717` | 17.9:1 with `#fff` (AAA) | Solid monochrome primary buttons so actions stand out without colour clutter. |
| `--on-primary` | `#ffffff` | 17.9:1 | Text on primary actions. |
| `--accent` | `#c4452b` | 4.96:1 on `#fff` (AA) | Warm reef terracotta-coral reserved for wiki links, cross-space graph edges, unread dots, and keyboard focus rings. |
| `--accent-soft` | `#fff4f1` | — | Subtle coral tint for selected/focused surfaces when needed. |
| `--code-bg` / `--code-ink` | `#0a0a0a` / `#ededed` | 16.9:1 (AAA) | High-contrast dark code blocks that anchor commands inside technical notes. |
| `--danger` | `#c81e1e` | 5.7:1 on `#fff` (AA) | Destructive actions and error states, verified for AA legibility. |
| `--warn-bg` / `--warn-border` / `--warn-ink` | `#fffbeb` / `#fde68a` / `#92400e` | 7.1:1 (AAA) | Experimental badges and caution notices. |
| `--ok-bg` / `--ok-border` / `--ok-ink` | `#ecfdf5` / `#a7f3d0` / `#065f46` | 7.5:1 (AAA) | Passed checks and saved confirmations. |

### Colour — Dark Mode (D1 · Pure Obsidian)

| Token | Value | Contrast | Role & Reason |
|---|---|---|---|
| `--ground` | `#000000` | — | True black rail and topbar matching B1's zero-tint monochrome discipline. |
| `--panel` | `#0a0a0a` | — | Slightly lifted reading surface to prevent white-on-black halation during long sessions. |
| `--elevated` | `#141414` | — | Active list rows, secondary buttons, and popovers. |
| `--hairline` | `#262626` | — | Crisp 1px structural borders on dark surfaces. |
| `--hairline-strong` | `#3a3a3a` | — | Input borders and graph grid markers. |
| `--ink` | `#ededed` | 16.9:1 on `#0a0a0a` (AAA) | Primary dark-mode ink without harsh glare. |
| `--ink-secondary` | `#b3b3b3` | 9.5:1 on `#0a0a0a` (AAA) | Long-form reading prose. |
| `--muted` | `#8a8a8a` | 5.3:1 on `#141414` (AA) | Secondary labels and timestamps, verified AA on elevated surfaces. |
| `--primary` / `--on-primary` | `#ffffff` / `#0a0a0a` | 19.8:1 (AAA) | Inverted high-contrast primary actions. |
| `--accent` | `#f27457` | 6.99:1 on `#0a0a0a` (AA) | Luminous reef coral for dark-mode links, cross-space graph edges, and focus rings. |
| `--danger` | `#f87171` | 7.16:1 on `#0a0a0a` (AAA) | Clear destructive feedback on dark ground. |

### Typography

- **UI & Reading:** `Geist`, with system sans fallbacks (`-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`). *SIL OFL license; engineered clarity with tight, modern proportions.*
- **Data, Paths, Revisions & Code:** `Geist Mono`, with system monospace fallbacks (`ui-monospace, SFMono-Regular, Menlo, monospace`). *Gives slugs, version numbers, counts, and uppercase section labels an unmistakable technical voice.*
- **Scale:** `11px` mono labels (`--text-xs`), `12px` metadata/controls (`--text-sm`), `13px` UI base (`--text-base`), `14px` prose (`--text-md`), `16px` pane titles (`--text-lg`), `22px` page titles (`--text-xl`). *Keeps hierarchy clear without oversized cartoony headings.*

### Spacing & Density (C2 · Balanced Technical)

- **Base unit:** `4px` grid (`4, 8, 12, 16, 24, 32px`). *Predictable alignment across panes, rows, and forms.*
- **Chrome heights:** `46px` topbar, `30px` standard buttons, `32px` standard text inputs, `204px` desktop sidebar rail. *Comfortable to click and scan without wasting vertical space.*
- **Reading measure:** `660px` max line width at `1.65` line-height. *Keeps Markdown engrams easy to read on wide monitors.*

### Radius & Shadows

- **Radii:** `--r-xs: 3px` (tags, kbd), `--r-sm: 4px` (buttons, inputs, nav items), `--r-md: 6px` (cards, code blocks, empty states, modals). *Sharp architectural corners replace the previous bubbly 12–18px radii.*
- **Elevation:** Structural `1px solid var(--hairline)` borders first; minimal `0 1px 1px rgba(0,0,0,0.03)` on secondary controls and `0 12px 32px rgba(0,0,0,0.12)` only on floating menus/sheets. *Flat precision beats heavy drop shadows.*

### Motion & Accessibility

- **Motion:** `--ease: cubic-bezier(0.16, 1, 0.3, 1)`, `--t-fast: 120ms` (hovers, switches), `--t-base: 180ms` (drawers, menus). Zero spring bounce; all transitions collapse to `0ms` under `prefers-reduced-motion: reduce`. *Responsive and calm.*
- **Focus:** `2px solid var(--accent)` with `2px` offset on `:focus-visible`, plus `0 0 0 2px var(--accent-ring)` on focused inputs. *Every interactive control is keyboard-trackable under WCAG 2.2.*

## Components

- **Buttons:** Solid `--primary` for the single primary action per view; white/elevated `--hairline`-bordered secondary buttons; red text ghost or danger-bordered buttons for destructive actions. *Clear visual weight stops actions from competing.*
- **Inputs:** Crisp `32px` bordered fields (`4px` radius) with cobalt focus ring; `16px` text on a phone, because Safari zooms in on anything smaller. *Immediately distinguishable from static labels.*
- **Tags (C1 bordered):** Square `3px`-radius `1px solid var(--hairline)` monospace chips (`10.5px`). *Tightens visual rhythm to match Precision Grid.*
- **List rows (C2 balanced):** Full-bleed `1px` dividers, `10px 14px` padding, 3 lines (title + version, one-line summary, updated/editor + tag), `2px` solid `--primary` active left bar. *Lets users scan a space without opening every engram.*
- **Empty states:** Structured horizontal `--ground` card with a bordered geometric icon, one plain sentence, and one clear action button. *Helpful without decorative illustrations.*
- **Fold control:** A `24px` borderless chevron button (`--muted`, `--subtle` fill on hover) in front of every heading in the engram reading view; it points right when the section is folded and down when open, and a folded heading ends in a faint `…`. From `900px` it sits in the left margin so heading text keeps the reading column's edge. One secondary button in the page bar folds or unfolds all sections. *Same chevron as the sidebar's space folds, so folding looks the same everywhere.*
- **Outline (table of contents):** Shown from three headings. Beside the text: a `200px` sticky column behind a `--hairline` left border, a mono uppercase `Contents` label, `12px` `--muted` links indented by heading level, and the current section in `--ink` with a `2px` `--primary` left bar. When the reading layout is narrower than `760px` it becomes a bordered `--ground` menu above the text, closed until opened. *The active bar matches list rows; coral stays reserved for links and focus.*
- **Theme choice:** `System`, `Light` and `Dark` sit as three rows under a mono uppercase `Theme` label in the account menu, with a check mark on the one in force. `System` follows the device. Picking one applies at once and leaves the menu open. *One place per person-level setting, and no settings page until there is more to put on it.*
- **Icons:** `1.65px` stroke geometric line icons (`14px`–`16px`), inline SVG with `aria-hidden="true"`. *Zero external icon dependency and consistent weight with Geist.*

## Home

- **Order:** search, Add files and New engram, news in one sentence or a few, what you use most, your conversations, what others shared, two numbers. The two create actions form a compact wrapping row: Add files is primary, New engram secondary, both with 44px touch targets. Both start with an explicit space choice, defaulting only to writable Personal. Connecting an assistant stays in contextual setup guidance. A content section without anything to say is absent. The full list stands behind "See everything", a search or a number. *Home is for going on; the list is for finding.*
- **Only recorded facts:** who changed what, which assistant opened or changed what, how often. No guess about what a conversation was about, and no praise. *A guess that is wrong once costs the trust in all the rest.*
- **News:** `--text-xl` in `--muted`, with only what you can open in `--ink`. Since yesterday, or of the past week when that is empty. *The only large text on the page is about what you do not know yet.*
- **What you use most:** the shapes of the graph, whose surface follows the number of uses, with that number in words below. *Shape and size help to scan; the text carries the meaning.*
- **Conversations:** one row each: the assistant and the time, one sentence, and up to four things joined by a thin line, the changed ones first. On a phone the line runs down and each thing is a `44px` row. *You recognise a conversation by what it touched.*

## Editing an engram

- **One surface:** you edit the text as it reads: same width, letters and spacing as the reading page. No separate preview. *You see the result while you type.*
- **Marks:** the Markdown marks show in `--muted`, only in the piece where the cursor is, and only after you put it there. *The text stays quiet, and nothing is hidden from who needs it.*
- **The text is the source:** the editor only draws; it never rewrites. Opening and saving gives the same characters back. *Assistants read and write these texts too.*
- **Bar:** Cancel, Save and the buttons stay at the top, also when a phone opens its keyboard. On a phone every button is `44px`. *You never scroll to save.*

## Memory Graph (G3)

- **Its own page:** the graph lives at `/app/graph`. *It shows how things hang together; the lists are for finding one thing.*
- **Visual design (G3 · Space Network):** Subtle `20px` dot-grid canvas; each space is a dashed ring with a monospace uppercase name. Three shapes say what something is: a coral circle for an engram, a filled diamond for an artifact, a page with a folded corner for a file. A bigger shape has more links, up to six. *Shape carries the kind, so it also works without colour.*
- **Lines:** solid grey is a link in a text, dashed grey is "made from, or attached to", thin coral goes to another space. A line never runs through something it does not belong to, except in a crowded space. *A line through a dot reads as two links.*
- **Choosing:** the first click or tap chooses: the links light up, the rest fades, and the bar under the graph names it with an Open button. The second click opens it, and Escape clears. *A touch screen has no hover, so the links need a click of their own.*
- **Filters:** one row above the graph: search, kinds, space, number of links, used lately. Kind, space and links leave the rest out and lay the graph out again; search and "Used lately" only fade the rest. *Leaving out makes room; fading keeps the place you know.*
- **Files and artifacts without links are counted, not drawn.** *A dot without a line says nothing in a graph.*
- **Zoom and pan:** A `− + Fit` button row with a mono hint sits directly under the canvas. Pinch or Ctrl/Cmd + scroll zooms towards the pointer (up to 5×); a plain scroll stays with the page, and pans the graph only once it is zoomed in. Dragging the background (or a ring, when zoomed in) moves the view; dragging an engram still moves the engram. With focus on the graph, `+` / `-` zoom, `0` fits and the arrow keys pan. Type, dots and strokes grow with the fourth root of the zoom, and engram names appear once they have a free spot. *Zooming in should make room to read, not bigger blobs, and the graph must never trap the page scroll.*
