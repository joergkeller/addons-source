# AGENTS.md - DescendantView

## Scope

This directory contains the Gramps 6.0 `DescendantView` navigation addon.
Follow `../AGENTS.md` for repository structure, testing conventions,
branching, and packaging commands. This file adds only addon-specific rules.

## Find implementation code

- `DescendantView.py` - view integration, configuration, redraw signals,
  navigation, and export/print actions.
- `descendant_tree.py` - descendant traversal and generation -1 families.
- `descendant_layout.py` - tree styles, box placement, spacing, and routes.
- `descendant_canvas.py` - GTK/Cairo drawing and pointer callbacks.
- `hit_testing.py` - box hit-testing and click tracking.
- `person_box.py` - person-box formatting, measurement, and drawing.
- `person_menu.py` - person context menu.
- `descendant_output.py` - PDF, PNG, SVG, and print output.

## Addon-specific rules

- Read `docs/features.md` for the functional specification and update it only
  for behavior or interface changes.
- Keep GTK-free traversal, layout, hit-testing, and output geometry separate
  from GTK/Cairo modules.
- Preserve the selected person as the active/root and rebuild the same root
  after layout, partner, parent, marriage, or database-setting changes.
- Use a default depth of 3 generations. The supported setting range is 2
  through 12 generations, including Compact, Standard, and Expanded styles.
- Keep generation -1 parent display outside the descendant depth count.
- Deduplicate descendant handles and include partners at the depth limit.
- Preserve Pedigree navigation, person-menu behavior, scroll restoration,
  stable export snapshots, and independent tree-style configuration.

## Synchronize with local Gramps

The installed plugin is a copy, not a symlink. After source changes, sync
this addon to the local Gramps 6.0 plugin directory and restart Gramps:

```bash
rsync -a --delete --exclude '__pycache__' \
  addons-source/DescendantView/ \
  "$HOME/Library/Application Support/gramps/gramps60/plugins/DescendantView/"
```

Run the rsync command from the workspace containing `addons-source/`. Adjust
the destination for another platform or Gramps installation; do not edit the
installed plugin copy directly.
