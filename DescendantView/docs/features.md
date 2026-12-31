# Descendant View

## Feature Description

**DescendantView** is a person navigation view that displays the descendants of
the currently selected individual. It reverses the standard Pedigree view: the
selected person is the root, descendants branch downward through family
relationships, and the layout follows the configured direction.

The view uses pedigree-style person boxes and supports Standard, Compact and
Expanded tree styles, configured independently of the Pedigree view.

## Functional Specification

- Provide a new `DescendantView` addon with a `VIEW` registration.
- Use **Descendants** in the toolbar, View menu, and Plugin Manager. Retain
  **Descendant View** as the addon documentation name.
- Use the selected person as the root node.
- Display direct children and their descendants recursively.
- Deduplicate descendants globally by person handle. A repeated person is
  shown only at its first occurrence in traversal order.
- Use a default tree depth of 3 generations; allow configuration from depth 2
  through 8 in every tree style.
- Provide **Tree style** in the Layout configuration, saved independently
  for Descendant View, with **Standard** as the default:
  - **Standard** displays name and
    birth/death dates with optional photos in every descendant generation. The final generation is not reduced to names only.
  - **Compact** shows dates and optional photos at the root and in the first
    two descendant generations, then one generation with life years and names and just names farther away (independent of configured depth).
    Halve the base sibling, partner and
    family gaps, preserving space required for marriage labels. Keep the
    existing family placement and routing instead of Pedigree's fixed
    interleaved binary templates.
  - **Expanded** shows birth/death dates and places with optional photos in
    every descendant and partner box, with twice Standard's base sibling,
    partner and family gaps. Parent boxes remain simplified.
  - Keep the spacing between generations unchanged in all styles.
  - Partners use the detail policy of their displayed generation.
- Use horizontal, root to right, as the default direction.
- Support the standard Pedigree view's four direction options:
  - Vertical downward
  - Vertical upward
  - Horizontal right
  - Horizontal left
- Render person boxes with:
  - Name and configured date formatting
  - Alive/deceased and gender-derived styling
  - Optional photos
  - Optional tag colors
- Omit the death-symbol line for people Gramps considers living when no death
  date is recorded. Keep it for deceased people, including those whose death
  date is unknown, and preserve recorded death dates.
- When Gramps reports a relationship-loop recursion error while estimating
  life status, show an unknown status and its diagnostic in a neutral box
  without a deceased mark. The neutral color takes precedence over tag colors.
  Preserve recorded death dates and omit an undated death-symbol line.
- Show spouses/partners for the root and each displayed descendant by default.
  Partners use the same person-box style and size and are not expanded into
  their other relationships. In horizontal layouts, each person and its
  displayed partners share the widest measured box width in that group.
- Switching from another style into **Compact** sets **Show partner** off.
  Users can enable partners while remaining in Compact. Selecting Compact
  again without changing style and restarting with a saved override do not
  reset it. Leaving Compact keeps the current **Show partner** setting.
- Include partners from childless families, including at the tree-depth limit.
- When **Show partner** is off, display only descendants and retain the
  descendant-only family routing.
- **Sort children/partner** is off by default. When enabled, sort children by
  birthdate within each family and partners by marriage date. Dated entries
  are sorted within their existing dated positions; entries without a date
  retain their database positions.
- **Show marriage data** is on by default. With spouses shown, display each
  family's marriage date in the configured Gramps date format beside its
  dotted partner line. For multiple partners, place each date close to its
  respective partner along the line; keep connector segments clear of labels.
  For a single partner, keep the date centered in the gap beside its line. Use
  smaller text with the configured marriage symbol, as in the Pedigree view.
  Increase layout spacing as needed to fit the text in all four directions.
- Do not show dates or reserve extra space when **Show marriage data** is off,
  spouses are hidden, or the family has no dated marriage event. Marriage
  places and fallback relationship events are not displayed.
- With spouses shown, use larger gaps between partners, next to children
  with partners, and between children from different families. Children of
  different families of the same person are separated by twice the partner
  gap. Other siblings retain the smaller spacing. Scale these base gaps
  according to the selected tree style.
- When a person has more than one family with children, keep each family's
  children apart from the others: center each partner on its own children
  block, and the person on the children of families without a partner (laid
  out first). Otherwise, the person stays directly before the first partner.
  Partners keep their order and minimum gaps; a pushed partner moves its own
  and later children blocks along. Child branches of different families
  then never overlap or cross. Only families that all lack a partner share
  the person as their common branch origin.
