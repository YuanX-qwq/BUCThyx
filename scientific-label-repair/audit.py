"""Optional local checks. No network or image modification."""
import json
import sys
import struct
import zlib
from pathlib import Path


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def check_png(path):
    with path.open("rb") as stream:
        if stream.read(8) != b"\x89PNG\r\n\x1a\n":
            raise ValueError("bad PNG signature")
        seen = []
        while True:
            size, kind = struct.unpack(">I4s", stream.read(8))
            data = stream.read(size)
            crc, = struct.unpack(">I", stream.read(4))
            if zlib.crc32(kind + data) != crc:
                raise ValueError("bad PNG CRC")
            if not seen and (kind != b"IHDR" or size != 13 or
                             min(struct.unpack(">II", data[:8])) == 0):
                raise ValueError("bad header")
            seen.append(kind)
            if kind == b"IEND":
                if size or b"IDAT" not in seen:
                    raise ValueError("incomplete image")
                break


def finish(case):
    c = read(case)
    root = Path(c["output_root"]).resolve()
    result = {"case_id": c["case_id"]}
    contract = c["output_contract"]
    if not contract:
        raise ValueError("empty contract")
    for key, spec in contract.items():
        if spec["type"] != "path" or key == "case_id":
            raise ValueError("handle custom contract manually")
        name = spec["value"]
        path = (root / name).resolve()
        if (Path(name).is_absolute() or root not in path.parents or
                path == root / "result.json" or not path.is_file() or not path.stat().st_size):
            raise ValueError("missing or invalid output: " + name)
        if path.suffix.lower() == ".json" and not read(path):
            raise ValueError("empty check")
        if path.suffix.lower() == ".png":
            check_png(path)
        result[key] = name
    (root / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    print(result)


def diff(source, edited, boxes):
    from PIL import Image, ImageChops, ImageDraw
    a, b = (Image.open(p).convert("RGBA") for p in (source, edited))
    if a.size != b.size:
        raise ValueError("canvas changed")
    mask = Image.new("L", a.size)
    draw = ImageDraw.Draw(mask)
    for x, y, r, s in read(boxes):
        if not (0 <= x < r <= a.width and 0 <= y < s <= a.height):
            raise ValueError("box outside canvas")
        draw.rectangle((x, y, r-1, s-1), fill=255)
    peak = Image.new("L", a.size)
    for channel in ImageChops.difference(a, b).split():
        peak = ImageChops.lighter(peak, channel)
    inside = peak.histogram(mask)
    outside = peak.histogram(ImageChops.invert(mask))
    print(json.dumps(dict(inside_changed=sum(inside[1:]), outside_changed=sum(outside[1:]),
                          outside_max=max((i for i, n in enumerate(outside) if n), default=0))))


if __name__ == "__main__":
    if sys.argv[1:] and sys.argv[1] == "finish":
        finish(*sys.argv[2:])
    elif sys.argv[1:] and sys.argv[1] == "diff":
        diff(*sys.argv[2:])
    else:
        sys.exit("finish CASE | diff ORIGINAL EDITED BOXES")
