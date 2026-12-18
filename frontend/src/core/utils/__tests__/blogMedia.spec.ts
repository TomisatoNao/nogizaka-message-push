import { describe, expect, it } from "vitest";
import {
  buildBlogImgMapper,
  collectResolvedBlogImages,
  renderStructuredBlogBlocks,
  rewriteTranslatedHtmlImages,
  sanitizeOriginalBlogHtml,
  type BlogContentBlock,
  type BlogMediaSource,
} from "@/core/utils/blogMedia";

describe("blogMedia utilities", () => {
  it("maps sparse numbered local images to original bottom slot in both original and translated modes", () => {
    const blog: BlogMediaSource = {
      images_json: JSON.stringify([
        "https://static.example.com/deco/01.gif",
        "https://static.example.com/deco/02.gif",
        "https://static.example.com/deco/03.gif",
        "https://static.example.com/deco/04.gif",
        "https://static.example.com/photo/05.jpg",
        "https://static.example.com/deco/06.gif",
      ]),
      image_paths_json: JSON.stringify(["data/blog_images/17804/05_hq.jpg"]),
    };

    const resolved = collectResolvedBlogImages(blog);
    expect(resolved).toEqual(["/api/archive/blog_media/17804/05_hq.jpg"]);

    const bodyHtml = [
      '<p>冒頭テキスト<img src="https://static.example.com/deco/01.gif"></p>',
      '<br><span style="color:#ff24aa">ピンクの行</span><img src="https://static.example.com/deco/02.gif">',
      '<p>途中の行<img src="https://static.example.com/deco/03.gif"></p>',
      '<p>後半テキスト<img src="https://static.example.com/deco/04.gif"></p>',
      '<p>末尾テキスト</p>',
      '<p><img src="https://static.example.com/photo/05.jpg"></p>',
      '<p>サイン<img src="https://static.example.com/deco/06.gif"></p>',
    ].join("");

    const mapper = buildBlogImgMapper(blog, resolved, 6);
    const originalHtml = sanitizeOriginalBlogHtml(bodyHtml, mapper);

    expect(originalHtml).toContain("<br>");
    expect(originalHtml).toContain('style="color:#ff24aa"');
    expect(originalHtml).toContain('class="blog-inline-emoji"');
    expect(originalHtml).toContain("/api/archive/blog_media/17804/05_hq.jpg");

    const bottomTextIdx = originalHtml.indexOf("末尾テキスト");
    const photoIdx = originalHtml.indexOf("/api/archive/blog_media/17804/05_hq.jpg");
    const firstEmojiIdx = originalHtml.indexOf("01.gif");
    expect(bottomTextIdx).toBeGreaterThan(-1);
    expect(photoIdx).toBeGreaterThan(bottomTextIdx);
    expect(firstEmojiIdx).toBeLessThan(bottomTextIdx);

    const blocks: BlogContentBlock[] = [
      { type: "text", jp: "冒頭テキスト", zh: "开头文本" },
      { type: "img", src: "https://static.example.com/deco/01.gif" },
      { type: "text", jp: "途中の行", zh: "中间行" },
      { type: "img", src: "https://static.example.com/deco/02.gif" },
      { type: "img", src: "https://static.example.com/deco/03.gif" },
      { type: "img", src: "https://static.example.com/deco/04.gif" },
      { type: "text", jp: "末尾テキスト", zh: "结尾文本" },
      { type: "img", src: "https://static.example.com/photo/05.jpg" },
      { type: "img", src: "https://static.example.com/deco/06.gif" },
    ];

    for (const mode of ["ja-zh", "zh-ja", "zh-only"] as const) {
      const m = buildBlogImgMapper(blog, resolved, 6);
      const rendered = renderStructuredBlogBlocks(blocks, mode, m, false);
      const pIdx = rendered.indexOf("/api/archive/blog_media/17804/05_hq.jpg");
      const endMarker = mode === "ja-zh" ? "结尾文本" : mode === "zh-ja" ? "末尾テキスト" : "结尾文本";
      expect(pIdx).toBeGreaterThan(rendered.indexOf(endMarker));
      expect(rendered).toContain('class="blog-inline-emoji"');
    }
  });

  it("preserves div lines without extra breaks, unwraps image-only links, and marks gif emojis", () => {
    const emojiUrls = Array.from({ length: 9 }, (_, i) => `https://static.example.com/emoji/e${i + 1}.gif`);
    const photoUrls = [
      "data/blog_images/20001/01.jpeg",
      "data/blog_images/20001/02.jpeg",
    ];
    const blog: BlogMediaSource = {
      images_json: JSON.stringify([
        ...emojiUrls.slice(0, 5),
        "https://static.example.com/p/1.jpeg",
        ...emojiUrls.slice(5),
        "https://static.example.com/p/2.jpeg",
      ]),
      image_paths_json: JSON.stringify([
        ...emojiUrls,
        ...photoUrls,
      ]),
    };

    const resolved = collectResolvedBlogImages(blog);
    const bodyHtml = [
      `<div>こんにちは<a href="http://deco.dead.example/item/1"><img src="${emojiUrls[0]}"></a></div>`,
      `<div>今日も<img src="${emojiUrls[1]}"><img src="${emojiUrls[2]}"></div>`,
      `<div><img src="${emojiUrls[3]}"><img src="${emojiUrls[4]}"></div>`,
      `<div><a href="http://photo.dead.example/view/1"><img src="https://static.example.com/p/1.jpeg"></a></div>`,
      `<div>続き<img src="${emojiUrls[5]}"><img src="${emojiUrls[6]}"></div>`,
      `<div>おやすみ<img src="${emojiUrls[7]}"><img src="${emojiUrls[8]}"></div>`,
      `<div><img src="https://static.example.com/p/2.jpeg"></div>`,
    ].join("");

    const mapper = buildBlogImgMapper(blog, resolved, 11);
    const sanitized = sanitizeOriginalBlogHtml(bodyHtml, mapper);

    expect(sanitized).toContain("<div>こんにちは");
    expect(sanitized).not.toContain("<br>");
    expect(sanitized).not.toContain("deco.dead.example");
    expect(sanitized).not.toContain("photo.dead.example");
    expect(sanitized.match(/class="blog-inline-emoji"/g)?.length).toBe(9);
    expect(sanitized).toContain("/api/archive/blog_media/20001/01.jpeg");
    expect(sanitized).toContain("/api/archive/blog_media/20001/02.jpeg");

    const fallbackMapper = buildBlogImgMapper(blog, resolved, 11);
    const rewritten = rewriteTranslatedHtmlImages(bodyHtml, fallbackMapper);
    expect(rewritten).not.toContain("deco.dead.example");
    expect(rewritten.match(/class="blog-inline-emoji"/g)?.length).toBe(9);
  });

  it("does not duplicate bottom images when resolved_images falls back to CDN while image_paths_json is non-empty", () => {
    const cdnImgs = [
      "https://cdn.hinatazaka46.com/files/14/diary/official/member/moblog/202612/mobeR2FG1.jpg",
      "https://cdn.hinatazaka46.com/files/14/diary/official/member/moblog/202612/moboQu4Vf.jpg",
    ];
    const blog: BlogMediaSource = {
      images_json: JSON.stringify(cdnImgs),
      image_paths_json: JSON.stringify([
        "hinatazaka/大越 ひなの/話し足りない-20261208/01.jpg",
        "hinatazaka/大越 ひなの/話し足りない-20261208/02.jpg",
      ]),
      resolved_images: cdnImgs,
    };

    const resolved = collectResolvedBlogImages(blog);
    expect(resolved).toEqual(cdnImgs);

    const blocks: BlogContentBlock[] = [
      { type: "img", src: cdnImgs[0] },
      { type: "text", jp: "本文1", zh: "正文1" },
      { type: "img", src: cdnImgs[1] },
    ];
    const blockMapper = buildBlogImgMapper(blog, resolved, 2);
    const blockHtml = renderStructuredBlogBlocks(blocks, "ja-zh", blockMapper, false);
    expect(blockMapper.getUnplacedImgs()).toEqual([]);
    expect(blockHtml.match(/<img\b/gi)?.length).toBe(2);
    expect(blockHtml).toContain(cdnImgs[0]);
    expect(blockHtml).toContain(cdnImgs[1]);

    const origBody = `<p><img src="${cdnImgs[0]}"></p><p>本文1</p><p><img src="${cdnImgs[1]}"></p>`;
    const origMapper = buildBlogImgMapper(blog, resolved, 2);
    const sanitized = sanitizeOriginalBlogHtml(origBody, origMapper);
    expect(origMapper.getUnplacedImgs()).toEqual([]);
    expect(sanitized.match(/<img\b/gi)?.length).toBe(2);
  });

  it("treats Python urllib.parse.quote and JS encodeURIComponent paths as equivalent without duplicating", () => {
    const cdnImgs = ["https://cdn.example.test/pic1.jpg"];
    // Python quote() encodes '!' and '()' into %21, %28, %29, while JS encodeURIComponent leaves them unencoded
    const pyEncoded = "/api/archive/blog_media/hinatazaka/%E5%A4%A7%E8%B6%8A/%E3%81%8A%E3%81%AF%E3%82%88%E3%81%86%21%28test%29/01.jpg";
    const blog: BlogMediaSource = {
      images_json: JSON.stringify(cdnImgs),
      image_paths_json: JSON.stringify(["hinatazaka/大越/おはよう!(test)/01.jpg"]),
      resolved_images: [pyEncoded],
    };

    const resolved = collectResolvedBlogImages(blog);
    const mapper = buildBlogImgMapper(blog, resolved, 1);
    const blocks: BlogContentBlock[] = [
      { type: "text", jp: "おはよう", zh: "早安" },
      { type: "img", src: cdnImgs[0] },
    ];
    const rendered = renderStructuredBlogBlocks(blocks, "ja-zh", mapper, false);
    expect(mapper.getUnplacedImgs()).toEqual([]);
    expect(rendered.match(/<img\b/gi)?.length).toBe(1);
    expect(rendered).toContain(pyEncoded);
  });

  it("still returns genuinely unplaced images when body contains no inline img slots", () => {
    const blog: BlogMediaSource = {
      images_json: JSON.stringify(["https://cdn.example.test/1.jpg", "https://cdn.example.test/2.jpg"]),
      image_paths_json: JSON.stringify([]),
      resolved_images: ["https://cdn.example.test/1.jpg", "https://cdn.example.test/2.jpg"],
    };
    const resolved = collectResolvedBlogImages(blog);
    const mapper = buildBlogImgMapper(blog, resolved, 0);
    const sanitized = sanitizeOriginalBlogHtml("<p>纯文本博客</p>", mapper);
    expect(sanitized).toBe("<p>纯文本博客</p>");
    expect(mapper.getUnplacedImgs()).toEqual(resolved);
  });

  it("adds break-all to sanitized external links to prevent mobile horizontal overflow", () => {
    const mapper = buildBlogImgMapper({}, [], 0);
    const url = "https://www.hinatazaka46.com/s/official/page/5th_omotenashi?utm_source=very_long_param";
    const sanitized = sanitizeOriginalBlogHtml(`<p><a href="${url}">${url}</a></p>`, mapper);
    expect(sanitized).toContain('class="underline text-[var(--skin-accent)] break-all"');
    const rewritten = rewriteTranslatedHtmlImages(`<div><a href="${url}">${url}</a></div>`, mapper);
    expect(rewritten).toContain('class="underline text-[var(--skin-accent)] break-all"');
  });
});