- Connect each person-partner pair with a dotted line drawn behind the boxes.
  For multiple partners, offset the straight connectors where needed and
  start each family's orthogonal child branch next to its respective partner.
  Use a clear orthogonal inter-generation bus for single-child branches so
  routes do not cross boxes in other families.
  Incoming child routes detour around marriage labels in the next generation.
- **Show parents** is on by default. Show the main-family parents of the
  root and, with spouses shown, of each displayed partner as generation -1,
  before the root's generation in all four directions. Generation -1 does not
  count toward the tree depth. Show only existing parents, without empty
  boxes and without marriage dates; omit people already displayed elsewhere.
  Parents shared by the root and a partner are shown once.
- Draw generation -1 as simplified boxes without photos: the name and the
  life years from the birth and death (or fallback) events, such as
  `1941-2026`, `1941-` or `-2026`; omit the years line if both are unknown.
  Keep life-status colors, the deceased mark and tag colors. These parent
  boxes remain simplified in all three tree styles.
- Center each parent couple on its children, joined by a dotted line, and
  spread overlapping couples symmetrically. Route each couple's orthogonal
  child branch through the gap before the root's generation; longer branches
  turn closer to the children so branches do not cross.
- Clicking a person makes that person the active/root navigation target.
- Changing layout options redraws the same active root and brings it into view.
- Database redraws preserve the current scroll position.
- Changing **Show marriage data** or **Show parents** redraws the same
  active root. Marriage
  event changes also rebuild the displayed dates.
- Rebuild the displayed tree after relevant database and UI changes.
- Preserve Back, Forward, and Home navigation through `NavigationView`.

### Export and Printing

- **Export Descendant View...** and **Print Descendant View...** are available
  in the **Family Trees** menu and as toolbar buttons, including with a
  read-only database. Printing also uses the standard view-printing shortcut
  Ctrl+Shift+P (Command+Shift+P on macOS).
- Export and print the entire currently configured tree, not just the visible
  area. Keep its root, depth, direction, tree style, partners, parents,
  marriage labels, photos, and tag colors.
- Export as **PDF**, **PNG**, or **SVG** using the save dialog's format filter.
  The selected format determines the filename extension. Confirm replacement
  of an existing destination before writing.
- PDF contains one custom-sized page matching the full tree, keeping the
  nominal text size rather than fitting the tree to ordinary paper. SVG also
  contains the full tree. Both preserve vector boxes, lines, and text, with
  the view's existing thumbnails embedded as raster photographs.
- PNG uses the full scene's existing pixel dimensions, without a resolution
  selector. Exported files use a white background.
- PNG output is limited to 32767 pixels per side and 256 MiB of uncompressed
  image data. Larger trees show an error suggesting PDF/SVG or a reduced
  depth; they are never silently resized.
- Printing uses the native Gramps/GTK print dialog and page setup. Fit the
  whole tree, preserving its aspect ratio, onto one printable page with the
  chosen paper size, orientation, margins, and native printer settings.
  Large trees may consequently print with small text.
- Do not add custom tiled-printing or DPI controls: there are no directly
  reusable controls for these in Gramps' Cairo view-printing helpers.
  Backend-specific printer options remain available in the native dialog.
- Output actions are disabled when there is no tree. Cancellation and output
  do not change navigation, layout settings, or scroll position. Each job
  uses a stable snapshot, even if the scene changes while a dialog is open.
- Failed exports report an error and do not replace an existing file with
  incomplete output.

### Click and Navigation Behavior

Behaves like the standard Pedigree view:

- A single left click on a person box makes that person the active person.
  The tree is rebuilt with that person as root, showing their descendants up
  to the configured depth; a person without descendants is shown alone.
- A click activates only when the left button is pressed and released on the
  same person box. Clicks on the background, on lines, with other buttons, or
  dragging from one box to another do nothing.
- Clicking the already active person does not add a history entry.
- Every activation is pushed to the shared Person navigation history, so
  Back and Forward step through previously shown root persons and Home jumps
  to the home person.
- Back, Forward and Home are available in the toolbar and the Go menu, with
  the standard keyboard shortcuts; Back/Forward are disabled at the ends of
  the history.
- Navigating to a person that no longer exists shows an empty view.
- Right-clicking a person box (or Ctrl-click on macOS) opens the Pedigree
  view's person context menu: go to the person, **Edit**, **Copy**, submenus
  to navigate to Spouses, Siblings, Children, Parents and Related persons
  (persons with further children/parents in bold italics), then **Previous**,
  **Next**, **Home** and **Set Home Person**. Right-clicks elsewhere do
  nothing.

