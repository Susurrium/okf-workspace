from __future__ import annotations

import argparse
import hashlib
import html
import json
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).with_name("archify")
OUTPUT = ROOT / "docs/architecture/visualizations"


class SectionSpec(NamedTuple):
    id: str
    group: str
    label: str
    summary: str
    doc_anchor: str
    related: tuple[tuple[str, str], ...]


SECTION_SPECS: tuple[SectionSpec, ...] = (
    SectionSpec(
        id="system",
        group="macro",
        label="系统全景",
        summary="总览多入口、Obsidian/Engine 进程边界、Vault 同步域与本机非同步 State 的信任划分。",
        doc_anchor="system-overview",
        related=(
            ("components", "深入：组件与模块 →"),
            ("information", "深入：信息流与契约 →"),
            ("deployment", "查看：部署与灾备 →"),
        ),
    ),
    SectionSpec(
        id="components",
        group="macro",
        label="组件与模块",
        summary="展示 Dashboard（Apex+Tasks）、Claudian 隔离层与 Engine 全模块（含 Sources 与 Retrieval 底座）的职责边界。",
        doc_anchor="module-boundaries",
        related=(
            ("system", "回看：系统全景"),
            ("information", "下游：信息流与契约 →"),
            ("ai-bridge", "聚焦：AI 交接时序 →"),
        ),
    ),
    SectionSpec(
        id="information",
        group="macro",
        label="信息流与契约",
        summary="追踪笔记、Capture、原件与 Feed 如何经人工决策落入 Vault 长期内容、State 运行态及检索回读。",
        doc_anchor="data-ownership",
        related=(
            ("intake", "聚焦：文件导入与转换 →"),
            ("feeds", "聚焦：订阅与源管理 →"),
            ("semantic-lifecycle", "聚焦：语义状态机 →"),
        ),
    ),
    SectionSpec(
        id="intake",
        group="focus",
        label="文件导入",
        summary="展开跨端原件归档、v5 申请同步核验、5 路格式转换、QC 门禁重试与 State/Vault 双持久化回执。",
        doc_anchor="文件导入与多引擎转换",
        related=(
            ("information", "上游：信息流与契约"),
            ("semantic-lifecycle", "后续：语义状态机 →"),
            ("deployment", "关联：外部解析部署 →"),
        ),
    ),
    SectionSpec(
        id="feeds",
        group="focus",
        label="订阅管理",
        summary="刻画双 forced-command SSH 安全边界、四流与独立游标路由、惰性 Digest 及五态人工决策。",
        doc_anchor="订阅读取保留与源管理",
        related=(
            ("information", "上游：信息流与契约"),
            ("semantic-lifecycle", "后续：语义状态机 →"),
            ("deployment", "关联：计划任务与部署 →"),
        ),
    ),
    SectionSpec(
        id="ai-bridge",
        group="focus",
        label="AI 交接",
        summary="对比 Dashboard 经 okfBridge v1 固定交接 Codex 的审批时序，以及 Engine 显式 AI 接口的受控写区保护。",
        doc_anchor="claudian-接入",
        related=(
            ("components", "底座：组件隔离边界"),
            ("semantic-lifecycle", "对比：后台语义状态机 →"),
        ),
    ),
    SectionSpec(
        id="semantic-lifecycle",
        group="focus",
        label="语义状态机",
        summary="呈现后台语义任务的真实阶段、子进程超时、发布前取消门禁、孤立恢复与失败重试回路。",
        doc_anchor="后台语义任务状态机",
        related=(
            ("ai-bridge", "对比：AI 交互与显式接口"),
            ("intake", "触发源：文件导入"),
            ("feeds", "触发源：订阅决策"),
        ),
    ),
    SectionSpec(
        id="deployment",
        group="focus",
        label="部署灾备",
        summary="说明 OKF/OKF-Test 双环境强隔离、宿主进程管道、LiveSync、外部解析服务与三层灾备恢复。",
        doc_anchor="部署多端同步与双环境隔离",
        related=(
            ("system", "回看：系统全景"),
            ("intake", "关联：外部解析服务"),
            ("feeds", "关联：计划任务与 SSH"),
        ),
    ),
)

