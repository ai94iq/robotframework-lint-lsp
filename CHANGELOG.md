# Changelog

All notable changes to robotframework-lint-lsp. Versions follow the git tags.

## 1.4.1 - 2026-12-28

- The auto-fix hook fixes the whole file after an Edit, not only the edited lines.
- The server does not lint files outside the project root.

## 1.4.0 - 2026-12-06

**Breaking:** Python 3.11 or later is now required. Python 3.10 is no longer supported.

- Move to pygls 3.0.0, which needs Python 3.11.
- Move to robocop 9.5.0. Its defaults changed: `too-many-arguments` (LEN07) is now off, and the nesting-depth rules (CPX05, CPX06) and the required and optional argument-count rules (LEN34, LEN35) are now on.
- No server code changed. All 212 tests pass on the new pins.
- Update the dev dependency hypothesis to 6.170.29.

## 1.3.4 - 2026-12-01

- Update the plugin skill to match 1.3.3.

## 1.3.3 - 2026-12-01

- The default cap is now 9 findings per file. Claude Code shows only the first 10 diagnostics, so the overflow line now reaches the agent. `maxDiagnostics` still sets any other cap.
- The server answers `initialize` at once. The workspace scan runs in a worker.
- The server reuses robocop linters and lints off the event loop.
- The server splits a buffer's lines once per publish and reverts the index when a file closes.
- Fix the install check in the docs and the site's rule count and defaults.

## 1.3.2 - 2026-11-25

- Child processes no longer share the server's stdin pipe.

## 1.3.1 - 2026-11-25

- Bound the workspace scan walk.

## 1.3.0 - 2026-11-25

- Findings on lines unchanged since `HEAD` carry an `(old)` tag.
- Findings on changed lines come first, because Claude Code shows only 10.
- Fuzz tests run the server on random Robot text.
- The release tests run on Windows and Ubuntu.

## 1.2.1 - 2026-11-25

- The hook stays on the lines the edit wrote, and a lint crash is shown.
- A project `robocop.toml` works without a wrapper.
- An oversized file is reported as a lint error, and the version no longer goes stale in a source tree.
- RFL007 skips item assignment such as `${CONFIG}[key]=` and follows section order.
- Robotcode findings keep their columns and stay off closed files.
- Fix hook payload edge cases and a scan race.

## 1.2.0 - 2026-11-24

- Add RFL007: a local variable that hides a suite variable.
- Follow the project's robocop `select` and `ignore`. Errors come first under the cap.
- Resolve navigation through resource imports.

## 1.1.1 - 2026-11-24

- The auto-fix hook changes only the lines an edit wrote.

## 1.1.0 - 2026-11-15

- Add an opt-in robotcode tier on save.
- Auto-fix RFL001 by adding `mode=SHORTEST`.
- Report the package version in `serverInfo`.

## 1.0.0 - 2026-11-15

- First release under the name `robotframework-lint-lsp`, with a plugin marketplace entry.
- Rewrite the README, add agent install steps, a lint skill and a benchmarks page.

## 0.1.0 - 2026-11-14

- Language server with diagnostics, keyword navigation and workspace symbol search.
- Result caps with an overflow marker.
- Positions use the encoding the client negotiates.
- Findings are grouped and name a one-command fix.
- A hook applies robocop's safe fixes after each edit.
- Rules RFL001 to RFL006 cover RF 7.0 and 7.5 deprecations.
- Audit hardening of the scan, the close handler and the hook.
