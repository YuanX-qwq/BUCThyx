"""Asset registry: reuse one canonical drawing per scientific object.

``assets_map.json`` comes in several plausible shapes; :func:`load_registry`
normalises all of them into::

    {"assets": {"sample_tube": {"file": ..., "label": ..., "aliases": [...],
                                "expected": {"series_a": 1, ...}}}}

Every asset SVG is converted into a 100x100 ``<symbol>`` so the same object is
drawn from exactly one definition in every figure of the series; figures keep
the position and size of the object they replace.
"""

from __future__ import annotations

import hashlib
import json
import os
import re

import svgcore as S

SYMBOL_SIZE = 100.0
_CONTAINER_KEYS = ("assets", "mapping", "objects", "bindings", "items",
                   "stages", "asset_map", "registry")
_FILE_KEYS = ("file", "svg", "path", "src", "source", "asset", "filename",
              "file_name", "href")
_LABEL_KEYS = ("label", "name", "title", "display", "display_name")
_ALIAS_KEYS = ("aliases", "alias", "synonyms", "also_known_as", "keys")
_EXPECT_KEYS = ("stages", "usage", "counts", "figures", "expected", "appears_in")


def _slug(text):
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "-", str(text).strip().lower())
    return re.sub(r"-+", "-", s).strip("-") or "asset"


