# Repository Guidelines for Agents

## Scope and intent

- Work only toward the user-requested ScanOCR change.
- Read the existing architecture and relevant documentation before changing behavior.
- Preserve working phase-one behavior and avoid unrelated refactoring.
- Prefer small, explicit components and deterministic tests over speculative abstractions.

## Accessibility invariants

- Accessibility is a core requirement, not an optional enhancement.
- Preserve keyboard navigation, accessible names and descriptions, native GTK states,
  focus behavior, and caret restoration.
- Preserve the validated new-page sequence: load the text, focus the editor, place the
  GTK caret at the start of the new page (offset zero for a first page), and emit
  `PageReady` with that offset only after the focus and caret are stable.
- Preserve the Orca integration boundary: D-Bus `PageReady`, AT-SPI validation, and
  native Orca Say All. Do not simulate keys, send speech directly, or manipulate Orca's
  focus.
- Keep ScanOCR fully usable without Orca or the optional Orca extension.
- Use standard GTK4/libadwaita widgets and keep every user-visible or accessible string
  translatable through gettext.

## Application and packaging boundaries

- Application code must remain distribution-independent. Discover external commands
  through the execution environment and `PATH`.
- Do not add Nix, NixOS, `/nix/store`, Arch package names, or distribution detection to
  Python application logic.
- Distribution-specific dependency wiring belongs in packaging files inside this
  repository.
- Never modify the user's NixOS configuration, Home Manager configuration, system flake,
  or any file outside this repository without explicit prior authorization.
- A request to inspect, diagnose, or explain does not authorize such external changes.
- Project-local Nix files may be changed when the requested ScanOCR work includes
  development or packaging changes.

## Data and processing

- Never hard-code a scanner vendor, model, backend, transport, or device identifier.
  Discover scanners and their opaque identifiers dynamically through SANE.
- Never overwrite an acquired original image. Perform orientation correction,
  preprocessing, and OCR on working copies.
- Keep `Page.orientation` as the single page-orientation business property, limited to
  `0`, `90`, `180`, and `270`.
- Keep external processes off the GTK main loop and surface failures accessibly.
- Keep physical scanner access out of automated tests; mock subprocesses and use fixtures
  where practical.

## Validation

- Run the complete test suite after implementation changes.
- Check Python compilation, gettext catalogs, and the GSettings schema when affected.
- Check the project flake and package when Nix files or runtime dependencies change.
- Do not weaken or rewrite phase-one tests merely to accommodate a regression.
- Clearly distinguish automated validation from manual tests requiring a scanner, Orca,
  AT-SPI, or a graphical session.

## Commits

- Create focused commits at useful, verified milestones when the worktree state permits.
- Before committing, inspect `git status` and the relevant diff. Commit only changes that
  belong to the current task; preserve unrelated user changes.
- Use concise imperative commit subjects that describe the outcome.
- Do not amend, squash, rebase, force-push, or otherwise rewrite existing history unless
  the user explicitly requests it.
- Do not commit known failing work. If validation cannot be completed, leave the changes
  uncommitted and report the reason.
