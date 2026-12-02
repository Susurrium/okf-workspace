from __future__ import annotations

import posixpath
import re
import shutil
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import cast

from okf_workspace.okf.paths import resolve_bundle_path, slugify
from okf_workspace.sources import SourcePublisher

from .archive_paths import contained_output_path, safe_relative_path
from .asset_links import asset_links, rewrite_asset_links
from .models import ImportAttachment, ImportRequest, ParserExport
from .originals import VaultOriginalStore, sha256_file

MAX_INPUT_BYTES = 64 * 1024 * 1024


def attachment_fields(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise ValueError("附件清单必须是列表")
    result: list[dict[str, object]] = []
    for raw in cast(list[object], value):
        if not isinstance(raw, Mapping):
            raise ValueError("附件条目必须包含相对路径、原件路径和校验信息")
        item = cast(Mapping[str, object], raw)
        relative, file, digest, size = (
            item.get("relative_path"), item.get("file"),
            item.get("file_sha256"), item.get("size_bytes"),
        )
        if not isinstance(relative, str) or not isinstance(file, str):
            raise ValueError("附件缺少相对路径或原件路径")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("附件 SHA-256 无效")
        if type(size) is not int or not 0 < size <= MAX_INPUT_BYTES:
            raise ValueError("单个附件必须大于 0 且不超过 64 MiB")
        result.append({
            "relative_path": safe_relative_path(relative).as_posix(),
            "file": file, "file_sha256": digest, "size_bytes": size,
        })
    return result


def resolve_attachments(vault: Path, value: object) -> tuple[ImportAttachment, ...]:
    result: list[ImportAttachment] = []
    for item in attachment_fields(value):
        digest = str(item["file_sha256"])
        source = resolve_bundle_path(vault, str(item["file"]).removeprefix("/"))
        if source.parent != (vault / "sources" / "originals" / digest).resolve():
            raise ValueError("附件必须位于声明的原件目录")
        if (not source.is_file() or source.stat().st_size != item["size_bytes"]
                or sha256_file(source) != digest):
            raise FileNotFoundError("附件尚未同步完整")
        result.append(ImportAttachment(
            str(item["relative_path"]), source, digest, int(str(item["size_bytes"])),
        ))
    return tuple(result)


def freeze_inputs(request: ImportRequest, store: VaultOriginalStore) -> ImportRequest:
    relative = safe_relative_path(
        request.relative_path or request.source_filename or request.source.name,
    )
    attachments: list[ImportAttachment] = []
    seen = {relative.as_posix().casefold()}
    for item in request.attachments:
        path = safe_relative_path(item.relative_path).as_posix()
        if path.casefold() in seen:
            raise ValueError(f"导入文件的相对路径重复：{path}")
        seen.add(path.casefold())
        if not 0 < item.source.stat().st_size <= MAX_INPUT_BYTES:
            raise ValueError(f"附件大小无效：{path}")
        if item.sha256 is not None and sha256_file(item.source) != item.sha256:
            raise ValueError(f"附件内容与校验值不符：{path}")
        if item.size_bytes is not None and item.source.stat().st_size != item.size_bytes:
            raise ValueError(f"附件长度与申请不符：{path}")
        original = store.ingest(
            item.source, filename=PurePosixPath(path).name, attachment=True,
        )
        attachments.append(ImportAttachment(
            path, original.stored_path, original.sha256, original.size_bytes,
        ))
    return replace(request, relative_path=relative.as_posix(), attachments=tuple(attachments))


def stage_inputs(request: ImportRequest, original: Path, root: Path) -> Path:
    target = contained_output_path(root, request.relative_path or original.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(original, target)
    for item in request.attachments:
        attachment = contained_output_path(root, item.relative_path)
        attachment.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(item.source, attachment)
    return target


def bind_markdown_attachments(
    vault: Path, request: ImportRequest, export: ParserExport,
) -> ParserExport:
    files = {item.relative_path: item.source for item in request.attachments}
    digests = {
        item.relative_path: item.sha256 or sha256_file(item.source) for item in request.attachments
    }
    source_digest = sha256_file(request.source)
    input_path = request.relative_path or request.source_filename or request.source.name
    files[input_path] = request.source
    digests[input_path] = source_digest
    names = {name.casefold(): name for name in files}
    parent = posixpath.dirname(
        request.relative_path or request.source_filename or request.source.name,
    )
    mapping: dict[str, str] = {}
    assets = dict(export.assets)
    warnings = list(export.warnings)
    publisher = SourcePublisher(vault)
    for link in asset_links(export.markdown):
        path = link.path
        if path is None:
            continue
        if link.target.startswith("/") and (vault / path).is_file():
            continue
        relative = path if link.target.startswith("/") else posixpath.normpath(
            posixpath.join(parent, path),
        )
        matches = [names[relative.casefold()]] if relative.casefold() in names else []
        if link.wiki and not matches:
            matches = [
                name for name in files
                if name.casefold() == relative.casefold() + ".md"
                or PurePosixPath(name).name.casefold() in {path.casefold(), path.casefold() + ".md"}
            ]
        if len(matches) != 1:
            warnings.append(f"本地引用{'存在歧义' if matches else '缺少文件'}：{link.target}")
            continue
        source = files[matches[0]]
        digest = digests[matches[0]]
        if source.suffix.casefold() == ".md":
            existing = publisher.find_by_sha256(digest)
            if existing is not None and "text" in existing[1].frontmatter:
                text, _ = publisher.resolve_text(existing[1])
                target = "/" + text.relative_to(vault).as_posix()
            elif existing is not None:
                target = f"/sources/text/documents/{existing[0].name}"
            else:
                name = PurePosixPath(matches[0]).stem
                if digest == source_digest:
                    name = Path(request.source_filename or request.source.name).stem
                slug = f"{slugify(name)}-{digest[:10]}"
                target = f"/sources/text/documents/{slug}.md"
        else:
            target = f"files/{digest}/{source.name}"
            if target not in assets:
                assets[target] = source.read_bytes()
        mapping[path] = target
    return replace(export, markdown=rewrite_asset_links(export.markdown, mapping),
                   assets=assets, warnings=tuple(dict.fromkeys(warnings)))
