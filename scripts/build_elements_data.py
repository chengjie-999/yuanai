# -*- coding: utf-8 -*-
"""T43 元素数据构建脚本（2026-12-06）

把 Bowserinator/Periodic-Table-JSON（MIT 许可，公开数据集）转换为项目
vendored 数据文件 api/v1/elements_data.json：字段裁剪 + 中文名/类别/物态映射
+ 第一电离能提取。

数据源下载（国内镜像，重跑时若仓库有变动可重新拉取）：
    curl -sL -o pt2.json "https://ghproxy.net/https://raw.githubusercontent.com/Bowserinator/Periodic-Table-JSON/master/PeriodicTableJSON.json"

用法：python scripts/build_elements_data.py <源pt2.json路径>
"""
import json
import os
import sys

# 118 个元素中文名（新规范名；104+ 为 2016 年 IUPAC 中文定名）
NAME_ZH = {
    1: "氢", 2: "氦", 3: "锂", 4: "铍", 5: "硼", 6: "碳", 7: "氮", 8: "氧", 9: "氟", 10: "氖",
    11: "钠", 12: "镁", 13: "铝", 14: "硅", 15: "磷", 16: "硫", 17: "氯", 18: "氩",
    19: "钾", 20: "钙", 21: "钪", 22: "钛", 23: "钒", 24: "铬", 25: "锰", 26: "铁", 27: "钴", 28: "镍", 29: "铜", 30: "锌",
    31: "镓", 32: "锗", 33: "砷", 34: "硒", 35: "溴", 36: "氪",
    37: "铷", 38: "锶", 39: "钇", 40: "锆", 41: "铌", 42: "钼", 43: "锝", 44: "钌", 45: "铑", 46: "钯", 47: "银", 48: "镉", 49: "铟", 50: "锡",
    51: "锑", 52: "碲", 53: "碘", 54: "氙",
    55: "铯", 56: "钡", 57: "镧", 58: "铈", 59: "镨", 60: "钕", 61: "钷", 62: "钐", 63: "铕", 64: "钆", 65: "铽", 66: "镝", 67: "钬", 68: "铒", 69: "铥", 70: "镱", 71: "镥",
    72: "铪", 73: "钽", 74: "钨", 75: "铼", 76: "锇", 77: "铱", 78: "铂", 79: "金", 80: "汞", 81: "铊", 82: "铅", 83: "铋", 84: "钋", 85: "砹", 86: "氡",
    87: "钫", 88: "镭", 89: "锕", 90: "钍", 91: "镤", 92: "铀", 93: "镎", 94: "钚", 95: "镅", 96: "锔", 97: "锫", 98: "锎", 99: "锿", 100: "镄", 101: "钔", 102: "锘", 103: "铹",
    104: "𬬻", 105: "𬭊", 106: "𬭳", 107: "𬭛", 108: "𬭶", 109: "鿏", 110: "𫟼", 111: "𬬭",
    112: "鿔", 113: "鿭", 114: "𫓧", 115: "镆", 116: "𫟷", 117: "鿬", 118: "鿫",
}

CATEGORY_ZH = {
    "alkali metal": "碱金属",
    "alkaline earth metal": "碱土金属",
    "transition metal": "过渡金属",
    "post-transition metal": "贫金属",
    "metalloid": "类金属",
    "nonmetal": "非金属",
    "diatomic nonmetal": "非金属（双原子）",
    "polyatomic nonmetal": "非金属（多原子）",
    "halogen": "卤素",
    "noble gas": "稀有气体",
    "lanthanide": "镧系",
    "actinide": "锕系",
    "unknown, predicted to be noble gas": "稀有气体（预测）",
    "unknown, probably transition metal": "过渡金属（推定）",
    "unknown, probably post-transition metal": "贫金属（推定）",
    "unknown, probably metalloid": "类金属（推定）",
    "unknown, probably noble gas": "稀有气体（推定）",
    "unknown, probably halogen": "卤素（推定）",
    "unknown, probably alkali metal": "碱金属（推定）",
    "unknown, probably alkaline earth metal": "碱土金属（推定）",
}

PHASE_ZH = {"solid": "固态", "liquid": "液态", "gas": "气态"}


