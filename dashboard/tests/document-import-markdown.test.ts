import type { App } from "obsidian";
import { JSDOM } from "jsdom";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import { batchAttachments } from "../src/imports/batch-files.js";
import { DocumentImportModal } from "../src/plugin/document-import-modal.js";
import { TestElement } from "./obsidian-runtime.js";

beforeAll(() => vi.stubGlobal("document", new JSDOM().window.document));
afterAll(() => vi.unstubAllGlobals());

describe("Markdown batch import", () => {
  it("shows companions restored with an existing original", async () => {
    const image = { file: new File(["<svg/>"], "figure.svg"), relativePath: "images/figure.svg" };
    const note = { file: new File(["![图](images/figure.svg)"], "note.md"),
      relativePath: "note.md", attachments: [image] };
    const save = vi.fn(async () => ({ saved_path: "note.md", request_path: "request.md", request_id: "id" }));
    const persist = vi.fn();
    const modal = new DocumentImportModal({} as App, [note], {}, "context", save,
      undefined, undefined, true, "convert", false, false, "learn", undefined, persist);
    modal.open();
    const content = modal.contentEl as unknown as TestElement;
    await vi.waitFor(() => expect(content.descendants().some(item =>
      item.tagName === "li" && item.textContent.includes("关联附件 · images/figure.svg"))).toBe(true));
    await vi.waitFor(() => expect(content.descendants().find(item => item.tagName === "button"
      && item.textContent === "保存并转换正文")!.disabled).toBe(false));
    const companion = content.descendants().find(item => item.tagName === "li"
      && item.textContent.includes("关联附件 · images/figure.svg"))!;
    companion.children.find(item => item.tagName === "button")!.click();
    modal.close();
    expect(persist).toHaveBeenLastCalledWith(expect.objectContaining({
      files: [expect.objectContaining({ relativePath: "note.md" })],
    }));
  });
  it("resolves selected relative, reference-style, Wiki and HTML dependencies", async () => {
    const note = { file: new File([
      "# 正文\n![图][figure]\n\n[figure]: ../images/图%20一.png\n\n"
      + "![[图 一.png|图片]]\n[next](next.md#位置)\n<img src='../images/图%20一.png'>\n"
      + "`![示例](ignored.png)`\n![外链](https://example.com/external.png)",
    ], "note.md"), relativePath: "notes/note.md" };
    const image = { file: new File(["image"], "图 一.png"), relativePath: "images/图 一.png" };
    const next = { file: new File(["# 下一节"], "next.md"), relativePath: "notes/next.md" };
    const ignored = { file: new File(["image"], "ignored.png"), relativePath: "notes/ignored.png" };
    const related = await batchAttachments([note, image, next, ignored]);
    expect(related.get(note)).toEqual([image, next]);
    expect(related.get(next)).toEqual([]);
  });

  it("preserves ambiguous Wiki dependencies for Engine diagnostics", async () => {
    const note = { file: new File(["![[图.png]]"], "note.md"), relativePath: "note.md" };
    const first = { file: new File(["a"], "图.png"), relativePath: "a/图.png" };
    const second = { file: new File(["b"], "图.png"), relativePath: "b/图.png" };
    expect((await batchAttachments([note, first, second])).get(note)).toEqual([]);
  });

  it("imports Markdown with attachments while converters are unavailable", async () => {
    const note = { file: new File(["![图](images/figure.svg)\n"], "note.MD"), relativePath: "note.MD" };
    const image = { file: new File(["<svg/>"], "figure.svg"), relativePath: "images/figure.svg" };
    const load = vi.fn(async () => { throw new Error("Engine offline"); });
    const save = vi.fn(async () => ({ saved_path: "note.MD", request_path: "request.md", request_id: "id" }));
    const modal = new DocumentImportModal({} as App, [note, image], {}, "command", save, load,
      undefined, true, "convert");
    modal.open();
    const content = modal.contentEl as unknown as TestElement;
    await vi.waitFor(() => {
      const submit = content.descendants().find(item => item.tagName === "button" && item.textContent === "保存并转换正文")!;
      expect(submit.disabled).toBe(false);
    });
    expect(load).not.toHaveBeenCalled();
    expect(content.descendants().some(item => item.textContent === "转换方式")).toBe(false);
    expect(content.descendants().some(item => item.textContent.includes("关联附件"))).toBe(true);
    content.descendants().find(item => item.tagName === "button" && item.textContent === "保存并转换正文")!.click();
    await vi.waitFor(() => expect(save).toHaveBeenCalledOnce());
    expect(save).toHaveBeenCalledWith(note.file, expect.objectContaining({
      method: "auto", relativePath: "note.MD", attachments: [image],
    }));
  });
});
