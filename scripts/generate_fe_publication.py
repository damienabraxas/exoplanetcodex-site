#!/usr/bin/env python3
"""Build the Fe appendices and share graphic from a pinned science checkout.

Fe.json owns product membership and every product value. Committed proof,
line-list and reference artifacts supply information that the feed does not carry.
Missing line evidence is exported explicitly, never replaced with an older pool.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import shutil
import subprocess
import sys
from pathlib import Path
from appendix_tables import standardize_tables, TABLE_RENDERER_SHA256

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'assets/data/fe-publication'
BANDS = ['near-UV', 'VIS', 'red-optical', 'NIR', 'H']
# RYA-1223 / RYA-1226. Option B (Ryan, 2026-09-19) published the complete bands first and
# HELD near-UV until RYA-1226 wired its measured uncertainty components. RYA-1226 has now
# landed (PR #559): six of the eight near-UV Fe rows carry a complete, validated RYA-587
# budget -- the first products in the feed to carry one at all -- so the band is no longer
# held and no longer reads "systematic under development".
#
# ⚠️ WHAT REMAINS IS NARROWER AND IS SAID PLAINLY RATHER THAN DROPPED. Two Fe I molecfit rows
# keep a legacy bar because their xi pool MOVED (Fe I 3427.119 A rails at xi = 1.10), so
# stellar.xi is an honest HOLD and an incomplete budget must not publish. And on the six that
# did migrate, 81.6% of the published variance is a single term -- profile_ew, measured by
# RYA-1220 on N I at 8216 A, a different element, band and holding. That is a real property
# of the published bar, so a reader is told rather than left to infer it from a wide bar.
#
# The dict is kept (rather than deleted now that nothing is "held") because a band-level
# caveat is a recurring need; the next one is a one-line change.
HELD_BANDS = {'near-UV': 'Uncertainty budget closed for six of eight rows (RYA-1226); '
                         'two Fe I Kitt Peak/molecfit rows keep a legacy bar pending their '
                         'microturbulence bracket. On the migrated rows most of the quoted '
                         'systematic is a conservative profile-width term carried from a '
                         'measurement in another band.'}
LABELS = {'harps': 'HARPS', 'crires_plus': 'CRIRES+',
          'kpno_solar_atlas': 'Kitt Peak', 'iag_fts_solar_atlas': 'IAG'}
CYAN, GOLD, BG = '#63dce6', '#ebc77c', '#081219'
VERSION = '1.0.0'



#: Plain-language names for published-line-set selectors (site rule: no internal IDs). The
#: same wording the C/N/O/Si/Al pages use (generate_cno_publication.INDICATOR_NAMES).
SELECTOR_NAMES = {'SET-FE_AGSS21': 'Asplund et al. 2021 lines',
                  'ASPLUND_AGSS21': 'Asplund et al. 2021 lines',
                  'SET-FE_RYA1397_REDOPT': 'Fe I 8293.513 Å supplemental line',
                  'SET-FEII_RYA1397_7515': 'Fe II 7515.830 Å supplemental line',
                  'SET-FEII_RYA1397_7220': 'Fe II 7222.391 Å supplemental line'}



def sig(p):
    """Published sigma: Asplund 2021's convention (`sigma_asplund`), else the row's own total."""
    return p['sigma_asplund'] if p.get('sigma_asplund') is not None else p['sigma_reported']

def selector_label(p):
    return SELECTOR_NAMES.get(str(p.get('selector')), p.get('selector'))

def esc(value):
    return html.escape(str(value))


def read_csv(path):
    return pd.read_csv(path, comment='#', low_memory=False)


def write_csv(name, records):
    keys = list(dict.fromkeys(k for r in records for k in r))
    with (OUT / name).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys, lineterminator='\n')
        w.writeheader()
        w.writerows({k: json.dumps(v, ensure_ascii=False, sort_keys=True)
                     if isinstance(v, (dict, list)) else v for k, v in r.items()} for r in records)


def label(p):
    return f"{LABELS.get(p['instrument'], p['instrument'])} · {p['display']} · {p['grade']}"


def held(p):
    return p.get('adoption') == 'EXPERIMENTAL-NOT-ADOPTED'


def forest(products, reference, name, social=False):
    """Use the feed's completed uncertainty, including xi exactly once."""
    height = 4.7 if social else max(3.5, len(products) * .78 + 1.2)
    fig, ax = plt.subplots(figsize=(12 if social else 14, height), facecolor=BG)
    ax.set_facecolor(BG)
    ref, sigma = reference['asplund2021'], reference['sigma_external']
    ax.axvspan(ref-sigma, ref+sigma, color=GOLD, alpha=.12)
    ax.axvline(ref, color=GOLD, lw=1.2)
    labels = []
    for y, p in enumerate(products):
        color = GOLD if p['tier'] != 'ALL' else CYAN
        if held(p):
            color = '#f07848'
        ax.errorbar(p['A'], y, xerr=sig(p), fmt='o',
                    color=color, mfc=color if p['tier'] != 'ALL' else BG,
                    capsize=3, lw=1.2, markersize=5)
        text = label(p)
        if social:
            text = f"{LABELS[p['instrument']]} {p['band']} · {p['display']}\n{p['grade']} · n={p['n_lines']}"
        else:
            text += f"\n{p['holding']} · {selector_label(p)}\n{p['route']} · {p['treatment']}"
        labels.append(text)
        ax.text(1.025, y, f"{p['A']:.3f} ± {sig(p):.3f}" + ('*' if p.get('sigma_reported_caveat') else '') +
                ('' if social else f"  n={p['n_lines']}"),
                transform=ax.get_yaxis_transform(), va='center', color=color, fontsize=9)
    ax.set_yticks(range(len(products)), labels, color='#dae4eb', fontsize=9 if social else 8)
    ax.invert_yaxis()
    ax.tick_params(axis='x', colors='#b8c8d3')
    ax.tick_params(axis='y', length=0, pad=12)
    ax.set_xlabel('A(Fe) · bar: uncertainty as Asplund 2021 quote it', color='#b8c8d3', fontsize=9)
    caveats = [p['sigma_reported_caveat'] for p in products if p.get('sigma_reported_caveat')]
    if caveats:
        footnote = '* Lower-bound uncertainty; microturbulence term unavailable.' if all('LOWER BOUND' in c for c in caveats) else '* Reported uncertainty is qualified; see source product CSV.'
        fig.text(.02, .01, footnote, color='#b8c8d3', fontsize=8)
    ax.set_title(f"{'Solar iron · HARPS + CRIRES+' if social else 'Solar iron · HARPS / Kitt Peak arm comparison' if name == 'harps-arm-offset-dark' else 'Solar iron · ' + name}\n"
                 f"Asplund et al. 2021: {ref:.2f} ± {sigma:.2f}", color=CYAN, loc='left', pad=20, fontsize=13)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.grid(axis='x', alpha=.12)
    fig.subplots_adjust(left=.44 if social else .48, right=.81, top=.81 if social else .89, bottom=.17 if social else .13)
    stem = 'fe-social-forest' if social else name
    fig.savefig(OUT / (stem+'.svg'), facecolor=BG, transparent=False, metadata={'Date': None}, bbox_inches='tight', pad_inches=.25)
    if social or name == 'harps-arm-offset-dark':
        fig.savefig(OUT / (stem+'.png'), dpi=180, facecolor=BG, bbox_inches='tight', pad_inches=.25)
    plt.close(fig)


