"""References for an ATOMIC-only element's appendix (RYA-1233), resolved from records.

`cno_references.reconcile` is C/N/O-specific (CNO grids, adjudication files, molecular
deliveries). For an element measured on atomic lines alone, every source is already
recorded in the science repo, so nothing here is typed per element:
  line set   -> data/reference/line_sets/REGISTRY.csv `bibliography_key` (SET-<NAME>)
  gf         -> the DOIs in each product's own transition_data `line_sources`, joined to
                data/refs/bibliography.csv by DOI; plus that source's recorded lineage
  engine     -> 1D-LTE: Turbospectrum (gerber2023); ENGINE-A: the Amarsi 2020 GALAH grid
  context    -> asplund2021 + lodders2025, and the litscan comparison sources by DOI
A product whose gf DOI or line set is not in the bibliography RAISES -- an appendix never
cites a source it cannot resolve.
"""
import csv
import json
import re
import yaml

from cno_references import LAYER_ORDER

#: Ti artifacts carry per-line provenance cells longer than csv's 128 KiB default.
csv.field_size_limit(2**31 - 1)

BIB = 'data/refs/bibliography.csv'
SETS = 'data/reference/line_sets/REGISTRY.csv'
#: A gf source's recorded LINEAGE: Amarsi & Asplund 2017 adopt Garz 1973 renormalised to
#: O'Brian & Lawler 1991 lifetimes (bibliography row amarsi2017_si; RYA-1233 Garz Table 1).
GF_LINEAGE = {'amarsi2017_si': ['garz1973', 'obrian1991']}
ENGINE_A_GRID = 'amarsi2020_galah'
#: Elements whose ENGINE-A grid is not the Amarsi 2020 GALAH one: (bibliography key, grid CSV,
#: provenance file), as config/constants.py wires them in the science repo.
ENGINE_A_GRIDS = {'Ti': ('mallinson2024', 'Ti_Mallinson2024_PySME.csv',
                         'Ti_Mallinson2024_PySME.csv.prov.json'),
                  'Cr': ('bergemann_cescutti2010', 'Cr_Bergemann2010_MPIA.csv',
                         'Cr_Bergemann2010_MPIA.prov.json'),
                  # RYA-724 / RYA-402: S runs on the Amarsi et al. 2025 departure grid (Zenodo 17064337).
                  'S': ('amarsi2025_s', 'S_Amarsi2025_PySME.csv',
                        'S_Amarsi2025_PySME.prov.json')}


