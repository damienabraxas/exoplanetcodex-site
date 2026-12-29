#!/usr/bin/env python3
"""Generate independently gated CNO appendices from a clean, pinned science checkout.

Feed products/quarantine/archive membership owns admission. No abundance analysis,
engine ranking, indicator averaging, or promotion from campaign prose happens here.
"""
from __future__ import annotations
import argparse
from collections import Counter
import csv
import hashlib
import html
import json
import math
from pathlib import Path
import re
import subprocess

from element_appendix_pdf import make_report, render_pdf
from appendix_tables import standardize_tables, TABLE_RENDERER_SHA256
from cno_references import reconcile, render_references, SUPPLEMENT
from cno_selection import (BAND_ORDER, REJECTED_SELECTORS, best_in_band, eligible_for_headline, statistical,
                           fill_grades, headline, rank_key, systematic, total_sigma)

ROOT = Path(__file__).resolve().parents[1]
OUT = Path('assets/data/cno-publication')
AUDIT = 'data/audit/rya1214_cno_products/'
IDENTITY = ('element', 'ion', 'band', 'instrument', 'holding', 'tier', 'selector', 'route', 'treatment', 'line_set', 'indicator')
NAMES = dict(C='Carbon', N='Nitrogen', O='Oxygen', Si='Silicon', Al='Aluminium', Mg='Magnesium', Na='Sodium', Ca='Calcium', Ti='Titanium', Cr='Chromium', V='Vanadium', Ni='Nickel', P='Phosphorus', S='Sulfur', Li='Lithium', K='Potassium', Mn='Manganese', Zn='Zinc')
#: Elements measured on molecular indicators too; the rest are atomic-only (RYA-1233).
CNO = ('C', 'N', 'O')
#: Reader-facing instrument names. Unknown ids fall through unchanged rather than raising.
LABELS = {'harps': 'HARPS', 'kpno_solar_atlas': 'Kitt Peak',
          'iag_fts_solar_atlas': 'IAG FTS', 'crires_plus': 'CRIRES+'}