def line_exports(science, products):
    sys.path.insert(0, str(science / 'scripts'))
    import rya515_fe_perline_provenance as proof
    canonical = read_csv(science / 'data/linelists/canonical_gf.csv')
    canonical = canonical[canonical.species.isin(['Fe I', 'Fe II'])]
    records, coverage = [], []
    for p in products:
        path, reason = proof.perline_path(p)
        # The MLP route has a different, explicit sidecar schema.
        mlp = p['treatment'] == 'ENGINE-A-3DNLTE'
        if mlp:
            candidate = science / p['provenance']['copied_to'].replace('_products.csv', '_per_line.csv')
            if candidate.is_file():
                path, reason = str(candidate), 'resolved from product provenance'
        if not path and p.get('selector') in ('SET-FE_RYA1397_REDOPT', 'SET-FEII_RYA1397_7515', 'SET-FEII_RYA1397_7220'):
            source = science / p['provenance']['copied_to']
            suffix = f"_{p['treatment']}_lines.csv"
            stem = source.name.removesuffix('_products.csv').removesuffix('_ENGINE-A')
            candidate = source.with_name(stem + suffix)
            if candidate.is_file():
                path, reason = str(candidate), 'resolved from committed product sidecar'
        entry = {k: p.get(k) for k in ['publication_id', 'ion', 'band', 'instrument', 'holding', 'tier', 'selector', 'route', 'treatment', 'A', 'n_lines']}
        if path:
            df = read_csv(path)
            if mlp:
                df = df[df.a_3dnlte.notna() & df.in_domain.eq(True)]
                df = df.rename(columns={'a_3dnlte': 'abundance', 'elo_eV': 'ep_eV'})
            else:
                df = df[df.in_aggregate.eq(True)]
            if len(df) != p['n_lines'] or abs(df.abundance.median()-p['A']) > .0006:
                path, reason = None, 'per-line count or median does not reproduce the live product'
        if path:
            for _, r in df.iterrows():
                if p['tier'] == 'ALL':
                    continue  # requested download is the graded pool
                gf = canonical[(canonical.species == 'Fe '+p['ion']) &
                               ((canonical.wavelength_air_A-r.wavelength_air_A).abs() <= .005)]
                if pd.notna(r.get('ep_eV')):
                    gf = gf[(gf.excitation_potential_eV-r.ep_eV).abs() <= .02]
                values = gf.log_gf.dropna().unique()
                source_gf = r.get('loggf', r.get('loggf_asplund', np.nan))
                loggf = source_gf if pd.notna(source_gf) else values[0] if len(values) == 1 else None
                records.append({**entry, 'wavelength_air_A': r.wavelength_air_A,
                                'abundance': r.abundance, 'ep_eV': r.get('ep_eV'),
                                'log_gf': loggf, 'gf_basis': 'per-line artifact' if pd.notna(source_gf) else
                                'unique canonical_gf match' if len(values) == 1 else 'unresolved canonical_gf match',
                                'perline_artifact': str(Path(path).relative_to(science))})
        coverage.append({**entry, 'resolved': bool(path), 'reason': reason,
                         'perline_artifact': str(Path(path).relative_to(science)) if path else ''})
    write_csv('Fe_graded_perline.csv', records)
    write_csv('Fe_perline_coverage.csv', coverage)
    return records, coverage


