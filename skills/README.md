# Skills

Skills the agent loads at startup (`src/core/skills.js`). Every skill's
`name` + `description` is injected into the system prompt on every turn
(cheap, always-on routing) but the full `SKILL.md` body is only pulled into
context when the model calls `read_file` on it — this mirrors how skills
work for Claude itself (progressive disclosure), not the old "inject
everything always" approach this file used to describe.

## On-disk formats

```
skills/<name>/SKILL.md      preferred — scripts/references live alongside
skills/<name>.md            flat file, for a short skill with no assets
skills/_generated/<name>/   agent-synthesized (see Capability Synthesis below)
```

A `SKILL.md` needs YAML-ish frontmatter with at least `name:` and
`description:`:

```markdown
---
name: my-skill
description: One sentence the router uses to decide when this applies.
---

Body: the actual instructions, loaded on demand.
```

## Installed (hand-authored, from Anthropic's public skills)

| Skill | What it gives Jojo |
|---|---|
| `docx` | Create/edit/read real Word (`.docx`/`.dotx`) files — tracked changes, comments, templates |
| `pdf` | Create, merge/split, watermark, fill forms, OCR, encrypt PDFs |
| `pptx` | Create/edit PowerPoint decks, including templates and speaker notes |
| `xlsx` | Create/edit spreadsheets with real formulas, not just static values |
| `file-reading` | Router for correctly reading an uploaded file by type (pdf/docx/xlsx/csv/json/images/archives) instead of guessing |
| `pdf-reading` | Deeper PDF inspection: text/table/form-field extraction, page rasterization for scanned docs |
| `frontend-design` | Aesthetic/typography judgment for UI work — intentional design instead of templated defaults |

These are copied verbatim from Anthropic's maintained skill set (each keeps
its own `LICENSE.txt`), so update them the same way: replace the folder
wholesale rather than hand-editing, to stay in sync with upstream fixes.

## Soft budget

Hand-authored *project-specific* skills (ones you write for Jojo itself, not
imported ones like the above) should stay close to ~300 lines in the main
`SKILL.md` body — put anything longer in a `REFERENCE.md`/`scripts/` the
skill points to, so routing stays cheap. Imported skills above are exempt:
they're already structured for progressive disclosure upstream (e.g.
`pdf/REFERENCE.md`, `pdf/FORMS.md`) and two (`file-reading`,
`pdf-reading`) run slightly over 300 lines in their main body — that's
upstream's call, not a regression to fix here.

## Capability Synthesis (agent-written skills)

The agent can write its own new skills from a problem it just solved
(`synthesize_skill`, see `src/tools/skill_tools.js`), landing under
`skills/_generated/<slug>/SKILL.md`, tagged `synthesized: true`,
`confidence: unverified`. These start on probation (🌱), get promoted to
⭐ core after a track record of logged successes
(`log_skill_outcome` → `SkillLedger.getScore`), or get quietly retired
(hidden from the prompt, never deleted) after repeated failures.
Hand-authored skills — everything in the table above — are immune to
retirement.

Revising an *existing* hand-authored skill based on usage data goes through
`review_skill_performance` (proposes a diff, never writes) →
`apply_skill_update` (writes only after explicit human approval in chat).

## Adding more

Drop a `skills/<name>/SKILL.md` folder in (frontmatter + body, scripts
alongside if needed) and restart, or call `mcp reload`-style reload path if
one exists for skills; otherwise the next `agent.init()` picks it up.
