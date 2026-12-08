# Changelog

## Unreleased

### Changed
- Default model is now `nvidia-nemotron-nano-9b-v2`, and the default URL is `http://127.0.0.1:1234`.
- Reasoning is now switched with `/no_think` (default) or `/think` (`--think`) at the end of the system prompt. Nemotron Nano v2 ignores `chat_template_kwargs.enable_thinking` in LM Studio, so every turn used to start with hundreds of hidden reasoning tokens. `enable_thinking` is still sent for Qwen3 templates.
- The stats footer and the budget warning name the model in use (`[<model>: peak …]`) instead of a hard-coded `qwen`.
- `reasoning_content` is no longer sent back in the conversation history. Streamed reasoning is kept, so a reasoning-only answer is still shown as `[reasoning only]`.
- A repeated `read_file` of the same file returns a short pointer to the earlier result instead of the whole content again.

### Fixed
- `grep` silently skipped files over `--max-file-bytes` (500 KB) and answered "No matches" for large logs. It now scans files up to 50 MB and lists any file it skips.

### Added
- `read_file` accepts `start_line` / `end_line` (1-based, inclusive) or `tail` (last N lines), streamed line by line, so files over `--max-file-bytes` can be read in slices. Reading an oversized file without a slice returns the first and last 40 lines with a `[truncated: … use start_line/end_line or tail …]` note instead of refusing. Each distinct slice counts as one read against the budget; repeating the same slice is free.
- `tests/test_agent_lm.py`: stdlib `unittest` suite (no LM Studio needed) for grep on large files, the skip note, slices and the head/tail fallback, the repeat-call guard, `/no_think` vs `/think`, and the footer model name.
- Identical `grep` / `list_dir` calls are not re-run; the model gets a note pointing to the earlier result. After 3 repeated calls, tools are disabled and the model is asked to answer, with its own footer warning.

## v0.1.2 — 2026-04-19

### Changed
- Default `--read-budget` raised from 10 to 15. Covers the common ground — triage, admin-API audits, small-to-medium site page inventories — without needing to pass the flag. Higher defaults risk brushing the 64k context window ceiling on worst-case read accumulations, so 15 is the ceiling for a safe one-size-fits-all.

### Added
- Budget-exhaustion warning: when the read budget is hit and tools get force-disabled, a clear `[WARNING: read budget exhausted...]` line is appended to the stats footer — parallel to the max-tokens truncation warning. Incomplete answers from either cause are now always loud, so users stop having to count files.

## v0.1.1 — 2026-04-19

### Changed
- Default `--max-tokens` raised from 2000 to 6000. Dense inventory/enumeration tasks on larger codebases were truncating silently at the old default. 6000 sits comfortably inside a 64k context window even at peak prompt; users on 96k+ windows can push to 10000-12000.

### Added
- Truncation warning: when the final-answer turn hits `finish_reason == "length"` (i.e. output got cut off at `--max-tokens`), a clear `[WARNING: output was truncated...]` line is appended to the stats footer so the truncation is never silent. Tells you exactly what flag to raise.

## v0.1.0 — 2026-04-19

Initial public release. Forked and extended from [ClassicalDude's gist](https://gist.github.com/ClassicalDude/fec04535926190093466177423fe34ac).

### Added
- `grep(pattern, path, glob)` tool for fast regex search across files — skips binaries, build dirs, and oversized files. Biggest practical capability jump over the original two-tool design.
- Read budget with mechanical cap (`--read-budget`, default 10). Only `read_file` counts; `list_dir` and `grep` are free. When the budget hits, tools are force-disabled via the API and the model must produce an answer.
- Read cache keyed by resolved absolute path. Repeated reads of the same file return cached content with a note telling the model not to retry, and don't consume budget.
- Streaming of the final answer over SSE, so users see output flowing instead of silence. Tool-call turns remain non-streamed.
- Token-usage footer printed after every run: `[qwen: peak N prompt tok @ turn X | M completion across K turn(s)]`. Visible on stdout so it surfaces in Desktop apps that don't show stderr.
- Model-availability preflight: if the requested model isn't loaded in LM Studio, fail immediately with a clear list of what IS loaded.
- Connection-refused error includes a pointer to LM Studio's Developer tab and the usual port.
- `--max-read-chars` and `--max-file-bytes` flags to tune truncation and large-file refusal.
- `--quiet` flag to suppress per-turn progress logs for scripting.
- System prompt tightened with explicit rules: prefer depth over breadth, don't re-read files, synthesize after ~60% of budget.

### Changed
- Default model: `qwen3.6-35b-a3b` (was MLX community Qwen3.5).
- Default `--max-turns` raised from 10 to 15 (more breathing room around the budget cap).
- `enable_thinking: false` now wired through `chat_template_kwargs` on every request (requires a one-time Jinja template edit in LM Studio, documented in the README).
- `read_file` refuses to read binaries (extension blocklist + null-byte content sniff) and files larger than `--max-file-bytes`.
- Path traversal check now uses `Path.is_relative_to()` instead of string prefix matching, closing the `/tmp/work-evil/` prefix-attack hole.

### Notes
- Stdlib-only, no pip dependencies.
- Known limit: quality on 30B-class local models lags cloud models on subtle correctness — spot-check security/correctness findings.
