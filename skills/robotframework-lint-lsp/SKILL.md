---
name: robotframework-lint-lsp
description: Use when a .robot or .resource file is edited, when lint findings (RFL or robocop rule IDs) are missing or need reading, or when running the robocop lint CLI on Robot Framework tests.
---

# robotframework-lint-lsp

This plugin lints `.robot` and `.resource` files after each edit. The
language server pushes findings, and the auto-fix hook applies robocop's
safe fixes. The server needs the `robotframework-lint-lsp` command on PATH,
the hook the `robotframework-lint-autofix` command; one install gives both.

## Reading the diagnostics

- Each finding is one line: `RULEID message`, at most 120 characters.
  Example: `DEPR05 Set Test Variable used instead of VAR; fix all: robocop format --select ReplaceWithVAR <file>`.
- By default, at most 9 findings per file. After them, one `overflow`
  line says how many more were cut. Claude Code shows the first 10
  diagnostics of a file, so the default leaves room for that line. Findings on lines changed since git HEAD are kept first, then
  errors, then other warnings, then style (LEN, SPC, NAME, DOC, COM, ORD,
  TAG). Fix the shown ones, save again, and the rest appear.
- `RULEID (old) message`: the line is unchanged since git HEAD, so the
  finding was there before your edit. Fix findings without `(old)` first.
- The project's `robocop.toml` or `[tool.robocop.lint]` in `pyproject.toml`
  (nearest to the file) picks which rules run, through its `select` and
  `ignore` lists only. A rule it ignores is not reported and not auto-fixed.
- A call to a keyword that does not exist is not reported, unless the user
  set `robotcodeCommand` in the plugin's `.lsp.json`. Without it, run
  `robot --dryrun` to find unknown keywords.
- A line ending in `fix all: <command>` can be fixed by running that
  command on the file. Run it, then re-read the file.
- By default, only warnings and errors are shown. Info rules that have a
  `fix all:` command are raised to warning.
- Findings are pushed, so one can arrive on the next tool result, not the
  edit that caused it. A finding already shown is not repeated.

## The auto-fix hook

After each Edit or Write on a `.robot` or `.resource` file, the hook fixes
DEPR03 to DEPR11, MISC04, MISC09, VAR01 and RFL001. For example, it
rewrites `Set Test Variable    ${x}    1` to `VAR    ${x}    1    scope=TEST`.
After an Edit, it changes only the lines the edit wrote. After a Write, it
changes the whole file. So the file on disk can differ from the text you
sent. Read the file again before you edit the same lines.

## Fixing findings

- Fix every reported finding before you finish.
- Do not add `# robocop: off` or disable rules to hide a finding.
- After lint fixes, run `robot --dryrun` on the suite. A lint fix must not
  change test results.

## Finding keywords and variables

Use the LSP tool, not grep, to find where a keyword or variable is
defined or used. The server follows `Resource` imports, and Robot names
ignore case, spaces and underscores, which grep misses.

- `workspaceSymbol` with a keyword name: where it is defined.
- `goToDefinition` on a keyword call or `${VAR}`: its definition, also
  through a chain of imported resources.
- `hover` on a keyword call: its arguments and first documentation line.
- `findReferences` on a keyword: every call to it.

## Linting from the command line

Run this when you need the findings for a path without an edit. The
install puts robocop in the tool's own environment, not on PATH, so call it
through uv:

```bash
uv tool run --from robotframework-lint-lsp==1.4.0 robocop check --custom-rules robotframework_lint path/to/tests
```

`robocop list rules` has no `--custom-rules` flag. To list the RFL rules,
set `custom_rules = ["robotframework_lint"]` under `[tool.robocop.lint]` in
a config file, then run the same `uv tool run` command with
`robocop list rules --config <file>`.

## Rules from this plugin

| ID | Finds |
|---|---|
| RFL001 | `for ... in zip` without `mode=` (auto-fix adds `mode=SHORTEST`) |
| RFL002 | Deprecated Telnet standard library (RF 7.5) |
| RFL003 | Deprecated tag patterns such as `XORY` and `&` (RF 7.5) |
| RFL004 | Deprecated French or Finnish translations of headers and settings (RF 7.5) |
| RFL005 | `Tags:` in keyword documentation without an empty row (RF 7.5) |
| RFL006 | Deprecated argument names such as `list_=` and `time_=` (RF 7.5) |
| RFL007 | A local assignment that hides a suite variable of the same normalized name (error, by this tool's choice; same file's Variables section only) |

## Troubleshooting: no diagnostics

Check in this order and stop at the first failure. If the hook rewrites a
new `Set Test Variable` line to `VAR`, the hook runs. If `Library    Telnet`
gives `RFL002`, the server runs.

1. PATH: run `which robotframework-lint-lsp` (Windows: `where
   robotframework-lint-lsp`). No path means the server is not installed or
   not on PATH. Install it with `uv tool install robotframework-lint-lsp==1.4.0`
   and fix PATH. Do not change PATH without the user's approval.
2. Plugin: run `claude plugin list`. The row for `robotframework-lint-lsp`
   must show `Status: enabled`. If not, run
   `claude plugin install robotframework-lint-lsp@robotframework-lint-lsp --scope user`.
3. Reload: ask the user to run `/reload-plugins` or restart Claude Code.
   An agent cannot do this itself. Wait for the user to confirm.

To confirm both parts run, the user can start a session with
`claude --debug-file debug.log` and search the log for
`LSP Diagnostics: Delivering` and `robotframework-lint-autofix`.

Install steps and expected results: the "Install" section of the repo
README.
