"""Planning between scenes: what the opposition does next, and what has stood still."""
import json

import pytest

import adventure_tools
from test_run_page import start
from test_storylines import call, world  # noqa: F401  (fixture)


def test_plan_is_saved_and_returned(world):
    at = dict(campaign=world['campaign'], pc=world['a'])
    assert 'scene_plan' not in call('get-context', **at, compact=True)
    call('set-scene', **at, scene='The pier', opposition='Roman sends two men.', toward='The boathouse')
    ctx = call('get-context', **at, compact=True)
    plan = ctx['scene_plan']
    assert (plan['opposition'], plan['toward'], plan['at']) == ('Roman sends two men.', 'The boathouse', 'd8/day')
    assert ctx['campaign']['myth-current-scene'] == 'The pier'


def test_scene_without_a_plan_says_what_is_waiting(world):
    at = dict(campaign=world['campaign'], pc=world['a'])
    ag = call('add-agenda', **at, holder=world['npc'], title='Hunt them', clock=4)['id']
    for day in (12, 9, 11, 10):
        call('add-beat', **at, agenda=ag, title=f'Day {day}', when=f'd{day}/day')
    first = call('set-scene', **at, scene='One', opposition='x', toward='The boathouse')
    assert 'still' not in first and 'next_events' not in first
    second, third, fourth = (call('set-scene', **at, scene=n) for n in ('Two', 'Three', 'Four'))
    assert second['dropped_plan']['toward'] == 'The boathouse' and second['still'] == []
    assert 'dropped_plan' not in third
    assert [x['title'] for x in fourth['still']] == ['Hunt them']
    assert [x['title'] for x in fourth['next_events']] == ['Day 9', 'Day 10', 'Day 11']
    call('advance-agenda', id=ag)
    assert call('set-scene', **at, scene='Five')['still'] == []


def test_no_storyline_works_as_before(throwaway_database):
    if throwaway_database is None:
        pytest.skip('TypeDB required')
    c = call('create-campaign', name='No clocks')['id']
    assert 'still' not in call('set-scene', campaign=c, scene='The inn')
    call('set-scene', campaign=c, scene='The road', opposition='x', ok=False)
    assert call('get-campaign', campaign=c)['campaign']['myth-current-scene'] == 'The inn'


def test_plans_do_not_cross_storylines(world):
    c = world['campaign']
    a, b = dict(campaign=c, pc=world['a']), dict(campaign=c, pc=world['b'])
    call('add-agenda', **b, holder=world['npc'], title='Theirs', clock=4)
    call('set-scene', **a, scene='One', opposition='secret', toward='x')
    for name in ('Two', 'Three', 'Four'):
        out = call('set-scene', **a, scene=name)
    assert out['still'] == []
    call('set-scene', **a, scene='Five', opposition='secret', toward='x')
    assert 'scene_plan' not in call('get-context', **b, compact=True)


def test_plan_and_page_never_reach_the_player(world, tmp_path):
    at, _ = start(world, tmp_path)
    call('set-scene', **at, scene='The pier', opposition='Roman sends two men.', toward='The boathouse')
    shown = json.dumps([call('character-view', **at, id=world['a']), call('get-log', **at)])
    for secret in ('Roman', 'boathouse', 'thrown away'):
        assert secret not in shown


def test_act_check():
    act = {'act': 'I', 'title': 'THE COMMISSION', 'index_from': 32, 'index_to': 39}
    arc = {'acts': [act], 'now': 'I'}

    def beat(i, status='pending'):
        return {'title': f'b{i}', 'time_index': i, 'status': status}
    check = adventure_tools.act_check
    assert check(arc, [beat(33, 'played'), beat(35)], 35) is None
    assert check(arc, [beat(33, 'played'), beat(38)], 35) is None
    assert check(arc, [beat(33, 'played'), beat(50)], 35)['left_over'] == []
    done = check(arc, [beat(33, 'played'), beat(34)], 35)
    assert (done['act'], done['title'], done['left_over']) == ('I', 'THE COMMISSION', ['b34'])
    assert check(arc, [beat(50), beat(None)], 35) is None
    assert check({'acts': [act], 'now': None}, [beat(33, 'played')], 50) is None


def test_act_finished_is_reported_even_with_a_plan(world, tmp_path):
    at, _ = start(world, tmp_path)
    ag = call('add-agenda', **at, holder=world['npc'], title='Hunt them', clock=4)['id']
    beat = call('add-beat', **at, agenda=ag, title='The letter', when='d8/day')['id']
    assert 'act_finished' not in call('set-scene', **at, scene='One')
    call('fire-beat', **at, id=beat, outcome='played')
    assert call('set-scene', **at, scene='Two', opposition='x', toward='y')['act_finished']['act'] == 'I'
    assert 'act_finished' not in call('set-scene', **at, scene='Three')
    # A new event reopens the act, so finishing it again is news.
    beat = call('add-beat', **at, agenda=ag, title='The reply', when='d8/day')['id']
    assert 'act_finished' not in call('set-scene', **at, scene='Four')
    call('fire-beat', **at, id=beat, outcome='played')
    assert 'act_finished' in call('set-scene', **at, scene='Five')


def test_ending_an_adventure_clears_the_plan(world, tmp_path):
    at, aid = start(world, tmp_path)
    call('set-scene', **at, scene='The pier', opposition='x', toward='y')
    call('update-adventure', **at, id=aid, status='concluded', outcome='Home.')
    assert 'scene_plan' not in call('get-context', **at, compact=True)


def test_a_split_party_makes_its_own_plan(world):
    c = world['campaign']
    stats = json.dumps(dict(STR=11, CON=12, SIZ=11, DEX=12, INT=14, POW=15, CHA=12))
    d = call('create-character', campaign=c, name='Fourth', type='pc', species='humanoid', stats=stats)['id']
    call('assign-storyline', campaign=c, id=world['sa'], pcs=f"{world['a']},{d}")
    call('set-player-wants', campaign=c, storyline=world['sa'], text='Scares.')
    call('set-scene', campaign=c, storyline=world['sa'], scene='One', opposition='x', toward='y')
    call('split-storyline', campaign=c, id=world['sa'], name='Away', pcs=d, scene='Elsewhere')
    ctx = call('get-context', campaign=c, storyline='Away', compact=True)
    assert 'scene_plan' not in ctx and ctx['player_wants'] == 'Scares.'
