from __future__ import annotations

import argparse
import hashlib
import html
import json
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).with_name("archify")
OUTPUT = ROOT / "docs/architecture/visualizations"
SECTIONS = {
    "system": "系统总览",
    "writing": "直接写作与任务",
    "information": "信息流与复用",
    "intake": "文件导入",
    "feeds": "订阅与保留",
    "ai": "AI 执行",
    "modules": "模块与写入",
    "deployment": "部署与同步",
}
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


def viewer(source: Path) -> bytes:
    links = []
    for name, label in SECTIONS.items():
        current = ' aria-current="page"' if name == "system" else ""
        links.append(
            f'      <a href="{name}.html" data-diagram="{name}"{current}>{html.escape(label)}</a>'
        )
    template = (source / "viewer.html").read_text(encoding="utf-8")
    if template.count("__DIAGRAM_LINKS__") != 1:
        raise ValueError("Viewer template must contain a single diagram navigation slot")
    return template.replace("__DIAGRAM_LINKS__", "\n".join(links)).encode("utf-8")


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


def describe(source: Path, output: Path, preview: bytes, evidence: Path | None = None) -> dict:
    diagrams = {}
    revisions = set()
    for name in SECTIONS:
        spec_path = source / f"{name}.json"
        candidate = spec_path.read_bytes()
        spec = json_object(candidate, spec_path)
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
