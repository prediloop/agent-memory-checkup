# muse-audit-diag

A lightweight, read-only Python diagnostic script to inspect **context bloat**, **oversized skills/prompts**, **stale references**, and **scheduled-job drift** in personal AI agent workspaces (built for Meta Muse, adaptable to any Markdown-based agent setup such as Claude Code or custom agent directories).

> Companion tool for the *Story of AI* post: **[The More You Use Your AI Partner, the Heavier It Gets](https://storyofai.substack.com/p/the-more-you-use-your-ai-partner)**

---

## Why This Exists

When an AI agent feels slower or burns through token limits, the culprit is rarely "too many cron jobs." In our 6-day audit (`2,235M` input tokens vs. `~17M` output tokens), **~99% of token traffic was re-reading accumulated context** on every turn.

This script gives you a quick, factual baseline of what your agent is loading before you start trimming.

## Quick Start

Requires Python 3.9+ (standard library only — zero external dependencies).

```bash
git clone https://github.com/prediloop/muse-audit-diag.git
cd muse-audit-diag

# Run against your agent workspace
python3 muse_audit_diag.py \
  --home "$HOME" \
  --workspace "$HOME/workspace" \
  --skills-dir "$HOME/workspace/custom-skills"
```

### Optional Flags

* `--legacy-term <TERM>`: Search for leftover references to an old project, brand, or environment name. (Can be repeated.)
* `--ignore-regex <PATTERN>`: Exclude intentional historical notes or valid paths from legacy-term warnings (e.g., "legacy|archive"). (Can be repeated.)
* `--def-files <LIST>`: Comma-separated list of definition files to measure.

Run `python3 muse_audit_diag.py --help` to see all available options.

## Two Measurement Traps to Watch Out For

* **Do not trust `wc -m` for multibyte text:** Depending on locale settings, `wc -m` can miscount UTF-8 bytes as characters. This script uses Python `len()` for exact character counts.
* **Do not treat cron projection files as ground truth:** Scanning directories like `goals/*/crons/` or `cron.d/` often picks up dead one-off runs and duplicate copies. Always cross-check against your runtime's live job list (e.g., `cron.list`).

## How to Use the Diagnostic Results

Once you have the report, focus on the highest-leverage fixes first instead of deleting things at random:

### 1. Trim Always-Loaded Definition Files (Target: Keep Core Lean)

* **What to look at:** Total characters across your root files (MEMORY.md, AGENTS.md, TOOLS.md, USER.md, etc.) and any auto-injected summary files.
* **How to act:**
  * Move changelogs, past incident logs, and reference tables out of root files into on-demand subdirectories (`memory/`, `references/`), leaving only a 1-line pointer or index.
  * Watch for auto-generated synthesis files — in our audit, an auto-injected summary file (29,742 chars) outweighed all seven hand-trimmed definition files combined (18,429 chars). Shrinking upstream inputs helps keep auto-summaries smaller.

### 2. Split Oversized Skills into 3 Layers

* **What to look at:** Custom skills larger than ~2,000 characters, or SKILL.md files missing YAML frontmatter (name / description).
* **How to act:**
  * Keep SKILL.md under ~2,000 characters as a routing and judgment core (when to trigger + core rules).
  * Move detailed procedures, examples, and edge cases into `references/` and move history into CHANGELOG.md.
  * Add missing YAML frontmatter so the agent can match and load skills reliably without reading every file.

### 3. Offload Mechanical Checks from LLMs to Scripts + Hooks

* **What to look at:** Frequent scheduled jobs that only check "is anything broken?" or poll status.
* **How to act:**
  * Replace routine LLM polling with a deterministic Python script or lifecycle hook, and wake the LLM only when an anomaly or exception occurs.

### 4. Clean Up Stale Legacy References Safely

* **What to look at:** Hits from `--legacy-term`.
* **How to act:**
  * Filter out intentional notes (e.g., "formerly X") with `--ignore-regex`, then clean up genuinely stale instructions or old permissions.

## Share What You Found

If you run this on your own agent workspace, feel free to open an Issue or comment on the Substack post with:

* Your total root-definition character count before/after cleanup
* Any unexpected "hidden weight" or diagnostic traps you ran into

## License

MIT
