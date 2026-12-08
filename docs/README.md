# APEC Water ERP - documentation set

Web-based, multi-branch business management system for APEC Water Technology (Bangladesh). Python + Django.

**Status: nothing is built yet.** This folder contains the specification and working rules. Application code will be added stage by stage following `docs/project/DEVELOPMENT_ROADMAP.md`.

## Files
| File | Purpose |
|---|---|
| `CLAUDE.md` | Instructions for Claude Code (or any AI/developer): reading order, rules, workflow. **Read first.** |
| `README.md` | This overview |
| `docs/project/` | `PROJECT_OVERVIEW`, `REQUIREMENTS` (with open client questions), `BUSINESS_RULES`, `DEVELOPMENT_ROADMAP` |
| `docs/architecture/` | `ARCHITECTURE`, `DATABASE_DESIGN`, `MODULE_GUIDE`, `INFRASTRUCTURE_ARCHITECTURE`, `SCALABILITY` |
| `docs/security/` | `PERMISSIONS`, `SECURITY_GUIDE`, `AUDIT_LOGGING`, `BACKUP_AND_RECOVERY` |
| `docs/development/` | `CODING_STANDARDS`, `TESTING_GUIDE`, `DEBUGGING_GUIDE`, `CHANGELOG`, `DECISIONS` |
| `docs/deployment/` | `DEPLOYMENT_GUIDE`, `STORAGE_MANAGEMENT` |

## How to use
1. Put these files at the root of the new project folder.
2. Open the folder in Claude Code; it reads `CLAUDE.md` first.
3. Ask for one stage at a time ("Build Stage 1 from the roadmap"); review, then continue.
4. Keep the docs current: update `CHANGELOG.md` and the status labels after each stage.
