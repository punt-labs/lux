# Lux plugin sources

Use [the catalog](catalog.json) to find each host's inputs and installed package.

| Host | Edit here | Installed from |
| --- | --- | --- |
| Claude Code | `../plugin/` | Marketplace Git subdirectory `plugin/` |
| Devin | `devin/plugin.json`, `devin/mcp.json` | `devin.zip` in the Lux wheel |
| OpenCode | [opencode/](opencode/README.md) | `opencode.zip` in the Lux wheel |
| Pi | [pi/](pi/README.md) | `pi.zip` in the Lux wheel |

Pi and Devin share [the Lux skill](shared/skills/lux/SKILL.md). The wheel
builder copies the skill into each archive, stamps both manifests with the
project version and places Devin's files at `.devin-plugin/plugin.json` and
`.mcp.json`. Edit the shared skill once. Keep versions in `pyproject.toml`.

Run `make check-plugins` from the repository root. `make test-plugin-bundles`
builds and checks the three archives. `make test-pi-installed` also runs the
packaged Pi extension in an isolated checkout with a private Hub and a local
model stub. It requires no host account or graphics session.
