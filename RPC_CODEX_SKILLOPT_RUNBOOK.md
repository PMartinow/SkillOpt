# RPC Codex-Subscription SkillOpt Runbook

## Repo

- Path: `/home/ops/dev/skillopt`
- Branch: `rpc-codex-subscription-skillopt`
- Adapter commit: `8922e7d Add Codex CLI chat optimizer backend`

## Purpose

Run Microsoft SkillOpt end-to-end through local Codex CLI subscription auth, without OpenAI/Azure/Anthropic API keys.

## Verified backends

- Optimizer: `codex_chat`
- Target rollout: `codex_exec`

## Verified smoke result

- Split: `/tmp/skillopt_searchqa_smoke_split`
- Output: `outputs/rpc_codex_train_smoke`
- Steps: `1`
- `test_hard`: `1.0000`
- `test_soft`: `1.0000`
- API keys unset:
  - `OPENAI_API_KEY`
  - `AZURE_OPENAI_API_KEY`
  - `ANTHROPIC_API_KEY`

## Smoke command

```bash
cd /home/ops/dev/skillopt
source .venv/bin/activate

unset OPENAI_API_KEY
unset AZURE_OPENAI_API_KEY
unset ANTHROPIC_API_KEY

export CODEX_SANDBOX_MODE=read-only
export CODEX_APPROVAL_POLICY=never

python scripts/train.py \
  --config configs/searchqa/default.yaml \
  --split_dir /tmp/skillopt_searchqa_smoke_split \
  --optimizer_backend codex_chat \
  --target_backend codex_exec \
  --backend codex_exec \
  --codex_exec_path "$(command -v codex)" \
  --codex_exec_sandbox danger-full-access \
  --num_epochs 1 \
  --train_size 1 \
  --batch_size 1 \
  --workers 1 \
  --max_api_workers 1 \
  --out_root outputs/rpc_codex_train_smoke
```

## Known caveat

On this RPC host, `codex_exec` target rollouts require:

```bash
--codex_exec_sandbox danger-full-access
```

because stricter Codex sandbox modes fail with:

```text
bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted
```

The optimizer backend `codex_chat` works with `CODEX_SANDBOX_MODE=read-only` because it does not run shell commands.

## Safety rule

Do not run larger training on real repositories while target rollout requires `danger-full-access`, unless the run happens in a disposable worktree/container/VM.
