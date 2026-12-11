# muse-audit-diag

A small, read-only diagnostic script for people who live with an AI agent.

If you use an AI agent every day, its instructions, notes, and definitions quietly grow. Every reply re-reads them. This script measures that weight: how large your definition files are, how many skills and scheduled jobs you actually have, and whether stale references are hiding in your workspace.

It changes nothing. It only reads and reports.

## What it checks

- Total size (in characters) of your core definition files
- Skill files that exceed a size guideline, and skills missing frontmatter
- Scheduled-job counts — with a warning: counting projected files can overcount badly. Always treat the scheduler's own list command as the source of truth
- Leftover references to old project names or deprecated terms (passed as arguments, so nothing about your setup is baked in)

## Usage

python3 muse_audit_diag.py --root /path/to/your/workspace --legacy-terms "OldName,DeprecatedTerm"

All paths and patterns are arguments. The script contains no proper names, no account information, and no paths from anyone's real environment.

## Why

This was written after measuring one real setup: over six days, an AI agent read 2,235M tokens while writing only about 17M — roughly 99% of the traffic was re-reading accumulated records. The full story is on Story of AI: "The More You Use Your AI Partner, the Heavier It Gets."
