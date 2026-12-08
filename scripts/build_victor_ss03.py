#!/usr/bin/env python3
"""Build a separately named Victor Mono derivative with ss03 as the default zero."""
import hashlib
import io
import pathlib
import urllib.request
from fontTools.ttLib import TTFont

BASE = "https://raw.githubusercontent.com/rubjo/victor-mono/v1.5.6/"
OUT = pathlib.Path("dist/victor-ss03")
FAMILY = "Bujo Mono"
POSTSCRIPT = "BujoMono-Regular"

def download(path, blob_sha):
    with urllib.request.urlopen(BASE + path, timeout=60) as response:
        data = response.read()
    actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if actual != blob_sha:
        raise ValueError("Upstream blob mismatch: " + path)
    return data

def main():
    data = download("src/assets/VictorMono-Regular.ttf", "b92868ddcc29861a1b1969baa680d78e7f066d6a")
    license_data = download("LICENSE", "fcfa0ea24947d639f1ee8eb83dac18a8c0b8a27e")
    font = TTFont(io.BytesIO(data))
    original = font.getBestCmap().copy()
    zero = original[0x30]
    gsub = font["GSUB"].table
    features = [r.Feature for r in gsub.FeatureList.FeatureRecord if r.FeatureTag == "ss03"]
    if not features:
        raise ValueError("Missing ss03")
    targets = set()
    for feature in features:
        for index in feature.LookupListIndex:
            for sub in gsub.LookupList.Lookup[index].SubTable:
                sub = getattr(sub, "ExtSubTable", sub)
                if zero in getattr(sub, "mapping", {}):
                    targets.add(sub.mapping[zero])
    if len(targets) != 1:
        raise ValueError(f"Ambiguous ss03 zero: {targets}")
    target = targets.pop()
    if target == zero or font["hmtx"][zero][0] != font["hmtx"][target][0]:
        raise ValueError("Invalid alternate or changed advance width")
    # Change only Unicode zero mappings; leave all glyph outlines and GSUB intact.
    for table in font["cmap"].tables:
        if table.isUnicode() and table.cmap.get(0x30) == zero:
            table.cmap[0x30] = target
    names = {1:FAMILY, 2:"Regular", 3:"BujoMono-Regular;1.5.6-ss03.1", 4:FAMILY+" Regular", 6:POSTSCRIPT, 16:FAMILY, 17:"Regular", 21:FAMILY, 22:"Regular"}
    for record in font["name"].names:
        if record.nameID in names:
            record.string = names[record.nameID].encode(record.getEncoding())
    OUT.mkdir(parents=True, exist_ok=True)
    output = OUT / "BujoMono-Regular.ttf"
    font.save(output)
    with TTFont(output) as check:
        expected = dict(original)
        expected[0x30] = target
        assert check.getBestCmap() == expected
        assert check["hmtx"].metrics == font["hmtx"].metrics
        assert check["name"].getDebugName(1) == FAMILY
    (OUT / "LICENSE.txt").write_bytes(license_data)
    (OUT / "README.txt").write_text("Derived from Victor Mono v1.5.6; default Unicode zero mapped to ss03. All other Unicode mappings and advance widths preserved. SIL OFL 1.1.\n")
    print(f"Verified {zero} -> {target}; SHA256 {hashlib.sha256(output.read_bytes()).hexdigest()}")

if __name__ == "__main__":
    main()
