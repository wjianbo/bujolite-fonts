#!/usr/bin/env python3
"""Import pinned upstream font releases, preserving original font bytes and licenses."""
import hashlib, json, pathlib, tempfile, urllib.request, zipfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCES = [
    dict(id="firge35", name="Firge35", version="0.3.0", upstream="https://github.com/yuru7/Firge", url="https://github.com/yuru7/Firge/releases/download/v0.3.0/Firge_v0.3.0.zip", filename="Firge35-Regular.ttf", size=23908237, digest=None),
    dict(id="maple-mono-cn", name="Maple Mono Normal NL CN", version="7.9", upstream="https://github.com/subframe7536/maple-font", url="https://github.com/subframe7536/maple-font/releases/download/v7.9/MapleMonoNormalNL-CN.zip", filename="MapleMonoNormalNL-CN-Regular.ttf", size=140540740, digest="20e31f4c2188e2da8519048a92b3cc0413eb02e3bb960c5f94ac7c65ad0a9e2d"),
]
def sha(data):
    return hashlib.sha256(data).hexdigest()
def main():
    entries = []
    for source in SOURCES:
        with tempfile.TemporaryDirectory() as tmp:
            archive = pathlib.Path(tmp) / "font.zip"
            with urllib.request.urlopen(source["url"], timeout=120) as response, archive.open("wb") as out:
                import shutil
                shutil.copyfileobj(response, out)
            assert archive.stat().st_size == source["size"], "Unexpected archive size"
            digest = sha(archive.read_bytes())
            if source["digest"]:
                assert digest == source["digest"], "Archive digest mismatch"
            with zipfile.ZipFile(archive) as z:
                candidates = [n for n in z.namelist() if pathlib.PurePosixPath(n).name == source["filename"]]
                if len(candidates) != 1:
                    raise ValueError(f"Expected one {source['filename']}; found {candidates}. Archive entries: {z.namelist()[:100]}")
                font = z.read(candidates[0])
                assert font[:4] in (b"\x00\x01\x00\x00", b"OTTO"), "Not a font"
                licenses = [n for n in z.namelist() if pathlib.PurePosixPath(n).name.lower() in ("ofl.txt", "license.txt", "license", "licence.txt") and not n.startswith("__MACOSX/")]
                if not licenses and source["id"] != "firge35":
                    raise ValueError(f"No upstream license in archive: {z.namelist()[:100]}")
                dest = ROOT / "fonts" / source["id"] / source["version"]
                dest.mkdir(parents=True, exist_ok=True)
                (dest / source["filename"]).write_bytes(font)
                license_paths = []
                for i, name in enumerate(licenses):
                    target = dest / f"LICENSE-{i+1}.txt"
                    target.write_bytes(z.read(name))
                    license_paths.append(str(target.relative_to(ROOT)))
                if source["id"] == "firge35":
                    # Preserve the release-tag license and both constituent font notices.
                    for name in ("LICENSE", "source/LICENSE_FiraMono", "source/LICENSE_GenJyuuGothic_GenShinGothic"):
                        url = "https://raw.githubusercontent.com/yuru7/Firge/v0.3.0/" + name
                        with urllib.request.urlopen(url, timeout=60) as response:
                            data = response.read()
                        if b"OPEN FONT LICENSE" not in data.upper():
                            raise ValueError("Invalid upstream license: " + name)
                        target = dest / (pathlib.PurePosixPath(name).name + ".txt")
                        target.write_bytes(data)
                        license_paths.append(str(target.relative_to(ROOT)))
                print(f"Extracted {source['id']}: {len(font)} bytes; {len(license_paths)} licenses", flush=True)
                entries.append(dict(id=source["id"], name=source["name"], version=source["version"], upstream=source["upstream"], archiveSha256=digest, path=str((dest/source["filename"]).relative_to(ROOT)), size=len(font), sha256=sha(font), licenses=license_paths))
    (ROOT / "catalog.json").write_text(json.dumps(dict(schemaVersion=1, fonts=entries), indent=2)+"\n")
if __name__ == "__main__":
    main()
