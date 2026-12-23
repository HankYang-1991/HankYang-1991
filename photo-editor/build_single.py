"""Bundle index.html, style.css and the scripts into one self-contained HTML file.

Usage:  python build_single.py [output.html] [--artifact]
  --artifact  the version published as a Claude artifact: safe-area padding for the
              Claude app and a search description, no install/offline tags.
"""
import pathlib
import re
import sys

here = pathlib.Path(__file__).parent
html = (here / "index.html").read_text(encoding="utf-8")
css = (here / "style.css").read_text(encoding="utf-8")
scripts = re.findall(r'<script src="(?!https?:)([^"]+)"></script>', html)
js = "\n".join((here / src).read_text(encoding="utf-8") for src in scripts)

body = html.split("<!--APP-->", 1)[1].split("<!--/APP-->", 1)[0]
title = re.search(r"<title>(.*?)</title>", html).group(1)
fonts = re.search(r'<link rel="stylesheet" href="(https://fonts[^"]+)">', html).group(1)
js_safe = js.replace("</script", "<\\/script")

args = [a for a in sys.argv[1:] if not a.startswith("--")]
out = pathlib.Path(args[0]) if args else here / "darkroom-single.html"

if "--artifact" in sys.argv:
    about = ("暗房 Darkroom 是在瀏覽器裡使用的修圖與剪輯工具，類似 Photoshop。可以分圖層修圖、套用閃光相機風格與濾鏡、"
             "調整光線色彩、AI 去背並換背景、加文字，也能把照片和影片剪成 MP4。深灰色介面，手機和電腦都能用。Photo editor, background remover, video clip maker.")
    doc = ('<!DOCTYPE html>\n<html lang="zh-Hant"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n'
           f'<title>{title}</title>\n<meta name="claude:search" content="{about}">\n'
           "<style>:root{box-sizing:border-box;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}"
           "img{max-width:100%}</style>\n"
           f'<link rel="stylesheet" href="{fonts}">\n<style>\n{css}</style></head><body>\n'
           f"{body}<script>\n{js_safe}</script>\n</body></html>\n")
else:
    head = html.split("<!--APP-->", 1)[0]
    head = re.sub(r'<link rel="(manifest|icon|apple-touch-icon)"[^>]*>\n?', "", head)
    head = head.replace('<link rel="stylesheet" href="style.css">', f"<style>\n{css}</style>")
    doc = f"{head}{body}<script>\n{js_safe}</script>\n</body>\n</html>\n"

out.write_text(doc, encoding="utf-8")
print(f"wrote {out} ({len(doc) // 1024} KB)")
