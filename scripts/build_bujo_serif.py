"""Build Bujo Serif from the two pinned, unmodified catalog fonts."""
import hashlib
import json
import sys
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.merge import Merger
from fontTools import subset
from fontTools.ttLib.scaleUpem import scale_upem

src, out = map(Path, sys.argv[1:3])
catalog = json.loads(Path("catalog.json").read_text())
entries = {e["id"]: e for e in catalog["fonts"]}
def load(id, filename):
    p = src / filename
    e = entries[id]
    assert p.stat().st_size == e["size"]
    assert hashlib.sha256(p.read_bytes()).hexdigest() == e["sha256"]
    return TTFont(p, recalcTimestamp=False)
latin = load("special-elite", "SpecialElite-Regular.ttf")
cjk = load("huiwen-mincho", "Huiwenmincho-improved.ttf")
ascii_set = set(range(32, 127))
assert ascii_set <= set(latin.getBestCmap()), "Missing ASCII in Special Elite"
original = set(cjk.getBestCmap())
assert {ord(c) for c in "日本語かなカナ中文，。"} <= original
assert "glyf" in latin and "glyf" in cjk, "Expected TrueType outlines"
# Keep CJK metrics as the base. Subset the donor to printable ASCII;
# remove ASCII mappings from the base without removing any shared outlines.
opt = subset.Options()
opt.layout_features = []
opt.hinting = False
sub = subset.Subsetter(options=opt)
sub.populate(unicodes=ascii_set)
sub.subset(latin)
scale_upem(latin, cjk["head"].unitsPerEm)
for table in cjk["cmap"].tables:
    if table.isUnicode() and hasattr(table, "cmap"):
        for code in ascii_set:
            table.cmap.pop(code, None)
# Avoid incompatible TrueType hint programs and stale layout/signatures.
# Base layout is retained where the merger supports it.
for font in (cjk, latin):
    for glyph in font["glyf"].glyphs.values():
        pass
    for name in font.getGlyphOrder():
        g = font["glyf"][name]
        if hasattr(g, "removeHinting"):
            g.removeHinting()
    for tag in ("fpgm", "prep", "cvt ", "DSIG", "hdmx", "LTSH", "VDMX"):
        if tag in font:
            del font[tag]
    font["head"].modified = 3700000000
    font["head"].created = 3700000000
    font.recalcTimestamp = False
cjk.save(src / "base.ttf")
latin.save(src / "latin.ttf")
font = Merger().merge([str(src / "base.ttf"), str(src / "latin.ttf")])
font.recalcTimestamp = False
font["head"].created = font["head"].modified = 3700000000
# Independent family, not a replacement for either upstream font.
names = {1:"Bujo Serif",2:"Regular",3:"Bujo Serif 1.000",4:"Bujo Serif Regular",5:"Version 1.000",6:"BujoSerif-Regular",16:"Bujo Serif",17:"Regular"}
for rec in list(font["name"].names):
    if rec.nameID in names or rec.nameID in (18,20,21,22,25):
        font["name"].removeNames(nameID=rec.nameID)
for i, value in names.items():
    font["name"].setName(value,i,3,1,0x409)
    font["name"].setName(value,i,1,0,0)
font["name"].setName("Derived from Huiwen Mincho and Special Elite; see accompanying notices.",0,3,1,0x409)
font["name"].setName("Apache 2.0 and Huiwen upstream terms; see accompanying notices.",13,3,1,0x409)
font["post"].isFixedPitch = 0
out.parent.mkdir(parents=True, exist_ok=True)
font.save(out)
result = TTFont(out)
mapping = result.getBestCmap()
assert (original | ascii_set) <= set(mapping), "Lost Unicode coverage"
# Compare outline geometry and advance widths with the actual donor.
def geometry(f, name):
    g = f["glyf"][name]
    coords, ends, flags = g.getCoordinates(f["glyf"])
    return list(coords), list(ends)
for code in ascii_set:
    a, b = latin.getBestCmap()[code], mapping[code]
    assert geometry(latin,a) == geometry(result,b), hex(code)
    assert latin["hmtx"][a][0] == result["hmtx"][b][0], hex(code)
for code in original - ascii_set:
    a, b = cjk.getBestCmap()[code], mapping[code]
    assert geometry(cjk,a) == geometry(result,b), hex(code)
    assert cjk["hmtx"][a][0] == result["hmtx"][b][0], hex(code)
print(f"Verified {len(mapping)} Unicode mappings; {out.stat().st_size} bytes")
