from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from okf_workspace.api import create_app
from okf_workspace.api.auth import LocalTokenStore
from okf_workspace.cli import main
from okf_workspace.config import BrainPaths
from okf_workspace.dashboard.catalog import scan_notes
from okf_workspace.importers import (
    ConversionMethod,
    DocumentImporter,
    DocumentImportWorker,
    ImportAttachment,
    ImportIntent,
    ImportRequest,
)
from okf_workspace.importers.synced_intake import SyncedDocumentIntake
from okf_workspace.okf.frontmatter import OkfDocument, read_document, write_document
from okf_workspace.okf.templates import initialize_vault


def importer_at(root: Path) -> DocumentImporter:
    return DocumentImporter(
        vault=initialize_vault(root / "vault"), originals=root / "originals", state=root / "state",
    )


def test_cli_rejects_oversize_markdown_before_saving(tmp_path: Path) -> None:
    importer = importer_at(tmp_path)
    source = tmp_path / "large.md"
    with source.open("wb") as output:
        output.truncate(64 * 1024 * 1024 + 1)
    with pytest.raises(SystemExit) as result:
        main([
            "import", str(source), "--intent", "source", "--vault", str(importer.vault),
            "--state", str(importer.state_root),
        ])
    assert result.value.code == 1
    assert not importer.original_store.root.exists()


@pytest.mark.parametrize("body", [
    "短句", "```python\nx = 1\n```", "$$E=mc^2$$", "| a |\n|---|\n| 1 |",
])
def test_native_markdown_preserves_short_valid_content(tmp_path: Path, body: str) -> None:
    importer = importer_at(tmp_path)
    source = tmp_path / "note.MD"
    source.write_bytes(b"\xef\xbb\xbf" + body.encode("utf-8"))
    result = importer.import_document(ImportRequest(
        source, ImportIntent.SOURCE, method=ConversionMethod.AI_DIRECT,
    ))
    assert result.method is ConversionMethod.MARKDOWN_NATIVE
    assert result.qc.passed
    assert result.source_text is not None
    document = read_document(result.source_text)
    assert document.frontmatter["parser"] == "markdown"
    assert document.body.strip() == "# note\n\n" + body
    assert result.original.stored_path.read_bytes() == source.read_bytes()


def test_original_yaml_is_literal_body_with_real_title(tmp_path: Path) -> None:
    importer = importer_at(tmp_path)
    source = tmp_path / "note.md"
    original = (
        "---\n# 原始注释\ntype: Other\ntitle: '原始标题'\ninvalid: [\n"
        "---\n\n# 正文标题\n\n短文\n"
    )
    source.write_text(original, encoding="utf-8")
    result = importer.import_document(ImportRequest(source, ImportIntent.SOURCE))
    assert result.source is not None and result.source_text is not None
    text = read_document(result.source_text)
    assert text.frontmatter["type"] == "Source Text"
    assert "invalid" not in text.frontmatter
    assert text.body.startswith("\n~~~yaml\n---\n# 原始注释\n")
    assert "invalid: [\n---\n~~~\n\n# 正文标题" in text.body
    assert read_document(result.source).frontmatter["title"] == "正文标题"
    assert all(
        not item.path.startswith("sources/originals/") for item in scan_notes(importer.vault)
    )


def test_cross_note_link_follows_existing_original_only_identity(tmp_path: Path) -> None:
    importer = importer_at(tmp_path)
    linked = tmp_path / "renamed.md"
    linked.write_text("# 下一节\n", encoding="utf-8")
    importer.save_original(ImportRequest(
        linked, ImportIntent.SOURCE, source_filename="old-name.md",
    ))
    source = tmp_path / "note.md"
    source.write_text("# 正文\n\n[后续](renamed.md)\n", encoding="utf-8")
    first = importer.import_document(ImportRequest(
        source, ImportIntent.SOURCE, attachments=(ImportAttachment("renamed.md", linked),),
    ))
    second = importer.import_document(ImportRequest(linked, ImportIntent.SOURCE))
    assert first.source_text is not None and second.source_text is not None
    assert second.source_text.name.startswith("old-name-")
    assert "/" + second.source_text.relative_to(importer.vault).as_posix() in (
        read_document(first.source_text).body
    )


