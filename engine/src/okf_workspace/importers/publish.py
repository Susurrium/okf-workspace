"""Publish one Source, one full Source Text, and an optional routed target."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from markdown_it import MarkdownIt

from okf_workspace.ingestion import FILE_IMPORT
from okf_workspace.okf.file_io import FileWriteConflict, atomic_write_bytes, file_sha256
from okf_workspace.okf.frontmatter import OkfDocument, render_document
from okf_workspace.okf.paths import resolve_bundle_path, slugify
from okf_workspace.sources import SourcePublisher

from .asset_links import referenced_assets, rewrite_asset_links
from .models import ImportIntent, ImportRequest, OriginalRecord, ParserExport, ParserName

_HEADING = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class PublishedImport:
    source: Path
    source_text: Path
    routed_target: Path | None
    text_sha256: str | None
    reused_existing: bool = False


def _title(export: ParserExport, original: OriginalRecord) -> str:
    if export.parser is ParserName.MARKDOWN:
        tokens = MarkdownIt().parse(export.markdown)
        for index, token in enumerate(tokens[:-1]):
            if token.type == "heading_open" and token.tag == "h1":
                return tokens[index + 1].content
        return Path(original.filename).stem
    match = _HEADING.search(export.markdown)
    return match.group(1).strip() if match else Path(original.filename).stem


def _ensure_h1(markdown: str, title: str) -> str:
    body = markdown.strip()
    if _HEADING.search(body):
        return body + "\n"
    return f"# {title}\n\n{body}\n"


def _copy_assets(
    vault: Path,
    slug: str,
    export: ParserExport,
    *,
    publish: bool = True,
) -> str:
    mapping: dict[str, str] = {}
    for normalized, data in sorted(referenced_assets(export.markdown, export.assets).items()):
        target_relative = f"sources/assets/{slug}/{normalized}"
        target = resolve_bundle_path(vault, target_relative)
        if target.exists() and target.read_bytes() != data:
            # Never change assets still referenced by the previous authority text.
            digest = hashlib.sha256(data).hexdigest()
            target_relative = f"sources/assets/{slug}/versions/{digest}/{normalized}"
            target = resolve_bundle_path(vault, target_relative)
        if not target.exists() and publish:
            atomic_write_bytes(target, data, create_only=True)
        elif target.exists() and target.read_bytes() != data:
            raise FileWriteConflict(f"Source asset changed: {target}")
        mapping[normalized] = f"/{target_relative}"

    return rewrite_asset_links(export.markdown, mapping)


def _source_entry(relative: str) -> list[dict[str, str]]:
    return [{"resource": f"/{relative}"}]


def _purpose(intent: ImportIntent) -> str:
    return {
        ImportIntent.LEARN: "study",
        ImportIntent.COURSE: "study",
        ImportIntent.WIKI: "wiki",
        ImportIntent.SOURCE: "reference",
        ImportIntent.LATER: "undecided",
    }[intent]


def _route_draft(
    vault: Path,
    request: ImportRequest,
    *,
    slug: str,
) -> Path | None:
    if request.intent is ImportIntent.SOURCE:
        return None
    if request.intent is ImportIntent.LATER:
        return None
    contextual_slug = f"{slug}-{slugify(request.project)}" if request.project is not None else slug
    if request.intent is ImportIntent.WIKI:
        path = vault / "knowledge" / "wiki" / f"{contextual_slug}.md"
    elif request.intent is ImportIntent.COURSE or request.course:
        if not request.course:
            raise ValueError("--course is required for course intent")
        path = vault / "learning" / "courses" / request.course / "guides" / f"{contextual_slug}.md"
    else:
        path = vault / "learning" / "guides" / f"{contextual_slug}.md"
    return path


def publish_import(
    vault: Path,
    request: ImportRequest,
    original: OriginalRecord,
    export: ParserExport,
    *,
    replace_existing: bool = False,
    expected_text_sha256: str | None = None,
) -> PublishedImport:
    with SourcePublisher(vault).transaction():
        return _publish_import_locked(
            vault, request, original, export,
            replace_existing=replace_existing, expected_text_sha256=expected_text_sha256,
        )


def publish_original(vault: Path, request: ImportRequest, original: OriginalRecord) -> Path:
    """Register an original without fabricating text or a conversion operation."""
    publisher = SourcePublisher(vault)
    with publisher.transaction():
        existing = publisher.find_by_sha256(original.sha256)
        if existing:
            source, document = existing
        else:
            title = Path(original.filename).stem
            slug = f"{slugify(title)}-{original.sha256[:10]}"
            source = vault / "sources" / "records" / "documents" / f"{slug}.md"
            document = OkfDocument({
                "type": "Source", "title": title,
                "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "resource": original.resource, "sha256": original.sha256,
                "kind": original.extension.lstrip("."), "ingested_via": FILE_IMPORT,
            }, f"# {title}\n\n- 原件："
               f"[[{original.resource.removeprefix('/')}|{original.filename}]]\n")
        publisher.resolve_use(
            document, purpose=_purpose(request.intent),
            course=request.course, project=request.project,
        )
        return publisher.publish_record(source, document)


def _publish_import_locked(
    vault: Path,
    request: ImportRequest,
    original: OriginalRecord,
    export: ParserExport,
    *,
    replace_existing: bool,
    expected_text_sha256: str | None,
) -> PublishedImport:
    vault = vault.resolve()
    publisher = SourcePublisher(vault)
    title = _title(export, original)
    slug = f"{slugify(Path(original.filename).stem)}-{original.sha256[:10]}"
    existing = publisher.find_by_sha256(original.sha256)
    if existing is None:
        source_relative = f"sources/records/documents/{slug}.md"
        text_relative = f"sources/text/documents/{slug}.md"
        source = vault / source_relative
        source_text = vault / text_relative
        source_document = OkfDocument({}, "")
        text_document = OkfDocument({}, "")
    else:
        source, source_document = existing
        if "text" in source_document.frontmatter:
            source_text, text_document = publisher.resolve_text(source_document)
        else:
            source_text = vault / "sources" / "text" / "documents" / source.name
            text_document = OkfDocument({}, "")
        source_relative = source.relative_to(vault).as_posix()
        text_relative = source_text.relative_to(vault).as_posix()
        slug = source.stem
        if not replace_existing and "text" in source_document.frontmatter:
            publisher.resolve_use(
                source_document, purpose=_purpose(request.intent),
                course=request.course, project=request.project,
            )
            publisher.publish_pair(source, source_text, source_document, text_document)
            return PublishedImport(
                source, source_text, _route_draft(vault, request, slug=slug), None, True,
            )
    original_only = existing is not None and "text" not in source_document.frontmatter
    markdown = _copy_assets(vault, slug, export, publish=False)
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    source_document.frontmatter.update(
        {
            "type": "Source",
            "text": f"/{text_relative}",
            "sha256": original.sha256,
        }
    )
    source_document.frontmatter.setdefault("title", title)
    source_document.frontmatter.setdefault("resource", original.resource)
    source_document.frontmatter.setdefault("kind", original.extension.lstrip("."))
    source_document.frontmatter.setdefault("ingested_via", FILE_IMPORT)
    source_document.frontmatter.setdefault("created_at", now)
    publisher.resolve_use(
        source_document,
        purpose=_purpose(request.intent),
        course=request.course,
        project=request.project,
    )
    if not source_document.body.strip():
        source_document.body = (
            f"# {title}\n\n"
            f"- 转换正文：[{text_relative}](/{text_relative})\n"
            f"- 原件：[[{original.resource.removeprefix('/')}|{original.filename}]]\n"
        )
    elif original_only:
        source_document.body = source_document.body.rstrip() + (
            f"\n\n- 转换正文：[{text_relative}](/{text_relative})\n"
        )
    text_fields = text_document.frontmatter
    text_fields.update(
        {
            "type": "Source Text",
            "parser": export.parser.value,
            "parser_version": export.parser_version,
            "sources": _source_entry(source_relative),
        }
    )
    text_fields.setdefault("title", f"{title} - 完整正文")
    text_fields.setdefault("created_at", now)
    if export.degraded_from is not None:
        text_fields["fallback_from"] = export.degraded_from.value
    else:
        text_fields.pop("fallback_from", None)
    # Body links describe durable dependencies; the complete parser inventory lives in State.
    text_fields.pop("assets", None)
    text_title = text_fields.get("title")
    native_body = markdown
    if export.parser is ParserName.MARKDOWN and not any(
        token.type == "heading_open" and token.tag == "h1"
        for token in MarkdownIt().parse(markdown)
    ):
        native_body = f"# {title}\n\n{markdown}"
    text_document.body = native_body if export.parser is ParserName.MARKDOWN else _ensure_h1(
        markdown, text_title if isinstance(text_title, str) and text_title.strip() else title,
    )
    text_sha256 = hashlib.sha256(
        render_document(text_fields, text_document.body).encode("utf-8"),
    ).hexdigest()
    if existing is not None and source_text.is_file() and file_sha256(source_text) not in {
        expected_text_sha256, text_sha256,
    }:
        # The candidate hash also permits recovery after publication succeeded
        # but the conversion receipt was not persisted before shutdown.
        raise FileWriteConflict(
            "Source Text has human changes or no publication baseline; preserved the note. "
            "The new conversion is available in the runtime export directory."
        )
    published_markdown = _copy_assets(vault, slug, export)
    if published_markdown != markdown:
        raise FileWriteConflict("Source assets changed during publication; retry the import")
    publisher.publish_pair(
        source,
        source_text,
        source_document,
        text_document,
    )
    draft = _route_draft(
        vault,
        request,
        slug=slug,
    )
    return PublishedImport(
        source, source_text, draft,
        text_sha256,
    )


def route_existing_import(
    vault: Path,
    source: Path,
    *,
    intent: ImportIntent,
    course: str | None = None,
    project: str | None = None,
    require_text: bool = False,
) -> tuple[Path, Path | None, Path | None]:
    vault = vault.resolve()
    source = source.resolve()
    request = ImportRequest(
        source=source,
        intent=intent,
        course=course,
        project=project,
    )
    draft = _route_draft(
        vault,
        request,
        slug=source.stem,
    )
    publisher = SourcePublisher(vault)
    with publisher.transaction():
        document = publisher.read_record(source)
        if "text" not in document.frontmatter:
            if require_text:
                raise ValueError("这份资料仅保存了原件，请先转换正文再生成笔记")
            publisher.resolve_use(
                document, purpose=_purpose(intent), course=course, project=project,
            )
            publisher.publish_record(source, document)
            return source, None, None
    pair = publisher.update_use(
        source,
        purpose=_purpose(intent),
        course=course,
        project=project,
    )
    return pair.source, pair.source_text, draft
