---
name: example-skill
description: Template skill showing the required structure. Copy this folder to create a new skill. Not meant to be invoked directly — replace this description with a specific trigger that tells Claude WHEN to use the skill.
---

# Example skill (template)

This is a starter template. To create a real skill:

1. Copy this folder to `.claude/skills/<your-skill-name>/`.
2. Rename and rewrite the frontmatter:
   - `name` — kebab-case, matches the folder name.
   - `description` — the most important field. Describe *when* to use the skill and include
     trigger words the user might say. Claude reads only the description to decide whether to
     load the skill, so be specific and concrete.
3. Replace this body with step-by-step instructions.

## Structure of a skill

```
.claude/skills/
  my-skill/
    SKILL.md          # required — frontmatter + instructions
    reference/        # optional — supporting docs the skill can point to
    scripts/          # optional — helper scripts the skill can run
```

## Writing good instructions

- Write the body as instructions *to Claude*, not documentation for humans.
- Keep the main SKILL.md focused; move long reference material into `reference/` files and
  link to them so they're loaded only when needed.
- Prefer concrete commands and examples over prose.
