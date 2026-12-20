# KoiApna: notes for Claude

The public name is **KoiApna** (कोई अपना). Garmahat is the internal codename: keep it in packages, AWS resources, the metrics namespace and browser storage keys, and never show it to users.

Read `README.md` and `docs/architecture.md` first, then `contracts/README.md`. Contracts in `contracts/` are the only shared surface between owners.

## Commits and pull requests

- Use Conventional Commits: `<type>(<scope>): <summary>`, imperative mood, lower-case summary, no trailing period, about 72 characters max.
  - Types: `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `chore`, `ci`, `build`, `style`, `revert`.
  - Scopes are folders or areas: `contracts`, `core`, `ai`, `web`, `infra`, `sim`, `data`, `docs`, `repo`.
  - Examples: `feat(contracts): add task action conflict response`, `fix(core): release reservation on task cancel`, `ci: run contracts checks on pull requests`.
  - Breaking contract changes: add `!` after the scope (`feat(contracts)!: ...`) and a `BREAKING CHANGE:` footer.
- Use a body for the why when the change isn't obvious. Keep one logical change per commit.
- **Do not add Claude as a co-author.** No `Co-Authored-By: Claude ...` trailer on commits, and no "Generated with Claude Code" line in PR descriptions.
- Branch per task: `<name>/<TASK-ID>-<slug>` (e.g. `satyam/CORE-3-intake`). Merge to `main` only through a PR that passes CI and has approval from every affected owner.

## Checks before a PR

- `make test` (every folder with a Makefile) and `make -C contracts ci` when `contracts/` changed.
- After changing a model or an API operation: `make -C contracts gen` and commit the generated `openapi.yaml` and `ts/` files.
- `make lint-infra` when `infra/` changed.