def _num(v):
    return v if isinstance(v, (int, float)) else None


def _first(v):
    """取数组第一个值（电离能字段可能是单值或数组）。"""
    if isinstance(v, list):
        return v[0] if v else None
    return _num(v)


def _radius(v):
    """原子半径：atomic_radii 是 dict（empirical/calculated/…），取 calculated 覆盖最全。"""
    if isinstance(v, dict):
        for key in ("calculated", "empirical"):
            vals = v.get(key)
            if isinstance(vals, list) and vals:
                return vals[0]
        return None
    return _first(v)


def convert(src_path: str, dst_path: str) -> None:
    with open(src_path, encoding="utf-8") as f:
        raw = json.load(f)
    out = []
    for e in raw["elements"]:
        if e["number"] > 118:
            continue  # 119 号占位（未发现）
        cat = e.get("category") or "unknown"
        out.append({
            "number": e["number"],
            "symbol": e["symbol"],
            "name": e["name"],
            "name_zh": NAME_ZH[e["number"]],
            "category": cat,
            "category_zh": CATEGORY_ZH.get(cat, "未知性质"),
            "phase": e.get("phase"),
            "phase_zh": PHASE_ZH.get((e.get("phase") or "").lower(), ""),
            "period": e["period"],
            "group": e.get("group"),  # 镧系/锕系无族号（周期表布局用 xpos/ypos）
            "block": e.get("block"),
            "xpos": e.get("xpos"),
            "ypos": e.get("ypos"),
            "atomic_mass": _num(e.get("atomic_mass")),
            "density": _num(e.get("density")),          # g/cm³
            "melt": _num(e.get("melt")),                # K
            "boil": _num(e.get("boil")),                # K
            "electronegativity": _num(e.get("electronegativity_pauling")),  # Pauling
            "ionization_energy": _first(e.get("ionization_energies")),      # 第一电离能 kJ/mol
            "electron_affinity": _num(e.get("electron_affinity")),          # kJ/mol
            "atomic_radius": _radius(e.get("atomic_radii")),               # pm
            "electron_configuration": e.get("electron_configuration"),
            "shells": e.get("shells"),
            "summary": e.get("summary"),
            "discovered_by": e.get("discovered_by"),
        })
    out.sort(key=lambda x: x["number"])
    os.makedirs(os.path.dirname(dst_path), exist_ok=True)
    with open(dst_path, "w", encoding="utf-8") as f:
        json.dump({"elements": out}, f, ensure_ascii=False, indent=1)
    print(f"written {len(out)} elements -> {dst_path}")
    return out


# 分析管线内置数据集用扁平 CSV（T43-C3）：类别列取中文标签（分类分析自动选
# object 列），group 转字符串（镧锕系空串）；number/xpos/ypos 不进相关性矩阵。
CSV_COLUMNS = ["symbol", "name_zh", "category_zh", "phase_zh", "period", "group", "block",
               "atomic_mass", "density", "melt", "boil", "electronegativity",
               "ionization_energy", "electron_affinity", "atomic_radius"]


def write_csv(elements: list, csv_path: str) -> None:
    import csv
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLUMNS)
        for e in elements:
            w.writerow([
                e.get("symbol"), e.get("name_zh"), e.get("category_zh"), e.get("phase_zh"),
                e.get("period"), "" if e.get("group") is None else str(e.get("group")),
                e.get("block") or "",
                "" if e.get("atomic_mass") is None else e.get("atomic_mass"),
                "" if e.get("density") is None else e.get("density"),
                "" if e.get("melt") is None else e.get("melt"),
                "" if e.get("boil") is None else e.get("boil"),
                "" if e.get("electronegativity") is None else e.get("electronegativity"),
                "" if e.get("ionization_energy") is None else e.get("ionization_energy"),
                "" if e.get("electron_affinity") is None else e.get("electron_affinity"),
                "" if e.get("atomic_radius") is None else e.get("atomic_radius"),
            ])
    print(f"written csv -> {csv_path}")


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "pt2.json"
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dst = os.path.join(root, "api", "v1", "elements_data.json")
    elements = convert(src, dst)
    write_csv(elements, os.path.join(root, "api", "v1", "elements_data.csv"))
