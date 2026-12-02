from __future__ import annotations

from pathlib import Path

from markdown_it import MarkdownIt
from mdit_py_plugins.front_matter import front_matter_plugin

from .models import ParserExport, ParserName


class MarkdownClient:
    parser = ParserName.MARKDOWN

    def convert(
        self, source: Path, working_directory: Path, *, timeout_seconds: float = 900.0,
    ) -> ParserExport:
        text = source.read_bytes().decode("utf-8-sig")
        tokens = MarkdownIt().use(front_matter_plugin).parse(text)
        frontmatter = next((token for token in tokens if token.type == "front_matter"), None)
        if frontmatter is not None and frontmatter.map is not None:
            lines = text.splitlines(keepends=True)
            start, end = frontmatter.map
            original = "".join(lines[start:end])
            fence = "~~~"
            while fence in original:
                fence += "~"
            original = original.rstrip("\r\n")
            text = f"{fence}yaml\n{original}\n{fence}\n" + "".join(lines[end:])
        return ParserExport(text, {}, ParserName.MARKDOWN, "1")