def diagnostics(science, products):
    result = []
    rules = read_csv(science / 'data/catalog/line_curation_exclusions.csv').fillna('')
    rule = rules[rules.astype(str).apply(lambda c: c.str.contains('CH G-band')).any(axis=1)].iloc[0]
    import rya515_fe_perline_provenance as proof
    source = 'data/catalog/line_curation_exclusions.csv'
    wl = float(rule.wavelength_air_A)
    linelist = read_csv(science / 'data/linelists/linelist_solar.csv')
    transitions = linelist[(linelist.wavelength_air_A-wl).abs() <= proof.FIT_HALF_WIDTH_A]
    write_csv('FeII_CH_window.csv', transitions.fillna('').to_dict('records'))
    fig, ax = plt.subplots(figsize=(11, 4), facecolor=BG)
    ax.set_facecolor(BG)
    for title, group, color in [('CH', transitions[transitions.element=='CH'], CYAN),
                                ('Other transitions', transitions[transitions.element!='CH'], '#89939c')]:
        ax.vlines(group.wavelength_air_A, 0, group.central_depth, color=color, label=f'{title} (n={len(group)})')
    ax.axvline(wl, color=GOLD, linestyle='--', label=f'Curated Fe II {wl:.3f}')
    ax.set_xlabel('Air wavelength [Å]', color='white')
    ax.set_ylabel('Catalogued central depth', color='white')
    ax.tick_params(colors='white'); ax.legend(fontsize=8, labelcolor='white', frameon=False)
    fig.tight_layout(); fig.savefig(OUT / 'fe2-ch-artifact.svg', metadata={'Date': None}, transparent=True); plt.close(fig)
    result.append(('CH G-band artifact', 'fe2-ch-artifact.svg',
                   str(rule.reason)+' · '+str(rule.evidence)+' The plot shows the committed transition census in the proof generator’s fit window; it is not a synthetic spectrum.', source))
    lever_path = 'data/results/rya1207/nearuv_molecular_lever.json'
    lever = json.loads((science / lever_path).read_text())['the_lever_measured_PAIRED']
    fig, ax = plt.subplots(figsize=(9, 4), facecolor=BG)
    ax.set_facecolor(BG)
    measurements = {ion+' '+k: v for ion in ['Fe_I_dex', 'Fe_II_dex'] for k, v in lever[ion].items()}
    ax.barh(list(measurements), list(measurements.values()), color=CYAN)
    ax.tick_params(colors='white', labelsize=8)
    ax.set_xlabel('A(Fe) change, molecules ON - OFF [dex]', color='white')
    fig.tight_layout(); fig.savefig(OUT / 'nearuv-opacity.svg', metadata={'Date': None}, transparent=True); plt.close(fig)
    result.append(('Near-UV molecular opacity', 'nearuv-opacity.svg', lever['method'], lever_path))
    # Compare like-for-like live Fe II products by engine, without averaging arms.
    vis = [p for p in products if p['ion']=='II' and p['band']=='VIS']
    forest(vis, REFERENCE, 'harps-arm-offset-dark')
    result.append(('HARPS arm offset', 'harps-arm-offset-dark.png',
                   'Current Fe II VIS products, separated by holding and engine. The arm offset persists after the curated CH artifact was removed.',
                   'data/products/solar/Fe.json'))
    h = [p for p in products if p['band']=='H' and p['instrument']=='crires_plus']
    fig, ax = plt.subplots(figsize=(10, 3.5), facecolor=BG)
    ax.set_facecolor(BG)
    ys = range(len(h))
    ax.barh(ys, [p['n_lines'] for p in h], color=CYAN, label='Measured / included')
    ax.barh(ys, [p['n_excluded'] for p in h], left=[p['n_lines'] for p in h], color='#596773', label='Excluded / not served')
    ax.set_yticks(list(ys), [p['display'] for p in h], color='white', fontsize=8)
    ax.tick_params(axis='x', colors='white'); ax.set_xlabel('Line count', color='white'); ax.legend(fontsize=8, labelcolor='white', frameon=False, loc='lower left', bbox_to_anchor=(0, 1.02), ncol=2)
    fig.tight_layout(); fig.savefig(OUT / 'crires-h-coverage.svg', metadata={'Date': None}, transparent=True); plt.close(fig)
    result.append(('CRIRES+ H model coverage', 'crires-h-coverage.svg',
                   'Included and excluded line counts from each current product. Excluded rows are not automatically failed fits; the per-line reason distinguishes unavailable NLTE coverage.',
                   'data/products/solar/Fe.json'))
    census_path = 'data/audit/rya515_fe_perline/fe2_blend_census.csv'
    census = read_csv(science / census_path)
    depth = census.obs_depth.dropna()
    saturation = f"Committed proof census: {len(depth)} line/holding records; {100*(depth > .70).mean():.0f}% have observed depth > 0.70. Median observed log10(EW[mÅ]/λ[Å]) = {census.obs_rew.median():.3f}. In consistent Å units this is {census.obs_rew.median()-3:.3f}. These diagnostics characterize the audited saturated pool, not every newly added product."
    return result, saturation