def test_native_self_links_and_embeds_follow_published_text(tmp_path: Path) -> None:
    importer = importer_at(tmp_path)
    source = tmp_path / "note.md"
    source.write_text(
        "# 标题\n\n[本节](note.md#标题)\n\n![[/notes/note.md#标题]]\n", encoding="utf-8",
    )
    result = importer.import_document(ImportRequest(
        source, ImportIntent.SOURCE, relative_path="notes/note.md",
    ))
    assert result.source_text is not None
    body = read_document(result.source_text).body
    target = "/" + result.source_text.relative_to(importer.vault).as_posix()
    assert f"({target}#标题)" in body
    assert f"![[{target}#标题]]" in body
    assert not result.qc.warnings


def test_queued_markdown_preserves_attachment_snapshot_and_cross_note_link(tmp_path: Path) -> None:
    importer = importer_at(tmp_path)
    source, picture, linked = (tmp_path / name for name in ("note.md", "图.svg", "next.md"))
    source.write_text("![图](../images/图.svg)\n\n[后续](next.md#下一节)\n", encoding="utf-8")
    picture.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    linked.write_text("# 下一节\n", encoding="utf-8")
    record = importer.enqueue(ImportRequest(
        source, ImportIntent.SOURCE, relative_path="notes/note.md",
        attachments=(
            ImportAttachment("images/图.svg", picture), ImportAttachment("notes/next.md", linked),
        ),
    ))
    picture.unlink()
    worker = DocumentImportWorker(importer)
    assert worker.run_once()
    completed = cast(dict[str, Any], importer.store.load(str(record["conversion_id"])))
    assert completed["status"] == "imported"
    text = read_document(Path(completed["outputs"]["source_text"]))
    assert "/sources/assets/" in text.body
    assert "/sources/text/documents/next-" in text.body
    assert "#下一节" in text.body
    assert list((importer.vault / "sources" / "assets").rglob("*.svg"))


def test_api_accepts_markdown_and_related_uploads(tmp_path: Path) -> None:
    importer = importer_at(tmp_path)
    paths = BrainPaths(importer.vault, importer.original_store.root, importer.state_root)
    token = LocalTokenStore(paths.state).ensure()
    client = cast(Any, TestClient(create_app(paths, document_importer=importer)))
    response = client.post("/documents/import", headers={"Authorization": f"Bearer {token}"},
        data={"intent": "source", "relative_path": "note.md", "attachment_paths": '["pic.png"]'},
        files=[("file", ("note.md", b"![figure](pic.png)\n", "text/markdown")),
               ("attachments", ("pic.png", b"fixture image bytes", "image/png"))])
    assert response.status_code == 200, response.text
    assert response.json()["method"] == "markdown-native"
    assert response.json()["qc"]["passed"] is True


def test_synced_request_waits_for_declared_attachment(tmp_path: Path) -> None:
    importer = importer_at(tmp_path)
    source = tmp_path / "note.md"
    source.write_text("![图](pic.png)\n", encoding="utf-8")
    original = importer.original_store.ingest(source)
    attachment = b"fixture image bytes"
    digest = hashlib.sha256(attachment).hexdigest()
    request_id = str(uuid.uuid4())
    request = importer.vault / "system" / "imports" / request_id / "request.md"
    write_document(request, OkfDocument({
        "type": "Document Import Request", "title": "note", "created_at": "2026-11-15T00:00:00Z",
        "request_id": request_id, "request_version": 5, "action": "convert",
        "file": original.resource, "filename": "note.md", "file_sha256": original.sha256,
        "size_bytes": original.size_bytes, "intent": "source", "method": "auto",
        "quality": "quick", "generate": False, "relative_path": "note.md",
        "attachments": [{"relative_path": "pic.png", "file": f"/sources/originals/{digest}/pic.png",
                         "file_sha256": digest, "size_bytes": len(attachment)}],
    }, "# note\n"))
    intake = SyncedDocumentIntake(importer)
    assert intake.scan() == 0
    receipt = request.with_name("receipt.md")
    assert read_document(receipt).frontmatter["processing_status"] == "waiting-for-file"
    picture = tmp_path / "pic.png"
    picture.write_bytes(attachment)
    importer.original_store.ingest(picture, attachment=True)
    intake = SyncedDocumentIntake(importer)
    assert intake.scan() == 1
    assert DocumentImportWorker(importer).run_once()
    intake = SyncedDocumentIntake(importer)
    intake.scan()
    assert read_document(receipt).frontmatter["processing_status"] == "imported"
