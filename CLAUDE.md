# Project instructions

## Spec-Driven Development

- Follow `.specify/memory/constitution.md`.
- Use the active feature's spec, plan, contracts and tasks as the source of truth.
- Implement only the explicitly requested task group.
- Do not redesign approved architecture without authorization.
- Mark tasks completed only after verification.
- Do not commit unless explicitly requested.

## Implementation and testing

- Follow TDD.
- Run backend pytest, Ruff and mypy through Docker Compose.
- Rebuild test images after source changes.
- Reuse existing test helpers and fixtures.
- New mocks and fake providers are unit-test only.
- Run focused tests during implementation.
- Reserve full regression suites for planned checkpoints.
- Preserve separate JUnit reports and verify actual exit codes.
- Do not automatically regenerate golden fixtures.

## Security and data

- Never read or print secrets or credentials from `.env`.
- Never run unfiltered `docker compose config`.
- Real external AI calls require explicit authorization.
- Preserve development database contents.
- Never run `docker compose down -v` on the development environment.
- Do not reimport or reindex datasets unless requested.
- Do not read raw or canonical datasets unless explicitly authorized.

## Efficiency

- Read only relevant files and specification sections.
- Avoid repeatedly loading entire documents.
- Avoid unnecessary subagents and duplicated reviews.
- Limit terminal output to useful diagnostics.
- Preserve UTF-8 encoding and existing line endings.
- Stop immediately after completing the requested scope.

## Reporting

Provide a concise summary in Spanish:
- Completed tasks.
- Main implementation changes.
- Test results and evidence paths.
- Deviations, risks and pending decisions.