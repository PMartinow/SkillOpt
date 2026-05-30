#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

PYTHON_BIN="${PYTHON_BIN:-}"
if [[ -z "$PYTHON_BIN" ]]; then
  if [[ -x ".venv/bin/python" ]]; then
    PYTHON_BIN=".venv/bin/python"
  else
    PYTHON_BIN="python3"
  fi
fi

CODEX_BIN="${CODEX_BIN:-}"
if [[ -z "$CODEX_BIN" ]]; then
  CODEX_BIN="$(command -v codex || true)"
fi
if [[ -z "$CODEX_BIN" ]]; then
  echo "codex CLI not found on PATH; set CODEX_BIN=/path/to/codex" >&2
  exit 1
fi

if find /tmp -maxdepth 1 -type d -name 'skillopt-codex-run-*' | grep -q .; then
  echo "Found pre-existing /tmp/skillopt-codex-run-* directories; inspect or remove them before running." >&2
  find /tmp -maxdepth 1 -type d -name 'skillopt-codex-run-*' | sort >&2
  exit 1
fi

unset OPENAI_API_KEY
unset AZURE_OPENAI_API_KEY
unset ANTHROPIC_API_KEY
export CODEX_SANDBOX_MODE=read-only
export CODEX_APPROVAL_POLICY=never

BASELINE_OUT="outputs/rpc_codex_learning_baseline"
TRAIN_OUT="outputs/rpc_codex_learning_train"
rm -rf "$BASELINE_OUT" "$TRAIN_OUT"

TRAIN_SIZE="$("$PYTHON_BIN" - <<'PY'
import json
from pathlib import Path

root = Path("tests/fixtures/searchqa_learning/train")
count = 0
for path in root.glob("*.json"):
    count += len(json.loads(path.read_text(encoding="utf-8")))
print(count)
PY
)"

echo "== regression tests =="
"$PYTHON_BIN" -m pytest tests/test_codex_disposable_workdir.py -q

echo "== baseline eval =="
"$PYTHON_BIN" scripts/eval_only.py \
  --config configs/searchqa/default.yaml \
  --skill skillopt/envs/searchqa/skills/initial.md \
  --split_dir tests/fixtures/searchqa_learning \
  --backend codex_exec \
  --codex_exec_path "$CODEX_BIN" \
  --codex_exec_sandbox danger-full-access \
  --codex_exec_disposable_workdir true \
  --codex_exec_keep_workdir false \
  --out_root "$BASELINE_OUT"

echo "== training =="
"$PYTHON_BIN" scripts/train.py \
  --config configs/searchqa/default.yaml \
  --split_dir tests/fixtures/searchqa_learning \
  --optimizer_backend codex_chat \
  --target_backend codex_exec \
  --backend codex_exec \
  --codex_exec_path "$CODEX_BIN" \
  --codex_exec_sandbox danger-full-access \
  --codex_exec_disposable_workdir true \
  --codex_exec_keep_workdir false \
  --num_epochs 3 \
  --train_size "$TRAIN_SIZE" \
  --batch_size 1 \
  --workers 1 \
  --max_api_workers 1 \
  --out_root "$TRAIN_OUT"

echo "== assertions =="
"$PYTHON_BIN" - <<'PY'
import json
from pathlib import Path

baseline_root = Path("outputs/rpc_codex_learning_baseline")
train_root = Path("outputs/rpc_codex_learning_train")
baseline = json.loads((baseline_root / "eval_summary.json").read_text(encoding="utf-8"))
summary = json.loads((train_root / "summary.json").read_text(encoding="utf-8"))
config = json.loads((train_root / "config.json").read_text(encoding="utf-8"))
initial_skill = Path("skillopt/envs/searchqa/skills/initial.md").read_text(encoding="utf-8")
best_skill = (train_root / "best_skill.md").read_text(encoding="utf-8")

checks = [
    (baseline["hard"] < 1.0, f"expected imperfect baseline eval, got hard={baseline['hard']}"),
    (summary["baseline_test_hard"] < summary["test_hard"], (
        "expected final test hard to improve over baseline test hard, got "
        f"{summary['baseline_test_hard']} -> {summary['test_hard']}"
    )),
    (summary["test_hard"] == 1.0, f"expected final test hard=1.0, got {summary['test_hard']}"),
    (summary["test_soft"] == 1.0, f"expected final test soft=1.0, got {summary['test_soft']}"),
    (summary["total_accepts"] >= 1, f"expected at least one accepted candidate, got {summary['total_accepts']}"),
    (best_skill != initial_skill, "expected best_skill.md to differ from the initial skill"),
    ("BRAVO_CODE" in best_skill, "expected learned BRAVO_CODE rule in best_skill.md"),
    (config["optimizer_backend"] == "codex_chat", f"unexpected optimizer_backend={config['optimizer_backend']}"),
    (config["target_backend"] == "codex_exec", f"unexpected target_backend={config['target_backend']}"),
    (config["codex_exec_disposable_workdir"] is True, "codex_exec_disposable_workdir was not true"),
    (config["codex_exec_keep_workdir"] is False, "codex_exec_keep_workdir was not false"),
]

errors = [message for ok, message in checks if not ok]
if errors:
    for message in errors:
        print(f"ASSERTION FAILED: {message}")
    raise SystemExit(1)

print("baseline_hard", baseline["hard"])
print("baseline_test_hard", summary["baseline_test_hard"])
print("final_test_hard", summary["test_hard"])
print("final_test_soft", summary["test_soft"])
print("accepted_candidates", summary["total_accepts"])
print("best_step", summary["best_step"])
PY

if find /tmp -maxdepth 1 -type d -name 'skillopt-codex-run-*' | grep -q .; then
  echo "ASSERTION FAILED: rollout temp directories remain:" >&2
  find /tmp -maxdepth 1 -type d -name 'skillopt-codex-run-*' | sort >&2
  exit 1
fi

echo "RPC Codex SkillOpt learning proof passed."
