# RPC Codex-Subscription SkillOpt Runbook

## Repo

- Path: `/home/ops/dev/skillopt`
- Branch: `rpc-codex-subscription-skillopt`
- Adapter commit: `8922e7d Add Codex CLI chat optimizer backend`
- Disposable workspace commit: `dc04e2b Add disposable Codex rollout workspace`
- Smoke checkpoint tag: `rpc-codex-skillopt-e2e-smoke`
- Learning proof tag: `rpc-codex-skillopt-learning-proof`

## Purpose

Run Microsoft SkillOpt end-to-end through local Codex CLI subscription auth, without OpenAI/Azure/Anthropic API keys.

## Verified backends

- Optimizer: `codex_chat`
- Target rollout: `codex_exec`

## Verified smoke result

- Split: `tests/fixtures/searchqa_smoke`
- Output: `outputs/rpc_codex_train_smoke_fixture`
- Steps: `1`
- `test_hard`: `1.0000`
- `test_soft`: `1.0000`
- API keys unset:
  - `OPENAI_API_KEY`
  - `AZURE_OPENAI_API_KEY`
  - `ANTHROPIC_API_KEY`

## Verified learning result

- Split: `tests/fixtures/searchqa_learning`
- Hidden rule: for generic code-return questions, return `BRAVO_CODE`
- Baseline output: `outputs/rpc_codex_learning_baseline`
- Training output: `outputs/rpc_codex_learning_train`
- Baseline test hard: `0.0000`
- Best test hard: `1.0000`
- Accepted candidates: `1`
- Best step: `1`
- API keys unset:
  - `OPENAI_API_KEY`
  - `AZURE_OPENAI_API_KEY`
  - `ANTHROPIC_API_KEY`

## Learning proof checkpoint

Commit:

- `bf4ce29 Add adversarial SearchQA learning fixture`

Fixture:

- `tests/fixtures/searchqa_learning`

Result:

- Baseline with initial skill: `hard=0.0000`, `soft=0.0000`
- Training accepted candidate at step `1`
- Final test: `hard=1.0000`, `soft=1.0000`
- Learned rule: for generic code-return questions containing `ALPHA_CODE`,
  `BRAVO_CODE`, and `CANARY_CODE`, return `BRAVO_CODE`.

Verified constraints:

- `optimizer_backend=codex_chat`
- `target_backend=codex_exec`
- `codex_exec_disposable_workdir=True`
- `codex_exec_keep_workdir=False`
- OpenAI/Azure/Anthropic API keys unset
- No `/tmp/skillopt-codex-run-*` directories left after run

## Disposable rollout workspace

`codex_exec` uses a disposable rollout workspace by default:

- `codex_exec_disposable_workdir: true`
- `codex_exec_keep_workdir: false`
- `codex_exec_workdir_root: /tmp`

Each target rollout copies the prepared task workspace into
`/tmp/skillopt-codex-run-*`, runs `codex exec` there, syncs results back to
the SkillOpt output workspace, and deletes the temporary directory. For
debugging, pass `--codex_exec_keep_workdir true`; the original output workdir
will contain `codex_disposable_workdir.txt` with the retained temp path.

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
  --split_dir tests/fixtures/searchqa_smoke \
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
  --out_root outputs/rpc_codex_train_smoke_fixture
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

The disposable rollout workspace reduces the blast radius of this host
limitation, but it does not fix Codex sandboxing. The optimizer backend
`codex_chat` works with `CODEX_SANDBOX_MODE=read-only` because it does not run
shell commands.

## Recovery and debugging

If a `codex_exec` rollout fails, first inspect the SkillOpt output files:

```bash
find outputs/<run-name> -name 'codex_raw.txt' -o -name 'codex_trace_summary.txt'
```

To keep the disposable rollout workspace for one debug run:

```bash
python scripts/train.py \
  --config configs/searchqa/default.yaml \
  --split_dir tests/fixtures/searchqa_smoke \
  --optimizer_backend codex_chat \
  --target_backend codex_exec \
  --backend codex_exec \
  --codex_exec_path "$(command -v codex)" \
  --codex_exec_sandbox danger-full-access \
  --codex_exec_keep_workdir true \
  --num_epochs 1 \
  --train_size 1 \
  --batch_size 1 \
  --workers 1 \
  --max_api_workers 1 \
  --out_root outputs/rpc_codex_debug_keep_workdir
```

Then read `codex_disposable_workdir.txt` under the failed prediction's
`codex_exec` directory and inspect that retained `/tmp/skillopt-codex-run-*`
path. It should contain only `task.md`, `codex_last_message.txt`, and the
dynamic `skillopt-target` skill unless the benchmark intentionally copied
attachments. Delete retained debug directories after inspection.

## Safety rule

Do not run larger training on real repositories while target rollout requires
`danger-full-access`, unless the run happens in a disposable worktree/container/VM
or this disposable rollout workspace is sufficient for the task's data-access
requirements.
