# Keeping the domain model current

- Domain terms live in `GLOSSARY.md` at the repo root. Decisions live in `docs/adr/`, one file per decision, numbered `NNNN-short-title.md`, listed in `docs/adr/README.md`.
- Naming a new module, table, log event or error code after a concept that is not in the glossary: add the term first, in the same commit.
- A word used two ways (for example "task" meaning both job and asyncio task): pick one meaning, record it, and add the other under _Avoid_.
- A decision that a future session could reasonably undo (a library, a limit, a seam, a rejected idea): write an ADR with Context, Decision, Consequences, and Status (`Proposed`, `Accepted`, `Superseded by NNNN`).
- An ADR is never edited to reverse it. Write a new ADR and mark the old one `Superseded`.
