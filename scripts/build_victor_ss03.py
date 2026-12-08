#!/usr/bin/env python3
"""Build and verify the static Bujo Mono family from Victor Mono v1.5.6."""
import hashlib
import io
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen
from zipfile import ZipFile

import uharfbuzz as hb
from fontTools.ttLib import TTFont


BASE = "https://raw.githubusercontent.com/rubjo/victor-mono/v1.5.6/"
OUT = Path("dist/bujo-mono")
WEIGHTS = ("Thin", "ExtraLight", "Light", "Regular", "Medium", "SemiBold", "Bold")
SLANTS = ("", "Italic", "Oblique")
DEFAULTS = {"ss01": "a", "ss03": "0", "ss06": "7"}
FAMILY_NAME_IDS = {1, 4, 6, 16, 18, 20, 21, 25}


def download(path, blob_sha):
    with urlopen(BASE + quote(path), timeout=60) as response:
        data = response.read()
    actual = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
    if actual != blob_sha:
        raise ValueError(f"Upstream blob mismatch: {path}")
    return data


def default_glyphs(font):
    gsub = font["GSUB"].table
    cmap = font.getBestCmap()
    replacements = {}
    for tag, character in DEFAULTS.items():
        lookup_indices = {
            index
            for record in gsub.FeatureList.FeatureRecord if record.FeatureTag == tag
            for index in record.Feature.LookupListIndex
        }
        source = cmap[ord(character)]
        targets = set()
        for index in lookup_indices:
            lookup = gsub.LookupList.Lookup[index]
            for subtable in lookup.SubTable:
                mapping = getattr(subtable, "ExtSubTable", subtable).mapping
                if set(mapping) != {source}:
                    raise ValueError(f"Unexpected {tag} mapping: {mapping}")
                targets.add(mapping[source])
        if len(targets) != 1:
            raise ValueError(f"Expected one {tag} alternate for {character!r}: {targets}")
        target = targets.pop()
        if source == target or font["hmtx"][source][0] != font["hmtx"][target][0]:
            raise ValueError(f"Invalid {tag} alternate or changed advance width")
        replacements[source] = target
    return replacements


def preserve_substitutions(font, replacements):
    # The pinned fonts use single and alternate substitutions plus format 3
    # chaining contexts for these glyphs. Keep the old inputs and admit the
    # new defaults to the same rules (e.g. fractions and Italic joins).
    for lookup in font["GSUB"].table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            subtable = getattr(subtable, "ExtSubTable", subtable)
            mapping = getattr(subtable, "mapping", getattr(subtable, "alternates", {}))
            for source, target in replacements.items():
                if source in mapping and mapping[source] != target:
                    mapping.setdefault(target, mapping[source])
            for field in ("BacktrackCoverage", "InputCoverage", "LookAheadCoverage"):
                for coverage in getattr(subtable, field, ()):
                    coverage.glyphs.extend(
                        target for source, target in replacements.items()
                        if source in coverage.glyphs and target not in coverage.glyphs
                    )


def rename(font):
    postscript = font["name"].getDebugName(6).replace("VictorMono", "BujoMono")
    for record in font["name"].names:
        if record.nameID == 3:
            record.string = f"{postscript};1.5.6-ss010306.1"
        elif record.nameID in FAMILY_NAME_IDS:
            record.string = record.toUnicode().replace("Victor Mono", "Bujo Mono").replace(
                "VictorMono", "BujoMono"
            )


def shape(font, text, features):
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(font, buffer, features)
    return [
        (info.codepoint, info.cluster, pos.x_advance, pos.y_advance, pos.x_offset, pos.y_offset)
        for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions)
    ]


def verify_shaping(source, built):
    upstream = hb.Font(hb.Face(source))
    derived = hb.Font(hb.Face(built))
    sets = dict.fromkeys(DEFAULTS, 1)
    samples = [
        ("a 0 7", {}, sets),
        ("a 0 7", {"calt": 0}, sets | {"calt": 0}),
        ("a → 2026-12-07 00:07", {}, sets),
        ("== != === => -> <= >= ::< <=> && ||", {}, {}),
        ("::<", {"ss08": 1}, {"ss08": 1}),
        ("ae al", {}, sets),
        ("7/10 70/7", {"frac": 1}, sets | {"frac": 1}),
        ("20a 27a", {"ordn": 1}, sets | {"ordn": 1}),
        ("a07", {"subs": 1}, sets | {"subs": 1}),
        ("07", {"sups": 1}, sets | {"sups": 1}),
        ("à a\u0301", {}, sets),
    ]
    samples.extend(("0", {tag: 1}, {tag: 1}) for tag in ("ss02", "ss04", "ss05"))
    for text, derived_features, upstream_features in samples:
        actual = shape(derived, text, derived_features)
        expected = shape(upstream, text, upstream_features)
        if actual != expected:
            raise ValueError(f"Shaping differs for {text!r} with {derived_features}")


def build_font(data, style):
    output = OUT / f"BujoMono-{style}.ttf"
    with TTFont(io.BytesIO(data), recalcBBoxes=False, recalcTimestamp=False) as font:
        replacements = default_glyphs(font)
        codepoints = [ord(character) for character in DEFAULTS.values()]
        expected_cmaps = []
        for table in font["cmap"].tables:
            if table.isUnicode():
                table.cmap = table.cmap.copy()
                for codepoint in codepoints:
                    table.cmap[codepoint] = replacements[table.cmap[codepoint]]
            expected_cmaps.append(table.cmap.copy())
        preserve_substitutions(font, replacements)
        rename(font)
        font.save(output)
        built = output.read_bytes()

        with TTFont(io.BytesIO(built)) as check:
            if [table.cmap for table in check["cmap"].tables] != expected_cmaps:
                raise ValueError(f"{style}: cmap verification failed")
            if check["name"].getDebugName(6) != output.stem:
                raise ValueError(f"{style}: PostScript name does not match filename")
            if check.reader["name"] != font["name"].compile(font):
                raise ValueError(f"{style}: name table verification failed")
            # Ignore head.checkSumAdjustment, which must change after repackaging.
            before, after = font.reader["head"], check.reader["head"]
            if before[:8] + before[12:] != after[:8] + after[12:]:
                raise ValueError(f"{style}: font header changed")
            for tag in set(font.reader.keys()) - {"cmap", "GSUB", "head", "name"}:
                if check.reader[tag] != font.reader[tag]:
                    raise ValueError(f"{style}: unexpected change to {tag}")

    verify_shaping(data, built)
    mappings = ", ".join(f"{source} → {target}" for source, target in replacements.items())
    print(f"Verified {style}: {mappings}; SHA256 {hashlib.sha256(built).hexdigest()}")


def main():
    archive = download("public/VictorMonoAll.zip", "8cc3930f01dedc2aa81e5dddd8b33f6adb17f145")
    OUT.mkdir(parents=True, exist_ok=True)
    with ZipFile(io.BytesIO(archive)) as upstream:
        for weight in WEIGHTS:
            for slant in SLANTS:
                style = slant if weight == "Regular" and slant else weight + slant
                build_font(upstream.read(f"TTF/VictorMono-{style}.ttf"), style)
        (OUT / "LICENSE.txt").write_bytes(upstream.read("LICENSE.txt"))
    (OUT / "README.txt").write_text(
        "Bujo Mono is derived from Victor Mono v1.5.6 and licensed under the SIL OFL 1.1.\n"
        "This package contains 21 static TrueType fonts (seven weights, each with an\n"
        "upright, Italic and Oblique face). The default forms of a, 0 and 7 are\n"
        "Victor Mono's ss01, ss03 and ss06 alternates, respectively.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
