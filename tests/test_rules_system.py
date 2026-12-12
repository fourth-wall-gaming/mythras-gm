import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "mythras-gm"))
import mythras_gm as gm

# Rule pieces belong to rulesets now; the old --system names map onto them.

def test_piece_system_defaults_to_mythras_imperative():
    assert gm._piece_system({"id": "combat/impale"}) == "mythras-imperative"

def test_piece_system_reads_frontmatter():
    assert gm._piece_system({"id": "cfi/spell-heal", "system": "classic-fantasy"}) == "cfi"

def test_piece_system_strips_and_lowercases():
    assert gm._piece_system({"system": " Classic-Fantasy "}) == "cfi"

def test_piece_system_takes_a_ruleset_id():
    assert gm._piece_system({"system": "cfi"}) == "cfi"
