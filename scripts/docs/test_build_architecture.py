from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "architecture_builder", Path(__file__).with_name("build_architecture.py")
)
assert SPEC is not None and SPEC.loader is not None
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


def test_accepted_receipt_matches_artifact_bytes() -> None:
    candidate, artifact = b"candidate", b"html"
    summary = {
        "type": "architecture",
        "status": "pass",
        "gates": builder.GATES,
        "specification": {"sha256": builder.digest(candidate), "bytes": len(candidate)},
        "artifact": {"sha256": builder.digest(artifact), "bytes": len(artifact)},
    }
    builder.verify_receipt(summary, candidate, artifact, "architecture")
    with pytest.raises(ValueError, match="artifact"):
        builder.verify_receipt(summary, candidate, b"stale", "architecture")
    with pytest.raises(ValueError, match="specification"):
        builder.verify_receipt(summary, b"changed", artifact, "architecture")
    summary["gates"] = {**builder.GATES, "browser-check": "fail"}
    with pytest.raises(ValueError, match="all gates"):
        builder.verify_receipt(summary, candidate, artifact, "architecture")


def test_preview_matches_labels_and_routed_edges() -> None:
    geometry = (
        b'<g data-node-id="engine" data-node-label="Engine"/>'
        b'<path data-edge-key="0" data-edge-from="engine" data-edge-to="vault" '
        b'data-edge-label="write" data-composition-points="0,0;20,0"/>'
    )
    preview = b'<svg xmlns="http://www.w3.org/2000/svg">' + geometry + b"</svg>"
    page = b"<!doctype html><svg>" + geometry + b"</svg>"
    builder.verify_preview(preview, page)
    with pytest.raises(ValueError, match="currently rendered"):
        builder.verify_preview(preview.replace(b"write", b"read"), page)
    with pytest.raises(ValueError, match="currently rendered"):
        builder.verify_preview(preview.replace(b"20,0", b"40,0"), page)


def test_navigation_uses_every_standalone_diagram() -> None:
    launcher = builder.viewer(builder.SOURCE).decode()
    assert "__DIAGRAM_LINKS__" not in launcher
    for section in builder.SECTIONS:
        assert f'href="{section}.html" data-diagram="{section}"' in launcher


def test_overview_shows_independent_user_entries() -> None:
    overview = builder.read_json(builder.SOURCE / "system.json")
    edges = {(edge["from"], edge["to"]) for edge in overview["connections"]}
    assert {
        ("author", "native-editor"),
        ("native-editor", "notes"),
        ("author", "conversation"),
        ("workbench", "conversation"),
        ("terminal", "domain"),
    } <= edges


def test_ai_shows_direct_chat_and_optional_handoff() -> None:
    ai = builder.read_json(builder.SOURCE / "ai.json")
    edges = {(edge["from"], edge["to"]) for edge in ai["connections"]}
    assert {
        ("native-chat", "interactive"),
        ("handoff", "interactive"),
        ("interactive", "appserver"),
        ("appserver", "vault-context"),
    } <= edges
