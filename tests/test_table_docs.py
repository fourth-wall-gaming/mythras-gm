"""The shipped guidance names the commands the engine really has."""
import pathlib

import adventure_tools

SKILLS = pathlib.Path(__file__).resolve().parent.parent / 'skills'
GM = SKILLS / 'mythras-gm'


def text(*parts):
    return SKILLS.joinpath(*parts).read_text(encoding='utf-8')


def test_rolls_have_one_form():
    assert [str(p) for p in SKILLS.rglob('*.md')
            if '.venv' not in p.parts and '⟦' in p.read_text(encoding='utf-8')] == []


def test_docs_name_the_real_commands():
    for flag in ('--opposition', '--toward'):
        assert flag in text('mythras-gm', 'TABLE.md') and flag in text('mythras-play', 'SKILL.md')
    for word in ('--run-page-file', 'set-player-wants'):
        assert word in text('mythras-gm', 'SCENARIO.md')
        assert word in text('mythras-scenario', 'SKILL.md')
        assert word in text('mythras-gm', 'USAGE.md')
    assert 'set-player-wants' in text('mythras-play', 'SKILL.md')


def test_scenario_page_labels_match_the_engine():
    section = text('mythras-gm', 'SCENARIO.md').split('## How to run this', 1)[1].split('\n## ', 1)[0]
    for label in adventure_tools.RUN_PAGE_LABELS:
        assert f'**{label}:**' in section, label


def test_the_example_page_passes_the_gate():
    section = text('mythras-gm', 'SCENARIO.md').split('## How to run this', 1)[1].split('\n## ', 1)[0]
    page = section.split('```')[1]
    assert adventure_tools.run_page_gaps({'run_page': page}) == []
    assert len(page.split()) < 200


def test_between_scenes_says_a_plan_needs_a_storyline():
    section = text('mythras-gm', 'TABLE.md').split('### Between scenes', 1)[1].split('\n### ', 1)[0]
    assert 'create-storyline' in section
    assert 'create-storyline' in text('mythras-play', 'SKILL.md').split('At every scene change', 1)[1]


def test_docs_agree_on_what_the_player_hears_of_the_run_page():
    section = text('mythras-gm', 'SCENARIO.md').split('## How to run this', 1)[1].split('\n## ', 1)[0]
    assert '**Clues** and **Pressure** stay with you' in ' '.join(section.split())
    assert "run page's clues and pressure" in ' '.join(text('mythras-gm', 'TABLE.md').split())
