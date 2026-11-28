"""Adventure templates: prepared adventures that start on a date or a trigger
and then run on the world clock. Pure logic first, then the database."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "mythras-gm"))
import mythras_engine as eng  # noqa: E402


def test_offsets():
    a = eng.parse_time_key('d5/dusk')
    assert eng.resolve_offset('+0/night', a) == eng.parse_time_key('d5/night')
    assert eng.resolve_offset('+2/day', a) == eng.parse_time_key('d7/day')
    assert eng.resolve_offset('+1', a) == eng.parse_time_key('d6/dusk')
    assert eng.resolve_offset('+0/dawn', a) == a          # before the anchor: clamped
    assert eng.parse_offset('+3/night') == (3, 'night')
    assert eng.parse_offset('+1') == (1, None)
    for bad in ('2/day', '+x', '+1/noon', '-1/day', ''):
        with pytest.raises(ValueError):
            eng.parse_offset(bad)


def test_start_validation():
    assert eng.start_errors({'at': 'd3/day'}) == []
    assert eng.start_errors({'needs': [{'fact': 'f1'}, {'knows': {'who': 'c1', 'fact': 'f1'}}]}) == []
    assert eng.start_errors({'needs': {'any': [{'contact': 'l1'}, {'contact': 'c2'}]}}) == []
    assert eng.start_errors({})
    assert eng.start_errors({'at': 'd1/day', 'needs': [{'fact': 'f'}]})
    assert eng.start_errors({'needs': [{'smell': 'x'}]})
    assert eng.start_errors({'needs': {'any': [{'fact': 'f'}]}})       # any: only over contact
    assert eng.start_errors({'needs': []})
    assert eng.start_errors({'at': 'tomorrow'})
    assert sorted(eng.start_targets(
        {'needs': [{'fact': 'f1'}, {'knows': {'who': 'c1', 'fact': 'f2'}}]})) == ['c1', 'f1', 'f2']
    assert eng.start_targets({'at': 'd3/day'}) == []


def test_should_start():
    W = dict(facts=set(), knows=set(), places=set(), people=set())
    now = eng.parse_time_key('d4/day')
    assert eng.template_should_start({'at': 'd4/day'}, now, W)
    assert not eng.template_should_start({'at': 'd4/dusk'}, now, W)
    both = {'needs': [{'fact': 'f1'}, {'knows': {'who': 'c1', 'fact': 'f1'}}]}
    assert not eng.template_should_start(both, now, {**W, 'facts': {'f1'}})
    assert eng.template_should_start(both, now, {**W, 'facts': {'f1'}, 'knows': {('c1', 'f1')}})
    door = {'needs': {'any': [{'contact': 'stairs'}, {'contact': 'hesk'}]}}
    assert eng.template_should_start(door, now, {**W, 'people': {'hesk'}})
    assert eng.template_should_start(door, now, {**W, 'places': {'stairs'}})
    assert not eng.template_should_start(door, now, W)