CONTEXT = {
    'P': ('Phosphorus is measured from a handful of weak neutral P I lines in the near-infrared, '
          'between 0.95 and 1.65 microns. There is no usable phosphorus line in the visible, and the '
          'strong ultraviolet lines can only be observed from space. The infrared lines are 1 to 6 percent '
          'deep. The reference lines are the eight Asplund et al. 2021 used (from Scott et al. 2015); the '
          'fourteen lines Andrievsky & Korotin 2026 used are shown as a second set. All of these oscillator '
          'strengths come from one laboratory paper (Berzinsh et al. 1997) that gives no uncertainty per '
          'line. Three more lines, at 1.008, 1.118 and 1.648 microns, have only calculated oscillator '
          'strengths; they are measured on CRIRES+ and Kitt Peak and shown as a Theoretical Codex set. '
          'They read lower than the reference lines and do not change the headline value. '
          'One more line, at 1.711 microns, used to carry only a rough guessed oscillator strength. A '
          'newer calculation (Nahar & Shafique 2025) gives a value four times smaller. With it, the line '
          'reads about 0.9 dex above the headline on both CRIRES+ H spectra, so either the calculation '
          'is too low for this line or something unidentified is blended with it. It is shown as its own '
          'Theoretical Codex set and does not affect the headline. '
          'No model atom for phosphorus is wired into our own non-LTE engines yet, so the non-LTE '
          'values add the corrections Andrievsky & Korotin published for each line. Our LTE values are '
          'about 0.1 dex above the non-LTE ones, and the non-LTE values sit close to Asplund. Two very '
          'weak lines (9790 and 10769 \u00c5) read high on every spectrum, and the two products they '
          'disturb most are held back. Every infrared spectrum used here has been corrected for '
          'absorption by the Earth\'s atmosphere, and the lines were checked against it one by one.'),
    'Mn': ('Manganese is measured from neutral Mn I and ionized Mn II lines, from the near-ultraviolet to '
           'the K band. Every manganese line is split into several close components by the spin of the '
           'nucleus. Leaving that out makes a strong line look far too abundant, so the splitting is '
           'included wherever it has been measured. The best results come from the visible lines, where three '
           'spectra and nine analyses agree. Departures from LTE raise the value by about 0.03 to 0.05 dex and '
           'the 3D atmosphere by about 0.1 dex. The bluest lines, below 4200 \u00c5, read high because the '
           'spectrum there is crowded with other lines, and HARPS reads highest of all. The infrared rests on '
           'two to four lines with good oscillator strengths and reads slightly high. '
           'The Theoretical Codex products use calculated oscillator strengths. They are shown so that no '
           'line is skipped, but the ionized lines among them mostly read far too high and should not be taken as a '
           'manganese abundance. A single weak line at 9332 \u00c5 on the IAG spectrum gave an impossible value '
           'and was withdrawn.'),
    'Zn': ('Zinc is measured from a small number of neutral Zn I lines. The reference lines are the five '
           'Asplund et al. 2021 used, taken from Grevesse et al. 2015: 4722, 4810 and 6362 \u00c5 in the '
           'visible, and 11054 and 13053 \u00c5 in the infrared. The headline is measured on the Kitt Peak '
           'spectrum, which covers four of them; the fifth, 13053 \u00c5, is measured on CRIRES+ and reads '
           '4.56. The visible lines agree with each other to about 0.1 dex on all three spectra and '
           'on their own give 4.62 to 4.65. The 11054 \u00c5 line reads about 0.3 dex lower. It sits between two '
           'strong water lines from the Earth\'s atmosphere, and its value depends on how those are '
           'removed, so it is the least certain of the five. It is part of the published set and we keep it, '
           'but it does pull the headline down. '
           'The 3D and non-LTE values add the corrections Grevesse et al. 2015 published for each '
           'line: the atmosphere was computed in 3D and the non-LTE step in 1D. Zinc has no model atom in our '
           'own non-LTE engines yet. The visible line at 4680 \u00c5 has a good laboratory oscillator strength '
           'and is included in our own line sets, but we found no published non-LTE correction for it in the '
           'Sun, so it is shown in LTE only. '
           'In the near-ultraviolet, 3302 and 3345 \u00c5 give 4.55 on one Kitt Peak atlas and 4.30 on the '
           'other. Lines crowd the spectrum there and the true continuum is hard to see, which '
           'explains most of the difference; the error bars shown do not include it in full. '
           'We looked for every other zinc line from 3000 \u00c5 to 2.5 microns, including ionized zinc '
           'and lines with only calculated oscillator strengths. Nine lines gave a number, but '
           'other elements, water vapour or unidentified absorption make most of the feature, so they '
           'are left out of the averages; the Excluded lines table gives the reason for each. No usable Zn II line '
           'was found in this range. '
           'Lodders et al. 2025 give 4.55 \u00b1 0.11 for zinc from the solar spectrum; the yellow band in the plot '
           'shows their other value, 4.65 \u00b1 0.03, which comes from meteorites.'),
    'K': ('Potassium is measured from neutral K I lines in the red and the near-infrared. The two '
          'strongest lines, the resonance pair at 7665 and 7699 \u00c5, are badly placed: 7665 sits inside a '
          'band of oxygen absorption from the Earth\'s atmosphere, and on three corrected spectra it gave three '
          'answers 1 dex apart, so it is measured and shown but never averaged in. 7699 is clean but forms high '
          'in the atmosphere, where the non-LTE correction is large (about -0.3 dex). The reference lines are '
          'the three Asplund et al. 2021 used: 6938.8 \u00c5 in the red and 11769.6 and 12522.1 \u00c5 in the '
          'infrared. No single spectrum we hold at disk centre reaches the infrared, so these are flux values. '
          'The oscillator strengths are NIST values; for twelve lines NIST lists two fine-structure '
          'components at one wavelength, and we use their sum. Four weaker lines (8503, 8505, 11690 and '
          '11773 \u00c5) read high on every spectrum for a reason we have not found; they are kept and '
          'flagged. The 1D non-LTE values come from our own run on the Amarsi et al. 2020 grid; the 3D '
          'non-LTE values add the corrections Asplund et al. 2021 published for each line.'),
    'Li': ('Lithium is measured from a single feature: the neutral Li I resonance doublet at 6707.8 \u00c5. '
           'It is very weak in the Sun, only about 1 percent deep, because the Sun has destroyed most of its '
           'original lithium; the abundance in meteorites is about 200 times higher, and the two are not '
           'compared here. The feature sits on top of several weak lines of other elements, mostly iron, '
           'so it is measured by fitting a full synthetic spectrum of the region rather than by measuring '
           'its width. The oscillator strengths of the two doublet components come from laboratory and '
           'theoretical work with very small uncertainties (NIST grade AAA). We tested whether the line is '
           'really there by fitting the same spectra with no lithium at all; the fit gets clearly worse '
           'on every spectrum, so this is a measured value and not an upper limit. '
           'The 1D non-LTE values come from the Amarsi et al. 2020 lithium departure grid run through '
           'PySME: for this line in the Sun it lowers the abundance by 0.03 dex, close to the 0.04 dex '
           'Wang et al. 2021 find. An older model atom (Lind et al. 2009) gives a small correction of the '
           'opposite sign; Wang et al. trace the difference to an opacity source the older atom left out. '
           'The 3D non-LTE values add the correction Wang et al. 2021 published for this line in the Sun '
           '(-0.02 dex); lithium has no model atom in our own 3D engines yet. A different family of 3D '
           'solar models (CO5BOLD, Harutyunyan et al. 2018) gives +0.10 dex for the same step, and nobody '
           'has yet shown which is right. Following Asplund et al. 2021, we count half of that 0.12 dex '
           'disagreement in the uncertainty, which is why the error bar is 0.07 dex. '
           'Every published study of this line also adjusts the weak lines that overlap it, so we did the '
           'same with our own engine: we let the iron, carbon, nitrogen, oxygen, silicon and vanadium '
           'abundances float while fitting lithium, without changing any line strengths. Lithium moved by '
           'less than 0.01 dex on the Kitt Peak spectra (0.03 dex on HARPS), much as Harutyunyan et al. found, '
           'so the value stands. Lithium has two isotopes, 6Li and 7Li. The Sun has destroyed its 6Li, '
           'so the spectrum is computed with 7Li only, as Wang et al. 2021 do; the Earth mix would '
           'give a value 0.02 dex higher. '
           'We also fitted every other lithium line listed by NIST, 28 of them from 4600 \u00c5 to '
           '2.4 microns, on every solar spectrum we hold, including all six CRIRES+ infrared settings. '
           'None of them is detected. The best of them only shows that the abundance is below 2.4 '
           '(the line at 6104 \u00c5); in the infrared the best limit is 4.4, far above the real value. '
           'A few infrared fits did find something, but at lithium abundances a thousand times too high: '
           'they had fitted leftover absorption from the Earth\'s atmosphere or other lines, and they are '
           'excluded. So the 6707 \u00c5 doublet is the only lithium line that carries information in the Sun.'),
    'S': ('Sulfur is measured from a few neutral S I lines spread from the blue (469 nm) to the '
          'near-infrared (1.045 microns). The reference lines are the eight Asplund et al. 2021 used '
          '(from Scott et al. 2015); the seven lines Amarsi et al. 2025 used are shown as a second set. '
          'The three lines at 1.045 microns have laboratory oscillator strengths (Zerne et al. 1997); the '
          'others rely on calculated values. Most of these lines are weak, only a few percent deep, so '
          'where the continuum is drawn matters as much as the line itself. One of them, at 4695 Å, '
          'is so weak that a 2 percent ripple in the nearby continuum, seen in two different spectra, '
          'decides its answer; it is measured and shown but left out of the averages. '
          'There is no sulfur model atom in our own non-LTE engines yet, so the non-LTE values use the '
          'departure data and per-line corrections published by Amarsi and colleagues. '
          'The lines do not all agree: the red lines near 869 nm read highest, and the 1.045 micron '
          'lines read higher than the visible ones, an offset earlier studies also found (Caffau et al. '
          '2007). Every infrared spectrum used here has been corrected for '
          'absorption by the Earth\'s atmosphere, and the lines were checked against it one by one.'),
    'Ni': ('Solar nickel is measured from neutral Ni I lines and compared with ionized Ni II. '
           'The optical Ni I products include laboratory oscillator strengths. The infrared '
           'Ni I set uses the lines Elgueta et al. 2026 identified as reliable for Sun-like '
           'stars and calculated oscillator strengths. The Ni II set uses calculated oscillator '
           'strengths from Clear et al. 2026. Both sets are shown as Theoretical Codex. '
           'The H-band result is sensitive to continuum placement. The nickel model atom '
           'supports non-LTE line formation for Ni I.'),
    'V': ('Vanadium is measured from neutral V I and ionized V II lines in the visible and red. '
          'Most vanadium lines are split into many closely spaced parts by the nucleus (hyperfine '
          'structure), and the line lists carry every part, so each line is fitted as the whole group. '
          'The reference lines are the V I lines Asplund et al. 2021 used; a wider set of lines with '
          'laboratory oscillator strengths and the Codex\'s own line selection are shown as separate '
          'products. The visible V I lines agree with Asplund. V II has only a handful of usable lines, '
          'so it is a cross-check rather than the headline. The red lines measured on the IAG atlas read '
          'about 0.1 dex higher than the same lines on Kitt Peak. In the infrared (CRIRES+) the vanadium '
          'lines are only 1-3 percent deep and we could not measure them: the standard fit finds no line, '
          'and a fit that also adjusts the continuum returns similar numbers where there is no vanadium '
          'line at all, so no infrared product is published. The near-ultraviolet is held.'),
    'Cr': ('Chromium is measured from neutral Cr I and ionized Cr II lines from the near-ultraviolet '
           'to the near-infrared. The reference lines are the Cr I and Cr II lines Asplund et al. 2021 '
           'used, with the oscillator strengths they adopted; a wider set of lines with laboratory '
           'oscillator strengths and the Codex\'s own line selection are shown as separate products. '
           'The visible lines agree with Asplund. The near-infrared Cr I lines all come from one multiplet '
           'that the literature does not use, and they read about 0.5 dex high on every spectrum. The most '
           'likely cause is the laboratory oscillator strengths for this multiplet. Lines from the same upper '
           'levels and from the same lower level read normally in the blue and visible, and iron lines in the '
           'same infrared window read normally, so the spectrum and the model atmosphere are not to blame. '
           'The offset is the same for weak and strong lines, so it is not a blend or line broadening. '
           'Sobeck et al. 2007 calibrated their infrared values with a separate check on exactly these '
           'lines and did not use them on the Sun. We show the products as measured until better '
           'laboratory values exist. The near-ultraviolet result depends on which '
           'version of the Kitt Peak atlas is used. '
           'Chromium is also the first element with Theoretical Codex products. Past 973 nm no '
           'chromium line has a laboratory oscillator strength, so we measured the seven Cr I lines '
           'that Elgueta et al. 2026 found reliable in the Sun\'s Y and J bands, using oscillator '
           'strengths Kurucz calculated from atomic theory. They are shown as their own grade, '
           'never mixed with the laboratory grades and never used for the headline. Their '
           'uncertainty does not include the oscillator strengths, which have no published error, '
           'and we saw how they compare with the Sun before adopting them, so this is not a '
           'blind test.'),
    'Ti': ('Titanium is measured from neutral Ti I and ionized Ti II lines from the near-ultraviolet '
           'to the near-infrared. The reference lines are the Ti I and Ti II lines Asplund et al. 2021 '
           'used, with the oscillator strengths they adopted; a wider set of lines with laboratory '
           'oscillator strengths and the Codex\'s own line selection are shown as separate products. '
           'Ti I departs from LTE, so each spectrum also carries non-LTE products. No titanium line in '
           'the H or K band has a published oscillator-strength uncertainty, so those bands are gaps.'),
    'Ca': ('Calcium is measured from neutral Ca I and ionized Ca II lines in the visible and '
           'red-optical. The reference lines are the ten Ca I and five Ca II lines Asplund et al. '
           '2021 used, with the oscillator strengths they adopted; a wider set of lines with '
           'laboratory oscillator strengths and the Codex\'s own line selection are shown as separate '
           'products. In the infrared (Y and J bands, Kitt Peak and CRIRES+) no laboratory oscillator '
           'strength exists, so the lines use values Elgueta et al. 2024 calibrated on Cepheid '
           'stars, each with its own published uncertainty. In the H and K bands (CRIRES+) the only '
           'values not tuned to the Sun are ones Civis et al. 2013 calculated from atomic theory. '
           'We tested them: their magnesium values match our laboratory-graded magnesium lines to '
           'about 0.04 dex, and on the two calcium lines they share with the Cepheid calibration '
           'they differ by 0.11 dex, which we carry as each line\'s uncertainty. The values Kurucz '
           'computed, which we used before, are about 0.16 dex too strong for the main H-band lines '
           'and read calcium low by that much. No ionized calcium line in H or K is deep enough '
           'to measure, and no usable calcium line was found in the near-ultraviolet.'),
    'Na': ('Sodium is traced by neutral Na I lines from the near-ultraviolet to the K band. The reference '
           'lines are the five Asplund et al. 2021 used (4751, 5148, 6154, 6160 and 10746 \u00c5), with '
           'the oscillator strengths they adopted. Na I departs from LTE, so each spectrum also carries '
           'non-LTE products; each set, spectrum and treatment remains a separate product.'),
    'Mg': ('Magnesium is measured separately from neutral Mg I and ionized Mg II. '
           'Asplund et al. 2021 use eight Mg I and six Mg II features, average the lines '
           'within each ion, then weight the two ion means by their total uncertainties. '
           'Both ion results are required for the combined abundance.'),
    'Al': ('Aluminium is traced by Al I lines in the optical and near-infrared. The reference lines '
           'are the six Asplund et al. 2021 used (Nordlander & Lind 2017: 6696, 6698, 7835, 8912, '
           '10768 and 10872 \u00c5) with the oscillator strengths and uncertainties those authors '
           'adopted. Al I departs from LTE, so each spectrum also carries a non-LTE-corrected '
           'product; each set, spectrum and treatment remains a separate product.'),
    'Si': ('Silicon is traced by Si I lines from the blue to the H band and by the single '
           'Si II 6371 \u00c5 line. The optical lines are Asplund et al. 2021\'s set (Amarsi & '
           'Asplund 2017) with the gf the authors used; the infrared lines are the published '
           'sets of Deshmukh et al. 2022 and Elgueta et al. 2026 on Pehlivan Rhodin et al. 2024 '
           'oscillator strengths. Each set, spectrum and treatment remains a separate product.'),
    'C': 'Carbon is traced by atomic C I, including forbidden [C I], and molecular CH, C₂ and CO indicators. Each probes different line formation and molecular-equilibrium sensitivities. Indicator families and atmospheric treatments remain separate products.',
    'N': 'Nitrogen is traced by atomic N I in the red-optical and by molecular CN in the near-infrared. NH, the other molecule Asplund et al. 2021 use, has no usable band in our spectra. The top number is the plain mean of the atomic and molecular results, as theirs is. An unresolved or unconstrained fit supplies no adopted Solar nitrogen abundance.',
    'O': 'Oxygen is traced by forbidden [O I], permitted O I and molecular OH indicators where available. Blends, departures from LTE and atmospheric structure affect these families differently, so their results retain separate identities.'}
