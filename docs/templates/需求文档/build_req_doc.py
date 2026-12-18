"""把需求文档源 HTML 里的本地图片压成 webp 内嵌，输出单文件 HTML（无外链）。

用法：python build_req_doc.py 源.html 输出.html [--max 720] [--q 80]

- 源里写 <img src="本地路径">（相对源文件目录或绝对路径），data:/http 开头的不动。
- 同一路径只嵌一次，用 data-k 引用，由页尾脚本统一填 src（样式同双旦 UI 需求样板）。
- 图片宽或高超过 --max 时等比缩小；带透明通道的保持透明。
- 同一个 <figure> 里的 {size} 替换成该图原始像素“宽x高”；表格行里的 {size} 取本行第一张图。
- 找不到的图片会列出来并以退出码 1 结束，不会静默跳过。
"""
import argparse
import base64
import io
import os
import re
import sys

from PIL import Image

IMG_RE = re.compile(r'<img\b([^>]*?)\bsrc="([^"]+)"([^>]*)>', re.I)


def encode(path, max_side, quality):
    im = Image.open(path)
    w, h = im.size
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA" if "A" in im.getbands() or im.mode == "P" else "RGB")
    scale = min(1.0, max_side / max(w, h))
    if scale < 1:
        im = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=6)
    return (w, h), "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--max", type=int, default=720)
    ap.add_argument("--q", type=int, default=80)
    a = ap.parse_args()

    base = os.path.dirname(os.path.abspath(a.src))
    html = open(a.src, encoding="utf-8").read()
    keys, data, sizes, missing = {}, {}, {}, []

    def repl(m):
        pre, src, post = m.group(1), m.group(2), m.group(3)
        if src.startswith(("data:", "http:", "https:")):
            return m.group(0)
        p = src if os.path.isabs(src) else os.path.join(base, src)
        p = os.path.normpath(p)
        if p not in keys:
            if not os.path.isfile(p):
                missing.append(src)
                return m.group(0)
            k = "i%d" % len(keys)
            keys[p] = k
            sizes[k], data[k] = encode(p, a.max, a.q)
        k = keys[p]
        return '<img%s data-k="%s" data-size="%dx%d"%s>' % (pre, k, *sizes[k], post)

    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)  # 注释里的示例不处理
    html = IMG_RE.sub(repl, html)
    if missing:
        print("找不到这些图片：", *missing, sep="\n  ")
        sys.exit(1)

    # {size}：先在 figure 内替换，再在表格行内替换
    def fill(block):
        m = re.search(r'data-size="(\d+x\d+)"', block)
        return block.replace("{size}", m.group(1)) if m else block

    html = re.sub(r"<figure\b.*?</figure>", lambda m: fill(m.group(0)), html, flags=re.S)
    html = re.sub(r"<tr\b.*?</tr>", lambda m: fill(m.group(0)), html, flags=re.S)
    html = html.replace("{size}", "—")
    html = re.sub(r'\sdata-size="\d+x\d+"', "", html)

    js = "const I=%s;\ndocument.querySelectorAll('img[data-k]').forEach(e=>{e.src=I[e.dataset.k]});" % (
        "{" + ",".join('"%s":"%s"' % (k, v) for k, v in data.items()) + "}"
    )
    if "/*__IMAGES__*/" in html:
        html = html.replace("/*__IMAGES__*/", js)
    else:
        html = html.replace("</body>", "<script>%s</script></body>" % js)

    open(a.out, "w", encoding="utf-8").write(html)
    print("已生成 %s：%d 张图，%.1f KB" % (a.out, len(data), os.path.getsize(a.out) / 1024))


if __name__ == "__main__":
    main()