def section(title, body):
    return f'<section class="fe-section"><h2>{esc(title)}</h2>{body}</section>'


def appendix_references(science, ion, records, products):
    bibliography = {r['doi']: r for r in csv.DictReader((science/'data/refs/bibliography.csv').open())}
    wanted = {
        '10.1051/0004-6361/202140445': 'AGSS21 Solar reference and the green literature comparison; Table A.2 defines the Reference Grade Fe I line set.',
        '10.1007/s11214-025-01146-w': 'Table 6 present-day Solar composition, shown as the gold literature comparison.'}
    if any('3DNLTE' in p['treatment'] for p in products):
        wanted['10.1051/0004-6361/202244542'] = 'The Amarsi 3D non-LTE iron correction grid used by the displayed products.'
    if any('Gerber' in p['display'] for p in products):
        wanted['10.1051/0004-6361/202243673'] = 'The Gerber Turbospectrum non-LTE synthesis implementation named in the model rows.'
    canonical = read_csv(science/'data/linelists/canonical_gf.csv')
    canonical = canonical[(canonical.key_z==26) & (canonical.ion==(1 if ion=='I' else 2))]
    # Cite only laboratory sources whose actual gf matches a resolved exported line.
    for r in records:
        if r['ion'] != ion: continue
        hits = canonical[(abs(canonical.wavelength_air_A-float(r['wavelength_air_A'])) <= .02)
                         & (abs(canonical.excitation_potential_eV-float(r['ep_eV'])) <= .01)
                         & (abs(canonical.log_gf-float(r['log_gf'])) <= .001)]
        for doi in hits.gf_source_doi.dropna():
            if doi in bibliography:
                wanted[doi] = f'Laboratory transition probabilities used in the resolved Fe {ion} per-line evidence. Coverage and unresolved products are listed in the downloads.'
    return [dict(authors=bibliography[doi]['authors'], year=bibliography[doi]['year'],
                 title=bibliography[doi]['title'], doi=doi, url='https://doi.org/'+doi, role=role)
            for doi, role in wanted.items()]