GUIDE = ('Each row is one independent product, preserving its band, holding, engine, indicator and line set. '
         'Engines and indicator families are never averaged. Each bar is the uncertainty as Asplund et al. 2021 quote it: line-to-line scatter, the 3D-model term and the NLTE term (at least 0.03 dex). For a molecule the NLTE term is replaced by its dependence on the other element, and the 3D term comes from the 3D-to-1D difference Amarsi et al. 2021 publish for the same band. '
         'Atomic-data and observational terms are not in the bar, as in Asplund; they stay in the full error budget attached to the row. '
         'Grades describe the supplied line-pool provenance, not engine quality; evaluated theoretical CNO oscillator strengths are not relabelled as laboratory evidence. '
         'Quarantined, failed and unconstrained fits have no abundance mark. Experimental products remain explicitly not adopted. '
         'Literature references provide context, never tuning targets.')
DEEP_KEY = ('Yellow rows are Deep Grade: strong lines that saturate, kept but less certain '
            'than the other grades.')


def esc(v):
    return html.escape(str(v if v is not None else 'not supplied'))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def band_highlights(products):
    """One card per band: that band's top product by `cno_selection.rank_key`.

    RYA-1230: Reference Grade, then the most complete treatment (3D-NLTE first), then line
    count, then tightest total sigma. The rejected diagnostics are removed first; without
    that N's VIS card would read 7.384 +/- 1.134 from CN_red, the route the ratified policy
    rejects.
    """
    out = []
    for band in in_band_order(list(dict.fromkeys(p['band'] for p in products))):
        best = best_in_band(products, band)
        if best is not None:
            out.append(best)
    return out


def landmark(element, products):
    """The one number at the top -- the SAME value the Sun table shows. Asplund+2021's own
    method where we have its recipe (RYA-1232 families for C/N/O; RYA-1233 line set for
    Si/Al); otherwise the best single product, marked as such (`kind: best_product`)."""
    from cno_selection import literature_headline, anchor_product
    mark = literature_headline(products, element)
    if mark is not None:
        return mark
    best = anchor_product(products, element)
    if best is not None:
        return {'element': element, 'A': float(best['A']), 'sigma': float(total_sigma(best)),
                'kind': 'anchor', 'rule': 'the best HARPS Reference Grade product, else CRIRES+ or Kitt Peak',
                'families': [{'family': best.get('band'), 'A': float(best['A']),
                              'sigma': float(total_sigma(best)), 'product': best}],
                'missing': []}
    best = headline(products, element)
    if best is None:
        return None
    return {'element': element, 'A': float(best['A']), 'sigma': float(total_sigma(best)),
            'kind': 'best_product', 'rule': 'no Asplund et al. 2021 recipe in our products',
            'families': [{'family': best.get('band'), 'A': float(best['A']),
                          'sigma': float(total_sigma(best)), 'product': best}],
            'missing': []}


#: Reader-facing names for what a product measured. An unknown selector falls through to
#: its own token rather than raising.
INDICATOR_NAMES = {
    "SET-AL_PAPOULIA_8772": "Al I 8772.865 Å (Papoulia et al. 2019)",
    "SET-AL_PAPOULIA_8774": "Al I 8773.896 Å (Papoulia et al. 2019)",
    "SET-NI_RYA1397_8223": "N I 8223.128 Å (Caffau et al. 2009)",
    "SET-CRI_RYA1397_4829": "Cr I 4829 Å (Sobeck et al. laboratory components)",
    "SET-OI_RYA1397_6158": "O I 6158 Å (three NIST components)",
    "SET-NI_CAFFAU_RYA1397": "N I 7468.312 Å (Caffau et al. 2009)",
    'SET-AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-LBP25': 'N I 8629 + 8683 \u00c5, the two least-blended lines (Magg et al. 2022, adopted by Lodders et al. 2025)',
    'MOL-CH_Gband': 'CH G-band (molecular band)',
    'MOL-C2_Swan': 'C\u2082 Swan band (molecular band)',
    'MOL-CN_AX_IR': 'CN A\u2013X (0\u20130) band, near-infrared (molecular band)',
    'MOL-CN_red': 'CN red system, visible (molecular band; diagnostic only)',
    'ATOM-CI_5052': 'C I 5052 \u00c5 (single line)',
    'ATOM-CI_5380': 'C I 5380 \u00c5 (single line)',
    'FORB-OI_6300': '[O I] 6300 \u00c5 forbidden line (blended with Ni I)',
    'SET-SI_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-MG_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-AL_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-NA_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-CA_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-TI_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-SI_DESHMUKH2022': '{el} · Deshmukh et al. 2022 lines',
    'SET-SI_ELGUETA2026': '{el} · Elgueta et al. 2026 lines',
    'SET-P_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-P_AK26': '{el} · Andrievsky & Korotin 2026 lines',
    'SET-P_BERZINSH1997': '{el} · Berzinsh et al. 1997 lines (calculated gf)',
    'SET-P_NAHAR2025': '{el} · 1.711 micron line (Nahar & Shafique 2025 calculated gf)',
    'SET-S_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-LI_AGSS21': '{el} · Asplund et al. 2021 line',
    'SET-K_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-MN_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-MN_GRADED_ALL': '{el} · every line with a graded oscillator strength',
    'SET-MN_THEORETICAL': '{el} · lines with calculated oscillator strengths',
    'SET-ZN_AGSS21': '{el} · Asplund et al. 2021 lines',
    'SET-ZN_NIST_ALL': '{el} · every line NIST grades',
    'SET-ZN_THEORETICAL': '{el} · lines with calculated oscillator strengths',
    'SET-S_AMARSI2025': '{el} · Amarsi et al. 2025 lines',
}
HOLDING_NAMES = {
    'solar_harps_molecfit_corrected': 'HARPS',
    'solar_kpno_kurucz2005_corrected': 'Kitt Peak (Kurucz 2005)',
    'solar_kpno_molecfit_corrected': 'Kitt Peak (1984, molecfit)',
    'solar_iag': 'IAG FTS',
    'solar_crires_plus_j_rya1219': 'CRIRES+ J',
    'solar_crires_plus_y_rya794': 'CRIRES+ Y',
    'solar_crires_plus_y_wide_rya1054': 'CRIRES+ Y (full arm)',
    'solar_crires_plus_h_rya1094': 'CRIRES+ H',
    'solar_crires_plus_h_rya1232': 'CRIRES+ H (full arm, telluric-corrected)',
}
#: RYA-587 budget components in plain words, for the "largest uncertainty terms" column.
TERM_NAMES = {
    'measurement': 'fit / line-to-line scatter', 'transition_data': 'line strengths (gf)',
    'continuum': 'continuum placement', 'profile_ew': 'fit window', 'model_atmosphere': 'model atmosphere',
    'telluric': 'telluric residual', 'molecular_coupling': 'coupling to the other C/N/O abundances',
    'holding_instrument': 'spread between spectra', 'stellar.xi': 'microturbulence',
    'nlte': 'NLTE / 3D correction', 'blends': 'blends', 'pseudo_continuum': 'pseudo-continuum',
    'stellar.teff': 'effective temperature', 'stellar.logg': 'surface gravity',
    'stellar.metallicity': 'metallicity', 'hfs_isotopes': 'hyperfine / isotopes',
}


def _treatment_label(p):
    d = str(p.get('display') or '')
    for key in ('3D-NLTE', '3D-LTE', '1D-NLTE', '1D-LTE'):
        if key in d:
            return key
    return str(p.get('treatment'))


def _largest_terms(p, k=2):
    comps = [(c['name'], c['sigma_dex']) for c in (p.get('uncertainty') or {}).get('components', [])
             if c.get('sigma_dex')]
    comps.sort(key=lambda t: -t[1])
    return ', '.join(f'{TERM_NAMES.get(n, n)} {v:.2f}' for n, v in comps[:k]) or 'budget not attached'


