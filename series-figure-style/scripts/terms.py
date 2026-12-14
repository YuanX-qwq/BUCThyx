"""Terminology normalisation for figure labels (``terms.csv``).

The CSV may use any of the common layouts::

    canonical,variants,note
    OD600,"OD 600;OD-600;optical density at 600 nm",unitless absorbance

    term,aliases
    OD600,OD 600|OD-600

    preferred;deprecated
    OD600;OD 600

Everything that is not recognised as a header becomes a two-column mapping
(canonical, variants).  Replacement is case-insensitive on token boundaries so
numbers, units and unrelated words are never touched.
"""

from __future__ import annotations

import csv
import os
import re

import svgcore as S

_CANON_KEYS = ("canonical", "term", "preferred", "standard", "label", "name",
               "correct", "target", "canonical_term", "canonical_label")
_VARIANT_KEYS = ("variants", "variant", "aliases", "alias", "synonyms",
                 "synonym", "deprecated", "wrong", "avoid", "alternatives",
                 "variants_regex", "nonstandard")
_NOTE_KEYS = ("note", "notes", "comment", "reason", "rationale", "scope")
_VARIANT_SPLIT = re.compile(r"\s*[;|]\s*")
_ALT_SPLIT = re.compile(r"\s+/\s+")


def load_terms(path):
    out = {"source": path, "terms": [], "variants": {}, "warnings": []}
    if not path or not os.path.isfile(path):
        return out
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            rows = list(csv.reader(f, dialect))
    except OSError as exc:
        out["warnings"].append("cannot read terms file: %s" % exc)
        return out

    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if not rows:
        return out

    header = [c.strip().lower() for c in rows[0]]
    canon_idx = var_idx = note_idx = None
    for i, h in enumerate(header):
        if canon_idx is None and any(k == h or k in h for k in _CANON_KEYS):
            canon_idx = i
        elif var_idx is None and any(k == h or k in h for k in _VARIANT_KEYS):
            var_idx = i
        elif note_idx is None and any(k == h or k in h for k in _NOTE_KEYS):
            note_idx = i
    body = rows[1:] if (canon_idx is not None and var_idx is not None) else rows
    if canon_idx is None:
        canon_idx = 0
    if var_idx is None:
        var_idx = 1 if len(header) > 1 else 0

    for row in body:
        if len(row) <= max(canon_idx, var_idx):
            continue
        canonical = (row[canon_idx] or "").strip()
        if not canonical:
            continue
        raw = (row[var_idx] or "").strip()
        variants = []
        for piece in _VARIANT_SPLIT.split(raw) if raw else []:
            for sub in _ALT_SPLIT.split(piece):
                sub = sub.strip().strip('"').strip("'")
                if sub and sub != canonical:
                    variants.append(sub)
        note = (row[note_idx] or "").strip() if (note_idx is not None
                                                  and len(row) > note_idx) else ""
        out["terms"].append({"canonical": canonical, "variants": variants,
                             "note": note})
        for v in variants:
            out["variants"][v] = canonical
    # longest variants first so "optical density at 600 nm" beats "OD600"
    out["order"] = sorted(out["variants"].keys(), key=len, reverse=True)
    return out


def _token_pattern(variant):
    left = r"(?<![0-9A-Za-z])" if variant[:1].isalnum() else ""
    right = r"(?![0-9A-Za-z])" if variant[-1:].isalnum() else ""
    return left + re.escape(variant) + right


def normalise_text(text, terms):
    """Return (new_text, [(old, new), ...]) applying every known variant."""
    if not text or not terms.get("variants"):
        return text, []
    changes = []
    out = text
    for variant in terms.get("order") or sorted(terms["variants"], key=len,
                                                reverse=True):
        canonical = terms["variants"][variant]
        pattern = re.compile(_token_pattern(variant), re.IGNORECASE)
        if not pattern.search(out):
            continue
        # A label that is exactly the variant also takes the canonical casing;
        # inside a sentence the rest of the wording is left untouched.
        whole = re.compile(r"^\s*" + _token_pattern(variant) + r"\s*$",
                           re.IGNORECASE)
        if whole.match(out):
            new = canonical
        else:
            new = pattern.sub(canonical, out)
        if new != out:
            changes.append((variant, canonical))
            out = new
    return out, changes


def apply_terms(root, terms):
    """Rewrite every text node in the tree; returns a report."""
    report = {"replacements": [], "changed_nodes": 0, "terms_applied": []}
    if not terms.get("variants"):
        return report
    applied = set()
    for el in root.iter():
        if S.local(el.tag) not in ("text", "tspan"):
            continue
        if el.text:
            new, changes = normalise_text(el.text, terms)
            if changes:
                el.text = new
                report["changed_nodes"] += 1
                for old, canon in changes:
                    report["replacements"].append({"figure_text": old,
                                                   "canonical": canon})
                    applied.add(canon)
        for child in S.children(el):
            if S.local(child.tag) == "tspan" and child.tail:
                new, changes = normalise_text(child.tail, terms)
                if changes:
                    child.tail = new
                    report["changed_nodes"] += 1
                    for old, canon in changes:
                        report["replacements"].append({"figure_text": old,
                                                       "canonical": canon})
                        applied.add(canon)
    report["terms_applied"] = sorted(applied)
    return report


def term_document(terms, per_figure):
    return {
        "schema_version": "1.0",
        "skill": "series-figure-style",
        "kind": "term-map",
        "source": os.path.basename(terms.get("source") or ""),
        "terms": terms.get("terms", []),
        "replacements": per_figure,
        "rule": ("canonical spelling from the case glossary; replacements are "
                 "case-insensitive and token-bounded, values/units untouched"),
    }