## Code Structure

Each module has a single responsibility; GTK-free modules are unit tested.

| Module | Responsibility | GTK |
|--------|----------------|-----|
| `descendant_tree.py` | Build the bounded, cycle-safe descendant and family tree and the generation -1 parent families | no |
| `descendant_layout.py` | Tree-style detail/spacing policies, box sizes, partner and parent placement, orthogonal family routes, direction names | no |
| `hit_testing.py` | Map pointer positions to persons; press/release click detection | no |
| `person_box.py` | Style, measure and draw one Pedigree-style person box | yes |
| `descendant_canvas.py` | Lay out and draw a tree; report person clicks and right-clicks via callbacks | yes |
| `descendant_output.py` | Recorded full-tree output, Cairo PDF/PNG/SVG writing, single-page print fitting | no |
| `person_menu.py` | Pedigree-style person context menu: edit, copy, relative and history navigation, home person | yes |
| `DescendantView.py` | Gramps view: configuration, database signals, navigation | yes |
- Do not display unknown/empty descendants unless required by the selected
  layout or configuration.
- Keep tree-style settings independent of the Pedigree view's configuration.

## Proposed Files

- `DescendantView/DescendantView.py`
- `DescendantView/DescendantView.gpr.py`
- `DescendantView/descendant_tree.py`
- `DescendantView/descendant_layout.py`
- `DescendantView/hit_testing.py`
- `DescendantView/person_box.py`
- `DescendantView/person_menu.py`
- `DescendantView/descendant_canvas.py`
- `DescendantView/descendant_output.py`
- `DescendantView/tests/test_descendant_tree.py`
- `DescendantView/tests/test_hit_testing.py`
- `DescendantView/tests/test_descendant_output.py`
- `DescendantView/tests/test_descendant_canvas.py`
- `DescendantView/po/template.pot`, once translatable strings are added
- `DescendantView/docs/features.md`

## Implementation Overview and Process

### Implementation overview

- `DescendantView.gpr.py` registers the Gramps 6.0 view. `DescendantView.py`
  supplies the `NavigationView` integration, configuration, redraws and
  database/UI signal handling.
- `descendant_tree.py` builds a bounded descendant/family tree, including
  displayed partners. `descendant_layout.py` measures and places boxes and
  relationship routes in GTK-free geometry helpers for all four directions.
- `descendant_canvas.py` measures content and draws the scene with Cairo in a
  `Gtk.DrawingArea`, hosted in a `Gtk.ScrolledWindow`; it does not use a
  `Gtk.Grid`. `hit_testing.py` keeps person-box click detection independent of
  GTK.
- `person_box.py` formats and draws person boxes using Gramps helpers, and
  measures the marriage-symbol/date labels. The layout reserves space for
  dated marriage labels only when both spouse and marriage-data display are
  enabled.
- The canvas measures each displayed occurrence separately so a person shown
  both as a descendant and as a partner can have different Compact detail
  levels without one box's measurements overwriting the other's.
- Screen rendering and output share the prepared scene renderer. Cairo
  recordings capture the complete tree independently of viewport clipping.
  The output helper writes finalized files and fits recorded scenes to a
  native print page; only screen drawing resizes or scrolls the widget.
- `tests/` contains GTK-free traversal, layout, hit-testing, formatting and
  configuration regression tests, plus output-geometry tests. Cairo export
  and GTK scene/output tests run when those dependencies and a display are
  available, otherwise they skip cleanly.

### Change, test and sync process

1. Make a focused change in the responsible module and add or update
   regression tests for its behavior. Preserve unrelated worktree changes.
2. Run:
   - `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s DescendantView/tests -v`
   - `python3 -m black --check --line-length 79` on the changed Python files.
   - `git diff --check`.
   - When a compatible local installation is available, verify actual
     Gramps/GTK rendering and start-up as appropriate. Do not leave any test
     or helper processes running.
3. For local Gramps testing, sync the addon to its installed plugin directory:
   `rsync -a --delete --exclude __pycache__ DescendantView/ "$HOME/Library/Application Support/gramps/gramps60/plugins/DescendantView/"`
   The installed plugin is a copy, not a symlink. Restart Gramps after syncing
   to load the changes.

## Explicitly Excluded from the Initial Plugin

- Custom box shapes or a new visual theme
- Tiled printing, custom print preview, and export resolution controls
- Marriage place display and marriage editing
- Missing-person creation
- Timeline features
- Context menus beyond the Pedigree person menu (no family, background or
  missing-parent menus, no "Add New Parents")
- Unlimited descendant traversal