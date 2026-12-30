# Folder browsing — RUG-236

Mode: Operate. Extend Reef's existing typography, colours and item rows.

Folders express containment; tags describe subjects. The spatial thesis is one
expandable list inside the space, with immediate child folders above their own
items. No second tree in the sidebar and no cards around each branch. The wide
folder row toggles expansion; its separate arrow opens the focused folder page
with breadcrumbs, New and folder management.

Closed folders start compact. Remember expansion on this browser per person and
space, using stable folder IDs. Fetch direct contents only when expanded, with
independent pagination and retry. Root items appear under “Not in a folder”, which
also remains a drop destination. Sort applies throughout the visible branches;
folders themselves remain alphabetical. Counts include descendants.

Search and kind filters stay flat and include folder locations. Clearing them
restores expansion. Bulk operations select within a branch; a flat search or
kind-filter list can select across folders. Closing a branch discards its hidden
selection. File previews share one panel and one keyboard handler across branches.

Use native disclosure buttons (`aria-expanded` and `aria-controls`), nested lists,
44px targets, visible focus, and wrapping names. Mobile indentation stops growing
after two levels; focused folder navigation remains available for deep trees.
The small chevron transition respects reduced motion.

Validation: real browser checks at 390px and 1280px in light/dark, keyboard and
touch disclosure, nested empty folders, long names, branch retry, 51 direct items
with pagination, flat search restoration, drag/drop, mixed bulk moves and file
previews. API tests cover direct mixed membership, pagination, recursive search
compatibility, invalid scope and cross-account privacy. Component tests cover
account/space persistence and collapse cleanup.

Scope boundaries: no data refiling, tag changes, sidebar tree or settings redesign.
The native app foundation remains separate in draft #423. The API's new optional
`scope=direct` leaves existing callers' recursive default unchanged.
