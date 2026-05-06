# HIS Project — Claude Instructions

## Deployment Rules

**NEVER merge to `main` or deploy to production without explicit user approval.**

- Always push changes to `develop` only.
- Wait for the user to say "despliega a producción" (or an explicit equivalent like "deploy to production", "merge to main") before merging `develop` → `main`.
- This rule applies even when the user says "done" or "ship it" — those are not deployment instructions.
