import { isMarkdownDocument, MAX_DOCUMENT_BYTES, type ImportFile } from "./drop.js";

export function inputRelativePath(value: string): string {
  const normalized = value.replace(/\\/gu, "/");
  if (normalized.startsWith("/") || normalized.split("/").some(part =>
    !part || part === "." || part === ".." || /[<>:"|?*\u0000-\u001f]/u.test(part)
    || /[. ]$/u.test(part) || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/iu.test(part))) {
    throw new Error(`文件相对路径无效：${value}`);
  }
  return normalized;
}

async function targets(markdown: string): Promise<{ target: string; wiki: boolean }[]> {
  const [{ unified }, { default: remarkParse }, { default: wikilinks }, { visit }] = await Promise.all([
    import("unified"), import("remark-parse"),
    import("@flowershow/remark-wiki-link"), import("unist-util-visit"),
  ]);
  const parser = unified().use(remarkParse).use(wikilinks, { format: "regular" });
  const result: { target: string; wiki: boolean }[] = [];
  const tree = parser.parse(markdown);
  const definitions = new Map<string, string>();
  visit(tree, "definition", node => { definitions.set(node.identifier, node.url); });
  visit(tree, node => {
    const item = node as { type: string; url?: string; value?: string; identifier?: string };
    if (item.type === "wikiLink" || item.type === "embed") {
      if (item.value) result.push({ target: item.value, wiki: true });
    } else if (item.type === "link" || item.type === "image") {
      if (item.url) result.push({ target: item.url, wiki: false });
    } else if (item.type === "linkReference" || item.type === "imageReference") {
      const target = definitions.get(item.identifier ?? "");
      if (target) result.push({ target, wiki: false });
    } else if (item.type === "html" && item.value) {
      const template = document.createElement("template");
      template.innerHTML = item.value;
      for (const element of template.content.querySelectorAll("img[src],a[href]")) {
        const target = element.getAttribute("src") ?? element.getAttribute("href");
        if (target) result.push({ target, wiki: false });
      }
    }
  });
  return result;
}

export async function batchAttachments(files: readonly ImportFile[]): Promise<Map<ImportFile, ImportFile[]>> {
  const paths = new Map<string, ImportFile>();
  for (const item of files) {
    const path = inputRelativePath(item.relativePath);
    if (paths.has(path.toLowerCase())) throw new Error(`文件相对路径重复：${path}`);
    paths.set(path.toLowerCase(), item);
  }
  const result = new Map<ImportFile, ImportFile[]>();
  for (const item of files.filter(entry => isMarkdownDocument(entry.file)
    && entry.file.size > 0 && entry.file.size <= MAX_DOCUMENT_BYTES)) {
    const selected = new Set<ImportFile>(item.attachments ?? []);
    const base = new URL(inputRelativePath(item.relativePath).split("/").map(encodeURIComponent).join("/"), "https://input.invalid/");
    for (const { target, wiki } of await targets(await item.file.text())) {
      let url: URL;
      let relative: string;
      try {
        url = new URL(target, base);
        relative = decodeURIComponent(url.pathname.slice(1)).toLowerCase();
      } catch { continue; }
      if (url.origin !== base.origin) continue;
      const direct = paths.get(relative) ?? paths.get(relative + ".md");
      const name = relative.split("/").at(-1)!;
      const matches = direct ? [direct] : wiki ? [...paths.values()].filter(entry =>
        [entry.file.name.toLowerCase(), entry.file.name.toLowerCase().replace(/\.md$/u, "")]
          .includes(name)) : [];
      if (matches.length === 1 && matches[0] !== item) selected.add(matches[0]!);
    }
    result.set(item, [...selected]);
  }
  return result;
}