def recipe(element, products):
    """How the number was made, for a reader rather than a log.

    RYA-1230 (Ryan: "the table is not very well done"): the old version was one row per BAND
    with comma-joined internal ids, an unlabelled list of line counts, and two columns that
    read "not attributed" / "not recorded" on every row. Now: the method in plain words, then
    ONE ROW PER INDICATOR -- what was measured, on which spectra, by which treatments, how
    many lines, the range of results, and the two largest terms of its actual RYA-587 budget.
    """
    if not products:
        return ''
    name = NAMES[element].lower()
    method = (
        f'<p class="product-section-intro">Every {name} value on this page comes from fitting '
        f'synthetic spectra to the observed solar spectrum, line by line or band by band, with '
        f'the {name} abundance as the free parameter. The synthesis includes the atomic lines '
        + (f'<em>and</em> the molecular bands (CN, CH, C\u2082, OH and others) ' if element in CNO
           else 'and the molecular opacity ') +
        f'in every window, so '
        f'blended absorption is modelled rather than attributed to the line being measured. '
        f'The continuum is placed locally around every line by comparing the observation with '
        f'the synthesis on its own highest pixels, and ground-based spectra are '
        f'telluric-corrected across their full range.</p>'
        f'<p class="product-section-intro">Each indicator is measured independently on each '
        f'solar spectrum and reported separately; nothing is averaged across indicators or '
        f'instruments. Where a 3D or NLTE correction is published for the lines, it is applied '
        f'as its own product (1D-LTE, 1D-NLTE and 3D-NLTE are separate rows). Every value '
        f'carries a full uncertainty budget: fit, line strengths, microturbulence, continuum, '
        f'fit window, model atmosphere, telluric residual'
        + (', blends and coupling to the other C/N/O abundances' if element in CNO else '') +
        f', and the spread between spectra, each measured by refitting with that '
        f'one input changed. The headline at the top is the Asplund-grade product: a published '
        f'line set, the most complete treatment, then the most lines.</p>')
    if element == 'N':
        method = method.replace(
            'nothing is averaged across indicators or instruments.',
            'the combined headline averages the atomic and molecular results, '
            'while individual products remain separate.')
        method = method.replace(
            'The headline at the top is the Asplund-grade product: a published '
            'line set, the most complete treatment, then the most lines.',
            'The nitrogen headline follows Asplund et al. 2021 Sect. 2.3: '
            'the atomic–molecular mean, with an uncertainty that is the larger of '
            'half their separation and the two product errors combined.')
    groups = {}
    for p in products:
        groups.setdefault((p['band'], str(p.get('selector') or '')), []).append(p)
    order = {b: i for i, b in enumerate(BAND_ORDER)}
    rows = ''
    for (band, sel), group in sorted(groups.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1])):
        what = '; '.join(sorted({lines_name(p) for p in group}))
        spectra = ', '.join(sorted({HOLDING_NAMES.get(p['holding'], LABELS.get(p['instrument'], p['instrument']))
                                    for p in group}))
        treats = ', '.join(sorted({_treatment_label(p) for p in group}))
        ns = sorted({int(p['n_lines']) for p in group if p.get('n_lines')})
        lines = (f'{ns[0]}' if len(ns) == 1 else f'{ns[0]}\u2013{ns[-1]}') if ns else '\u2014'
        best = min(group, key=rank_key)
        top = [q for q in group if _treatment_label(q) == _treatment_label(best)]
        lo, hi = min(q['A'] for q in top), max(q['A'] for q in top)
        result = (f'{lo:.3f}' if abs(hi - lo) < 5e-4 else f'{lo:.3f}\u2013{hi:.3f}') + f' <small>({_treatment_label(best)})</small>'
        rows += (f'<tr><th scope="row">{esc(band)}</th><td>{esc(what)}</td><td>{esc(spectra)}</td>'
                 f'<td>{esc(treats)}</td><td class="num">{esc(lines)}</td><td class="num">{result}</td>'
                 f'<td>{esc(_largest_terms(best))}</td></tr>')
    return (method +
            '<div class="table-scroll"><table class="product-recipe">'
            '<thead><tr><th>Band</th><th>What was measured</th><th>Solar spectra</th>'
            '<th>Treatments</th><th>Lines</th><th>Result A(' + esc(element) + ')</th>'
            '<th>Largest uncertainty terms (dex)</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>')


def grades_section(element, products):
    """The three line grades, what each means, and what this element has in each."""
    from collections import defaultdict
    have = defaultdict(list)
    for p in products:
        have[p.get('grade') or 'ungraded'].append(p)
    rows = ''
    # RYA-1351: the theoretical grade is listed only where the element has one, so pages
    # without it keep their three-grade table.
    grades = ('Reference Grade', 'Codex Grade', 'Deep Grade') + (
        ('Theoretical Codex',) if have.get('Theoretical Codex') else ())
    for g in grades:
        ps = have.get(g, [])
        if ps:
            sets = sorted({lines_name(p) for p in ps})
            what = f'{len(ps)} product{"s" if len(ps) != 1 else ""} -- ' + '; '.join(sets)
        else:
            what = ('none for the Sun: every line in this grade is excluded as saturated or an '
                    'outlier (see Excluded lines)' if g == 'Deep Grade' else 'none published for this element yet')
        rows += (f'<tr><th scope="row">{esc(g)}</th><td>{esc(GRADE_EXPLAINED[g])}</td>'
                 f'<td>{esc(what)}</td></tr>')
    return ('<p class="product-section-intro">Every product is measured on one of '
            f'{"four" if len(grades) == 4 else "three"} '
            'grades of spectral lines and the grades are never mixed in one number.</p>'
            '<div class="table-scroll"><table class="product-recipe"><thead><tr><th>Grade</th>'
            '<th>What it means</th><th>This element</th></tr></thead><tbody>'
            + rows + '</tbody></table></div>')


#: problem_children classes that remove a line from the Sun's measurement, in words.
EXCLUSION_REASON = {
    'SATURATION_COG': ('saturated', 'on the flat part of the curve of growth, so the line barely '
                       'responds to the abundance (reduced width log W/λ above -4.9)'),
    'ABUND_OUTLIER': ('abundance outlier', 'disagrees with the other lines well beyond its error, '
                      'and no solar analysis in the literature uses it'),
    'DATA_GAP': ('not measurable', 'the line falls in a data gap or a saturated telluric band'),
    'BLEND': ('unmodelled blend', 'a blend the spectrum synthesis cannot model'),
    'ATOMIC_BLEND': ('contaminated by another atom', 'a stronger line of another element overlaps it, or its '
                     'wing covers it, and the spectrum synthesis does not reproduce that well enough'),
    'MOLECULAR_BLEND': ('contaminated by a molecule', 'molecular lines overlap it and the spectrum synthesis '
                        'does not reproduce them well enough'),
    'TELLURIC_ADJACENT': ('contaminated by Earth\'s atmosphere', 'absorption in the air above the telescope '
                          'falls on or beside it'),
    'BAD_GF': ('unusable oscillator strength', 'its listed strength is wrong, or belongs to a different line'),
    'ASTROPHYSICAL_GF': ('oscillator strength fitted to the Sun', 'its strength was tuned to match the solar '
                         'spectrum, so it cannot measure the Sun independently'),
    'BAD_FIT': ('poor fit', 'the synthetic spectrum does not match the observed line'),
    'NON_MINIMUM': ('no best fit', 'no abundance in the allowed range fits the line best'),
    'CONTINUUM_LIMITED': ('continuum too uncertain', 'the line is so weak that small changes in the continuum '
                          'level move its abundance a lot'),
}
EXCLUSION_REASON['ABUNDANCE_OUTLIER'] = EXCLUSION_REASON['ABUND_OUTLIER']


