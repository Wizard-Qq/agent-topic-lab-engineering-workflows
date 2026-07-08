# Installation and local testing

Codex does not load a plugin merely because its folder was copied. A local plugin must be exposed through a repo or personal marketplace, then installed from the Codex plugin browser. Codex installs a cached copy and tracks enablement separately.

## Validate before staging

```text
python tools/validate_package.py --root .
agentskills validate skills/workspace-governance
agentskills validate skills/harness-loop-engineering
agentskills validate skills/reproducible-project-scaffolding
agentskills validate skills/code-contribution
agentskills validate skills/git-commit-conventions
python tools/run_test_matrix.py --root . --jobs 1 --timeout-seconds 90
```

## Stage a repo-scoped local plugin

From the plugin root, preview:

```text
python tools/setup_local_plugin.py --source . --scope repo --root /path/to/repository
```

Execute only after reviewing the JSON plan:

```text
python tools/setup_local_plugin.py \
  --source . \
  --scope repo \
  --root /path/to/repository \
  --execute \
  --confirm-plugin-name agent-topic-lab-engineering-workflows
```

This copies the source to:

```text
$REPO_ROOT/plugins/agent-topic-lab-engineering-workflows
```

and merges an entry into:

```text
$REPO_ROOT/.agents/plugins/marketplace.json
```

The marketplace path is resolved relative to the repository root, so the entry uses:

```text
./plugins/agent-topic-lab-engineering-workflows
```

## Stage a personal local plugin

Preview:

```text
python tools/setup_local_plugin.py --source . --scope personal
```

The personal layout is:

```text
~/.codex/plugins/agent-topic-lab-engineering-workflows
~/.agents/plugins/marketplace.json
```

The marketplace entry uses the home-relative path:

```text
./.codex/plugins/agent-topic-lab-engineering-workflows
```

## Complete installation in Codex

After staging:

1. Restart Codex.
2. Open the plugin browser (`/plugins` in the CLI or Plugins in the app).
3. Select the local marketplace.
4. Open this plugin and choose **Install plugin**.
5. Start a new thread and verify the five bundled skills are available.

Codex loads an installed cached copy, not the source folder directly.

## Update

Replace the staged source with `--replace-source`, restart Codex, refresh or reinstall the local plugin as required by the current Codex client, and verify the installed version.

## Uninstall

Use **Uninstall plugin** in the Codex plugin browser. Removing only the staged source folder is not a complete uninstall because Codex may retain an installed cache entry and enablement state.

After uninstalling through Codex, remove the corresponding marketplace entry and staged source manually or through a reviewed repository change. Keep backups until the uninstall is verified.

## Direct skill authoring

For direct authoring without the plugin lifecycle, copy the five skill directories into a supported skills directory such as:

```text
$REPO_ROOT/.agents/skills/
$HOME/.agents/skills/
```

This is suitable for local iteration but is not the same as installing the plugin.