SECTIONS: dict[str, str] = {spec.id: spec.label for spec in SECTION_SPECS}
GATES = {name: "pass" for name in ("validate", "deliver", "check", "browser-check")}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_object(content: bytes, path: Path) -> dict:
    value = json.loads(content)
    if not isinstance(value, dict):
        raise TypeError(f"Expected an object in {path}")
    return value


def read_json(path: Path) -> dict:
    return json_object(path.read_bytes(), path)


def validate_section_links(specs: tuple[SectionSpec, ...] = SECTION_SPECS) -> None:
    known = {spec.id for spec in specs}
    for spec in specs:
        for target_id, _ in spec.related:
            if target_id not in known:
                raise ValueError(f"Unknown related diagram {target_id!r} in section {spec.id!r}")


def viewer(source: Path) -> bytes:
    validate_section_links(SECTION_SPECS)
    links: list[str] = []
    macro_specs = [spec for spec in SECTION_SPECS if spec.group == "macro"]
    focus_specs = [spec for spec in SECTION_SPECS if spec.group == "focus"]

    def append_group(title: str, items: list[SectionSpec]) -> None:
        links.append(f'      <span class="nav-group">{html.escape(title)}</span>')
        for spec in items:
            current = ' aria-current="page"' if spec.id == SECTION_SPECS[0].id else ""
            links.append(
                f'      <a href="{spec.id}.html" data-diagram="{spec.id}" '
                f'data-group="{spec.group}"{current}>{html.escape(spec.label)}</a>'
            )

    append_group("宏观", macro_specs)
    links.append('      <span class="nav-sep" aria-hidden="true"></span>')
    append_group("聚焦", focus_specs)

    total = len(SECTION_SPECS)
    meta_payload: dict[str, dict[str, object]] = {}
    for idx, spec in enumerate(SECTION_SPECS):
        meta_payload[spec.id] = {
            "group": spec.group,
            "index": idx + 1,
            "total": total,
            "label": spec.label,
            "summary": spec.summary,
            "docAnchor": spec.doc_anchor,
            "related": [[target, label] for target, label in spec.related],
            "prev": SECTION_SPECS[idx - 1].id if idx > 0 else None,
            "next": SECTION_SPECS[idx + 1].id if idx + 1 < total else None,
        }

    template = (source / "viewer.html").read_text(encoding="utf-8")
    if template.count("__DIAGRAM_LINKS__") != 1:
        raise ValueError("Viewer template must contain a single diagram navigation slot")
    if template.count("__DIAGRAM_META__") != 1:
        raise ValueError("Viewer template must contain a single diagram metadata slot")
    rendered = template.replace("__DIAGRAM_LINKS__", "\n".join(links)).replace(
        "__DIAGRAM_META__", json.dumps(meta_payload, ensure_ascii=False)
    )
    return rendered.encode("utf-8")


def diagram_marks(attributes: dict[str, str | None]) -> tuple[str | None, ...]:
    if "data-node-id" in attributes:
        names = ("data-node-id", "data-node-label", "data-node-sublabel")
    elif "data-edge-key" in attributes and "data-composition-points" in attributes:
        names = ("data-edge-key", "data-edge-from", "data-edge-to", "data-edge-label",
                 "data-composition-points")
    else:
        return ()
    return tuple(attributes.get(name) for name in names)


class DiagramHTML(HTMLParser):
    def __init__(self, content: bytes) -> None:
        super().__init__()
        self.marks: set[tuple[str | None, ...]] = set()
        self.feed(content.decode("utf-8"))
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        mark = diagram_marks(dict(attrs))
        if mark:
            self.marks.add(mark)


def verify_preview(preview: bytes, system: bytes) -> None:
    svg = ElementTree.fromstring(preview)
    marks = {mark for element in svg.iter() if (mark := diagram_marks(element.attrib))}
    if svg.tag != "{http://www.w3.org/2000/svg}svg" or not marks:
        raise ValueError("The overview preview must be an Archify SVG export")
    if marks != DiagramHTML(system).marks:
        raise ValueError("Export the currently rendered system diagram as overview.svg")


