# Repository skills

Skills are checked into `.agents/skills/` with their supporting scripts, data,
and references. Read only the skills relevant to the task. Project instructions
in `AGENTS.md` take precedence over generic examples in upstream skills.

| Directory | Use | Source |
| --- | --- | --- |
| `ui-ux-pro-max` | Layout, typography, color, responsive design, interaction | [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill), copied from installed plugin version 2.15.0 |
| `frontend-design` | Visual direction and frontend implementation | Installed `claude-plugins-official/frontend-design` plugin version 1.1.1; bundled license retained |
| `react-best-practices` | React rendering, data fetching, bundle performance | [Vercel agent skills](https://github.com/vercel-labs/agent-skills/tree/main/skills/react-best-practices) |
| `web-design-guidelines` | UI and accessibility review | [Vercel agent skills](https://github.com/vercel-labs/agent-skills/tree/main/skills/web-design-guidelines) |
| `playwright` | Browser navigation, screenshots, UI flow verification | [OpenAI skills](https://github.com/openai/skills/tree/main/skills/.curated/playwright) |
| `fastapi` | API routes, dependencies, Pydantic, streaming | [FastAPI](https://github.com/fastapi/fastapi/tree/master/fastapi/.agents/skills/fastapi) |

Downloaded/copied on 2026-11-28. These are vendored snapshots; review upstream
changes before replacing them. FastAPI was copied from the previously installed
skill. The Playwright skill's setup command was adapted to its repository path.

## Running bundled tools

Run these commands from the repository root:

```sh
python3 .agents/skills/ui-ux-pro-max/scripts/search.py "dashboard" --stack react
bash .agents/skills/playwright/scripts/playwright_cli.sh --help
```

The UI/UX search uses Python's standard library. The Playwright wrapper requires
Node.js/npm and downloads `@playwright/cli` through `npx` on first use; browser
automation may also require browser installation. Generated screenshots and
traces belong in `output/playwright/`.

React performance guidance also contains Next.js examples. Apply the rules that
fit React with Vite; adding Next.js is not required. Likewise, FastAPI skill
examples do not replace this repository's uv, Uvicorn, or Docker commands.

## Other useful candidates

These were reviewed as candidates and are not installed:

- [Anthropic webapp-testing](https://github.com/anthropics/skills/tree/main/skills/webapp-testing): Python Playwright scripts and a helper to manage local servers, useful when repeatable browser checks grow beyond interactive automation. Overlaps with the installed Playwright skill.
- [OpenAI security-best-practices](https://github.com/openai/skills/tree/main/skills/.curated/security-best-practices): explicit security reviews for Python and JavaScript/TypeScript applications, useful when adding authentication or processing user data.
