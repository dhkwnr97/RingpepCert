#!/usr/bin/env bash
# Development environment for WSL. Source it from the project root in each shell:
#     source scripts/dev-env.sh
#
# The project sits on a Windows drive (/mnt/<x>), where a virtual environment is slow and
# cannot hard-link from the uv cache. The environment therefore lives in the Linux home.
# Do not export UV_PROJECT_ENVIRONMENT globally (for example in ~/.bashrc): uv would then
# reuse this one environment for every project.

export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/ringpepcert"
export UV_LINK_MODE=copy

# Run folders go here instead of next to the input, so that analysing a case under
# data/raw (read-only by project rule) writes nothing into it.
export RINGPEPCERT_OUTPUT_DIR="$(pwd)/results/runs"

# uv is installed with miniconda on this machine and is not on the non-interactive PATH.
if ! command -v uv >/dev/null 2>&1 && [ -x "$HOME/App/miniconda3/bin/uv" ]; then
    export PATH="$HOME/App/miniconda3/bin:$PATH"
fi

echo "RingpepCert dev env: $(uv --version 2>/dev/null || echo 'uv not found'), venv=$UV_PROJECT_ENVIRONMENT"
echo "  first time:  uv sync --extra research"
echo "  tests:       uv run pytest -q          (smoke only: uv run pytest -m smoke)"
