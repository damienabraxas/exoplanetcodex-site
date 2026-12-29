#!/usr/bin/env python3
"""Generate the Solar/Fe website model from committed Codex science artifacts."""

from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cno_selection  # noqa: E402
import fe2_record  # noqa: E402


SITE_ROOT = Path(__file__).resolve().parents[1]
#: One atlas, one label. The graded (RYA-850) and ungraded (band product) rows carry
#: `Kitt Peak solar atlas` and `kpno_solar_atlas` for the same instrument; printing
#: both makes one instrument look like two.
ATLAS_LABEL = "NSO Kitt Peak solar flux atlas"
POOR_NIST_CLASSES = {"C", "C+", "D", "D+", "E"}


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(line for line in handle if not line.startswith("#")))


def metadata(path: Path) -> dict[str, str]:
    result = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.startswith("#"):
                break
            if ":" in line:
                key, value = line[1:].split(":", 1)
                result[key.strip()] = value.strip()
    return result


def write_species_csv(source: Path, destination: Path, ion: str) -> int:
    """Publish one appendix-sized CSV from the element-wide pipeline artifact."""
    source_rows = rows(source)
    species_rows = [row for row in source_rows if row["element"] == "Fe" and row["ion"] == ion]
    if not species_rows:
        raise SystemExit(f"No Fe {ion} rows found in {source}")

    comments = []
    with source.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.startswith("#"):
                break
            comments.append(line)
    comments.extend([
        f"# appendix_species: Fe {ion}\n",
        "# website_export: species-specific subset; source rows are unchanged\n",
    ])

    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        handle.writelines(comments)
        writer = csv.DictWriter(handle, fieldnames=species_rows[0].keys())
        writer.writeheader()
        writer.writerows(species_rows)
    return len(species_rows)


def total(stat: str, syst: str) -> float:
    return math.hypot(float(stat), float(syst))


def git_head(root: Path) -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip()


#: Ryan, 2026-10-09: the Sun table's Status column is for VISITORS -- no Linear tickets, no
#: internal verdict jargon ("rya-587 budget", "gold · generated", "arbiter"). Four words,
#: derived from the data, never typed per element.
PUBLIC_STATUS = ("Published", "In progress", "Pending", "Curation owed")


def public_status(item: dict, science: Path) -> dict:
    """Published  -- the row's value comes from a published feed product, or the element has
                     its published appendix page (Fe I / Fe II);
       In progress -- a feed or appendix exists but nothing is published yet (we are on it);
       Pending    -- measured with a passing verdict, not yet through the publication pipeline;
       Curation owed -- everything else.
    The internal status is kept as `statusDetail` (search text, never rendered)."""
    raw = str(item.get("status") or "")
    sym = item.get("symbol")
    feed = science / f"data/products/solar/{sym}.json"
    if raw.startswith("published") or raw in ("gold \u00b7 generated", "arbiter \u00b7 generated"):
        label = "Published"
    elif item.get("appendixPath") or feed.exists():
        label = "In progress"
    elif raw == "pass":
        label = "Pending"
    else:
        label = "Curation owed"
    return {**item, "status": label, "statusDetail": raw}


