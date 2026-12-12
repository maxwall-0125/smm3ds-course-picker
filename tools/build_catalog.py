#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_catalog.py
================
从「关卡总清单.csv」+ SMMDB 备份的 ``courseData.bson`` 生成选关器所需的两样东西：

1. 封面图片：``<lib>/封面/<关卡ID>.jpg``（等比压缩到宽 320、JPEG q70，过滤纯黑空图，支持断点续传）
2. 选关数据：``<lib>/选关器/选关数据.json``（或用 --out-json 指定），字段与前端契约一致：
   id / seq / file / rel / title / maker / stars / diff / style / theme / thumb

依赖：
    pip install pymongo pillow

示例：
    python build_catalog.py \
        --csv  "3DS关卡库/关卡总清单.csv" \
        --coursedata "backup-sanitized/admin/courseData.bson" \
        --lib  "3DS关卡库"

CSV 至少需要这些列（utf-8-sig，列名与本工具一致）：
    难度,风格,主题,序号,文件名,标题,作者,星级,关卡ID
其中「难度」是目录名（如 01_简单），「风格」是子目录名（SMB1/SMB3/SMW/NSMBU），
「关卡ID」是 24 位十六进制 MongoDB _id。
"""
import argparse
import csv
import io
import json
import os
import sys
import time


def parse_args():
    p = argparse.ArgumentParser(description="Build 选关数据.json + 封面 from CSV and courseData.bson")
    p.add_argument("--csv", required=True, help="关卡总清单.csv 路径（utf-8-sig）")
    p.add_argument("--coursedata", required=True, help="SMMDB 备份的 courseData.bson 路径")
    p.add_argument("--lib", default=".", help="关卡库根目录（默认当前目录）")
    p.add_argument("--thumb-dir", default=None, help="封面输出目录（默认 <lib>/封面）")
    p.add_argument("--out-json", default=None, help="选关数据.json 输出路径（默认 <lib>/选关器/选关数据.json）")
    p.add_argument("--thumb-width", type=int, default=320, help="封面最大宽度（默认 320）")
    p.add_argument("--quality", type=int, default=70, help="JPEG 质量（默认 70）")
    p.add_argument("--black-lum", type=float, default=12.0, help="平均亮度低于该值视为纯黑空图（默认 12）")
    return p.parse_args()


def main():
    args = parse_args()
    try:
        import bson  # noqa: F401
        from PIL import Image
    except ImportError:
        sys.exit("[错误] 缺少依赖，请先运行：pip install pymongo pillow")

    lib = os.path.abspath(args.lib)
    thumb_dir = os.path.abspath(args.thumb_dir) if args.thumb_dir else os.path.join(lib, "封面")
    out_json = os.path.abspath(args.out_json) if args.out_json else os.path.join(lib, "选关器", "选关数据.json")
    os.makedirs(thumb_dir, exist_ok=True)
    os.makedirs(os.path.dirname(out_json), exist_ok=True)

    # 1) 读 CSV
    with open(args.csv, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        sys.exit("[错误] CSV 没有数据行")
    required = ["关卡ID", "难度", "风格", "文件名"]
    missing = [c for c in required if c not in rows[0]]
    if missing:
        sys.exit(f"[错误] CSV 缺少必需列：{missing}；实际列：{list(rows[0].keys())}")
    print(f"CSV 行数: {len(rows)}", flush=True)
    idset = {r["关卡ID"].strip() for r in rows}

    existing = {fn[:-4] for fn in os.listdir(thumb_dir) if fn.lower().endswith(".jpg")}
    print("已存在封面:", len(existing), flush=True)

    def save_thumb(wid, jpeg):
        path = os.path.join(thumb_dir, wid + ".jpg")
        if wid in existing and os.path.exists(path) and os.path.getsize(path) > 0:
            return True  # 断点续传
        try:
            im = Image.open(io.BytesIO(jpeg)).convert("RGB")
            w, h = im.size
            small = im.resize((16, 16))
            px = list(small.getdata())
            lum = sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in px) / len(px)
            if lum < args.black_lum:
                return False  # 纯黑空图，不生成
            if w > args.thumb_width:
                im = im.resize((args.thumb_width, max(1, round(h * args.thumb_width / w))), Image.LANCZOS)
            im.save(path, "JPEG", quality=args.quality, optimize=True)
            return True
        except Exception as e:
            print("thumb fail", wid, repr(e), flush=True)
            return False

    # 2) 扫描 courseData.bson，提取 thumbnailPreview（4:3 JPEG）
    import bson
    has = {}
    t0 = time.time()
    scanned = hit = 0
    with open(args.coursedata, "rb") as f:
        for doc in bson.decode_file_iter(f):
            scanned += 1
            wid = str(doc.get("_id"))
            if wid in idset:
                hit += 1
                p = doc.get("thumbnailPreview")
                if isinstance(p, bytes):
                    has[wid] = save_thumb(wid, p)
            if scanned % 2000 == 0:
                print(f"扫描 {scanned} 条 / 命中 {hit} / 有封面 {sum(has.values())} / {time.time()-t0:.0f}s", flush=True)
    print(f"扫描完成 {scanned}，命中 {hit}，有真实封面 {sum(has.values())}", flush=True)

    # 3) 生成选关数据 JSON（字段与 选关器.html / picker_server.py 契约一致）
    data = []
    for r in rows:
        wid = r["关卡ID"].strip()
        diff = (r.get("难度") or "").strip()
        style = (r.get("风格") or "").strip()
        fname = (r.get("文件名") or "").strip()
        data.append({
            "id": wid,
            "seq": (r.get("序号") or "").strip(),
            "file": fname,
            "rel": f"{diff}\\{style}\\{fname}",
            "title": (r.get("标题") or "").strip(),
            "maker": (r.get("作者") or "").strip(),
            "stars": (r.get("星级") or "").strip(),
            "diff": diff,
            "style": style,
            "theme": (r.get("主题") or "").strip(),
            "thumb": bool(has.get(wid, False)),
        })

    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("JSON 已写:", out_json, "条数", len(data),
          "大小 %.1f MB" % (os.path.getsize(out_json) / 1048576), flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
