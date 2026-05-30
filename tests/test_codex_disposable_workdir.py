from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from skillopt.model.backend_config import configure_codex_exec, get_codex_exec_config
from skillopt.model.codex_harness import prepare_workspace, render_skill_md, run_codex_exec


@pytest.fixture(autouse=True)
def restore_codex_exec_config():
    original = get_codex_exec_config().copy()
    yield
    configure_codex_exec(
        path=str(original["path"]),
        sandbox=str(original["sandbox"]),
        profile=str(original["profile"]),
        full_auto=bool(original["full_auto"]),
        reasoning_effort=str(original["reasoning_effort"]),
        use_sdk=str(original["use_sdk"]),
        network_access=bool(original["network_access"]),
        web_search=bool(original["web_search"]),
        approval_policy=str(original["approval_policy"]),
        disposable_workdir=bool(original["disposable_workdir"]),
        keep_workdir=bool(original["keep_workdir"]),
        workdir_root=str(original["workdir_root"]),
    )


def _prepare_source_workspace(tmp_path: Path) -> Path:
    source = tmp_path / "source"
    prepare_workspace(
        work_dir=str(source),
        skill_md=render_skill_md("Use the task field named FINAL_ANSWER when present."),
        task_text="Question: What is the final answer?\nContext: FINAL_ANSWER: alpha-17\n",
    )
    return source


def _configure_disposable(root: Path, *, keep: bool) -> None:
    configure_codex_exec(
        path="codex",
        sandbox="danger-full-access",
        profile="",
        full_auto=False,
        reasoning_effort="none",
        use_sdk="cli",
        network_access=False,
        web_search=False,
        approval_policy="never",
        disposable_workdir=True,
        keep_workdir=keep,
        workdir_root=str(root),
    )


def test_codex_exec_disposable_workdir_is_deleted_and_minimal(tmp_path, monkeypatch):
    source = _prepare_source_workspace(tmp_path)
    root = tmp_path / "rollouts"
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'unrelated'\n", encoding="utf-8")
    (tmp_path / "skillopt").mkdir()
    seen_workdirs: list[Path] = []

    def fake_cli_exec(**kwargs):
        work_dir = Path(kwargs["work_dir"])
        seen_workdirs.append(work_dir)
        assert work_dir.parent == root
        assert work_dir.name.startswith("skillopt-codex-run-")
        assert (work_dir / "task.md").read_text(encoding="utf-8").startswith("Question:")
        assert (work_dir / ".agents" / "skills" / "skillopt-target" / "SKILL.md").exists()
        assert not (work_dir / "pyproject.toml").exists()
        assert not (work_dir / "skillopt").exists()
        (work_dir / "codex_last_message.txt").write_text("<answer>alpha-17</answer>\n", encoding="utf-8")
        return "<answer>alpha-17</answer>", "mock codex raw"

    monkeypatch.setattr("skillopt.model.codex_harness._run_codex_cli_exec", fake_cli_exec)
    _configure_disposable(root, keep=False)

    response, raw = run_codex_exec(
        work_dir=str(source),
        prompt="Read task.md and answer.",
        model="",
        timeout=5,
        sandbox="danger-full-access",
        full_auto=False,
    )

    assert response == "<answer>alpha-17</answer>"
    assert raw.endswith("mock codex raw")
    assert len(seen_workdirs) == 1
    assert not seen_workdirs[0].exists()
    assert (source / "codex_last_message.txt").read_text(encoding="utf-8").strip() == "<answer>alpha-17</answer>"


def test_codex_exec_disposable_workdir_is_retained_when_requested(tmp_path, monkeypatch):
    source = _prepare_source_workspace(tmp_path)
    root = tmp_path / "rollouts"
    seen_workdirs: list[Path] = []

    def fake_cli_exec(**kwargs):
        work_dir = Path(kwargs["work_dir"])
        seen_workdirs.append(work_dir)
        (work_dir / "codex_last_message.txt").write_text("<answer>alpha-17</answer>\n", encoding="utf-8")
        return "<answer>alpha-17</answer>", "mock codex raw"

    monkeypatch.setattr("skillopt.model.codex_harness._run_codex_cli_exec", fake_cli_exec)
    _configure_disposable(root, keep=True)

    run_codex_exec(
        work_dir=str(source),
        prompt="Read task.md and answer.",
        model="",
        timeout=5,
        sandbox="danger-full-access",
        full_auto=False,
    )

    assert len(seen_workdirs) == 1
    kept_workdir = seen_workdirs[0]
    assert kept_workdir.exists()
    assert (kept_workdir / "task.md").exists()
    assert (kept_workdir / ".agents" / "skills" / "skillopt-target" / "SKILL.md").exists()
    assert (source / "codex_disposable_workdir.txt").read_text(encoding="utf-8").strip() == str(kept_workdir)


def test_codex_chat_optimizer_does_not_write_to_working_directory(tmp_path, monkeypatch):
    from skillopt.model import codex_backend

    commands: list[list[str]] = []
    prompts: list[str] = []

    def fake_run(command, *, input, text, capture_output, timeout, check):
        commands.append(command)
        prompts.append(input)
        output_path = Path(command[command.index("--output-last-message") + 1])
        output_path.write_text("optimizer rewrite", encoding="utf-8")
        return subprocess.CompletedProcess(
            command,
            0,
            stdout='{"type":"turn.completed","usage":{"input_tokens":1,"output_tokens":2}}\n',
            stderr="",
        )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CODEX_WORKING_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("CODEX_SANDBOX_MODE", "read-only")
    monkeypatch.setattr(codex_backend.subprocess, "run", fake_run)

    before = set(tmp_path.iterdir())
    response, usage = codex_backend.chat_optimizer(
        "You rewrite skills.",
        "Return a short rewrite.",
        retries=1,
        timeout=5,
    )
    after = set(tmp_path.iterdir())

    assert response == "optimizer rewrite"
    assert usage == {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}
    assert after == before
    assert commands
    command = commands[0]
    assert "--ephemeral" in command
    assert command[command.index("--sandbox") + 1] == "read-only"
    assert "Do not modify files or run shell commands." in prompts[0]
