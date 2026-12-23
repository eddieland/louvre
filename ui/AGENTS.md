# ui/AGENTS.md

Rules for any agent working in `ui/`, Louvre's web UI. The repository's `AGENTS.md` still applies; this adds what is
specific here. Read `DESIGN.md` in this directory before changing anything visible: it is normative.

## Stack

Vite, React with the React Compiler, TanStack Router and Query, and Tailwind v4, pinned exactly in `package.json` as
canopy's UI pins the same packages. Check the current docs for these versions before using an API; do not code from
memory, and do not upgrade in passing. Add a library as the repository's `AGENTS.md` says, and pin it exactly like the
rest.

- FastAPI serves the built page at the root (`louvre.web.app`); there is no server rendering. The bridge, `src/bridge/`,
  is built apart into `dist/bridge/bridge.js` (`vite.bridge.config.ts`), and the server adds it to every artifact's
  page.
- Tailwind is configured in CSS (`src/index.css`, `src/styles/tokens.css`). There is no `tailwind.config.js`.
- The page loads nothing from another origin: its fonts are self-hosted from Fontsource.
- `src/routeTree.gen.ts` is generated from `src/routes/`: never edit it.

## Commands

From `ui/`, or `make ui-check`, `make ui-build`, `make ui-fmt` from the root:

| Command | Does |
|---|---|
| `npm run dev` | Vite on 127.0.0.1:5173, proxying `/api`, `/auth`, `/content`, and `/mcp` to `npm run dev:api` |
| `npm run check` | format check, lint, typecheck, unit tests, build: what CI runs |
| `npm test -- <files>` | the Vitest files named |
| `npm run fmt` | format with oxfmt |

`make screens` and `make screenshots` build `ui/` first: its pages are in the screen matrix like every other page.

## Rules

- **The lint is strict.** oxlint runs every rule in its correctness, suspicious, pedantic, and perf categories, and
  the style and restriction rules `.oxlintrc.json` names one by one; a rule turned off there says why. It runs with
  `--type-aware`. Fix what it finds. A line that must break a rule carries `oxlint-disable-next-line` with the rule's
  name and a comment saying why.
- **Tokens only.** No raw colors and no `dark:` in components; a theme difference is a token change in
  `src/styles/tokens.css`. `scripts/check-source.mjs`, part of `npm run lint`, fails otherwise.
  `src/styles/tokens.test.ts` holds every text token to WCAG AA on every base, in both themes.
- **Type and layout come from `src/index.css`**, its utilities (`title`, `heading`, `label`) and classes (`stage`,
  `sheet`), which say in CSS what `DESIGN.md` says in prose. A new recurring style goes there, not arbitrary values
  repeated across components.
- **Every export has a JSDoc comment**, and so does each field of an exported interface: what it is or does, in
  prose. No types in it: TypeScript has them. The lint enforces both.
- **Radix, if a component needs it**, comes from the one `radix-ui` package, through a wrapper in `src/components/ui/`,
  which nothing needs yet. The lint refuses it anywhere else.
- **No hand-written memoization.** The compiler memoizes. `useMemo`, `useCallback`, and `memo` are banned by the lint.
- **An artifact is untrusted.** Its HTML is only ever shown in an `<iframe sandbox>` without `allow-same-origin`, from
  the server's sandboxed route (REQUIREMENTS L7). Never render it, or a comment's text, as HTML in Louvre's own page:
  `react/no-danger` is on.