def reconcile_atomic(science, element, feed, audit):
    paths = {BIB, SETS}
    with (science / BIB).open(newline='') as fh:
        bib = {r['key']: r for r in csv.DictReader(fh)}
    by_doi = {r['doi'].strip().lower(): k for k, r in bib.items() if r.get('doi', '').strip()}
    with (science / SETS).open(newline='') as fh:
        set_key = {r['set_name']: r['bibliography_key'] for r in csv.DictReader(fh)
                   if r['element'] == element}
    sources, bindings, product_sources = {}, [], []
    table_registry = 'data/reference/solar_nlte_tables.yaml'
    declared = (yaml.safe_load((science / table_registry).read_text()).get('tables', [])
                if (science / table_registry).exists() else [])

    def applied_tables(product):
        artifact = (product.get('provenance') or {}).get('copied_to')
        if not artifact or not (science / artifact).exists():
            return []
        with (science / artifact).open(newline='') as fh:
            provenance = ' '.join(str(r.get('provenance') or '') for r in csv.DictReader(fh)
                                  if r.get('treatment') == product.get('treatment'))
        return [t for t in declared if t['element'] == element
                and str(product.get('ion')) in t['ions'] and t['citation'] in provenance]


    def ref(key):
        if key not in bib:
            raise ValueError(f'{element} appendix: bibliography has no row {key!r}')
        if key not in sources:
            r = bib[key]
            citation = f'{r["authors"]} ({r["year"]}). {r["title"]}. {r.get("venue", "")}'.strip()
            doi = r.get('doi', '').strip()
            url = r.get('url', '').strip() or ('https://doi.org/' + doi if doi else '')
            if not url:
                raise ValueError(f'{element} appendix: {key} has no URL or DOI')
            sources[key] = dict(id=key, citation=citation, doi=doi, url=url,
                                evidence=[dict(path=BIB, record=key)], layers=[], roles=[])
        return key

    def bind(subject, layer, keys, claim, evidence):
        for k in keys:
            if layer not in sources[k]['layers']:
                sources[k]['layers'].append(layer)
            if claim not in sources[k]['roles']:
                sources[k]['roles'].append(claim)
        bindings.append(dict(subject=subject, layer=layer, reference_ids=list(dict.fromkeys(keys)),
                             claim=claim, evidence=evidence))

    context = [ref('asplund2021'), ref('lodders2025')]
    bind('element-context', LAYER_ORDER[0], context,
         f'Solar {element} comparison literature; not an adopted Codex abundance.', [BIB])
    for record in audit:
        bucket, index = record['source_bucket'], record['source_index']
        if bucket not in ('products', 'quarantine'):
            continue
        p = feed[bucket][index]
        subject = record['publication_id']
        keys = list(context)
        sel = str(p.get('selector') or '')
        m = re.match(r'SET-(.+)$', sel)
        if m:
            name = m.group(1).removesuffix('-FREECONT')
            k = set_key.get(name)
            if not k:
                raise ValueError(f'{subject}: line set {name} has no registry bibliography_key')
            keys.append(ref(k))
            bind(subject, LAYER_ORDER[0], [k], f'Published line set {name} (the line selection).', [SETS])
        u = p.get('uncertainty')
        u = json.loads(u) if isinstance(u, str) else (u or {})
        td = next((c for c in u.get('components', []) if c.get('name') == 'transition_data'), {})
        gf = []
        _ev = td.get('evidence') or {}
        _ids = list(_ev.get('indicator_ids') or [])
        for _i, s in enumerate(_ev.get('line_sources', [])):
            key = by_doi.get(str(s).strip().lower())
            # RYA-724: S I rows that canonical_gf tags only 'VALD3', resolved line by line from
            # VALD's own reference codes (vald_solar_ir_9500_17000_hfson_raw.txt, vald_solar_raw.txt):
            # 10456.79 and 10459.46 are ZCBS = Zerne, Caiyan, Berzinsh & Svanberg 1997 (laser
            # lifetimes; their per-line sigma is the one the budget carries); 6757.15 is BQZ =
            # Biemont, Quinet & Zeippen 1993 (calculated). Keyed on the physical line id because
            # the two VALD3 rows in one pool have different sources.
            _pid = _ids[_i] if _i < len(_ids) else None
            if key is None and str(s).strip() == 'BQZ' and element == 'S':
                key = 'biemont1993_s'
            if key is None and str(s).strip() == 'VALD3' and element == 'S':
                key = {'pk_7b0abe0fe5d8': 'zerne1997', 'pk_ff7d9c6c7c2f': 'zerne1997',
                       'pk_3799d9e34017': 'biemont1993_s'}.get(_pid)
            if key is None:
                hit = [k for d, k in by_doi.items() if d and d in str(s).lower()]
                key = hit[0] if hit else None
            # Product uncertainty budgets preserve the human-readable NIST
            # class evidence rather than repeating the DOI.  Resolve that
            # declared source to the canonical bibliography record.
            if key is None and 'nist asd' in str(s).lower():
                key = 'nist_asd'
            if key is None and sel == 'SET-CRI_RYA1397_4829' and str(s).startswith('Sobeck et al. 2007'):
                key = 'sobeck2007'
            # GES truncates the Lawler et al. 2013 bibcode (ApJS 205, 11) to '2013ApJS..';
            # in canonical_gf it tags only Ti I lines, so it resolves there and nowhere else.
            if key is None and str(s).strip() == '2013ApJS..' and element == 'Ti' \
                    and str(p.get('ion')) == 'I':
                key = 'lawler2013'
            # The Si Reference Grade pool records Garz 1973 by name ('GARZ; sigma from NIST
            # class C ...'), not by DOI; it is the raw Garz table, without Amarsi's renormalisation.
            if key is None and str(s).strip().upper().startswith('GARZ'):
                key = 'garz1973'
            # VALD/GES reference code PGBH = Pinnington et al. 1993 (1993CaJPh..71..470P), on
            # Cr II lines only (science data/reference/heiter2021_ges/refs.tsv).
            if key is None and str(s).strip() == 'PGBH' and element == 'Cr':
                key = 'pinnington1993_cr2'
            # VALD/GES code MFW = Martin, Fuhr & Wiese 1988 (J. Phys. Chem. Ref. Data 17, Suppl. 3),
            # the Sc-through-Mn compilation; Fe-Ni is FMW (fuhr1988), so only Sc..Mn resolve here.
            if key is None and str(s).strip() == 'MFW' and element in ('Sc', 'Ti', 'V', 'Cr', 'Mn'):
                key = 'martin1988'
            # VALD/GES code WSM = Wiese, Smith & Miles 1969 (NSRDS-NBS 22, bibcode
            # 1969atp..book.....W), the Na-through-Ca volume, so only Na..Ca resolve here (RYA-734).
            if key is None and str(s).strip() == 'WSM' and element in (
                    'Na', 'Mg', 'Al', 'Si', 'P', 'S', 'Cl', 'Ar', 'K', 'Ca'):
                key = 'wiese1969'
            # The Theoretical Codex set CR_ELGUETA2026 records its gf delivery as 'VALD3'; the
            # values are Kurucz 2016 calculations (science SOURCES.yaml gf_basis), so the gf is
            # cited to Kurucz's database with VALD (Ryabchikova+2015) as the delivery lineage.
            if key is None and str(s).strip() == 'VALD3' and sel.removesuffix('-FREECONT') in (
                    'SET-CR_ELGUETA2026', 'SET-NI_ELGUETA2026'):
                key = 'kurucz_online'
                gf += [ref('ryabchikova2015')]
            # NI_CLEAR2026 synthesises Clear, Uylings & Raassen 2026's calculated gf in place of
            # the canonical rows (science SOURCES.yaml: loggf column clear2026_loggf, "replaces
            # Kurucz K03 (VALD3)"); the budget still names the replaced canonical tag 'VALD3'.
            if key is None and str(s).strip() == 'VALD3' and sel == 'SET-NI_CLEAR2026':
                key = 'clear2026_ni2'
            # RYA-717: P I 10581.577 entered canonical_gf as a VALD3 row (gf_167416, RYA-1233)
            # before the P sets; both P sets cite Berzinsh, Svanberg & Biemont 1997 HFR(corr)
            # for it at the same log gf (+0.45), so the gf is cited there.
            if key is None and str(s).strip() == 'VALD3' and sel.removesuffix('-FREECONT') in (
                    'SET-P_AGSS21', 'SET-P_AK26') and element == 'P':
                key = 'berzinsh1997_p'
            # RYA-717 all-band pass: the P_BERZINSH1997 Theoretical Codex set takes its gf from
            # Berzinsh et al. 1997 through VALD3 (tag BSB; 16482.93 is the older VALD3 row); the
            # set's SOURCES.yaml doi field holds the ADS bibcode, which the budget names.
            if key is None and str(s).strip() in ('VALD3', 'BSB', '1997A&A...326..412B') and \
                    sel.removesuffix('-FREECONT') == 'SET-P_BERZINSH1997' and element == 'P':
                key = 'berzinsh1997_p'
            # RYA-730, Mn: the theoretical pool takes its calculated gf from VALD extracts (cited to
            # the VALD paper as the delivery; the set itself is cited to Kurucz) and from Kurucz's
            # own files. BXPNL is VALD's code for Blackwell-Whitehead et al. 2005.
            if key is None and element == 'Mn':
                _s = str(s).strip()
                key = ('ryabchikova2015' if _s == 'VALD3' or _s.startswith('VALD3 hfs-on extract') else
                       'kurucz_online' if _s == 'K09' or _s.startswith('Kurucz K07/K16') else
                       'denhartog2011' if _s.startswith('Den Hartog Lawler Sobeck Sneden Cowan 2011') else
                       'blackwellwhitehead2005_mn1' if _s == 'BXPNL' else None)
            # GES/VALD code LMW = Lambert, Mallia & Warner 1969 (1969MNRAS.142...71L), the source of
            # Zn I 13053.63 (RYA-1268). Zinc only: no other element has been checked against it.
            if key is None and str(s).strip() == 'LMW' and element == 'Zn':
                key = 'lambert1969_zn'
            # Huber & Sandeman 1980 (A&A 86, 95) has no DOI; the Ni I near-UV Reference Grade
            # budget names it by citation ('Huber & Sandeman 1980 (A&A 86, 95), table parsed ...').
            if key is None and str(s).strip().startswith('Huber & Sandeman 1980') and element == 'Ni':
                key = 'huber1980_ni1'
            # The GES v5 report maps K07 to Kurucz's calculated oscillator strengths.
            # K04 (VALD code, Kurucz 2004 release) is the same calculated source (RYA-724, S I).
            # K12 is Kurucz's 2012 calculated release (GES refs.tsv: kurucz.harvard.edu, RYA-734, K I).
            if key is None and str(s).strip() in ('K04', 'K07', 'K08', 'K12'):
                key = 'kurucz_online'
            # GES code KP = Kurucz & Peytremann 1975 (1975SAOSR.362.....K), semi-empirical (RYA-734, K I).
            if key is None and str(s).strip() == 'KP':
                key = 'kurucz_peytremann1975'
            if key is None and str(s).strip() == '2003ApJ...' and element == 'Ni' and sel == 'SET-NI_AGSS21':
                bind(subject, LAYER_ORDER[1], [ref(set_key['NI_AGSS21'])],
                     'Scott et al. list the same log gf for the 4811.98 Å feature. '
                     'The truncated synthesis-list citation cannot identify its source.',
                     ['data/reference/line_sets/ni_agss21_NiI.csv'])
                paths.add('data/reference/line_sets/ni_agss21_NiI.csv')
                continue
            if key is None:
                raise ValueError(f'{subject}: gf source {s!r} is not in the bibliography')
            gf += [ref(key)] + [ref(x) for x in GF_LINEAGE.get(key, [])]
        gf = list(dict.fromkeys(gf))
        if gf:
            keys += gf
            bind(subject, LAYER_ORDER[1], gf,
                 f'{element} {p.get("ion")} oscillator strengths of this pool, as the product\'s '
                 f'own uncertainty budget records them (with their lineage).',
                 [f'data/products/solar/{element}.json'])
        t = p.get('treatment', '')
        cited = applied_tables(p) if t in ('ENGINE-A', 'ENGINE-A-3DNLTE') else []
        if cited:
            refs_here = [ref(table['bibliography_key']) for table in cited]
            keys += refs_here
            evidence = [table_registry] + [table['source'] for table in cited]
            paths.update(evidence)
            note = ('Cited solar abundance differences from the published model columns, '
                    'applied additively to our LTE fits; not a new in-transfer 3D calculation. '
                    'Baseline atmosphere: ' + ', '.join(table['baseline'] for table in cited))
            bind(subject, LAYER_ORDER[2], refs_here, note, evidence)
        elif t in ('synth-1D-LTE-gerber', 'ENGINE-B-NLTE'):
            keys.append(ref('gerber2023'))
            note = ('Feed treatment: ' + t + '; Turbospectrum on the registered Gerber deck. '
                    'The product retains its own atmosphere and ion identity.')
            bind(subject, LAYER_ORDER[2], ['gerber2023'], note, ['pipeline/gerber_nlte.py'])
        elif t in ('synth-mean3D-LTE-gerber-stagger', 'synth-mean3D-NLTE-gerber-stagger'):
            keys += [ref('gerber2023'), ref('magic2013')]
            note = ('Feed treatment: ' + t + '; Turbospectrum on the registered Gerber deck with the '
                    'horizontally averaged 3D (<3D>) Stagger solar model; not a full 3D calculation.')
            bind(subject, LAYER_ORDER[2], ['gerber2023', 'magic2013'], note,
                 ['pipeline/gerber_nlte.py'])
        elif t in ('synth-1D-LTE-openmulti3d', 'synth-1D-NLTE-openmulti3d'):
            keys.append(ref('gerber2023'))
            note = ('Feed treatment: ' + t + '. Turbospectrum synthesis on the solar MARCS '
                    'atmosphere, paired with the OpenMULTI3D 1D departure calculation.')
            bind(subject, LAYER_ORDER[2], ['gerber2023'], note,
                 ['pipeline/openmulti3d_nlte.py'])
            paths.add('pipeline/openmulti3d_nlte.py')
        elif t == '1D-LTE':
            keys.append(ref('gerber2023'))
            note = 'Feed treatment: 1D-LTE synthesis (Turbospectrum); no NLTE/3D correction claimed.'
            bind(subject, LAYER_ORDER[2], ['gerber2023'], note, ['pipeline/band_products.py'])
        elif t == 'ENGINE-A':
            grid_key, grid_csv, grid_prov = ENGINE_A_GRIDS.get(
                element, (ENGINE_A_GRID, f'{element}_Amarsi2020_PySME.csv',
                          f'{element}_Amarsi2020_PySME.prov.json'))
            keys.append(ref(grid_key))
            grid_name = {'mallinson2024': 'Mallinson et al. 2024',
                         'amarsi2025_s': 'Amarsi et al. 2025'}.get(grid_key, 'Amarsi 2020 GALAH')
            note = ('Feed treatment: 1D NLTE, per-line correction from the ' + grid_name +
                    ' departure grid via PySME (data/nlte_grids/' + grid_csv + ').')
            paths.add(f'data/nlte_grids/{grid_prov}')
            bind(subject, LAYER_ORDER[2], [grid_key], note, [f'data/nlte_grids/{grid_prov}'])
        else:
            note = 'Model reference unresolved for treatment ' + t
            if record['visible']:
                raise ValueError(note)
        product_sources.append(dict(publication_id=subject, source_bucket=bucket, source_index=index,
                                    identity=record['identity'],
                                    reference_ids=list(dict.fromkeys(keys)), model_note=note))
    refs = [r for r in sources.values() if r['layers']]
    return dict(references=refs, bindings=bindings, product_sources=product_sources,
                source_paths=sorted(paths),
                policy='Sources resolved from the science repo records: line-set registry, the '
                       'products\' own gf sources, and the engine of each treatment.')
