# -*- coding: utf-8 -*-
"""导入「上上月」（8月）数据 → D:/zkn/济南/数据/YYYY-MM_*.csv（文件名带月份，便于识别）

⚠️ ERP 导出文件名有误导性（「门店毛利率分析-*.csv」里装的其实是类别/商品销售分析），
   因此一律按【表头内容】识别，不认文件名。

识别规则：
  · 客单分析报表  : 表头含 门店名称 + 客单价
  · 类别销售分析  : 表头含 二级类别
  · 商品销售分析  : 表头含 sku货号
  · 充值销售汇总  : 表头含 到账金额
  · 商品时段销售分析 : 表头含 小时（该表无日期列，改用「实收合计≈目标月合计」识别）

时间判别：有日期列 → 日期区间须落在 --ym（默认 2026-08）；
          无日期列   → 实收合计与同批次有日期文件的合计一致（±1%）。

用法：python build_prev2_data.py [--ym 2026-08] [--dry]
"""
import csv, sys, shutil
from pathlib import Path

DATA_DIR = Path("D:/zkn/济南/数据")
DL       = Path("C:/Users/L/Downloads")

YM = "2026-08"
DRY = "--dry" in sys.argv
if "--ym" in sys.argv:
    YM = sys.argv[sys.argv.index("--ym") + 1]

DST = {
    "客单": "客单分析报表.csv",
    "类别": "类别销售分析.csv",
    "商品": "商品销售分析.csv",
    "充值": "充值销售汇总.csv",
    "时段": "商品时段销售分析.csv",
}


def sniff(path: Path):
    raw = path.read_bytes()
    enc = None
    for e in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
        try:
            txt = raw.decode(e); enc = e; break
        except Exception:
            pass
    else:
        return None
    lines = [l for l in txt.splitlines() if l.strip()]
    hi = None
    for i, l in enumerate(lines):
        parts = [p.strip().strip('"') for p in next(csv.reader([l]))]
        if any(k in parts for k in ("门店名称", "二级类别", "sku货号", "到账金额", "小时")):
            hi = i; hdr = parts; break
    if hi is None:
        return None
    rows = list(csv.DictReader(txt.splitlines()[hi:]))
    if not rows:
        return None
    if "sku货号" in hdr:
        kind = "商品"
    elif "二级类别" in hdr:
        kind = "类别"
    elif "到账金额" in hdr:
        kind = "充值"
    elif "小时" in hdr:
        kind = "时段"
    elif "门店名称" in hdr and "客单价" in hdr:
        kind = "客单"
    else:
        return None

    dates = sorted(set((r.get("时间") or r.get("日期") or "").strip() for r in rows
                       if (r.get("时间") or r.get("日期") or "").strip()))
    tot = 0.0
    for r in rows:
        try:
            tot += float((r.get("实收金额") or "0").strip() or 0)
        except Exception:
            pass
    return dict(path=path, kind=kind, enc=enc, n=len(rows), dates=dates, total=tot,
                mtime=path.stat().st_mtime)


def main():
    print("=" * 68)
    print(f"  导入「上上月」({YM}) 数据 → {DATA_DIR}")
    print("=" * 68)

    cands = []
    for f in sorted(DL.glob("*.csv")):
        if f.name.startswith("~$"):
            continue
        try:
            info = sniff(f)
        except Exception:
            continue
        if info:
            cands.append(info)

    print(f"\n① 扫描 Downloads：{len(cands)} 个可识别 CSV")

    # 1) 有日期的类型：按月份过滤
    picked = {}
    for info in cands:
        if info["kind"] == "时段":
            continue
        if not info["dates"]:
            continue
        ym = info["dates"][0][:7].replace("/", "-")
        if ym != YM:
            continue
        prev = picked.get(info["kind"])
        if prev is None or info["mtime"] > prev["mtime"]:
            picked[info["kind"]] = info

    for k in ("客单", "类别", "商品", "充值"):
        if k in picked:
            i = picked[k]
            print(f"   ✔ {k:<4} {i['path'].name}  ({i['n']} 行, {i['dates'][0]}~{i['dates'][-1]}, "
                  f"实收 {i['total']:,.2f})")
        else:
            print(f"   ✘ {k:<4} 未找到 {YM} 的文件")

    # 2) 时段（无日期列）：按「实收合计」匹配同月合计
    ref = [i["total"] for i in picked.values() if i["total"] > 0]
    ref_total = max(ref) if ref else 0
    best = None
    for info in cands:
        if info["kind"] != "时段" or ref_total <= 0:
            continue
        if abs(info["total"] - ref_total) <= ref_total * 0.01:
            if best is None or info["mtime"] > best["mtime"]:
                best = info
    if best:
        picked["时段"] = best
        print(f"   ✔ 时段 {best['path'].name}  ({best['n']} 行, 实收 {best['total']:,.2f} ≈ {ref_total:,.2f})")
    else:
        print(f"   ✘ 时段 未找到合计≈{ref_total:,.2f} 的文件")

    # 3) 写盘
    print("\n② 写入数据盘：")
    for k, dst in DST.items():
        out = f"{YM}_{dst}"
        if k not in picked:
            print(f"   ⚠️ 跳过 {out}（源缺失）")
            continue
        src = picked[k]["path"]
        if DRY:
            print(f"   [dry] {src.name} → {out}")
        else:
            shutil.copy2(src, DATA_DIR / out)
            print(f"   {src.name}\n     → {out}  ({picked[k]['n']} 行)")

    print(f"\n③ 数据盘 {YM}_* 现状：")
    for f in sorted(DATA_DIR.glob(f"{YM}_*.csv")):
        print(f"   {f.name:<34} {f.stat().st_size/1024:>8.1f} KB")


if __name__ == "__main__":
    main()
