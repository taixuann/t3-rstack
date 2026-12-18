# Workspace Tools

Workspace-local tools and virtual environments live under `tools/`. Each tool keeps its own folder (`tools/<name>/`) and, for Python tools, its own `.venv/` (`tools/<name>/.venv/`).

`/t3-rstack:setup-research` reads this file to verify that each tool's entry command is available.

## Tools

Snapshot of rstack's `tools.yaml` taken when this workspace was set up. `active` tools are called by a playbook or script; `candidate` tools are present but nothing in rstack calls them yet.

{{TOOLS_TABLE}}

### Notes on `figrecipe`

- The 16 journal presets are bundled in `rstack` (`skills/figures/presets/`).
- To add custom presets or override bundled ones, place YAML files in `tools/figrecipe/presets/`.
- `tools/figrecipe/.venv` is the one Python environment for all rstack scripts. `pyproject.toml` at the workspace root lists its packages; `init_workspace.py <workspace> --check` verifies them.
- `figrecipe` is AGPL-3.0-only (scitex-ai). It is installed from PyPI into the venv; nothing from it is copied into rstack. The presets in `presets/` are YAML files added here.
- `gwyddion` is a GUI: record each operation and its settings in the analysis folder so the result stays reproducible.