def stamp_cache_bust(site: Path = SITE_ROOT) -> None:
    """Rewrite the Sun page's `?v=` on the report data + renderer to each file's own content
    hash. RYA-1230 added the cache-bust BY HAND (`?v=5fee27a1`) and nothing ever updated it,
    so every regenerated report since was masked by the cached copy -- Si published with its
    appendix and the live Sun table still rendered the pre-Si data (2026-10-09)."""
    import hashlib
    import re as _re
    page = site / "systems/sol/index.html"
    html = page.read_text(encoding="utf-8")
    for rel in ("assets/data/solar-report.generated.js", "assets/js/solar-report.js"):
        h = hashlib.sha256((site / rel).read_bytes()).hexdigest()[:12]
        html = _re.sub(r'(/' + _re.escape(rel) + r')\?v=[0-9A-Za-z]+', r'\1?v=' + h, html)
    page.write_text(html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--science-root", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=SITE_ROOT / "assets/data/solar-report.generated.js")
    args = parser.parse_args()
    science = args.science_root.resolve()
    cno_selection.set_line_table(science)   # RYA-1232: headline ranks by resolved lines

    perline_path = science / "data/products/solar/Fe_perline.csv"
    gold_path = science / "data/reference/solar/solar_abundances_v5.csv"
    tracker_path = science / "data/audit/element_status_tracker.csv"
    matrix_path = science / "data/results/rya850/rya850_element_table.csv"
    live_tracker_path = science / "data/results/rya935/live_tracker.html"
    live_status_path = science / "data/results/rya935/live_status.json"
    product_paths = [
        science / "data/results/rya847/gated/FeI_3000_3780_kpno_solar_atlas_SYNTH_products.csv",
        science / "data/results/rya847/gated/FeI_10000_12935_kpno_solar_atlas_SYNTH_products.csv",
        science / "data/results/rya847/gated/ts-lte/FeI_3800_6910_kpno_solar_atlas_PROFILEFIT_products.csv",
        science / "data/results/rya847/gated/gerber-nlte/FeI_3800_6910_kpno_solar_atlas_PROFILEFIT_products.csv",
    ]
    required = [perline_path, gold_path, tracker_path, matrix_path,
                live_tracker_path, live_status_path, *product_paths,
                *fe2_record.required_paths(science)]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise SystemExit("Missing required science artifacts:\n" + "\n".join(missing))

    perline = rows(perline_path)
    meta = metadata(perline_path)
    gold = next(row for row in rows(gold_path) if row["element"] == "Fe" and row["ion"] == "I")

    # 🔴 THE Fe I ELEMENT-TABLE ROW READS THE FEED, NOT THE GOLD RECORD (RYA-850/819).
    # It used to publish `gold["A_X"]` = 7.466, and that number is retired as a headline:
    # RYA-819 showed the Magic-2013 -0.05 correction that constructed it wrong in both
    # magnitude and shape, and RYA-850 promoted the graded laboratory-gf pool to the PRIMARY
    # reported value on 2026-09-13. The gold file is a write-once ratification record and is
    # NOT edited here -- it keeps its own account of what was ratified and why. The site
    # simply stops reading it for this row.
    #
    # The product selected is the one the Fe appendix already renders as the anchor, so the
    # two pages cannot disagree: Fe I, VIS, Reference Grade, the AGSS21 selector, the Amarsi
    # full-3D-NLTE treatment, on HARPS -- which this same report calls the "Primary
    # direct-solar dataset" in observingCoverage. `test_sun_table_matches_appendix_anchor`
    # pins the agreement, because a shared rule written twice is a rule that drifts.
    feed = json.loads((science / "data/products/solar/Fe.json").read_text(encoding="utf-8"))
    anchors = [q for q in feed["products"]
               if q["ion"] == "I" and q["band"] == "VIS" and q.get("grade") == "Reference Grade"
               and q.get("selector") == "ASPLUND_AGSS21" and q["route"] == "SYNTH"
               and q["treatment"] == "ENGINE-A-3DNLTE"
               and q["holding"] == "solar_harps_molecfit_corrected"]
    if len(anchors) != 1:
        raise SystemExit(f"expected exactly one HARPS Reference Amarsi VIS Fe I product, "
                         f"found {len(anchors)} -- refusing to guess the headline")
    anchor = anchors[0]
    tracker = next(row for row in rows(tracker_path) if row["element"] == "Fe")
    graded = [
        row for row in rows(matrix_path)
        if row["element"] == "Fe" and row["ion"] == "I" and row["primary_is_graded"] == "True"
    ]

    products = []
    for row in graded:
        products.append({
            "band": row["band"], "instrument": ATLAS_LABEL,
            "engine": row["engine"], "method": row["pool"],
            "value": float(row["A"]), "sigma": float(row["total_dex"]),
            "lineCount": int(row["n_lines"]), "role": "graded",
        })
    seen = set()
    for path in product_paths:
        for row in rows(path):
            key = (row["band"], row["instrument"], row["treatment"], row["handler"])
            if key in seen:
                continue
            seen.add(key)
            products.append({
                "band": row["band"], "instrument": ATLAS_LABEL,
                "engine": row["treatment"], "method": row["handler"],
                "value": float(row["A"]), "sigma": total(row["stat_dex"], row["syst_dex"]),
                "lineCount": int(row["n_lines"]), "role": "ungraded",
            })

    # 🔴 COUNT LINES, NOT ROWS (RYA-1229). These three counts fed a sentence that says
    # "near-UV Fe I LINES", and they used to be row counts -- which was the same number
    # only because the per-line product held one row per line. Since it became a
    # projection of the feed, a line appears once per PUBLISHED PRODUCT it is evidence
    # for, and the sentence silently went from "17 of 40" to "430 of 566": the same pool,
    # counted 14 times over. Dedupe on the line itself, by wavelength AND excitation
    # potential -- never wavelength alone (RYA-780/852).
    def _line_key(r):
        return (round(float(r["wavelength_air_A"]), 3),
                round(float(r["excitation_potential_eV"]), 3)
                if (r.get("excitation_potential_eV") or "").strip() not in ("", "nan")
                else None)

    uv_rows = [r for r in perline
               if r["element"] == "Fe" and r["ion"] == "I" and r["arm"] == "near-UV"]
    uv = {_line_key(r): r for r in uv_rows}
    nist = {k: r for k, r in uv.items() if r["gf_grade"].startswith("NIST:")}
    poor = {k: r for k, r in nist.items()
            if r["gf_grade"].split(":", 1)[1] in POOR_NIST_CLASSES}
    provenance = {
        "poolCount": len(uv), "nistClassCount": len(nist), "poorNistClassCount": len(poor),
        "poorClasses": sorted(POOR_NIST_CLASSES),
        "sentence": (
            f"{len(nist)} of {len(uv)} near-UV Fe I lines carry a citable NIST accuracy class; "
            f"{len(poor)} of those are in the C/C+/D/D+/E classes."
        ),
    }

    # ⚠️ AN ARBITRARY EIGHT BECOMES A DIFFERENT ARBITRARY EIGHT. This took the first
    # eight problem rows in FILE ORDER, which was stable only while the file's order was.
    # RYA-1229 changed the row set and the shown eight changed with it, for no reason a
    # reader could see. Ordered by wavelength, so the same eight are shown whatever order
    # the rows arrive in, and `problemCount` says how many there are in total so that
    # eight is never mistaken for all of them.
    problems = sorted(
        (r for r in perline if r["ion"] == "I" and r["status"] != "in_aggregate"),
        key=lambda r: (float(r["wavelength_air_A"]), r["reason_code"]))
    diagnostics = []
    diagnostic_keys = set()
    for row in problems:
        key = (round(float(row["wavelength_air_A"]), 3), row["reason_code"])
        if key in diagnostic_keys:
            continue
        diagnostic_keys.add(key)
        diagnostics.append({
            "line": f'{float(row["wavelength_air_A"]):.3f} Å',
            "category": row["reason_code"].replace("_", " ").lower(),
            "caption": row["reason_note"] or "Disposition emitted by the problem-line registry.",
            "status": row["status"],
        })
        if len(diagnostics) == 8:
            break
    n_problem_lines = len({(round(float(r["wavelength_air_A"]), 3), r["reason_code"])
                           for r in problems})

    # 🔴 RYA-906 — select the secondary product by its PHYSICS, not by the spelling of
    # its label. This was `p["engine"] == "ENGINE-B-NLTE"`, the same compare-against-a-
    # label shape RYA-869 was filed about; there it silently matched nothing, here a bare
    # `next()` would raise StopIteration and take the whole report down. Prefer the axis
    # columns the science repo now emits (route/scale/model), fall back to the legacy
    # label for artifacts that predate them, and say plainly what was being looked for.
    def _is_nlte_synth(p):
        route, scale = p.get("route"), p.get("scale")
        if route and scale:
            return route == "synth" and scale != "1D-LTE"
        return p.get("engine") == "ENGINE-B-NLTE"

    secondary = next(
        (p for p in products if p["band"] == "VIS" and _is_nlte_synth(p)), None)
    if secondary is None:
        raise SystemExit(
            "no VIS NLTE-synthesis product found (route=synth, scale!=1D-LTE, legacy "
            "label ENGINE-B-NLTE). The Solar report names one as its secondary; refusing "
            "to render a page that silently drops it.")
    atomic_numbers = {
        "Li": 3, "C": 6, "N": 7, "O": 8, "Na": 11, "Mg": 12, "Al": 13,
        "Si": 14, "P": 15, "S": 16, "K": 19, "Ca": 20, "Sc": 21, "Ti": 22,
        "V": 23, "Cr": 24, "Mn": 25, "Fe": 26, "Co": 27, "Ni": 28, "Cu": 29,
        "Zn": 30, "Sr": 38, "Y": 39, "Zr": 40, "Ba": 56, "Eu": 63,
    }
    names = {
        "Li":"Lithium", "C":"Carbon", "N":"Nitrogen", "O":"Oxygen", "Na":"Sodium",
        "Mg":"Magnesium", "Al":"Aluminium", "Si":"Silicon", "P":"Phosphorus", "S":"Sulfur",
        "K":"Potassium", "Ca":"Calcium", "Sc":"Scandium", "Ti":"Titanium", "V":"Vanadium",
        "Cr":"Chromium", "Mn":"Manganese", "Co":"Cobalt", "Ni":"Nickel", "Cu":"Copper",
        "Zn":"Zinc", "Sr":"Strontium", "Y":"Yttrium", "Zr":"Zirconium", "Ba":"Barium", "Eu":"Europium",
    }
    # 🔴 EVERY element row comes from the GENERATED tracker (RYA-654), not from the
    # gold reference. The gold file is a write-once ratification record: it carries a
    # blank A_X for every CURATION-OWED element and its `ion` column still reads I for
    # species measured as II (Ba, Sr, Y, Zr, Eu). Reading it for the front table threw
    # away every measured non-Fe value and mislabelled five species.
    # Asplund+2021 Table 2, not the gold record's asplund2021 column (Na 6.24 / Li 1.05 there).
    from asplund2021 import TABLE2
    asplund_of = {el: v for el, (v, _s) in TABLE2.items()}

    def optional(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    # 🔴 CNO NOW HAS PUBLISHED PRODUCTS, AND THE TABLE MUST NOT DISAGREE WITH THEM.
    # The tracker carries the phase_c verdict, which for C/N/O measured a different pool
    # than the published feed: the table read C 8.491 and O 8.735 while the appendix pages
    # those same rows LINK TO read 8.469 and 8.894. Two carbon abundances on one site.
    #
    # data/products/solar/<El>.json is the source of truth for a published product
    # (RYA-1034: "a product is published HERE or it does not exist"), so the headline for
    # an element WITH products is taken from it -- the same landmark the appendix shows.
    # Elements with no published feed keep the tracker verdict exactly as before.
    # RYA-1230: the pick is `cno_selection.headline` -- the SAME function the appendix
    # header uses, so the Sun table and the element page cannot disagree. Best VIS
    # Reference Grade product, else the best product of any band; ranked Reference Grade,
    # then treatment (3D-NLTE first), then line count, then total sigma.
    def published_landmark(symbol):
        feed_path = science / f'data/products/solar/{symbol}.json'
        if not feed_path.exists():
            return None
        feed = json.loads(feed_path.read_text(encoding='utf-8'))
        prods = cno_selection.fill_grades(feed.get('products', []), science)
        # RYA-1232/1233: Asplund+2021's own method where we have its recipe (C/N/O families,
        # Si/Al line set) -- the SAME function the element page uses; else the best product.
        comb = cno_selection.literature_headline(prods, symbol)
        if comb is not None:
            n_lines = sum(int(f['product'].get('n_lines') or 0) for f in comb['families'])
            best = {'A': comb['A'], 'n_lines': n_lines, 'grade': 'Reference Grade',
                    'uncertainty': True, '_asplund': comb}
            return best, comb['sigma'], feed.get('version')
        best = cno_selection.anchor_product(prods, symbol) or cno_selection.headline(prods, symbol)
        # Mg has a deliberate two-ion Asplund recipe. Until both published-set
        # ions exist, keep the combined headline pending but still show the
        # best available HARPS VIS product in the element table, matching the
        # per-element display rule used for other elements.
        if best is None and symbol == 'Mg':
            vis = [p for p in prods
                   if p.get('ion') == 'I'
                   and p.get('band') == 'VIS'
                   and p.get('holding') == 'solar_harps_molecfit_corrected']
            if vis:
                best = min(vis, key=cno_selection.rank_key)
        if best is None:
            return None
        return best, cno_selection.total_sigma(best), feed.get('version')

    other_elements = []
    tracker_rows = rows(tracker_path)
    # Mg's feed is now versioned, but phase_c has not yet ratified an Mg
    # tracker row.  The website can still expose its measured product while
    # retaining the honest combined-ion hold in the status text.
    if not any(r.get('element') == 'Mg' for r in tracker_rows):
        tracker_rows.append({
            'element': 'Mg', 'ion': 'I', 'verdict': 'published',
            'confidence': 'Deep Grade', 'method': 'best available HARPS VIS Mg I product',
            'verdict_value': '', 'sigma': '', 'n_lines': '', 'delta_vs_asplund': ''})
    # RYA-1268: the tracker lists the elements phase_c knew. One it never listed (Zn) had a
    # published feed and an element page but no row here; the feed is what earns the row.
    for path in sorted((science / 'data/products/solar').glob('*.json')):
        symbol = path.stem
        if symbol in atomic_numbers and symbol != 'Fe' and published_landmark(symbol) is not None \
                and not any(r.get('element') == symbol for r in tracker_rows):
            tracker_rows.append({
                'element': symbol, 'ion': 'I', 'verdict': 'published', 'confidence': '',
                'method': '', 'verdict_value': '', 'sigma': '', 'n_lines': '',
                'delta_vs_asplund': ''})
    for row in tracker_rows:
        symbol = row["element"]
        if symbol == "Fe" or symbol not in atomic_numbers:
            continue
        value = optional(row["verdict_value"])
        item = {
            "atomicNumber": atomic_numbers[symbol], "symbol": symbol,
            "ion": row["ion"], "name": names[symbol],
            # The tracker's own verdict + tier, not a re-derived label.
            "status": (row["verdict"] or "no verdict").lower(),
            # The gold record's tier vocabulary (owed / gold / gf_floor) is obsolete and read
            # "owed" on published rows (Ryan 2026-10-28); the row shows its value only.
            "tier": "",
            "method": row["method"],
            "asplund": optional(asplund_of.get(symbol)),
            # RYA-844: an element with no ratified value keeps a row and states why,
            # rather than being dropped from the table.
            "measurementNote": "" if value is not None else (row["method"] or ""),
        }
        # Every element with a generated appendix page is linked (Ni was missed by a hand list).
        if row["ion"] == "I" and (SITE_ROOT / f"systems/sol/elements/{symbol.lower()}/index.html").exists():
            item["appendixPath"] = f"/systems/sol/elements/{symbol.lower()}/"
        required_selector = cno_selection.REQUIRED_FAMILY_SELECTORS.get(symbol)
        if required_selector and row["ion"] == "I":
            feed_path = science / f'data/products/solar/{symbol}.json'
            # not `products`: that name is the Fe rows' list, emitted below (RYA-1315)
            family = json.loads(feed_path.read_text()).get('products', []) if feed_path.exists() else []
            hold = cno_selection.headline_hold(family, symbol)
            if hold:
                value = None
                item['measurementNote'] = hold
                item['status'] = 'combined abundance pending'
        published = published_landmark(symbol) if row["ion"] == "I" else None
        if published is not None:
            best, sigma_total, feed_version = published
            item["primaryValue"] = {
                "value": round(best["A"], 4),
                "sigmaTotal": round(sigma_total, 4),
                "lineCount": best.get("n_lines"),
            }
            if best.get("_asplund"):
                _c = best["_asplund"]
                if _c.get("kind") == "line_set":
                    item["method"] = (f'Asplund+2021 line set, {_c["n_lines"]} lines on '
                                      f'{_c["families"][0]["product"].get("instrument")}: ' + ", ".join(
                        f'{f["family"]} {f["product"].get("band")} {f["A"]:.3f}' for f in _c["families"])
                        + f' ({symbol}.json v{feed_version})')
                else:
                    item["method"] = ("Asplund+2021 combination of " + ", ".join(
                        f'{f["family"]} {f["A"]:.3f}' for f in _c["families"]) + f' ({symbol}.json v{feed_version})')
            else:
                item["method"] = (f'{best.get("instrument")} {best.get("band")} · '
                                  f'{best.get("selector") or "full pool"} · {best.get("treatment")} '
                                  f'({best.get("grade")}, {symbol}.json v{feed_version})')
            item["measurementNote"] = ""
            # RYA-1230: a published product's status is the FEED's, not the tracker's
            # phase_c verdict (N read "curation-owed" for a gf floor the RCA refuted).
            item["status"] = ("published \u00b7 " + str(best.get("grade") or "graded").lower()
                              + (" \u00b7 rya-587 budget" if best.get("uncertainty") else ""))
            asp = asplund_of.get(symbol)
            item["delta"] = (round(best["A"] - float(asp), 4)
                             if asp not in (None, "") else None)
        elif value is not None:
            item["primaryValue"] = {
                "value": value,
                "sigmaTotal": optional(row["sigma"]),
                "lineCount": optional(row["n_lines"]),
            }
            # Publish the tracker's own delta rather than recomputing it here — a
            # number declared in two places is the RYA-845 defect.
            item["delta"] = optional(row["delta_vs_asplund"])
        other_elements.append(item)
    other_elements.sort(key=lambda item: item["atomicNumber"])

    fe2 = fe2_record.build(science, perline)

    # RYA-935 Al evidence is intentionally a product record, not a ratified
    # abundance. Preserve each band/engine/value/error-bar tuple for the Al
    # appendix's Fe-style presentation.
    live_status = json.loads(live_status_path.read_text(encoding="utf-8"))
    # The evidence rows are a snapshot of feed products; each shows the feed's Asplund 2021
    # sigma when the feed carries one, matched on identity and value.
    evidence_keys = ("element", "ion", "band", "instrument", "holding", "tier", "selector",
                     "treatment", "A")
    feed_sigma = {}
    for element in ("Fe", "Al"):
        for q in json.loads((science / f"data/products/solar/{element}.json")
                            .read_text(encoding="utf-8")).get("products", []):
            if q.get("sigma_asplund") is not None:
                feed_sigma[tuple(q.get(k) for k in evidence_keys)] = (
                    float(q["sigma_asplund_stat"]), float(q["sigma_asplund_syst"]))
    def evidence_sigma(row):
        return feed_sigma.get(tuple(row.get(k) for k in evidence_keys),
                              (float(row["sigma_stat"]), float(row["sigma_syst"])))
    def product_display(row):
        declared = str(row.get("display") or "").strip()
        if declared:
            return declared
        fallback = {
            "ENGINE-A": "EW · 1D-NLTE · Bergemann",
            "ENGINE-B": "Synth · 1D-LTE",
            "ENGINE-B-NLTE": "Synth · 1D-NLTE · Gerber",
        }
        return fallback.get(row.get("treatment"), row.get("treatment") or "unspecified")
    al_products = []
    for row in live_status.get("products", []):
        if row.get("element") != "Al" or row.get("ion") != "I":
            continue
        al_products.append({
            "band": row.get("band", ""),
            "instrument": row.get("instrument", ""),
            "holding": row.get("holding"),
            "engine": row.get("treatment") or "unspecified",
            "method": row.get("handler", ""),
            "displayName": product_display(row),
            "telluric": "not declared — holding absent" if not row.get("holding") else row.get("telluric_applied", "not declared"),
            "value": float(row["A"]),
            "sigma": math.hypot(*evidence_sigma(row)),
            "sigmaStat": evidence_sigma(row)[0],
            "sigmaSys": evidence_sigma(row)[1],
            "lineCount": row.get("n_lines"),
            "role": "RYA-935 evidence",
        })
    al_bands = []
    al_instruments = []
    for product in al_products:
        if product["band"] not in al_bands:
            al_bands.append(product["band"])
        if product["instrument"] not in al_instruments:
            al_instruments.append(product["instrument"])
    al_coverage = [
        {
            "instrument": instrument,
            "band": band,
            "state": "present" if any(p["instrument"] == instrument and p["band"] == band for p in al_products) else "gap",
            "range": "",
        }
        for instrument in al_instruments for band in al_bands
    ]
    fe_evidence_products = []
    for row in live_status.get("products", []):
        if row.get("element") != "Fe" or row.get("ion") != "I":
            continue
        fe_evidence_products.append({
            "band": row.get("band", ""),
            "instrument": row.get("instrument", ""),
            "holding": row.get("holding"),
            "engine": row.get("treatment") or "unspecified",
            "method": row.get("handler", ""),
            "displayName": product_display(row),
            "telluric": "not declared — holding absent" if not row.get("holding") else row.get("telluric_applied", "not declared"),
            "value": float(row["A"]),
            "sigma": math.hypot(*evidence_sigma(row)),
            "sigmaStat": evidence_sigma(row)[0],
            "sigmaSys": evidence_sigma(row)[1],
            "lineCount": row.get("n_lines"),
            "role": "RYA-935 evidence",
        })
    fe_evidence_bands = []
    fe_evidence_instruments = []
    for product in fe_evidence_products:
        if product["band"] not in fe_evidence_bands:
            fe_evidence_bands.append(product["band"])
        if product["instrument"] not in fe_evidence_instruments:
            fe_evidence_instruments.append(product["instrument"])
    fe_evidence_coverage = [
        {
            "instrument": instrument,
            "band": band,
            "state": "present" if any(p["instrument"] == instrument and p["band"] == band for p in fe_evidence_products) else "gap",
            "range": "",
        }
        for instrument in fe_evidence_instruments for band in fe_evidence_bands
    ]

    iron_rows = [
        {"atomicNumber":26,"symbol":"Fe","ion":"I","name":"Iron","status":"gold · generated","appendixPath":"/systems/sol/elements/fe/","referenceKeys":["asplund2021","lodders2025","scott2015","bergemann2012"],
         # ⚠️ stat AND sys are now POPULATED. The old note said "no artifact splits the
         # ratified anchor into stat/sys, so those stay absent rather than invented" -- true
         # of the gold row, but the feed product splits it, so the table can stop showing a
         # total-only bar.
         "primary":{"value":float(anchor["A"]),
                    "sigmaStat":float(anchor["sigma_asplund_stat"] if anchor.get("sigma_asplund") is not None else anchor["sigma_stat"]),
                    "sigmaSys":float(anchor["sigma_asplund_syst"] if anchor.get("sigma_asplund") is not None else anchor["sigma_syst_complete"]),
                    "sigmaTotal":float(cno_selection.total_sigma(anchor)),
                    "lineCount":int(anchor["n_lines"]),
                    "sigmaBasis":f"Fe.json v{feed['version']} — {anchor['holding']}, "
                                 f"{anchor['grade']}, Amarsi 3D-NLTE (RYA-850 primary)"},
         "secondary":{"value":secondary["value"],"sigmaStat":None,"sigmaSys":None,"sigmaTotal":secondary["sigma"],"lineCount":secondary["lineCount"]},
         "asplund":float(gold["asplund2021"]),"products":products,"diagnostics":diagnostics,"diagnosticsShown":len(diagnostics),"problemCount":n_problem_lines,"provenance":provenance,
         "downloadPath":"/assets/data/solar/FeI_perline.csv"},
        # RYA-876: Fe II is its own species row and its own page. The value is READ
        # from the post-disposition band product (RYA-877 -> RYA-880); the 7.500 that
        # used to sit here was the element tracker's 2026-07-14 number.
        fe2,
    ]
    report = {
        "mode": "generated", "target": "Sun",
        "observingCoverage": [
            # RYA-1271: only the four instruments the published solar products are measured
            # on (holdings_manifest_registry.csv; band edges from config/synth_bands.yaml).
            # UVES, NIRPS and ACE-FTS are held but not used, so they are not shown.
            {"band":"Visible","range":"3780–6910 Å","instrument":"HARPS · ESO 3.6 m","role":"Direct sunlight","status":"in use","detail":"10 S1D exposures · R ≈ 115,000 · ESO 1102.D-0954(A) · telluric-corrected with molecfit"},
            {"band":"Near-UV to near-IR","range":"3000–13000 Å","instrument":"Kitt Peak solar atlas (NSO FTS)","role":"Ground-based solar flux atlas","status":"in use","detail":"Two independent telluric corrections, each its own product: our molecfit fit and Kurucz (2005)"},
            {"band":"Visible to near-IR","range":"from 4047 Å","instrument":"IAG solar flux atlas","role":"Second, independent solar atlas","status":"in use","detail":"Published already telluric-corrected (Reiners et al. 2016; Baker et al. 2020); also sets the continuum uncertainty"},
            {"band":"Y / J / H / K","range":"0.98–2.48 µm","instrument":"CRIRES+ · Vesta","role":"Sunlight reflected off the asteroid Vesta","status":"in use","detail":"Telluric-corrected with molecfit per night (J, H, K); Y from the Elgueta et al. (2026) reduction"},
        ],
        "bibliography": {
            "asplund2021":{"label":"Asplund, Amarsi & Grevesse (2021), The chemical make-up of the Sun","url":"https://doi.org/10.1051/0004-6361/202140445","role":"Primary 3D non-LTE solar abundance scale"},
            "lodders2025":{"label":"Lodders, Bergemann & Palme (2025), Solar System Elemental Abundances","url":"https://doi.org/10.1007/s11214-025-01146-w","role":"Solar-system abundance comparison"},
            "scott2015":{"label":"Scott et al. (2015), The elemental composition of the Sun II","url":"https://doi.org/10.1051/0004-6361/201424110","role":"Iron-group abundance reference"},
            "bergemann2012":{"label":"Bergemann et al. (2012), Non-LTE line formation of Fe","url":"https://doi.org/10.1111/j.1365-2966.2012.21687.x","role":"Fe non-LTE comparison"},
            "denhartog2019":{"label":"Den Hartog et al. (2019), Atomic transition probabilities for UV and blue lines of Fe II","url":"https://doi.org/10.3847/1538-4365/ab322e","role":"Primary-laboratory Fe II gf referee (2250–3280 Å + 4173–4584 Å)"},
            "melendez2009":{"label":"Meléndez & Barbuy (2009), Both accurate and precise gf-values for Fe II lines","url":"https://doi.org/10.1051/0004-6361/200811302","role":"Fe II log gf source; Table 1 L/S flags separate laboratory-normalised from solar-fitted"},
            "reiners2016":{"label":"Reiners et al. (2016), The IAG solar flux atlas","url":"https://doi.org/10.1051/0004-6361/201527530","role":"Optical/near-IR atlas"},
            # RYA-1271: labels and links copied from data/refs/bibliography.csv.
            "amarsi_grevesse2026":{"label":"Amarsi & Grevesse (2026), Solar chemical composition","url":"https://arxiv.org/abs/2608.23155","role":"Updated solar abundance reference"},
            "baker2020":{"label":"Baker, Blake & Reiners (2020), The IAG Solar Flux Atlas: Telluric Correction","url":"https://doi.org/10.3847/1538-4365/ab6a1c","role":"Telluric-corrected IAG atlas"},
            "kurucz2005_irradiance":{"label":"Kurucz (2005), Solar flux atlas with telluric lines removed","url":"http://kurucz.harvard.edu/sun/irradiance2005/","role":"Second telluric correction of the Kitt Peak atlas"},
            "smette2015":{"label":"Smette et al. (2015), Molecfit: a general tool for telluric absorption correction","url":"https://doi.org/10.1051/0004-6361/201423932","role":"Telluric correction for HARPS, Kitt Peak and CRIRES+"},
            "elgueta2026":{"label":"Elgueta et al. (2026), Gaia FGK Benchmark Stars: Selecting Infrared Lines","url":"https://doi.org/10.1051/0004-6361/202659148","role":"CRIRES+ Vesta solar spectrum (Y band) and infrared line selection"},
        },
        "pageReferenceKeys":["asplund2021","amarsi_grevesse2026","lodders2025","reiners2016","baker2020","kurucz2005_irradiance","smette2015","elgueta2026"],
        "references":[{"name":"Asplund et al. 2021","value":7.46,"sigma":0.04},{"name":"Lodders et al. 2025","value":7.51,"sigma":0.05}],
        "elements": [public_status(e, science) for e in iron_rows + other_elements],
        "alEvidence": {
            "products": al_products,
            "coverageGrid": al_coverage,
            "bands": al_bands,
            "reference": {"name": "Asplund et al. 2021", "value": 6.43, "sigma": 0.04},
        },
        "feEvidence": {"products": fe_evidence_products, "coverageGrid": fe_evidence_coverage},
        "reproducibility":{"generator":"scripts/generate_solar_report.py","version":"1.0.0","sourceArtifact":"data/products/solar/Fe_perline.csv","instrument":"Kitt Peak solar atlas + Solar gold v5","gitCommit":git_head(science),"productCommit":meta.get("commit_sha"),"goldVersion":meta.get("gold_version"),"generatedAt":meta.get("generated_utc")},
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("window.SOLAR_REPORT = " + json.dumps(report, indent=2, ensure_ascii=False) + ";\n", encoding="utf-8")
    download_fe1 = SITE_ROOT / "assets/data/solar/FeI_perline.csv"
    download_fe2 = SITE_ROOT / "assets/data/solar/FeII_perline.csv"
    count_fe1 = write_species_csv(perline_path, download_fe1, "I")
    count_fe2 = write_species_csv(perline_path, download_fe2, "II")
    live_destination = SITE_ROOT / "assets/data/rya935"
    live_destination.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(live_tracker_path, live_destination / "live_tracker.html")
    shutil.copyfile(live_status_path, live_destination / "live_status.json")
    print(f"generated {args.output.relative_to(SITE_ROOT)}")
    print(f"wrote {download_fe1.relative_to(SITE_ROOT)} ({count_fe1} rows)")
    print(f"wrote {download_fe2.relative_to(SITE_ROOT)} ({count_fe2} rows)")
    print(f"published RYA-935 tracker snapshot to {live_destination.relative_to(SITE_ROOT)}")
    print(provenance["sentence"])
    for finding in fe2["staleInputs"]:
        # the finding names its own category; not all of them are stale inputs
        print(f"{finding.get('category', 'stale input').upper()}: {finding['artifact']} · "
              f"Fe II {finding['engine']}: {finding['artifactLineCount']} lines vs "
              f"{finding['publishedLineCount']} published")


if __name__ == "__main__":
    main()
    stamp_cache_bust()
