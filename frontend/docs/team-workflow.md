# Team workflow

## Branches and commits

- `main` is the stable integrated branch.
- Work in `feature/infrastructure-monitoring`, `feature/security-monitoring`, `feature/ai-investigation`, or `feature/backend-dashboard` according to ownership.
- Use Conventional Commits, such as `feat: add brute force detection`, `fix: correct event validation`, and `docs: update integration guide`.
- Open a pull request into `main`; request review from a teammate who owns an affected contract or dependency.

## Before opening a pull request

1. Rebase or merge the latest `main` and keep the change scoped to your module.
2. Run that module's documented tests/build and include the exact results; do not report unrun checks as passing.
3. Send sample JSON through the backend or validate it against the shared schema.
4. Update the module README for setup, inputs, outputs, configuration, and checks.
5. For a contract change, update the schema and `docs/integration-contracts.md` in the same PR and discuss it with all affected owners first.
6. Check for credentials, sensitive log content, hardcoded container IPs, and unsafe retries.

Never change/remove an agreed field, endpoint, or response meaning without group agreement. Keep database access in backend, AI calls behind backend, and recommendations advisory. Each owner should coordinate before editing another module's code. Integrate by merging small reviewed PRs and then exercising the sample end-to-end flow.