def load_registry(map_path, series_dir):
    raw = {}
    if map_path and os.path.isfile(map_path):
        try:
            with open(map_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (ValueError, OSError):
            raw = {}
    if isinstance(raw, list):
        raw = {"assets": raw}

    container = {}
    if isinstance(raw, dict):
        for key in _CONTAINER_KEYS:
            if isinstance(raw.get(key), (dict, list)):
                container = raw[key]
                break
        else:
            container = raw

    entries = {}
    if isinstance(container, dict):
        for key, spec in container.items():
            if key in ("schema_version", "skill", "kind", "series_id",
                       "figures", "missing", "warnings", "reuse", "source"):
                continue
            entries[str(key)] = spec
    elif isinstance(container, list):
        for i, spec in enumerate(container):
            if isinstance(spec, dict):
                key = (spec.get("id") or spec.get("key") or spec.get("name")
                       or "asset-%d" % (i + 1))
                entries[str(key)] = spec

    registry = {"source": map_path, "series_id": raw.get("series_id")
                if isinstance(raw, dict) else None,
                "assets": {}, "warnings": []}
    for key, spec in entries.items():
        if isinstance(spec, str):
            spec = {"file": spec}
        if not isinstance(spec, dict):
            registry["warnings"].append("asset %r ignored: unsupported value" % key)
            continue
        fname = None
        for k in _FILE_KEYS:
            if isinstance(spec.get(k), str):
                fname = spec[k]
                break
        if not fname:
            src = spec.get("source")
            if isinstance(src, dict) and isinstance(src.get("file"), str):
                fname = src["file"]
        if not fname:
            src = spec.get("source")
            if isinstance(src, str):
                fname = src
        if not fname:
            registry["warnings"].append("asset %r has no file field" % key)
            continue
        label = None
        for k in _LABEL_KEYS:
            if isinstance(spec.get(k), str):
                label = spec[k]
                break
        aliases = []
        for k in _ALIAS_KEYS:
            v = spec.get(k)
            if isinstance(v, list):
                aliases.extend(str(x) for x in v)
            elif isinstance(v, str):
                aliases.append(v)
        expected = {}
        for k in _EXPECT_KEYS:
            v = spec.get(k)
            if isinstance(v, dict):
                for fig, n in v.items():
                    try:
                        expected[str(fig)] = int(n)
                    except (TypeError, ValueError):
                        expected[str(fig)] = 1
                break
            if isinstance(v, list):
                for fig in v:
                    expected[str(fig)] = expected.get(str(fig), 0) + 1
                break
        if not expected and isinstance(spec.get("expected"), dict):
            for fig, n in spec["expected"].items():
                try:
                    expected[str(fig)] = int(n)
                except (TypeError, ValueError):
                    expected[str(fig)] = 1
        path = _resolve_asset_path(fname, series_dir, map_path)
        src_spec = spec.get("source") if isinstance(spec.get("source"), dict) else {}
        registry["assets"][_slug(key)] = {
            "id": _slug(key),
            "key": str(key),
            "file": os.path.basename(fname),
            "path": path,
            "label": label or str(key),
            "aliases": aliases,
            "expected": expected,
            "sha256": src_spec.get("sha256"),
            "symbol_id": spec.get("canonical_symbol") or "asset-" + _slug(key),
            "symbol_svg": spec.get("symbol_svg") or src_spec.get("symbol_svg"),
        }
    return registry


def _resolve_asset_path(fname, series_dir, map_path):
    if os.path.isabs(fname) and os.path.isfile(fname):
        return fname
    roots = []
    if series_dir:
        roots.append(series_dir)
    if map_path:
        roots += [os.path.dirname(map_path),
                  os.path.join(os.path.dirname(map_path), "..", "inputs",
                               "series"),
                  os.path.join(os.path.dirname(map_path), "..")]
    for root in roots:
        p = os.path.abspath(os.path.join(root, fname))
        if os.path.isfile(p):
            return p
    return os.path.abspath(os.path.join(series_dir or "", fname))


def _sha256_file(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _clean_symbol_body(src_root):
    """Copy drawable children of an asset SVG, dropping wrapper metadata."""
    body = []
    vb = S.viewbox(src_root)
    for child in list(src_root):
        tag = S.local(child.tag)
        if tag in ("title", "desc", "metadata", "defs"):
            continue
        body.append(child)
    return body, vb


def build_symbols(registry, lock):
    """Return {symbol_id: <symbol>} plus per-asset geometry info.

    Each symbol keeps the asset's own drawing but is re-based on its content
    box, so a figure can place it with ``<use x y width height>`` and get an
    exact fit at whatever size the original object had.
    """
    symbols = {}
    info = {}
    for key, asset in registry["assets"].items():
        path = asset["path"]
        if path and os.path.isfile(path):
            src = S.load_svg(path)
            asset["sha256"] = _sha256_file(path)
            body, vb = _clean_symbol_body(src)
        elif asset.get("symbol_svg"):
            # a map written by this skill carries the canonical symbol itself,
            # so it stays reusable without the original asset files
            try:
                sym_el = S.load_svg_string(asset["symbol_svg"])
            except Exception:
                registry["warnings"].append(
                    "asset %s: embedded symbol_svg is not valid XML" % key)
                continue
            sym_el.set("id", asset["symbol_id"])
            sym_el.set("data-asset", key)
            sym_el.set("preserveAspectRatio", "xMidYMid meet")
            symbols[asset["symbol_id"]] = sym_el
            info[key] = {
                "symbol_id": asset["symbol_id"],
                "content_box": _viewbox_list(sym_el),
                "geometry_hash": _geometry_hash(sym_el),
                "from_embedded_symbol": True,
            }
            continue
        else:
            registry["warnings"].append("asset file missing: %s" % path)
            continue
        if not body:
            registry["warnings"].append("asset %s has no drawable content" % key)
            continue
        boxes = [S.element_bbox(child, S.IDENTITY) for child in body]
        content = S.union_bbox([b for b in boxes if b]) or (0.0, 0.0,
                                                            vb[2] or 100.0,
                                                            vb[3] or 100.0)
        x0, y0, x1, y1 = content
        pad = max(0.5, 0.02 * max(x1 - x0, y1 - y0))
        view = [x0 - pad, y0 - pad, max(1.0, (x1 - x0) + 2 * pad),
                max(1.0, (y1 - y0) + 2 * pad)]
        sym = S.new("symbol")
        sym.set("id", asset["symbol_id"])
        sym.set("viewBox", " ".join(S.fmt_num(v) for v in view))
        sym.set("data-asset", key)
        sym.set("data-source-file", asset["file"])
        sym.set("preserveAspectRatio", "xMidYMid meet")
        for child in body:
            sym.append(child)
        symbols[asset["symbol_id"]] = sym
        asset["symbol_box"] = view
        info[key] = {
            "symbol_id": asset["symbol_id"],
            "source_viewbox": [round(v, 3) for v in vb],
            "content_box": [round(v, 3) for v in view],
            "aspect": round(view[2] / view[3], 4),
            "geometry_hash": _geometry_hash(sym),
        }
    return symbols, info


def _viewbox_list(el):
    vb = el.get("viewBox") or ""
    vals = [float(v) for v in re.findall(r"[-+]?[0-9]*\.?[0-9]+", vb)]
    if len(vals) == 4:
        return [round(v, 3) for v in vals]
    return None


def _geometry_hash(el):
    """Geometry-only fingerprint: tags, structure and rounded coordinates."""
    parts = []

    def visit(node):
        tag = S.local(node.tag)
        if tag in ("linearGradient", "radialGradient", "filter", "style"):
            return
        nums = []
        for attr in ("d", "points", "x", "y", "x1", "y1", "x2", "y2", "cx",
                     "cy", "r", "rx", "ry", "width", "height", "transform"):
            v = node.get(attr)
            if v:
                nums.append("%s=%s" % (attr, re.sub(
                    r"-?\d+\.\d+", lambda m: "%.1f" % float(m.group(0)), v)))
        parts.append("%s[%s]" % (tag, ";".join(nums)))
        for child in S.children(node):
            visit(child)

    visit(el)
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------
# locate an object drawing inside a figure
# --------------------------------------------------------------------------

def _names_for(asset):
    names = {asset["key"], asset["id"]}
    if asset.get("label"):
        names.add(asset["label"])
    names.update(asset.get("aliases") or [])
    names.add(os.path.splitext(os.path.basename(asset.get("file") or ""))[0])
    out = set()
    for n in names:
        if not n:
            continue
        out.add(str(n).strip().lower())
        out.add(_slug(n))
    return {n for n in out if n}


def _attr_text(el):
    return " ".join(str(el.get(a) or "") for a in
                    ("id", "class", "data-asset", "data-role", "aria-label",
                     "inkscape:label")).lower()


def _shapeish_count(el):
    n = 0
    for child in el.iter():
        if child is el:
            continue
        if S.local(child.tag) in S.SHAPE_TAGS:
            n += 1
    return n


def _contains_text(el):
    return any(S.local(c.tag) in S.TEXT_TAGS for c in el.iter())


def find_targets(root, asset, fig_id):
    """Return [(element, how)] of drawings that represent this asset."""
    names = _names_for(asset)
    hits = []
    for el in root.iter():
        if not S.is_svg(el):
            continue
        tag = S.local(el.tag)
        raw = _attr_text(el)
        if not raw:
            continue
        if any(n and n in raw for n in names):
            if tag == "image":
                hits.append((el, "image-ref"))
            elif tag in ("g", "svg", "a"):
                if _shapeish_count(el) > 0:
                    hits.append((el, "group-id"))
            elif tag in S.SHAPE_TAGS:
                parent = _parent_map(root).get(el)
                if parent is not None and any(
                        n and n in _attr_text(parent) for n in names):
                    continue  # handled at the parent level
                hits.append((el, "shape-id"))
    # deduplicate: drop nested hits when an ancestor already matched
    parents = _parent_map(root)
    final = []
    for el, how in hits:
        anc = parents.get(el)
        nested = False
        while anc is not None:
            if any(a is anc for a, _ in hits):
                nested = True
                break
            anc = parents.get(anc)
        if not nested:
            final.append((el, how))
    return final


def _parent_map(root):
    parents = {}
    for parent in root.iter():
        for child in list(parent):
            parents[child] = parent
    return parents


def _local_bbox(el):
    boxes = [S.element_bbox(c, S.IDENTITY) for c in S.children(el)]
    boxes = [b for b in boxes if b]
    if not boxes and S.local(el.tag) in S.SHAPE_TAGS:
        return S.element_bbox(el, S.IDENTITY)
    return S.union_bbox(boxes)


def install_symbols(root, symbols):
    defs = None
    for el in S.children(root):
        if S.local(el.tag) == "defs":
            defs = el
            break
    if defs is None:
        defs = S.new("defs")
        root.insert(0, defs)
    present = {c.get("id") for c in S.children(defs)}
    for ident, sym in symbols.items():
        if ident not in present:
            defs.append(sym)
    return defs


def apply_assets(root, registry, symbols, fig_id, replace_text_anchored=True):
    """Replace every object drawing in ``root`` with its canonical symbol."""
    parents = _parent_map(root)
    report = []
    seen = set()
    for key, asset in registry["assets"].items():
        if asset["symbol_id"] not in symbols:
            continue
        targets = find_targets(root, asset, fig_id)
        if not targets and replace_text_anchored:
            targets = _text_anchored_targets(root, asset, parents)
        for el, how in targets:
            if id(el) in seen:
                continue
            seen.add(id(el))
            replaced = _replace_element(root, parents, el, key, asset)
            if replaced:
                report.append({"asset": key, "how": how,
                               "figure": fig_id, **replaced})
    return report


def _replace_element(root, parents, el, key, asset):
    """Swap ``el`` (a shape) or its graphic children (a group) for the symbol."""
    symbol_id = asset["symbol_id"]
    tag = S.local(el.tag)
    b = _local_bbox(el)
    if not b:
        return None
    w = max(1.0, b[2] - b[0])
    h = max(1.0, b[3] - b[1])
    use = S.new("use")
    use.set("href", "#" + symbol_id)
    use.set("{http://www.w3.org/1999/xlink}href", "#" + symbol_id)
    use.set("x", S.fmt_num(b[0]))
    use.set("y", S.fmt_num(b[1]))
    use.set("width", S.fmt_num(w))
    use.set("height", S.fmt_num(h))
    use.set("preserveAspectRatio", "xMidYMid meet")
    use.set("data-role", "icon")
    use.set("data-asset", key)
    use.set("data-icon-box", "%s %s %s %s" % (S.fmt_num(b[0]), S.fmt_num(b[1]),
                                              S.fmt_num(w), S.fmt_num(h)))

    if tag in S.SHAPE_TAGS:
        parent = parents.get(el)
        if parent is None:
            return None
        idx = list(parent).index(el)
        parent.remove(el)
        parent.insert(idx, use)
    else:
        for child in list(el):
            if S.local(child.tag) in S.TEXT_TAGS:
                continue
            el.remove(child)
        el.append(use)
        el.set("data-role", "icon")
        el.set("data-asset", key)
        old_id = el.get("id")
        if old_id:
            # the wrapper must not shadow the <symbol> id, otherwise a renderer
            # resolving url(#id) would find the wrapper (and loop)
            el.set("data-original-id", old_id)
            el.set("id", "grp-" + old_id)
    return {"x": round(b[0], 2), "y": round(b[1], 2),
            "w": round(w, 2), "h": round(h, 2), "scale": 1.0}


def _text_anchored_targets(root, asset, parents):
    """Fallback: an unlabelled icon sitting next to a matching caption."""
    names = _names_for(asset)
    labels = []
    for el in root.iter():
        if S.local(el.tag) != "text":
            continue
        txt = S.visible_text(el).strip().lower()
        if not txt:
            continue
        if any(n and (n in txt or txt in n) for n in names if len(n) > 2):
            labels.append(S.visible_text(el))
    if not labels:
        return []
    text_boxes = []
    for el in root.iter():
        if S.local(el.tag) != "text":
            continue
        txt = S.visible_text(el).strip()
        if txt in labels:
            b = S.element_bbox(el, S.IDENTITY)
            if b:
                text_boxes.append(b)
    candidates = []
    for el in root.iter():
        tag = S.local(el.tag)
        if tag not in ("g",):
            continue
        if _contains_text(el):
            continue
        n = _shapeish_count(el)
        if n < 1 or n > 6:
            continue
        b = _local_bbox(el)
        if not b:
            continue
        for tb in text_boxes:
            # icon above its caption, horizontally centred, icon-sized
            if (b[1] <= tb[1] and tb[1] - b[3] < 60
                    and abs((b[0] + b[2]) / 2 - (tb[0] + tb[2]) / 2) < 80):
                candidates.append(el)
                break
    uniq = []
    for el in candidates:
        if not any(el is u for u in uniq):
            uniq.append(el)
    return [(el, "text-anchored") for el in uniq[:1]]


def registry_document(registry, geometry, occurrences, fig_ids, symbols=None):
    """Build the reusable asset map written to ``config/assets_map.json``."""
    symbols = symbols or {}
    assets = {}
    for key, asset in registry["assets"].items():
        occ = [o for o in occurrences if o["asset"] == key]
        by_fig = {}
        for o in occ:
            by_fig.setdefault(o["figure"], []).append(
                {k: o[k] for k in ("x", "y", "w", "h", "scale", "how")})
        sym = symbols.get(asset["symbol_id"])
        assets[key] = {
            "id": key,
            "label": asset["label"],
            "aliases": asset["aliases"],
            "file": asset["file"],
            "source": {"file": asset["file"], "sha256": asset["sha256"]},
            "canonical_symbol": asset["symbol_id"],
            "symbol_viewbox": (sym.get("viewBox") if sym is not None else None),
            "symbol_use": '<use href="#%s" width="100" height="100"/>'
                          % asset["symbol_id"],
            "symbol_svg": (S.svg_string(sym, indent=False).split("\n", 1)[1].strip()
                           if sym is not None else None),
            "geometry": geometry.get(key, {}),
            "expected": asset["expected"],
            "placed": by_fig,
            "count": len(occ),
        }
    missing = []
    for key, asset in assets.items():
        for fig, n in (asset.get("expected") or {}).items():
            got = len(asset["placed"].get(fig) or [])
            if got < int(n):
                missing.append({"asset": key, "figure": fig, "expected": n,
                                "placed": got})
    return {
        "schema_version": "1.0",
        "skill": "series-figure-style",
        "kind": "asset-map",
        "series_id": registry.get("series_id"),
        "figures": list(fig_ids),
        "assets": assets,
        "missing": missing,
        "warnings": registry.get("warnings", []),
        "reuse": {
            "how": ("Add a new figure, give the object a group with "
                    "id/data-asset equal to the asset id (or place a caption "
                    "with the asset label), then run "
                    "`python3 scripts/serieskit.py extend --style config/style.lock.json "
                    "--assets config/assets_map.json --figure inputs/new.svg`."),
            "symbol_id_pattern": "asset-<id>",
        },
    }
