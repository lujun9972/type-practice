# Issue tracker: Local Markdown

Issues and PRDs for this repo live as markdown files in `.scratch/`.

## Conventions

- One feature per directory: `.scratch/<feature-slug>/`
- The PRD is `.scratch/<feature-slug>/PRD.md`
- Implementation issues are `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`
- Triage state is recorded as a **bare, unbolded** `Status: <label>` line (exact format — variants like `**Status:**` broke bulk sweeps; see `triage-labels.md` for the role strings)
- When an issue's implementation lands, flip its `Status:` to `done` and append the commit SHA in the same edit — a stale `ready-for-agent` line is a false "todo" signal; verify against code traces before acting on one
- Comments and conversation history append to the bottom of the file under a `## Comments` heading

## When a skill says "publish to the issue tracker"

Create a new file under `.scratch/<feature-slug>/` (creating the directory if needed).

## When a skill says "fetch the relevant ticket"

Read the file at the referenced path. The user will normally pass the path or the issue number directly.