def verify_receipt(summary: dict, candidate: bytes, artifact: bytes, kind: str) -> None:
    if summary.get("type") != kind or summary.get("gates") != GATES or summary.get("status") != "pass":
        raise ValueError(f"Archify did not pass all gates for {kind}")
    for field, content in (("specification", candidate), ("artifact", artifact)):
        record = summary.get(field, {})
        if record.get("sha256") != digest(content) or record.get("bytes") != len(content):
            raise ValueError(f"Archify receipt does not match the current {field}")


def verify_sources(spec: dict, repo_root: Path, spec_name: str) -> None:
    collections = ("components", "nodes", "participants", "states", "entities", "types", "events", "spans")
    line_counts: dict[str, int] = {}
    for key in collections:
        items = spec.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            for ref in item.get("sources") or ():
                rel = ref["path"]
                target = repo_root / rel
                if not target.is_file():
                    raise ValueError(f"{spec_name}: missing source file {rel}")
                if rel not in line_counts:
                    line_counts[rel] = len(target.read_text(encoding="utf-8").splitlines())
                total_lines = line_counts[rel]
                start = ref.get("line")
                end = ref.get("end_line")
                if start is not None and (start < 1 or start > total_lines):
                    raise ValueError(f"{spec_name}: {rel}:{start} out of range (1..{total_lines})")
                if end is not None and (end < (start or 1) or end > total_lines):
                    raise ValueError(f"{spec_name}: {rel}:{start}-{end} out of range (1..{total_lines})")


def describe(source: Path, output: Path, preview: bytes, evidence: Path | None = None) -> dict:
    validate_section_links(SECTION_SPECS)
    diagrams = {}
    revisions = set()
    for name in SECTIONS:
        spec_path = source / f"{name}.json"
        candidate = spec_path.read_bytes()
        spec = json_object(candidate, spec_path)
        verify_sources(spec, ROOT, name)
        artifact = (output / f"{name}.html").read_bytes()
        if spec["meta"]["output"] != f"docs/architecture/visualizations/{name}.html":
            raise ValueError(f"Unexpected output path in {spec_path}")
        kind = spec["diagram_type"]
        if evidence is not None:
            receipt = read_json(evidence / name / f"{name}.finalize-summary.json")
            try:
                verify_receipt(receipt, candidate, artifact, kind)
            except ValueError as exc:
                raise ValueError(f"{name}: {exc}") from exc
        revisions.add(spec["meta"]["repository"]["revision"])
        diagrams[name] = {
            "type": kind,
            "candidate_sha256": digest(candidate),
            "html_sha256": digest(artifact),
        }
    if len(revisions) != 1:
        raise ValueError("Every architecture view must cite the same repository snapshot")
    verify_preview(preview, (output / "system.html").read_bytes())
    return {
        "schema": 1,
        "revision": revisions.pop(),
        "diagrams": diagrams,
        "viewer_sha256": digest(viewer(source)),
        "overview_svg_sha256": digest(preview),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="检查或装配 Archify 架构查看器")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="检查仓库内图源和产物")
    mode.add_argument("--publish", action="store_true", help="使用已通过 Archify 检查的图装配查看器")
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--overview-svg", type=Path)
    args = parser.parse_args()
    if args.publish != (args.evidence is not None and args.overview_svg is not None):
        parser.error("--publish requires --evidence and --overview-svg")
    if args.check and (args.evidence is not None or args.overview_svg is not None):
        parser.error("--check accepts no publication inputs")

    try:
        manifest = OUTPUT / "manifest.json"
        launcher = OUTPUT / "index.html"
        svg = OUTPUT / "overview.svg"
        preview = (args.overview_svg if args.publish else svg).read_bytes()
        index_html = viewer(SOURCE)
        description = describe(SOURCE, OUTPUT, preview, args.evidence)
        if args.check:
            if description != read_json(manifest) or index_html != launcher.read_bytes():
                raise ValueError("Architecture artifacts differ from their published manifest")
        else:
            launcher.write_bytes(index_html)
            svg.write_bytes(preview)
            manifest.write_text(
                json.dumps(description, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
    except (OSError, ValueError, TypeError, KeyError, ElementTree.ParseError) as exc:
        parser.exit(1, f"Architecture check failed: {exc}\n")
    print(f"Archify: {len(SECTIONS)} diagrams, {description['revision'][:8]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
