from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from okf_workspace.ai.provider import CodexSettings
from okf_workspace.importers.ai_direct import AIDirectClient
from okf_workspace.importers.clients import RetryableConversionError


@pytest.mark.parametrize(("receipt", "message"), [
    (None, "未生成转换回执"),
    ({"completed": False, "coverage": "仅处理第一页", "warnings": []}, "尚未完成"),
    ({"completed": True, "coverage": "已处理", "warnings": []}, "未生成 Markdown"),
])
def test_adapter_rejects_incomplete_external_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    receipt: dict[str, object] | None, message: str,
) -> None:
    def completed_wait(**_options: Any) -> int:
        return 0

    def external_process(command: list[str], **_kwargs: Any) -> Any:
        if receipt is not None:
            result = Path(command[command.index("--output-last-message") + 1])
            result.write_text(json.dumps(receipt), encoding="utf-8")
        return SimpleNamespace(returncode=0, wait=completed_wait)

    monkeypatch.setattr("okf_workspace.importers.ai_direct.subprocess.Popen", external_process)
    client = AIDirectClient(CodexSettings("fixture-codex", tmp_path))
    with pytest.raises(ValueError, match=message):
        client.convert(tmp_path / "source.pdf", tmp_path / "working")
    assert list((tmp_path / "ai-runs").glob("*/prompt.md"))


def test_adapter_stops_its_process_tree_on_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    stopped: list[object] = []

    def timeout(**_options: Any) -> None:
        raise subprocess.TimeoutExpired("fixture-codex", 1)

    process = SimpleNamespace(returncode=None, wait=timeout)

    def external_process(*_args: Any, **_kwargs: Any) -> SimpleNamespace:
        return process

    monkeypatch.setattr("okf_workspace.importers.ai_direct.subprocess.Popen", external_process)
    monkeypatch.setattr("okf_workspace.importers.ai_direct.stop_process_tree", stopped.append)
    client = AIDirectClient(CodexSettings("fixture-codex", tmp_path))
    with pytest.raises(RuntimeError, match="超过时限"):
        client.convert(tmp_path / "source.pdf", tmp_path / "working", timeout_seconds=1)
    assert stopped == [process]


def test_adapter_stops_its_process_tree_when_owner_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    stopped: list[object] = []
    event = threading.Event()
    event.set()
    process = SimpleNamespace(returncode=None)

    def external_process(*_args: Any, **_kwargs: Any) -> SimpleNamespace:
        return process

    monkeypatch.setattr("okf_workspace.importers.ai_direct.subprocess.Popen", external_process)
    monkeypatch.setattr("okf_workspace.importers.ai_direct.stop_process_tree", stopped.append)
    client = AIDirectClient(CodexSettings("fixture-codex", tmp_path), stop_event=event)
    with pytest.raises(RetryableConversionError, match="执行器已停止"):
        client.convert(tmp_path / "source.pdf", tmp_path / "working")
    assert stopped == [process]
