from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "architecture_builder", Path(__file__).with_name("build_architecture.py")
)
assert SPEC is not None and SPEC.loader is not None
builder = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = builder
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


def test_navigation_and_guide_metadata_cover_every_diagram() -> None:
    launcher = builder.viewer(builder.SOURCE).decode()
    assert "__DIAGRAM_LINKS__" not in launcher
    assert "__DIAGRAM_META__" not in launcher
    assert "宏观" in launcher and "聚焦" in launcher
    for spec in builder.SECTION_SPECS:
        assert f'href="{spec.id}.html" data-diagram="{spec.id}"' in launcher
        assert f'"{spec.id}"' in launcher


def test_related_links_and_source_citations_are_valid() -> None:
    builder.validate_section_links(builder.SECTION_SPECS)
    for name in builder.SECTIONS:
        spec = builder.read_json(builder.SOURCE / f"{name}.json")
        builder.verify_sources(spec, builder.ROOT, name)


def test_overview_shows_independent_entries_and_boundaries() -> None:
    overview = builder.read_json(builder.SOURCE / "system.json")
    edges = {(edge["from"], edge["to"]) for edge in overview["connections"]}
    assert {
        ("author", "native-editor"),
        ("native-editor", "notes"),
        ("author", "conversation"),
        ("workbench", "conversation"),
        ("terminal", "domain"),
        ("clipper", "notes"),
    } <= edges
    assert len(overview.get("boundaries", [])) >= 3
    assert len(overview["meta"].get("views", [])) >= 3


def test_ai_bridge_sequence_shows_handoff_and_explicit_api() -> None:
    ai = builder.read_json(builder.SOURCE / "ai-bridge.json")
    assert ai["diagram_type"] == "sequence"
    pairs = {(msg["from"], msg["to"]) for msg in ai["messages"]}
    assert {
        ("dashboard", "claudian"),
        ("claudian", "codex"),
        ("codex", "vault"),
        ("dashboard", "engine"),
        ("engine", "vault"),
    } <= pairs


def test_semantic_lifecycle_protects_publish_from_cancel() -> None:
    lifecycle = builder.read_json(builder.SOURCE / "semantic-lifecycle.json")
    assert lifecycle["diagram_type"] == "lifecycle"
    cancelled_sources = {
        edge["from"] for edge in lifecycle["transitions"] if edge["to"] == "cancelled"
    }
    assert {"queued", "retrieving", "generating"} <= cancelled_sources
    assert "publishing" not in cancelled_sources
    assert "indexing" not in cancelled_sources
