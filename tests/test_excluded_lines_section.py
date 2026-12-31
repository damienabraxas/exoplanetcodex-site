"""The appendix lists every excluded line, each with a reason a reader can follow."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import generate_cno_publication as g  # noqa: E402

HEAD = ('species,lambda_or_scope,problem_class,required_treatment,observed_in,status,notes\n')


def _html(tmp_path, *rows):
    d = tmp_path / 'data/registry'
    d.mkdir(parents=True)
    (d / 'problem_children.csv').write_text(HEAD + '\n'.join(rows) + '\n', encoding='utf-8')
    return g.excluded_lines_section(tmp_path, 'X')


def test_an_entry_naming_several_lines_lists_each(tmp_path):
    h = _html(tmp_path, 'X I,4242.081 / 4252.520 / 4273.627,ATOMIC_BLEND,exclude,Sun,active,n')
    assert all(w in h for w in ('4242.081', '4252.520', '4273.627')) and '3 lines.' in h


def test_the_reason_is_in_words(tmp_path):
    h = _html(tmp_path, 'X I,5000.100,ATOMIC_BLEND,exclude,Sun,active,n')
    assert 'contaminated by another atom' in h and 'atomic_blend' not in h and '1 line.' in h


def test_two_names_for_one_reason_are_explained_once(tmp_path):
    h = _html(tmp_path, 'X I,5000.1,ABUND_OUTLIER,exclude,Sun,active,n',
              'X I,5001.1,ABUNDANCE_OUTLIER,exclude,Sun,active,n')
    assert h.count('<strong>Abundance outlier</strong>') == 1