def excluded_lines_section(science, element):
    """The lines removed from the Sun's measurement (the cull protocol): every one stays in the
    line lists for other stars. Read from the science repo's problem-children registry."""
    import csv
    import re
    path = science / 'data/registry/problem_children.csv'
    if not path.exists():
        return ''
    rows, seen = [], set()
    with path.open(newline='', encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            sp = r['species'].strip()
            if (sp.split()[0] != element or r['required_treatment'].strip() != 'exclude'
                    or r['status'].strip() != 'active'
                    or 'Sun' not in [o.strip() for o in r['observed_in'].split(';')]):
                continue
            #: one entry can name several lines ("4242.081 / 4252.520 / ..."): each gets its row
            m = re.match(r'\s*([0-9]+\.[0-9]+(?:\s*/\s*[0-9]+\.[0-9]+)*)', r['lambda_or_scope'])
            if not m:
                continue
            rew = re.search(r'log\(W/lambda\) = (-?[0-9.]+)', r['notes'])
            cls = r['problem_class'].strip()
            reason = EXCLUSION_REASON.get(cls, (cls.lower(), ''))[0]
            if rew:
                reason += f' (log W/λ = {float(rew.group(1)):.2f})'
            seen.add(cls)
            rows += [(float(w), sp, reason) for w in m.group(1).split('/')]
    if not rows:
        return ''
    rows = sorted(set(rows))
    body = ''.join(f'<tr><td>{esc(sp)}</td><td class="solar-number">{w:.3f}</td><td>{esc(why)}</td></tr>'
                   for w, sp, why in rows)
    return ('<p class="product-section-intro">These lines are left out of the Sun\'s measurement. '
            'They stay in the line lists: a cooler or more evolved star may measure them well. '
            'Most blended lines are kept, because the spectrum synthesis models the blend. '
            f'{len(rows)} line{"" if len(rows) == 1 else "s"}.</p><ul>'
            + ''.join(f'<li><strong>{esc(EXCLUSION_REASON[c][0][:1].upper() + EXCLUSION_REASON[c][0][1:])}</strong>: '
                      f'{esc(EXCLUSION_REASON[c][1])}.</li>' 
                      for c in {EXCLUSION_REASON[k][0]: k for k in sorted(seen) if k in EXCLUSION_REASON}.values())
            + '</ul><div class="table-scroll"><table class="product-recipe"><thead><tr>'
            '<th>Species</th><th>Wavelength (Å, air)</th><th>Why it is excluded</th></tr></thead><tbody>'
            + body + '</tbody></table></div>')


def section(title, body):
    return f'<section class="fe-section"><h2>{esc(title)}</h2>{body}</section>'


def identity(p):
    return {k: p.get(k) for k in IDENTITY}


def finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def audit_feed(feed, telluric):
    """Fail closed; preserve every input row, even when it cannot carry a mark."""
    if feed.get('schema') != 'codex.element_product/1':
        raise ValueError('Unsupported product schema')
    audit, visible, seen = [], [], set()
    for bucket in ('products', 'quarantine', 'archive', 'superseded'):
        for index, original in enumerate(feed.get(bucket, [])):
            p = dict(original)
            key = json.dumps(identity(p), sort_keys=True)
            pid = feed['element'] + '-' + bucket + '-' + digest((key + str(index)).encode())[:12]
            reasons = []
            if bucket != 'products':
                reasons.append(p.get('quarantine_reason') or f'{bucket}: not a current admitted product')
            else:
                if key in seen:
                    raise ValueError('Ambiguous current product identity: '+key)
                seen.add(key)
                if p.get('quarantine_codes') or p.get('quarantine_reason'):
                    reasons.append(p.get('quarantine_reason') or ', '.join(p['quarantine_codes']))
                # An unrecognized future disposition requires an explicit adapter.
                if p.get('adoption') not in (None, '', 'ADOPTED', 'EXPERIMENTAL-NOT-ADOPTED'):
                    reasons.append('adoption: '+str(p['adoption']))
                for field in ('disposition', 'publication_disposition', 'fit_status'):
                    if p.get(field) not in (None, '', 'MEASURED', 'PUBLISHED', 'ADOPTED', 'VALID', 'SUCCESS'):
                        reasons.append(field+': '+str(p[field]))
                if p.get('reliable') is False or p.get('valid') is False or p.get('constrained') is False or p.get('railed') is True:
                    reasons.append('failed/unreliable/unconstrained fit')
                if not finite(p.get('A')) or not finite(p.get('n_lines')) or p['n_lines'] <= 0:
                    reasons.append('no finite measured abundance / positive line count')
                if p.get('element') != feed['element']:
                    reasons.append('product element differs from feed')
                sy = systematic(p)
                if not finite(statistical(p)) or statistical(p) <= 0 or not finite(sy) or sy < 0:
                    reasons.append('missing, nonfinite or invalid uncertainty; no zero substitution')
                if telluric.get(p.get('holding')) != 'applied':
                    reasons.append('telluric correction not verified by holding registry')
                if any(not p.get(k) for k in ('element', 'ion', 'band', 'instrument', 'holding', 'route', 'treatment', 'display', 'grade')):
                    reasons.append('required product identity / grade not supplied')
            disposition = bucket if bucket != 'products' else p.get('adoption') or 'products'
            row = dict(publication_id=pid, source_bucket=bucket, source_index=index,
                       identity=identity(p), disposition=disposition,
                       quarantine_codes=p.get('quarantine_codes', []),
                       visible=not reasons, omission_reason='; '.join(reasons))
            audit.append(row)
            if not reasons:
                visible.append(dict(p, publication_id=pid))
    return visible, audit


def select_highlights(products, selectors):
    result = []
    for selector in selectors:
        if not selector or set(selector) - set(IDENTITY):
            raise ValueError('Highlight selectors must use scientific identity fields')
        matches = [p for p in products if all(p.get(k) == v for k, v in selector.items())
                   and p.get('adoption') != 'EXPERIMENTAL-NOT-ADOPTED']
        if len(matches) != 1:
            raise ValueError('Required highlighted product missing or ambiguous: '+json.dumps(selector))
        if matches[0] in result:
            raise ValueError('Duplicate highlight selector')
        result.extend(matches)
    return result


#: Ryan, 2026-10-09: "our naming has lost all meaning and looks like AI slop" -- the label
#: was a dump of internal ids (SET-SI_DESHMUKH2022 · Si I · Synth · 1D-LTE · SYNTH · 1D-LTE ·
#: line set not supplied). A reader needs WHICH LINES and WHICH TREATMENT, in words.
#: The three line grades (docs/catalog/model_registry_notes.md):
GRADE_EXPLAINED = {
    'Reference Grade': 'lines from a published solar line set (Asplund et al. 2021 and similar), '
                       'measured with the oscillator strengths the authors used',
    'Codex Grade': 'lines chosen by the Codex whose oscillator strength carries a published '
                   'uncertainty (laboratory measurement, NIST accuracy class A-C, or the '
                   'paper\'s own stated error), between 5% and 60% deep',
    'Deep Grade': 'the same oscillator-strength rule on lines deeper than 60% -- stronger '
                  'lines, more sensitive to damping and the model atmosphere',
    'Theoretical Codex': 'lines whose oscillator strength comes from atomic theory, calculated '
                         'rather than measured in a laboratory and with no published '
                         'uncertainty, adopted by name after review. Shown on their own and '
                         'never used for the headline value',
}
GRADE_POOL = {'Codex Grade': 'GRADED', 'Deep Grade': 'DEEPGRADED'}
#: Selector tokens for the Codex's own pools, in words.
POOL_NAMES = {'GRADED': '{el} · Codex-graded lines', 'DEEPGRADED': '{el} · Deep-graded lines',
              'DEEPGRADED-LOCALRENORM': '{el} · Deep-graded lines (local continuum)',
              'REFERENCE': '{el} · reference lines'}


def lines_name(p):
    sel = str(p.get('selector') or p.get('indicator') or '')
    el = f'{p["element"]} {p["ion"]}'
    if sel.endswith('-FREECONT'):
        # The same lines fitted a second time with the continuum left free (infrared).
        return lines_name({**p, 'selector': sel.removesuffix('-FREECONT')}) + ' (continuum fitted)'
    if sel in INDICATOR_NAMES:
        return INDICATOR_NAMES[sel].replace('{el}', el)
    if sel in POOL_NAMES:
        return POOL_NAMES[sel].replace('{el}', el)
    if not sel and p.get('grade') in GRADE_POOL:
        # No selector: the Codex's own line selection, named by the grade it was given.
        return POOL_NAMES[GRADE_POOL[p['grade']]].replace('{el}', el)
    return f'{el} lines' if not sel else sel


def treatment_name(p):
    """'1D LTE', '1D NLTE (Amarsi)', '3D NLTE' ... from the derived display name."""
    d = str(p.get('display') or '')
    scale = next((k for k in ('3D-NLTE', '3D-LTE', '1D-NLTE', '1D-LTE', '<3D>-NLTE', '<3D>-LTE')
                  if k in d), str(p.get('treatment') or ''))
    model = next((m for m in ('Amarsi', 'Bergemann', 'Gerber') if m in d), '')
    out = scale.replace('-', ' ') + (f' ({model})' if model else '')
    return out + (' · line-profile fit' if str(p.get('route')) == 'PROFILEFIT' else '')


def product_label(p):
    return f'{lines_name(p)} · {treatment_name(p)}'


def holding_name(p):
    return HOLDING_NAMES.get(p.get('holding'), LABELS.get(p.get('instrument'), p.get('instrument')))


#: AGSS21 photospheric abundances -- config/constants.SOLAR_ASPLUND2021 in the science
#: repo, read there and mirrored here so the plot cannot drift from the reference the
#: rest of the Codex compares against. The Fe forest draws the same line for iron; CNO
#: was drawing none at all, so a reader had no fixed point to judge a row against.
#:
#: ⚠️ VALUE ONLY, NO BAND. Fe shades +/- sigma_external because its tracker supplies one.
#: AGSS21's published uncertainties are not in the science repo, and inventing a width
#: would put an unsourced error band on a public plot.
from asplund2021 import TABLE2 as _AGSS21_TABLE2
ASPLUND2021 = {el: v for el, (v, _s) in _AGSS21_TABLE2.items()}

#: AGSS21's OWN published uncertainties (Asplund, Amarsi & Grevesse 2021, Table 2). The Fe
#: forest shades +/- sigma_external around its reference; CNO now does the same, so the
#: reference reads as a measurement with a bar rather than an infinitely sharp line.
#: These are the paper's stated values, not a width invented to make a band appear.
ASPLUND2021_SIGMA = {el: s for el, (_v, s) in _AGSS21_TABLE2.items()}

#: Diagnostics the ratified RYA-1220 policy REJECTS as abundance routes. They stay in the
#: feed and in the forest -- withdrawing evidence is not the same as hiding it -- but they
#: may never be the headline or a band highlight. CN_red carries a 1.134 dex bar and a
#: chi2 surface so flat its xi leg would not converge; putting it at the top of the page
#: as "the nitrogen result" would be the worst thing on here.
#: (now `cno_selection.REJECTED_SELECTORS`, shared with the Sun table)

#: Per-element standing caveats, shown directly under the headline.
#:
#: RYA-1230 REPLACED nitrogen's. The old text blamed "a gf / data-channel floor (RYA-161)"
#: for +0.36 dex. The RCA refuted that: our log gf equals Amarsi 2020 / Tachiev & Froese
#: Fischer to 0.002 dex, and the offset was two missing INPUTS -- no molecular (CN) opacity
#: in the atomic synthesis, and a "pre-normalised" atlas continuum 0.5-1% low around lines
#: only 0.3-1% deep. Both are now in the synthesis. The literature spread is stated, not
#: tuned to: AGSS21's atomic 7.77 rests on an empirical CN rescaling that Lodders,
#: Bergemann & Palme 2025 decline to use, adopting 7.94 +/- 0.11 from the two least-blended
#: lines instead.
PRELIMINARY = {
    'Ca': ('The Ca I value sits about 0.1 dex above Asplund et al. 2021. They fit the light from the '
           'centre of the solar disc; we fit the light of the whole disc, as we must for other stars. '
           'Fitting the disc centre with the same lines and code gives their value, so the difference '
           'comes from the strong lines\' edge-of-disc light, not from the line data. The Ca II lines '
           'agree with Asplund et al. 2021. The infrared values read about 0.1 dex higher still. '
           'On iron lines that also have laboratory values, the Cepheid-calibrated oscillator '
           'strengths sit about 0.14 dex low, which would push a calcium abundance up by about '
           'that much; the infrared products are shown as measured, with that caveat. In the '
           'red-optical only three Ca I lines can be measured (7148, 7202 and 7326 Angstrom), and '
           'they read about 0.2 to 0.3 dex below the visible lines; with so few lines those '
           'products are shown as measured but carry little weight. With the Civis et al. 2013 '
           'oscillator strengths, Ca I in the H band reads 6.18 to 6.28 on five or six lines and in '
           'the K band 6.27 to 6.37 on 19 to 22 lines, about 0.1 to 0.2 dex below the visible '
           'lines; with a 0.11 dex uncertainty on every line\'s oscillator strength, they are '
           'shown as measured. In the near ultraviolet, where the spectrum is crowded with other '
           'lines, only three Ca I lines can be measured, and the fits are poor; they read 6.61 to '
           '6.68, about 0.2 dex above the visible lines. They are shown as measured, as a first '
           'look at that part of the spectrum, and carry little weight.'),
    'Na': ('The three-dimensional non-LTE products apply published line-by-line corrections '
           '(Asplund et al. 2021; Canocchi et al. 2026) to our one-dimensional fits; they are not '
           'our own three-dimensional calculation. The H- and K-band products sit about 0.4 dex '
           'below the visible ones. They are shown as measured, with their full error bars.'),
    'Mg': ('The three-dimensional non-LTE products apply published line-by-line corrections '
           '(Asplund et al. 2021) to our one-dimensional fits; they are not our own '
           'three-dimensional calculation. The K-band products are the first for magnesium. No '
           'second telluric correction exists in the K band, so their telluric error is scaled '
           'from the J band of the same night.'),
    'N': ('The solar N I lines are weak (0.3–1% deep) and carry CN absorption inside '
          'their own profiles, so the result depends on molecular opacity and on continuum '
          'placement at the 0.1% level. Both are now modelled: CN is synthesised with the '
          'line, and the continuum is placed locally around every line. For comparison, '
          'Asplund et al. 2021 give 7.77 from '
          'N I after empirically rescaling the CN blends, and Lodders, Bergemann & Palme '
          '2025 adopt 7.94 ± 0.11 from the two least-blended lines. The combined nitrogen '
          'headline follows Asplund et al. 2021 Sect. 2.3: the mean of the atomic and '
          'molecular results. Its uncertainty is the larger of half their separation '
          'and the two product errors combined, so the combined bar is never smaller '
          'than the individual budgets (CN blending, continuum, telluric) support.'),
}

#: Spectral order, matching generate_fe_publication.BANDS. The cards are colour-coded by
#: spectral region, so emitting them in feed order put red-optical before VIS on oxygen --
#: the colours then read backwards against the wavelength they encode. K is appended for
#: the CO band, which Fe has no products in. Anything unrecognised sorts last, in the
#: order it appeared, rather than being dropped.
#: (now `cno_selection.BAND_ORDER`)

LODDERS_TABLE = 'data/reference/solar/lodders2025_table6.csv'


def lodders_comparator(science, element):
    """Lodders, Bergemann & Palme 2025 Table 6, PRESENT-DAY Sun.

    The Fe forest draws this as a second, yellow band beside the Asplund reference; CNO
    drew no comparator at all, and .cmp / .cmpband were sitting unused in the stylesheet
    exactly as .ref was.

    ⚠️ PRESENT-DAY, NOT PROTO-SOLAR. Table 6 publishes both, and the proto-solar column
    is ~0.09 dex higher across every element -- picking the wrong one would silently shift
    the comparator by more than our carbon offset from Asplund.
    """
    path = science / LODDERS_TABLE
    if not path.exists():
        return None
    with path.open() as fh:
        for row in csv.DictReader(r for r in fh if not r.startswith('#')):
            if row.get('element') == element:
                try:
                    t6 = {'name': 'Lodders, Bergemann & Palme 2025',
                          'value': float(row['A_present']),
                          'sigma': float(row['sigma_present']), 'basis': 'present-day Sun'}
                except (TypeError, ValueError, KeyError):
                    return None
                return _photospheric_if_table6_is_not(science, element, t6)
    return None


#: Table 6 vs Lodders' own photospheric value, in combined sigmas, beyond which Table 6 is
#: not a photospheric number. Measured over every LITSCAN element: all sit at z <= 1.4
#: except Li at 24.5 (Table 6 3.30 is meteoritic; the photosphere has burned its Li).
TABLE6_NOT_PHOTOSPHERIC_Z = 3.0


def _photospheric_if_table6_is_not(science, element, t6):
    """Swap in Lodders' Table 2 PHOTOSPHERIC value (from the element's LITSCAN) when Table 6
    disagrees with it beyond TABLE6_NOT_PHOTOSPHERIC_Z: meteoritic and photospheric
    abundances are never compared (RYA-740, Li)."""
    path = science / f'data/reference/litscan/{element}.yaml'
    if not path.exists():
        return t6
    import yaml
    for e in (yaml.safe_load(path.read_text()) or {}).get('entries') or []:
        if 'Lodders' not in str(e.get('source')) or 'Table 2' not in str(e.get('citation')):
            continue
        try:
            v, s = float(e['value']), float(e.get('sigma') or 0.0)
        except (TypeError, ValueError, KeyError):
            continue
        if abs(v - t6['value']) > TABLE6_NOT_PHOTOSPHERIC_Z * math.hypot(s, t6['sigma']):
            return {'name': t6['name'], 'value': v, 'sigma': s, 'basis': 'photosphere'}
    return t6


def in_band_order(bands):
    known = [b for b in BAND_ORDER if b in bands]
    return known + [b for b in bands if b not in BAND_ORDER]


def forest(element, products, cmp=None):
    if not products:
        return '<p class="product-pending">No publication-eligible abundance products. Quarantined entries are documented below without plotted values.</p>'
    out = '<div class="product-forest"><div class="product-forest-inner">'
    # Use all actual bands/holdings, including future molecular taxonomy, with no
    # Fe plot_grid tier preference, alternate collapse, or fixed instrument list.
    for band in in_band_order(list(dict.fromkeys(p['band'] for p in products))):
        rows = [p for p in products if p['band'] == band]
        extent = [(p['A']-total_sigma(p), p['A']+total_sigma(p)) for p in rows]
        # The axis ALWAYS spans the Asplund reference. Auto-ranging on the products alone
        # drops the line whenever a band sits clear of it -- which is precisely the band a
        # reader most needs it for. C red-optical (8.56-8.98 against a reference of 8.46)
        # rendered with no reference at all.
        ref = ASPLUND2021.get(element)
        rsig = ASPLUND2021_SIGMA.get(element, 0.0)
        values = [v for pair in extent for v in pair] + (
            [ref - rsig, ref + rsig] if ref is not None else [])
        if cmp is not None:
            values += [cmp['value'] - cmp['sigma'], cmp['value'] + cmp['sigma']]
        lo, hi = min(values) - .03, max(values) + .03
        def x(v): return (v-lo)/(hi-lo)*100
        out += f'<div class="forest-band">{esc(band)}</div>'
        for holding in dict.fromkeys(p['holding'] for p in rows):
            group = [p for p in rows if p['holding'] == holding]
            out += f'<div class="forest-instrument">{esc(holding_name(group[0]))}</div>'
            for p in group:
                experimental = p.get('adoption') == 'EXPERIMENTAL-NOT-ADOPTED'
                attr = ' data-experimental="true" style="--accent:#f07848;--text:#f07848;--text-dim:#f07848"' if experimental else ''
                tot = total_sigma(p)
                rsig = ASPLUND2021_SIGMA.get(element, 0.0)
                marks = ''
                if ref is not None:
                    # Fe uses axvspan + axvline across the whole plot; the HTML equivalent
                    # is the same band drawn in every row's track, FIRST so the product
                    # marks sit on top of it.
                    marks += (f'<i class="ref" style="left:{x(ref-rsig):.6f}%;'
                              f'width:{2*rsig/(hi-lo)*100:.6f}%"></i>'
                              f'<i class="refline" style="left:{x(ref):.6f}%"></i>')
                if cmp is not None:
                    marks += (f'<i class="cmpband" title="{esc(cmp["name"])}" '
                              f'style="left:{x(cmp["value"]-cmp["sigma"]):.6f}%;'
                              f'width:{2*cmp["sigma"]/(hi-lo)*100:.6f}%"></i>'
                              f'<i class="cmp" style="left:{x(cmp["value"]):.6f}%"></i>')
                # One total bar (stat (+) syst), as Asplund+2021 / Lodders+2025 quote it.
                marks += f'<i class="bar" style="left:{x(p["A"]-tot):.6f}%;width:{2*tot/(hi-lo)*100:.6f}%"></i>'
                marks += f'<i class="dot" style="left:{x(p["A"]):.6f}%"></i>'
                out += (f'<div class="forest" data-product-id="{p["publication_id"]}" data-selector="{esc(str(p.get("selector") or ""))}" data-line-set="{esc(str(p.get("line_set") or ""))}"{attr}><span class="forest-label">{esc(product_label(p))}'
                        f'<small>{esc(p["grade"])} · {p["n_lines"]} line{"s" if p["n_lines"] != 1 else ""}'
                        + (' · EXPERIMENTAL-NOT-ADOPTED' if experimental else '')
                        + f'</small></span><span class="track">{marks}</span><span class="forest-value">{p["A"]:.3f}'
                        f'<small>±{tot:.3f}</small></span></div>')
        if ref is not None:
            rs = ASPLUND2021_SIGMA.get(element, 0.0)
            out += (f'<p class="forest-reference-note">Green band: Asplund, Amarsi &amp; '
                    f'Grevesse 2021 photospheric reference, A({element}) = {ref:.2f} '
                    f'&plusmn; {rs:.2f}, drawn behind every row.'
                    + (f' Yellow band: {esc(cmp["name"])}, {cmp["value"]:.2f} '
                       f'&plusmn; {cmp["sigma"]:.2f} ({cmp.get("basis", "present-day Sun")}).' if cmp else '')
                    + '</p>')
        ticks = ''.join(f'<span class="tick" style="left:{j*25}%">{lo+(hi-lo)*j/4:.2f}</span>' for j in range(5))
        out += f'<div class="axis"><span></span><span class="ticks">{ticks}</span><span class="forest-value">A({element}) dex</span></div>'
    return out+'</div></div>'


def source_evidence(science, element):
    if element not in CNO:
        # RYA-1233: an atomic-only element's evidence is its line-set registry, the gf error
        # model and its literature scan -- none of the C/N/O campaign files apply.
        return (['data/refs/bibliography.csv', 'data/catalog/holdings_manifest_registry.csv',
                 'data/reference/line_sets/REGISTRY.csv', 'data/reference/gf_error_model.csv',
                 f'data/reference/litscan/{element}.yaml'], [])
    paths = ['data/refs/bibliography.csv', 'data/catalog/holdings_manifest_registry.csv', 'docs/co_indicator_strategy.md',
             AUDIT+'cno_gf_adjudication.prov.json', AUDIT+'agss21_indicator_gf_check.csv']
    pedigree = json.loads((science/paths[3]).read_text())
    notes = []
    if element == 'O':
        with (science/paths[4]).open() as f:
            checks = [r for r in csv.DictReader(f) if r['element']=='O' and 'DISAGREES' in r['verdict']]
        notes.extend(f'{r["species"]} {r["line_label"]}: {r["verdict"]}. {r["grade_verdict"]}. '
                     f'Store log gf {r["store_log_gf"]} ({r["store_nist_grade"]}); summed pull {r["pull_log_gf_summed"]} ({r["pull_grade_worst"]}).' for r in checks)
        notes.append(pedigree['oi_777_decision'])
    if element == 'N': notes.append(pedigree['n_i_caveat'])
    notes = list(dict.fromkeys(notes))
    return paths, notes



def build(science, element, selectors, site=ROOT):
    feed_path = f'data/products/solar/{element}.json'
    paths, notes = source_evidence(science, element)
    paths = [feed_path] + paths
    dirty = subprocess.check_output(['git','-C',str(science),'status','--porcelain','--',*paths],text=True)
    if dirty: raise ValueError('Science inputs differ from committed provenance: '+dirty)
    commit = subprocess.check_output(['git','-C',str(science),'rev-parse','HEAD'],text=True).strip()
    stamp = subprocess.check_output(['git','-C',str(science),'show','-s','--format=%cI','HEAD'],text=True).strip()
    feed = json.loads((science/feed_path).read_text())
    if feed.get('element') != element: raise ValueError('Element identity mismatch')
    feed = {**feed, 'products': fill_grades(feed.get('products', []), science)}
    with (science/'data/catalog/holdings_manifest_registry.csv').open() as f:
        telluric = {r['holding_id']:r['telluric_applied'] for r in csv.DictReader(f)}
    products, audit = audit_feed(feed, telluric)
    by_pid = {r['publication_id']: feed[r['source_bucket']][r['source_index']] for r in audit
              if r['source_bucket'] in ('products', 'quarantine')}
    highlights = select_highlights(products, selectors)
    if element in CNO:
        reference_bundle = reconcile(science, element, feed, audit)
    else:
        from element_references import reconcile_atomic
        reference_bundle = reconcile_atomic(science, element, feed, audit)
    refs = reference_bundle["references"]
    paths = list(dict.fromkeys(paths + reference_bundle["source_paths"]))
    dirty = subprocess.check_output(["git", "-C", str(science), "status", "--porcelain", "--", *paths], text=True)
    if dirty: raise ValueError("Reference inputs differ from committed provenance: " + dirty)
    status = 'products' if any(p.get('adoption') != 'EXPERIMENTAL-NOT-ADOPTED' for p in products) else 'NOT_YET_DEFENSIBLE'
    base = f'https://github.com/damienabraxas/exoplanetcodex/blob/{commit}'
    meta = dict(generator='scripts/generate_cno_publication.py', version='1.0.0', source_commit=commit,
                source_url=base, generated_at=stamp, timestamp_basis='source commit timestamp (deterministic build)',
                feed_version=feed['version'], feed_updated_at=feed['updated_at'],
                feed_sha256=digest((science/feed_path).read_bytes()),
                source_sha256={p:digest((science/p).read_bytes()) for p in paths},
                generator_sha256=digest(Path(__file__).read_bytes()),
                reference_resolver_sha256=digest((ROOT/'scripts/cno_references.py').read_bytes()),
                reference_supplement_sha256=digest(SUPPLEMENT.read_bytes()),
                reference_count=len(refs),
                template_sha256=digest((ROOT/'systems/sol/elements/fe/index.html').read_bytes()),
                highlight_selectors_sha256=digest(json.dumps(selectors,sort_keys=True).encode()),
                pdf_generator_sha256=digest((ROOT/'scripts/element_appendix_pdf.py').read_bytes()),
                pdf_brand_sha256=digest((ROOT/'scripts/codex_doc_brand.py').read_bytes()),
                counts={b:len(feed.get(b,[])) for b in ('products','quarantine','archive','superseded')},
                visible_products=len(products), dispositions=dict(Counter(r['disposition'] for r in audit)),
                highlight_selectors=selectors, status=status)
    no_adopted = 'No adopted Solar '+NAMES[element].lower()+' abundance is available from this feed.'
    # No version stamp at the top. Fe leads with its anchor; CNO led with
    # "C.json v1.19 · 17 visible products · 0 quarantined entries", which tells a reader
    # nothing about the Sun. The feed version and hashes live under Reproducibility.
    mark = landmark(element, products)
    if mark is not None:
        aref, asig = ASPLUND2021.get(element), ASPLUND2021_SIGMA.get(element, 0.0)
        # ⚠️ The reference paragraph is built SEPARATELY and concatenated. Inlining it as
        # `... + (X if cond else '') f'<p>...'` silently swallowed the rest of the header:
        # `else ''` and the next f-string are adjacent LITERALS, so Python folded them
        # into the else branch and the true branch returned only the reference line.
        ref_html = ''
        if aref is not None:
            ref_html = (f'<p class="fe-anchor-reference">Asplund, Amarsi &amp; Grevesse '
                        f'2021: {aref:.2f} &plusmn; {asig:.2f} &nbsp;&middot;&nbsp; '
                        f'this measurement {mark["A"] - aref:+.3f} dex</p>')
        caveat = PRELIMINARY.get(element)
        caveat_html = (f'<p class="fe-anchor-caveat">{esc(caveat)}</p>') if caveat else ''
        fam_html = ''.join(
            f'<li>{esc(f["family"])}: {f["A"]:.3f} &plusmn; {f["sigma"]:.3f}'
            + (f' (1D {f["A"] - f["shift"]:.3f} {f["shift"]:+.3f} to 3D)' if f.get("shift") else '')
            + f' &middot; '
            f'{esc(holding_name(f["product"]))} &middot; {esc(f["product"]["band"])} &middot; '
            f'{esc(product_label(f["product"]))}</li>' for f in mark['families'])
        miss = (f'<p>Not measurable in our spectra: {esc(", ".join(mark["missing"]))}.</p>'
                if mark['missing'] else '')
        kind = mark.get('kind')
        if kind == 'line_set':
            method_html = (f'<p>Measured the way Asplund, Amarsi &amp; Grevesse (2021) measure it: '
                           f'{esc(mark["rule"])}.</p>')
        elif kind == 'anchor' and mark['families'][0]['product'].get('holding') == 'solar_harps_molecfit_corrected':
            method_html = ('<p>Asplund, Amarsi &amp; Grevesse (2021) give no line recipe we can repeat for '
                           'this element, so this is our best HARPS product: the Reference Grade analysis with '
                           'the most complete treatment, then the most lines.</p>')
        elif kind == 'anchor':
            method_html = ('<p>Asplund, Amarsi &amp; Grevesse (2021) give no line recipe we can repeat for '
                           'this element and HARPS has no Reference Grade product, so this is our best '
                           'Reference Grade product from CRIRES+ or Kitt Peak.</p>')
        elif kind == 'best_product':
            method_html = ('<p>Asplund, Amarsi &amp; Grevesse (2021) give no line recipe we can '
                           'repeat for this element, so this is our best single product.</p>')
        else:
            method_html = (f'<p>Combined the way Asplund, Amarsi &amp; Grevesse (2021) combine it: '
                           f'{esc(mark["rule"])}. Each indicator is represented by our best analysis of it.</p>')
        body = (f'<p class="fe-anchor">Solar {NAMES[element].lower()}: '
                f'{mark["A"]:.3f} &plusmn; {mark["sigma"]:.3f}</p>'
                + ref_html + caveat_html
                + method_html + f'<ul class="fe-anchor-families">{fam_html}</ul>' + miss)
    else:
        from cno_selection import headline_hold
        hold = headline_hold(products, element)
        body = f'<p class="fe-anchor">{esc(hold or status)}</p><p>{esc(no_adopted)}</p>'
        if element in ASPLUND2021:
            body += (f'<p class="fe-anchor-reference">Asplund, Amarsi &amp; Grevesse 2021: '
                     f'{ASPLUND2021[element]:.2f} &plusmn; {ASPLUND2021_SIGMA[element]:.2f}</p>')
        if PRELIMINARY.get(element):
            body += f'<p>{esc(PRELIMINARY[element])}</p>'
    cards = []
    for p in band_highlights(products):
        spectrum = 'uv' if p['band'] in ('near-UV','violet') else 'visible' if p['band'] in ('VIS','red-optical') else 'ir'
        cards.append(f'<article class="fe-highlight-{spectrum}" data-highlight-product="{p["publication_id"]}"><h3>{esc(p["band"])}</h3>'
                     f'<strong>{p["A"]:.3f} ± {total_sigma(p):.3f}</strong>'
                     f'<p>{esc(product_label(p))} · {esc(holding_name(p))} · {esc(p["grade"])}</p></article>')
    body += section('Highlighted Products','<div class="fe-highlights">'+''.join(cards)+'</div>'+('' if cards else '<p>No adopted highlighted product has been selected. '+esc(no_adopted if status != 'products' else 'See the independent products below.')+'</p>'))
    body += section('Line grades', grades_section(element, products))
    body += '<section class="product-section"><h2>Error-bar Forest Plot</h2>'+forest(element, products, lodders_comparator(science, element))+f'<p class="product-section-intro"><strong>How to read this forest.</strong> {GUIDE}'+(f' <span class="deep-grade-key">{DEEP_KEY}</span>' if any(p.get("grade") == "Deep Grade" for p in products) else '')+'</p></section>'
    body += section('How this was measured', recipe(element, products))
    excl = excluded_lines_section(science, element)
    if excl:
        body += section('Excluded lines', excl)
    strategy = (f'<a href="{base}/docs/co_indicator_strategy.md">C/O indicator strategy</a>' if element in CNO
                else f'<a href="{base}/data/reference/line_sets/REGISTRY.csv">Published line sets</a> · '
                     f'<a href="{base}/data/reference/gf_error_model.csv">gf uncertainty model</a>')
    body += section('Solar '+NAMES[element].lower()+' context',f'<p>{CONTEXT[element]}</p><p>{strategy} · <a href="/method/">Methodology</a>' + (' · <a href="https://linear.app/ryans-adventure-zone/issue/RYA-369">Nitrogen strategy</a>' if element=='N' else '')+'</p>')
    if products:
        # The 'Product provenance and caveats' section used to esc(json.dumps(...)) the
        # whole product record onto the page -- a debug dump, not a caveat. Provenance
        # belongs in manifest.json and the downloadable feed, both linked below.
        pass
    if notes:
        body += section('Open provenance decisions', ''.join('<p>'+esc(n)+'</p>' for n in notes)+f'<p><a href="{base}/{AUDIT}cno_gf_adjudication.prov.json">Adjudication record</a> · <a href="{base}/{AUDIT}agss21_indicator_gf_check.csv">Indicator gf checks</a></p>')
    omitted = [r for r in audit if not r['visible']]
    # Product visibility audit: machine bookkeeping, not reader-facing. It ships as
    # visibility.json and is linked under 'Download the evidence'. With every product
    # visible it rendered an empty <details> anyway.
    pdf = f'solar_{element.lower()}_appendix.pdf'
    body += section('Download the evidence',f'<p><a download href="/assets/docs/appendices/{pdf}">Download PDF — Solar {element} appendix</a></p><ul>'
                    +''.join(f'<li><a download href="/{OUT}/{element}/{name}">{esc(label)}</a></li>' for name,label in [(element+'.json','Source feed — includes quarantined fit outputs, not adopted abundances'),('visibility.json','Complete product visibility audit'),('report.json','Shared website/PDF report'),('manifest.json','Reproducibility manifest'),('references.json','Complete references and product-to-source bindings')])+'</ul>')
    body += section('Reproducibility',f'<p>Generated from the pinned science snapshot. Source commit <code>{commit}</code><br>Feed {element}.json v{esc(feed["version"])} · updated {esc(feed["updated_at"])}<br>Generated {esc(stamp)} (source commit timestamp)<br>Feed SHA-256 <code>{meta["feed_sha256"]}</code><br>Generator {meta["generator"]} v{meta["version"]}</p><p><a href="{base}/{feed_path}">Pinned scientific source</a></p>')
    body += section('References / Data & Model Sources', render_references(reference_bundle, base,
        label_of=lambda pid: (lambda p: p and f'{p["band"]} · {holding_name(p)} · {product_label(p)}')(
            by_pid.get(pid))))
    body = standardize_tables(body, products, element)
    meta['table_renderer_sha256'] = TABLE_RENDERER_SHA256
    report = make_report('Solar '+element+' appendix','Sun',element,'',body,meta,products)
    report['site_url'] = f'https://exoplanetcodex.org/systems/sol/elements/{element.lower()}/'
    report.update(references=refs, reference_bindings=reference_bundle["bindings"], product_sources=reference_bundle["product_sources"], visibility_audit=audit, highlighted_products=highlights)
    dest = site/OUT/element
    dest.mkdir(parents=True,exist_ok=True)
    (dest/(element+'.json')).write_bytes((science/feed_path).read_bytes())
    for name,obj in [('manifest.json',meta),('visibility.json',audit),('report.json',report),('references.json',reference_bundle)]:
        (dest/name).write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    render_pdf(report,site/'assets/docs/appendices'/pdf,site)
    template = (ROOT/'systems/sol/elements/fe/index.html').read_text()
    start,end = template.index('  <main'),template.index('</main>')+len('</main>')
    template = template[:start]+'  <main class="container fe-publication">\n'+body+'\n  </main>'+template[end:]
    template = template.replace('Solar Iron Appendix','Solar '+NAMES[element]+' Appendix').replace('Iron <em>',''+NAMES[element]+' <em>').replace('<span>Fe Appendix</span>',f'<span>{element} Appendix</span>')
    template = re.sub(r'<meta name="description" content="[^"]*">',f'<meta name="description" content="Solar {element} products, publication dispositions, independent indicators and downloadable appendix.">',template)
    template = re.sub(r'<p class="page-subtitle">.*?</p>',f'<p class="page-subtitle">{element} · products, publication readiness and reproducible evidence</p>',template)
    page=site/f'systems/sol/elements/{element.lower()}/index.html'
    page.parent.mkdir(parents=True,exist_ok=True)
    css_version = digest((site/'assets/css/fe-publication.css').read_bytes())[:12]
    template = re.sub(r'/assets/css/fe-publication\.css(?:\?[^" ]*)?',
                      '/assets/css/fe-publication.css?v='+css_version, template)
    page.write_text(template)
    return meta


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--science-root',required=True,type=Path)
    parser.add_argument('--elements',nargs='+',choices=list(NAMES),default=list(NAMES))
    parser.add_argument('--highlight-selectors',type=Path,default=ROOT/'scripts/cno-highlight-selectors.json')
    args=parser.parse_args()
    selectors=json.loads(args.highlight_selectors.read_text())
    import cno_selection
    cno_selection.set_line_table(args.science_root.resolve())
    failures=[]
    for element in args.elements:
        try:
            meta=build(args.science_root.resolve(),element,selectors[element])
            print(element,json.dumps({k:meta[k] for k in ('status','counts','visible_products')}))
        except (ValueError,KeyError,OSError) as exc:
            failures.append(element+': '+str(exc))
    if failures: raise SystemExit('\n'.join(failures))

if __name__=='__main__': main()