def render_page(ion, products, feed, meta, reference, records, coverage, plots, saturation, science):
    own = [p for p in products if p['ion'] == ion]
    body = f'<p class="fe-stamp">Fe.json v{esc(feed["version"])} · {len(own)} Fe {ion} products · {len(products)} total</p>'
    anchors = [p for p in products if p['ion']=='I' and p['instrument']=='harps'
               and p['holding']=='solar_harps_molecfit_corrected' and p['band']=='VIS'
               and p['grade']=='Reference Grade' and p['selector']=='ASPLUND_AGSS21'
               and p['treatment']=='ENGINE-A-3DNLTE' and p['route']=='SYNTH']
    if len(anchors) != 1:
        raise ValueError('The selected HARPS Fe I reference anchor is missing or ambiguous')
    anchor = anchors[0]
    body += f'<p class="fe-anchor">Solar Fe I anchor: {anchor["A"]:.3f} ± {sig(anchor):.3f}</p><p>HARPS · Reference Grade · Amarsi 3D-NLTE · n = {anchor["n_lines"]}. The selected Fe I product anchors this Solar appendix; products and engines are not averaged together.</p>'
    highlights = []
    for band in BANDS:
        candidates = [p for p in own if p['band']==band and not held(p)]
        selected = []
        if ion == 'I' and band == 'VIS':
            for holding in ['solar_kpno_molecfit_corrected', 'solar_harps_molecfit_corrected']:
                matches = [p for p in candidates if p['holding'] == holding
                           and p['grade'] == 'Reference Grade' and p['selector'] == 'ASPLUND_AGSS21'
                           and p['route'] == 'SYNTH' and p['treatment'] == 'ENGINE-A-3DNLTE']
                if len(matches) != 1:
                    raise ValueError(f'Expected one reference Amarsi VIS product for {holding}')
                selected.extend(matches)
        elif candidates:
            selected = [min(candidates, key=lambda p: (sig(p), p['publication_id']))]
        for p in selected:
            spectrum = 'uv' if band == 'near-UV' else 'visible' if band in ('VIS', 'red-optical') else 'ir'
            product_label = label(p)
            if ion == 'I' and band == 'VIS':
                instrument_label = 'Kitt Peak Molecfit' if p['instrument'] == 'kpno_solar_atlas' else 'HARPS'
                product_label = f"{instrument_label} · Synth · 3D-NLTE · Amarsi · {p['grade']}"
            hold = HELD_BANDS.get(band)
            notice = f'<p class="fe-hold">{esc(hold)}</p>' if hold else ''
            highlights.append(f'<article class="fe-highlight-{spectrum}" data-highlight-product="{p["publication_id"]}"><h3>{esc(band)}</h3><strong>{p["A"]:.3f} ± {sig(p):.3f}</strong><p>{esc(product_label)} · n = {p["n_lines"]}</p>{notice}</article>')
    body += section('Highlighted band products', '<div class="fe-highlights">'+''.join(highlights)+'</div>')
    # 🔴 REFUSE A FOREST WITH AN EMPTY SECTION. RYA-1213's Reference tier published 19
    # plot_grid sections whose cells resolved to NOTHING, because the renderer's
    # line_set fallback knew GRADED and DEEPGRADED and not REFERENCE. The page built, the
    # tests passed, and the forest drew a SECOND Kitt Peak and a SECOND HARPS under labels
    # identical to the graded section beside them with every row reading N/A -- 68
    # products, the whole Reference tier, invisible. A section that resolves zero cells is
    # a broken join, never "a model nobody measured": real N/A rows are scattered across
    # sections, a broken join empties one outright. The check runs through the RENDERER's
    # own index so there is one implementation of the identity key, not two.
    join = json.loads(subprocess.check_output([
        'node', '-e',
        "const fs=require('fs'); const {gridJoinReport}=require('./assets/js/element-products.js'); "
        "const x=JSON.parse(fs.readFileSync(0,'utf8')); "
        "process.stdout.write(JSON.stringify(gridJoinReport(x.feed,x.ion)));"
    ], input=json.dumps({'feed': feed, 'ion': ion}), text=True, cwd=ROOT))
    if join['emptySections']:
        raise SystemExit(
            'REFUSED: %d of %d plot_grid sections for Fe %s resolve NOT ONE product, so the '
            'forest would render them as duplicate instrument headings with nothing under '
            'them:\n  %s\nThe plot_grid cell keys and the renderer\'s product index '
            'disagree on the identity -- fix the join, do not hide the section.'
            % (len(join['emptySections']), join['sections'], ion,
               '\n  '.join(join['emptySections'])))
    print('  forest join: %d/%d cells resolved across %d sections, 0 empty'
          % (join['resolved'], join['cells'], join['sections']))

    # Render the established component with its original band/holding/model hierarchy.
    forest_html = subprocess.check_output([
        'node', '-e',
        "const fs=require('fs'); const {forest}=require('./assets/js/element-products.js'); "
        "const x=JSON.parse(fs.readFileSync(0,'utf8')); process.stdout.write(forest(x.feed,x.ion,x.reference));"
    ], input=json.dumps({'feed': feed, 'ion': ion, 'reference': reference}), text=True, cwd=ROOT)
    guide = '<p class="product-section-intro"><strong>How to read this forest.</strong> Each measured row is a separate abundance product for an instrument, holding, line pool and treatment; engines are never averaged together. Each bar is the uncertainty as Asplund et al. 2021 quote it: line-to-line scatter, the 3D-model term and the NLTE term (at least 0.03 dex). Atomic-data and observational terms are not in the bar, as in Asplund; they stay in the full error budget attached to the row. Green and gold regions mark the Asplund and Lodders literature values and uncertainties, not pass/fail gates. Grades describe the line pool’s provenance and selection, not the quality of an engine. Reddish-orange mean-3D / Frankenstein rows are experimental and not adopted. <span class="deep-grade-key">Yellow rows are Deep Grade: strong lines that saturate, kept but less certain than the other grades.</span> Unmeasured model rows remain N/A.</p>'
    definitions = {
        'Reference Grade': 'An externally published reference line pool, using that reference’s line selection and oscillator strengths; the current Fe reference products use AGSS21. This is a provenance category, not a promise that every line has an individual primary-laboratory uncertainty.',
        'Codex Grade': 'The vetted Codex pool of primary-laboratory oscillator strengths, restricted to lines at or below the adopted feature-depth gate.',
        'Deep Grade': 'The corresponding laboratory-data pool above that depth gate. These stronger lines extend coverage but require particular care with saturation and blends.',
        'Ungraded': 'A supplemental line selection. For these supplemental Fe products, the adopted strengths carry no published per-line uncertainty. The full budgets include measured telluric and microturbulence terms.'}
    grades = list(dict.fromkeys(p['grade'] for p in own))
    if set(grades) - definitions.keys():
        raise ValueError('A new feed grade needs a sourced explanation')
    glossary = '<details><summary>Grades and model labels</summary><ul>'+''.join(
        '<li><strong>'+esc(g)+'.</strong> '+esc(definitions[g])+'</li>' for g in definitions if g in grades)+'</ul>'
    glossary += '<p><strong>1D-LTE</strong> uses a one-dimensional atmosphere with atomic populations in local thermodynamic equilibrium. <strong>1D-NLTE</strong> allows departures from that equilibrium; the named implementation supplies the correction or synthesis treatment.</p>'
    if any('3DNLTE' in p['treatment'] for p in own):
        glossary += '<p><strong>3D-NLTE (Amarsi)</strong> includes three-dimensional atmospheric structure and non-LTE line formation; these products apply the published Amarsi correction grid to a 1D baseline.</p>'
    if any(held(p) for p in own):
        glossary += '<p><strong>Mean-3D / Frankenstein</strong> combines a spatially and temporally averaged 3D atmosphere with the Gerber synthesis route. Averaging removes the full 3D fluctuations and velocity field; this experimental hybrid is not a full 3D calculation or an adopted engine.</p>'
    glossary += '<p><strong>Synthesis</strong> fits the spectral line profile.'
    if any(p['route'] in ('EW', 'PROFILEFIT') for p in own):
        glossary += ' <strong>EW</strong> infers abundance from a line’s integrated absorption (equivalent width).'
    glossary += ' See <a href="/method/">Methodology</a> for the full model, line-selection and uncertainty procedures.</p></details>'
    body += '<section class="product-section"><h2>Error-bar forest</h2>'+guide+glossary+forest_html+'</section>'
    accessible = '<details><summary>Read all product values, including alternate line sets and experiments</summary><ul>'+''.join(
        f'<li data-product-id="{p["publication_id"]}"'+(' class="is-deep"' if p.get('grade') == 'Deep Grade' else '')+'>'
        f'{esc(label(p))} · {esc(p["holding"])} · {esc(selector_label(p))} · {esc(p["route"])} · {esc(p["treatment"])}: '
        f'{p["A"]:.3f} ± {sig(p):.3f} (Asplund 2021 convention); n={p["n_lines"]}; ξ {esc(p.get("xi_state") or "unmeasured")}'
        + (' · '+esc(p['sigma_reported_caveat']) if p.get('sigma_reported_caveat') else '')
        + (' · experimental, not adopted' if held(p) else '')+'</li>' for p in own)+'</ul></details>'
    body += accessible
    context = ('Fe I supplies the bulk of the neutral-iron line statistics used for the Solar abundance reference. Separate instruments, line pools and treatments test the stability of that reference; their differences remain visible.' if ion == 'I' else 'Fe II traces singly ionized iron and is retained as an ionization and consistency diagnostic alongside Fe I, not an independent headline to average with it. The current resolved pool contains strong, saturation-sensitive lines and documented blend exclusions; the diagnostics below distinguish those limitations from model and holding differences.')
    body += section('Solar iron context', '<p>'+context+'</p>')
    for title, key in [('Near-UV opacity — report and noted', 'opacity_note'), ('Frankenstein — experimental, pending the Bride', 'adoption_note')]:
        source_products = products if key == 'adoption_note' else own
        notes = list(dict.fromkeys(p[key] for p in source_products if p.get(key)))
        if notes:
            count = f'<p>{sum(held(p) for p in products)} experimental products remain available in the Fe I product values and downloads.</p>' if key == 'adoption_note' else ''
            body += section(title, count+''.join('<p>'+esc(n)+'</p>' for n in notes))
    if ion == 'II':
        body += section('Saturation characterization', '<p>'+esc(saturation)+'</p>')
    body += section('Problem-line and model diagnostics', ''.join(
        f'<figure><h3>{esc(title)}</h3><img class="fe-diagnostic" src="/assets/data/fe-publication/{path}?v={meta["generator_sha256"][:12]}" alt="{esc(title)}"><figcaption>{esc(caption)} <a href="{meta["source_url"]}/{source}">Source evidence</a></figcaption></figure>'
        for title, path, caption, source in plots))
    missing = [r for r in coverage if not r['resolved'] and r['tier'] != 'ALL']
    gf_missing = sum(r['log_gf'] is None for r in records)
    body += section('Download the evidence', f'<p>{len(records)} graded per-line measurements exported. Evidence for {len(missing)} graded products is missing or does not reproduce the feed; {gf_missing} exported lines lack an unambiguous gf match. The download is explicitly incomplete until those upstream records are supplied.</p><ul>'+''.join(
        f'<li><a download href="/assets/data/fe-publication/{path}">{label_}</a></li>' for path, label_ in [
            ('Fe_graded_perline.csv','Graded per-line abundances (CSV)'), ('Fe_products.csv','All product fields (CSV; nested fields preserved as JSON)'),
            ('Fe_perline_coverage.csv','Per-product line-evidence coverage (CSV)'), ('Fe.json','Source Fe.json')])+'</ul>')
    body += section('Reproducibility', f'<p>Generator {esc(meta["generator"])} v{VERSION}<br>Science source commit <code>{meta["source_commit"]}</code><br>Fe.json v{esc(feed["version"])} · feed timestamp {esc(feed["updated_at"])}<br>Generated {esc(meta["generated_at"])}<br>Feed SHA-256 <code>{meta["feed_sha256"]}</code></p><p><a href="/assets/data/rya935/live_tracker.html">Refreshed product tracker</a> · <a href="/assets/data/fe-publication/manifest.json">Build manifest</a> · <a href="/systems/sol/elements/{"fe-ii" if ion=="I" else "fe"}/">Fe {"II" if ion=="I" else "I"} appendix</a></p>')
    references = appendix_references(science, ion, records, own)
    body += section('References', '<ul>'+''.join(
        f'<li>{esc(r["authors"])} ({esc(r["year"])}). <a href="{esc(r["url"])}">{esc(r["title"])}</a> (doi: {esc(r["doi"])}). {esc(r["role"])}</li>' for r in references)+'</ul>')
    pdf_name = f'solar_fe_{ion.lower()}_appendix.pdf'
    pdf_link = f'<p><a download href="/assets/docs/appendices/{pdf_name}">Download PDF — Solar Fe {ion} appendix</a></p>'
    # This semantic report is the single rendered body consumed by both exports.
    from element_appendix_pdf import make_report, render_pdf
    body = standardize_tables(body, own, 'Fe', ion)
    for selector, label_text in SELECTOR_NAMES.items():
        body = body.replace(selector, esc(label_text))
    meta['table_renderer_sha256'] = TABLE_RENDERER_SHA256
    report = make_report(f'Solar Fe {ion} appendix', 'Sun', 'Fe', ion, body, meta, own)
    report['references'] = references
    report['image_background'] = BG
    report['anchor_product'] = anchor
    report_path = OUT / f'solar_fe_{ion.lower()}_appendix.report.json'
    report_path.write_text(json.dumps(report, indent=2)+'\n')
    render_pdf(report, ROOT / 'assets/docs/appendices' / pdf_name, ROOT)
    body = body.replace('<section class="fe-section"><h2>Download the evidence</h2>', '<section class="fe-section"><h2>Download the evidence</h2>'+pdf_link)
    page = ROOT / f'systems/sol/elements/{"fe" if ion=="I" else "fe-ii"}/index.html'
    template = page.read_text()
    start, end = template.index('  <main'), template.index('</main>')+len('</main>')
    template = template[:start]+'  <main class="container fe-publication">\n'+body+'\n  </main>'+template[end:]
    import re
    template = re.sub(r'<script src="/assets/(?:js/(?:element-products|solar-report)|data/solar-report.generated)[^"]*"></script>\n?', '', template)
    template = re.sub(r'<link rel="stylesheet" href="/assets/css/(?:product-matrix)[^"]*">', '', template)
    template = re.sub(r'<p class="page-subtitle">.*?</p>', f'<p class="page-subtitle">Fe {ion} · measured products, uncertainty and reproducible evidence</p>', template)
    template = re.sub(r'<meta name="description" content="[^"]*">',
                      f'<meta name="description" content="Generated Solar Fe {ion} appendix: band-sectioned uncertainty forests, current products, problem-line evidence and reproducible downloads.">', template)
    if '/assets/css/element-products.css' not in template:
        template = template.replace('</head>', '  <link rel="stylesheet" href="/assets/css/element-products.css">\n</head>')
    if '/assets/css/fe-publication.css' not in template:
        template = template.replace('</head>', '  <link rel="stylesheet" href="/assets/css/fe-publication.css">\n</head>')
    # Version-stamp the page's own stylesheets so a change reaches readers at once (Pages
    # caches unstamped assets for 10 minutes; the Deep Grade highlight hid behind that).
    for sheet in ('fe-publication', 'element-products'):
        css_version = hashlib.sha256((ROOT / f'assets/css/{sheet}.css').read_bytes()).hexdigest()[:12]
        template = re.sub(rf'/assets/css/{sheet}\.css(?:\?[^" ]*)?',
                          f'/assets/css/{sheet}.css?v='+css_version, template)
    page.write_text('\n'.join(line.rstrip() for line in template.splitlines())+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--science-root', type=Path, required=True)
    args = parser.parse_args()
    science = args.science_root.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    raw = (science / 'data/products/solar/Fe.json').read_bytes()
    feed = json.loads(raw)
    source_commit = subprocess.check_output(['git', '-C', str(science), 'rev-parse', 'HEAD'], text=True).strip()
    # Refuse unstamped local edits to science inputs; the tracker itself is regenerated.
    if subprocess.check_output(['git', '-C', str(science), 'diff', 'HEAD', '--', 'data/products/solar/Fe.json'], text=True):
        raise SystemExit('Fe.json differs from the source commit')
    products = [dict(p, publication_id=f'Fe-{i:03d}') for i, p in enumerate(feed['products'])]
    tracker = json.loads((science / 'data/results/rya935/live_status.json').read_text())
    actual = [p for p in tracker['products'] if p['element']=='Fe']
    for p, t in zip(products, actual):
        for key in ['ion','band','holding','selector','route','treatment','A','sigma_reported','n_lines']:
            if p.get(key) != t.get(key):
                raise SystemExit(f'Tracker differs from feed: {key}')
    if len(actual) != len(products):
        raise SystemExit('Tracker product count differs from feed')
    global REFERENCE
    REFERENCE = dict(tracker['reference']['FeI'], best_external='Asplund, Amarsi & Grevesse 2021')
    plt.rcParams.update({'font.family': 'monospace', 'svg.fonttype': 'path', 'svg.hashsalt': 'fe-publication-v1'})
    font = ROOT / 'assets/fonts/SpaceMono-Regular.ttf'
    if font.exists():
        from matplotlib import font_manager
        font_manager.fontManager.addfont(str(font))
        plt.rcParams['font.family'] = 'Space Mono'
    records, coverage = line_exports(science, products)
    plots, saturation = diagnostics(science, products)
    write_csv('Fe_products.csv', products)
    (OUT / 'Fe.json').write_bytes(raw)
    meta = {'generator':'scripts/generate_fe_publication.py', 'version':VERSION,
            'source_commit':source_commit, 'source_url':f'https://github.com/damienabraxas/exoplanetcodex/blob/{source_commit}',
            'generated_at':tracker['generated'], 'feed_version':feed['version'],
            'feed_sha256':hashlib.sha256(raw).hexdigest(), 'products':len(products),
            'perline_rows':len(records), 'resolved_products':sum(r['resolved'] for r in coverage),
            'held_products':sum(held(p) for p in products),
            'generator_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'pdf_generator':'scripts/element_appendix_pdf.py',
            'pdf_generator_sha256':hashlib.sha256((ROOT/'scripts/element_appendix_pdf.py').read_bytes()).hexdigest(),
            'pdf_brand_sha256':hashlib.sha256((ROOT/'scripts/codex_doc_brand.py').read_bytes()).hexdigest(),
            'supplemental_sources':list(dict.fromkeys(['data/linelists/canonical_gf.csv', 'data/refs/bibliography.csv', 'docs/catalog/model_registry_notes.md',
                                    'data/linelists/linelist_solar.csv', 'data/reference/solar/CURRENT',
                                    'data/audit/rya515_fe_perline/fe2_blend_census.csv',
                                    'data/results/rya935/live_status.json']+[p[3] for p in plots]))}
    meta['table_renderer_sha256'] = TABLE_RENDERER_SHA256
    (OUT / 'manifest.json').write_text(json.dumps(meta, indent=2)+'\n')
    for ion in ['I','II']:
        render_page(ion, products, feed, meta, REFERENCE, records, coverage, plots, saturation, science)
    # Matplotlib leaves spaces at the ends of SVG path lines. Keep the generated
    # XML equivalent while avoiding whitespace-only failures in review diffs.
    for svg in OUT.glob('*.svg'):
        svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n')
    dest = ROOT / 'assets/data/rya935'
    for name in ['live_status.json','live_tracker.html']:
        shutil.copyfile(science / 'data/results/rya935' / name, dest / name)
    print(json.dumps(meta, indent=2))


if __name__ == '__main__':
    main()
