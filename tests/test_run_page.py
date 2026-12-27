"""The run page and the player's own wishes, carried with the storyline."""
import json

import pytest

import adventure_tools
from test_adventures import arc  # noqa: F401  (fixture)
from test_storylines import call, world  # noqa: F401  (fixture)

PAGE = """**About:** children who were thrown away, and who comes for them.
**Dwell on:** small kindnesses — "home", and what it costs.
**Humor:** plenty, from the kids; at nobody's expense.
**Clues:** Sarah and Edgar hold them. The hired men know a name and a place.
**Pressure:** Roman's crew, then Delphi.
**The hero's question:** can Alexandros be trusted with family?
"""


def start(w, tmp_path, page=PAGE, who='a', title='The Lost'):
    """An active original adventure for one storyline: (the call scope, its id)."""
    at = dict(campaign=w['campaign'], pc=w[who])
    acts = tmp_path / f'arc-{who}.md'
    acts.write_text('# ACT I - d8 to d9 · THE COMMISSION\n**For:** taking the job.\n')
    run_page = None
    if page is not None:
        run_page = tmp_path / f'page-{who}.md'
        run_page.write_text(page)
    call('set-saga', **at, line='A lost boy finds out what family is for.')
    aid = call('add-adventure', **at, title=title, pitch='x', run_page_file=run_page)['id']
    call('update-adventure', **at, id=aid, status='chosen')
    call('update-adventure', **at, id=aid, status='prepared', arc_file=acts)
    call('update-adventure', **at, id=aid, status='active')
    return at, aid


def test_run_page_rides_on_every_load(world, tmp_path):
    at, _ = start(world, tmp_path)
    for out in (call('get-context', **at, compact=True), call('forecast', **at),
                call('tick', **at, to='d8/dusk')):
        assert out['adventure']['run_page'] == PAGE.strip()


def test_a_game_without_a_page_still_plays(world, tmp_path):
    at, _ = start(world, tmp_path, page=None)
    ctx = call('get-context', **at, compact=True)
    assert ctx['adventure']['run_page'].startswith('NO RUN PAGE')
    call('tick', **at, to='d8/dusk')


def test_page_size_and_emptiness(world, tmp_path):
    at, aid = start(world, tmp_path)
    page = tmp_path / 'long.md'
    page.write_text('word ' * 301)
    assert '300' in call('update-adventure', **at, id=aid, run_page_file=page, ok=False)['error']
    page.write_text(' \n')
    call('update-adventure', **at, id=aid, run_page_file=page, ok=False)
    # Neither refusal touched the page already there.
    assert call('get-context', **at, compact=True)['adventure']['run_page'] == PAGE.strip()
    page.write_text('word ' * 300)
    call('update-adventure', **at, id=aid, run_page_file=page)


def test_page_survives_export(world, tmp_path):
    at, _ = start(world, tmp_path)
    call('export-campaign', campaign=at['campaign'], storyline='world', output=str(tmp_path / 'save'))
    copy = call('import-campaign', path=str(tmp_path / 'save'), new_ids=True)['id']
    story = next(s for s in call('list-storylines', campaign=copy)['storylines'] if s['name'] == 'Nimras')
    ctx = call('get-context', campaign=copy, storyline=story['id'], compact=True)
    assert ctx['adventure']['run_page'] == PAGE.strip()


def test_missing_page_blocks_only_published(world, arc, tmp_path):
    at = dict(campaign=world['campaign'], pc=world['a'])
    book = call('add-adventure', **at, title='The Book', pitch='x', source='A book')['id']
    assert any(g.startswith('No run page') for g in call('check-readiness', **at, id=book)['gaps'])
    page = tmp_path / 'page.md'
    page.write_text(PAGE.replace('**Clues:**', ''))
    call('update-adventure', **at, id=book, run_page_file=page)
    assert "Run page has no 'Clues' line" in call('check-readiness', **at, id=book)['gaps']
    ours = call('add-adventure', **at, title='Ours', pitch='x')['id']
    call('set-saga', **at, line='x')
    call('update-adventure', **at, id=ours, status='chosen')
    prep = call('update-adventure', **at, id=ours, status='prepared', arc_file=arc)
    assert prep['run_page'][0].startswith('No run page')
    assert call('update-adventure', **at, id=ours, status='active')['run_page']


def test_labels_are_read_however_they_are_marked():
    marked = '\n'.join(('## About', '- dwell on: x', '**Humor** x', 'CLUES: x', '* Pressure: x',
                        "**The hero’s question:** x"))
    assert adventure_tools.run_page_gaps({'run_page': marked}) == []
    assert adventure_tools.run_page_gaps({'run_page': 'All about: x'})[0] == "Run page has no 'About' line"


# -- what the player wants ----------------------------------------------------
def test_player_wants_carries_to_the_next_adventure(world, tmp_path):
    at, aid = start(world, tmp_path)
    call('set-player-wants', **at, text='More sneaking. Dark, but funny.')
    ended = call('update-adventure', **at, id=aid, status='concluded', outcome='Home.')
    assert 'Passions' in ended['review']
    assert call('get-context', **at, compact=True)['player_wants'] == 'More sneaking. Dark, but funny.'
    out = call('set-player-wants', **at, text='More talking this time.')
    assert out['previous'] == ['More sneaking. Dark, but funny.']
    assert call('list-adventures', **at)['player_wants'] == 'More talking this time.'


def test_player_wants_belongs_to_one_storyline(world):
    c = world['campaign']
    call('set-player-wants', campaign=c, pc=world['a'], text='Scares.')
    assert call('get-context', campaign=c, pc=world['b'], compact=True)['player_wants'].startswith('NOT ASKED')


def test_choosing_an_adventure_asks_for_the_interview(world):
    at = dict(campaign=world['campaign'], pc=world['a'])
    one = call('add-adventure', **at, title='One', pitch='x')['id']
    assert 'four questions' in call('update-adventure', **at, id=one, status='chosen')['interview']
    call('set-player-wants', **at, text='Scares.')
    two = call('add-adventure', **at, title='Two', pitch='x')['id']
    asked = call('update-adventure', **at, id=two, status='chosen')['interview']
    assert 'Scares.' in asked and 'what is different' in asked


# -- Passions ------------------------------------------------------------------
def test_a_moved_passion_reports_both_values(world):
    at = dict(campaign=world['campaign'], pc=world['a'], id=world['a'])
    new = call('update-character', **at, passions='{"Look after my own": 69, "Fear Delphi": 50}')
    assert {'passion': 'Look after my own', 'from': None, 'to': 69} in new['passion_changes']
    out = call('update-character', **at, passions='{"Look after my own": 71}')
    assert out['passion_changes'] == [{'passion': 'Look after my own', 'from': 69, 'to': 71}]
    assert 'passion_changes' not in call('update-character', **at, passions='{"Look after my own": 71}')
    gone = call('update-character', **at, passions='{"Look after my own": 71}', replace_json=True)
    assert gone['passion_changes'] == [{'passion': 'Fear Delphi', 'from': 50, 'to': None}]
