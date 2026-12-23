from __future__ import annotations

import json
import re
import sys
from pathlib import Path

INSTANCE_RE = re.compile(r"\bINSTANCE\s+(\w+)\s*\([^)]*\)\s*\{", re.I)
CONST_RE = re.compile(r"\bconst\s+int\s+(\w+)\s*=\s*([^;]+);", re.I)
ASSIGN_RE = re.compile(r"^\s*([A-Za-z_]\w*(?:\s*\[[^]]+\])?)\s*=\s*(.*?)\s*;", re.M)


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def blocks(text: str):
    clean = strip_comments(text)
    for match in INSTANCE_RE.finditer(clean):
        start = match.end()
        depth = 1
        pos = start
        in_string = False
        escaped = False
        while pos < len(clean) and depth:
            char = clean[pos]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
            elif char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            pos += 1
        if depth == 0:
            yield match.group(1), clean[start:pos - 1]


def parse_constants(root: Path) -> dict[str, int]:
    constants: dict[str, int] = {}
    for path in root.rglob("*.d"):
        text = strip_comments(path.read_text(encoding="utf-8-sig", errors="replace"))
        for name, expression in CONST_RE.findall(text):
            expression = expression.strip()
            if re.fullmatch(r"[-+]?\d+", expression):
                constants[name] = int(expression)
    return constants


def resolve(value: str, constants: dict[str, int]):
    value = value.strip()
    if re.fullmatch(r"[-+]?\d+", value):
        return int(value)
    return constants.get(value)


def parse_assignments(body: str) -> dict[str, str]:
    result = {}
    for key, value in ASSIGN_RE.findall(body):
        result[key.split("[", 1)[0].strip().lower()] = value.strip()
    return result


def string_value(value: str | None) -> str | None:
    if value is None:
        return None
    match = re.match(r'^"(.*)"$', value.strip(), re.S)
    return match.group(1) if match else None


def build(source: Path) -> list[dict]:
    items = source / "CONTENT" / "Items"
    if not items.is_dir():
        raise RuntimeError(f"Expected Daedalus item directory does not exist: {items}")
    constants = parse_constants(items)
    weapons = []
    seen = set()

    for path in sorted(items.rglob("*.d")):
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for instance, body in blocks(text):
            fields = parse_assignments(body)
            flags = fields.get("flags", "").upper()
            mainflag = fields.get("mainflag", "").upper()
            damage_expr = fields.get("damagetotal")
            if not damage_expr or not any(token in flags for token in ("ITEM_SWD", "ITEM_AXE", "ITEM_2HD", "ITEM_BOW", "ITEM_CROSSBOW")):
                continue
            damage = resolve(damage_expr, constants)
            value = resolve(fields.get("value", ""), constants)
            requirement = resolve(fields.get("cond_value", ""), constants)
            if damage is None or value is None or requirement is None:
                continue

            ranged = "BOW" in flags or "CROSSBOW" in flags or "ITEM_KAT_FF" in mainflag
            if "CROSSBOW" in flags:
                typ, family, category = "Crossbow", "Crossbow", "Crossbow"
            elif "BOW" in flags:
                typ, family, category = "Bow", "Bow", "Bow"
            else:
                two_handed = "2HD" in flags
                axe = "AXE" in flags
                family = "Axe" if axe else "Sword"
                typ = ("2H " if two_handed else "1H ") + family
                category = "Mage" if "MANA" in fields.get("cond_atr", "").upper() or "STAB" in instance.upper() else ("Long" if two_handed else "Short")

            cond_atr = fields.get("cond_atr", "").upper()
            attribute = "Dexterity" if "DEX" in cond_atr else "Strength"
            name = string_value(fields.get("name")) or instance
            range_value = resolve(fields.get("range", ""), constants) if fields.get("range") else None
            weapon = {
                "n": name, "i": instance, "t": typ, "d": damage, "c": requirement,
                "v": value, "r": range_value, "ct": attribute, "ow": "none",
                "fa": family, "ca": category, "so": "", "g": "",
                "m": False, "dom": False, "nt": [],
            }
            if instance not in seen:
                seen.add(instance)
                weapons.append(weapon)

    if not weapons:
        raise RuntimeError("No weapon instances with resolvable damage, requirement and value were found.")
    return weapons


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("Usage: build_weapons.py <scripts-repository> <output-json>")
    source = Path(sys.argv[1]).resolve()
    output = Path(sys.argv[2]).resolve()
    weapons = build(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"weapons": weapons}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[weapons] Generated {len(weapons)} weapons from {source}")


if __name__ == "__main__":
    main()
