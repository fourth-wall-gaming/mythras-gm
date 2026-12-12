"""
mythras_engine.py -- pure Mythras Imperative rules engine.

No TypeDB, no I/O: dice, success levels, opposed/differential resolution,
derived attributes, hit location tables, and damage application. The CLI
(mythras_gm.py) wraps this with persistence.

Rules source: Mythras Imperative SRD (https://github.com/raleel/mythras-srd).
"""

from __future__ import annotations

import math
import random
import re

# ---------------------------------------------------------------------------
# Dice
# ---------------------------------------------------------------------------

_DICE_TERM = re.compile(r"([+-]?)\s*(?:(\d*)d(\d+)|(\d+))")


def roll_dice(expr: str, rng: random.Random | None = None) -> dict:
    """Roll a dice expression like '1d8+1', '2d6', '1d10+1d8', '-1d4', '3'.

    Returns {"expr", "rolls": [per-die results], "total"}.
    """
    rng = rng or random
    expr = expr.strip()
    if not expr or expr in ("+0", "0", "-0"):
        return {"expr": expr or "+0", "rolls": [], "total": 0}

    total = 0
    rolls: list[int] = []
    pos = 0
    matched_any = False
    for m in _DICE_TERM.finditer(expr.replace(" ", "")):
        if m.start() != pos:
            raise ValueError(f"Bad dice expression: {expr!r}")
        pos = m.end()
        matched_any = True
        sign = -1 if m.group(1) == "-" else 1
        if m.group(3):  # NdM
            n = int(m.group(2) or 1)
            sides = int(m.group(3))
            these = [rng.randint(1, sides) for _ in range(n)]
            rolls.extend(sign * r for r in these)
            total += sign * sum(these)
        else:  # constant
            total += sign * int(m.group(4))
    if not matched_any or pos != len(expr.replace(" ", "")):
        raise ValueError(f"Bad dice expression: {expr!r}")
    return {"expr": expr, "rolls": rolls, "total": total}


# ---------------------------------------------------------------------------
# Skill checks
# ---------------------------------------------------------------------------

DIFFICULTY_GRADES = {
    "veryeasy":   lambda s: s * 2,
    "easy":       lambda s: math.ceil(s * 1.5),
    "standard":   lambda s: s,
    "hard":       lambda s: math.ceil(s * 2 / 3),
    "formidable": lambda s: math.ceil(s / 2),
    "herculean":  lambda s: math.ceil(s / 5),
}

SUCCESS_LEVELS = {"critical": 3, "success": 2, "failure": 1, "fumble": 0}


def effective_skill(skill: int, difficulty: str = "standard") -> int:
    key = difficulty.lower().replace("-", "").replace("_", "").replace(" ", "")
    if key not in DIFFICULTY_GRADES:
        raise ValueError(f"Unknown difficulty grade: {difficulty}")
    return DIFFICULTY_GRADES[key](skill)


def skill_check(skill: int, difficulty: str = "standard",
                rng: random.Random | None = None, roll: int | None = None) -> dict:
    """Roll 1d100 vs a (possibly graded) skill. Returns full result dict."""
    rng = rng or random
    eff = effective_skill(skill, difficulty)
    if roll is None:
        roll = rng.randint(1, 100)

    crit_range = math.ceil(eff / 10)
    fumble_floor = 100 if eff > 100 else 99  # 99-00 fumbles; only 00 if skill>100

    if roll >= fumble_floor:
        level = "fumble"
    elif roll <= 5:
        level = "critical" if roll <= crit_range else "success"
    elif roll >= 96:
        level = "failure"
    elif roll <= crit_range:
        level = "critical"
    elif roll <= eff:
        level = "success"
    else:
        level = "failure"

    return {"roll": roll, "skill": skill, "difficulty": difficulty,
            "effective": eff, "critical_range": crit_range, "level": level}


def _over_100_adjust(a_skill: int, b_skill: int) -> tuple[int, int]:
    """Opposed contests: highest skill over 100 subtracts the excess from all."""
    high = max(a_skill, b_skill)
    if high > 100:
        excess = high - 100
        return a_skill - excess, b_skill - excess
    return a_skill, b_skill


def opposed_roll(a_skill: int, b_skill: int,
                 a_difficulty: str = "standard", b_difficulty: str = "standard",
                 rng: random.Random | None = None) -> dict:
    """Win/lose opposed contest. Higher success level wins; tie -> higher roll
    within skill range wins; both fail -> 'none'."""
    rng = rng or random
    a_eff = effective_skill(a_skill, a_difficulty)
    b_eff = effective_skill(b_skill, b_difficulty)
    a_adj, b_adj = _over_100_adjust(a_eff, b_eff)
    a = skill_check(a_adj, "standard", rng)
    b = skill_check(b_adj, "standard", rng)
    la, lb = SUCCESS_LEVELS[a["level"]], SUCCESS_LEVELS[b["level"]]

    if la <= 1 and lb <= 1:
        winner = "none"
    elif la > lb:
        winner = "a"
    elif lb > la:
        winner = "b"
    else:  # same success level, both succeeded
        winner = "a" if a["roll"] >= b["roll"] else "b"
    return {"a": a, "b": b, "winner": winner}


def differential_roll(a_skill: int, b_skill: int,
                      a_difficulty: str = "standard", b_difficulty: str = "standard",
                      rng: random.Random | None = None,
                      b_auto_fail: bool = False) -> dict:
    """Combat-style differential: returns each side's result plus the number
    of special effects and who receives them ('a', 'b', or None)."""
    rng = rng or random
    a_eff = effective_skill(a_skill, a_difficulty)
    b_eff = effective_skill(b_skill, b_difficulty)
    a_adj, b_adj = _over_100_adjust(a_eff, b_eff)
    a = skill_check(a_adj, "standard", rng)
    if b_auto_fail:
        b = {"roll": None, "skill": b_skill, "difficulty": b_difficulty,
             "effective": b_adj, "critical_range": 0, "level": "failure"}
    else:
        b = skill_check(b_adj, "standard", rng)
    la, lb = SUCCESS_LEVELS[a["level"]], SUCCESS_LEVELS[b["level"]]
    diff = la - lb
    # No effects unless at least one side achieved Standard success or better
    if max(la, lb) < 2:
        diff = 0
    beneficiary = "a" if diff > 0 else ("b" if diff < 0 else None)
    return {"a": a, "b": b, "special_effects": abs(diff), "beneficiary": beneficiary}


# ---------------------------------------------------------------------------
# Derived attributes
# ---------------------------------------------------------------------------

def damage_modifier(str_val: int, siz_val: int) -> str:
    total = str_val + siz_val
    table = [
        (5, "-1d8"), (10, "-1d6"), (15, "-1d4"), (20, "-1d2"), (25, "+0"),
        (30, "+1d2"), (35, "+1d4"), (40, "+1d6"), (45, "+1d8"), (50, "+1d10"),
        (60, "+1d12"), (70, "+2d6"), (80, "+1d8+1d6"), (90, "+2d8"),
        (100, "+1d10+1d8"), (110, "+2d10"), (120, "+2d10+1d2"),
    ]
    for ceiling, mod in table:
        if total <= ceiling:
            return mod
    return "+2d10+1d2"  # beyond table: GM extends progression manually


def action_points(int_val: int, dex_val: int) -> int:
    """Action Points from INT+DEX (Classic Fantasy core / Mythras).

    1-12:1, 13-24:2, 25-36:3, 37-48:4, 49+:5, continuing in bands of 12.

    Note the divergence: Classic Fantasy IMPERATIVE gives everyone 2 at Rank 1
    and adds more from the class Rank tables. These campaigns run CF core
    (TDM500), which uses this table. The engine previously hardcoded 2, which
    silently under-powered every high-DEX character.
    """
    return 1 + max(0, int_val + dex_val - 1) // 12


def _step_table(value: int) -> int:
    """Shared progression for Healing Rate / Luck Points / Exp Modifier."""
    if value <= 6:
        return 1
    return 2 + (value - 7) // 6


def derive_attributes(chars: dict, species: str = "avian") -> dict:
    """Compute all derived attributes from a characteristics dict."""
    str_v, con, siz = chars["STR"], chars["CON"], chars["SIZ"]
    dex, int_v, pow_v, cha = chars["DEX"], chars["INT"], chars["POW"], chars["CHA"]
    move = {"avian": "4m walk / 12m fly", "humanoid": "6m"}.get(species, "6m")
    return {
        "action_points": action_points(int_v, dex),
        "damage_modifier": damage_modifier(str_v, siz),
        "experience_modifier": (-1 if cha <= 6 else 0 if cha <= 12 else _step_table(cha) - 1),
        "healing_rate": _step_table(con),
        "initiative_bonus": (dex + int_v) // 2,
        "luck_points": _step_table(pow_v),
        "magic_points": pow_v,
        "movement": move,
    }


def hp_for_location(con_plus_siz: int, location: str) -> int:
    """Hit points by location from CON+SIZ."""
    band = max(0, (con_plus_siz - 1) // 5)  # 0 for 1-5, 1 for 6-10, ...
    base = {"head": 1, "chest": 3, "abdomen": 2, "arm": 1, "leg": 1, "wing": 1}
    key = location.lower()
    for k in base:
        if k in key:
            b = base[k]
            # arms lag one band: 1,1,2,3...
            if k == "arm":
                return max(1, b + max(0, band - 1))
            return b + band
    return 2 + band  # default to abdomen-like


# Hit location tables: list of (lo, hi, name)
HIT_TABLES = {
    "humanoid": [
        (1, 3, "Right Leg"), (4, 6, "Left Leg"), (7, 9, "Abdomen"),
        (10, 12, "Chest"), (13, 15, "Right Arm"), (16, 18, "Left Arm"),
        (19, 20, "Head"),
    ],
    "avian": [  # winged Alar / avianoid
        (1, 2, "Right Leg"), (3, 4, "Left Leg"), (5, 7, "Abdomen"),
        (8, 10, "Chest"), (11, 12, "Right Wing"), (13, 14, "Left Wing"),
        (15, 16, "Right Arm"), (17, 18, "Left Arm"), (19, 20, "Head"),
    ],
    "winged-quadruped": [  # sky-drakes etc.
        (1, 2, "Right Hind Leg"), (3, 4, "Left Hind Leg"), (5, 7, "Hindquarters"),
        (8, 10, "Forequarters"), (11, 12, "Right Wing"), (13, 14, "Left Wing"),
        (15, 16, "Right Front Leg"), (17, 18, "Left Front Leg"), (19, 20, "Head"),
    ],
}


def build_hit_locations(chars: dict, species: str = "avian",
                        armor: dict | None = None) -> list[dict]:
    """Build the hit-location list for a new character.
    armor: optional {"Chest": 4, "Head": 2, ...} AP map."""
    armor = armor or {}
    cs = chars["CON"] + chars["SIZ"]
    table = HIT_TABLES.get(species, HIT_TABLES["humanoid"])
    out = []
    for lo, hi, name in table:
        hp = hp_for_location(cs, name)
        out.append({"name": name, "range": [lo, hi], "ap": armor.get(name, 0),
                    "hp": hp, "current_hp": hp})
    return out


def roll_hit_location(locations: list[dict], rng: random.Random | None = None,
                      roll: int | None = None) -> dict:
    rng = rng or random
    if roll is None:
        roll = rng.randint(1, 20)
    for loc in locations:
        if loc["range"][0] <= roll <= loc["range"][1]:
            return {"roll": roll, "location": loc["name"]}
    return {"roll": roll, "location": locations[-1]["name"]}


# ---------------------------------------------------------------------------
# Base skills
# ---------------------------------------------------------------------------

STANDARD_SKILL_BASES = {
    "Athletics": ("STR", "DEX"), "Boating": ("STR", "CON"), "Brawn": ("STR", "SIZ"),
    "Conceal": ("DEX", "POW"), "Dance": ("DEX", "CHA"), "Deceit": ("INT", "CHA"),
    "Drive": ("DEX", "POW"), "Endurance": ("CON", "CON"), "Evade": ("DEX", "DEX"),
    "First Aid": ("DEX", "INT"), "Influence": ("CHA", "CHA"), "Insight": ("INT", "POW"),
    "Locale": ("INT", "INT"), "Perception": ("INT", "POW"), "Ride": ("DEX", "POW"),
    "Sing": ("POW", "CHA"), "Stealth": ("DEX", "INT"), "Swim": ("STR", "CON"),
    "Unarmed": ("STR", "DEX"), "Willpower": ("POW", "POW"),
    # Setting addition: Flight is a standard skill for winged species
    "Flight": ("STR", "DEX"),
}
PLUS_40 = {"Customs": ("INT", "INT"), "Native Tongue": ("INT", "CHA")}


def base_skills(chars: dict, species: str = "avian") -> dict:
    skills = {}
    for name, (a, b) in STANDARD_SKILL_BASES.items():
        if name == "Flight" and species not in ("avian", "winged-quadruped"):
            continue
        if name == "Swim" and species == "avian":
            continue  # Alar sink like stones; Swim is professional for them
        skills[name] = chars[a] + chars[b]
    for name, (a, b) in PLUS_40.items():
        skills[name] = chars[a] + chars[b] + 40
    return skills


def roll_characteristics(species: str = "avian", rng: random.Random | None = None) -> dict:
    """3d6 for STR/CON/DEX/POW/CHA, 2d6+6 for SIZ/INT, plus species mods."""
    rng = rng or random
    d3 = lambda: sum(rng.randint(1, 6) for _ in range(3))
    d2p6 = lambda: sum(rng.randint(1, 6) for _ in range(2)) + 6
    chars = {"STR": d3(), "CON": d3(), "SIZ": d2p6(), "DEX": d3(),
             "INT": d2p6(), "POW": d3(), "CHA": d3()}
    if species == "avian":  # Alar: hollow-boned, quick, slight
        chars["SIZ"] = max(4, chars["SIZ"] - 3)
        chars["DEX"] = chars["DEX"] + 2
    return chars


# ---------------------------------------------------------------------------
# Damage application
# ---------------------------------------------------------------------------

WEAPON_SIZES = ["S", "M", "L", "H", "E"]


def parry_reduction(damage: int, attack_size: str, parry_size: str) -> int:
    """Damage remaining after a successful parry, by comparative weapon size."""
    ai = WEAPON_SIZES.index(attack_size.upper()[0])
    pi = WEAPON_SIZES.index(parry_size.upper()[0])
    if pi >= ai:
        return 0
    if pi == ai - 1:
        return damage // 2
    return damage


def apply_damage(locations: list[dict], location_name: str, damage: int,
                 ignore_armor: bool = False) -> dict:
    """Mutates the locations list; returns wound report."""
    for loc in locations:
        if loc["name"].lower() == location_name.lower():
            ap = 0 if ignore_armor else loc.get("ap", 0)
            net = max(0, damage - ap)
            loc["current_hp"] -= net
            cur, start = loc["current_hp"], loc["hp"]
            if net == 0:
                wound = "none"
            elif cur > 0:
                wound = "minor"
            elif cur > -start:
                wound = "serious"
            else:
                wound = "major"
            return {"location": loc["name"], "raw_damage": damage, "armor": ap,
                    "net_damage": net, "current_hp": cur, "starting_hp": start,
                    "wound": wound}
    raise ValueError(f"No such hit location: {location_name}")


FATIGUE_LEVELS = ["Fresh", "Winded", "Tired", "Wearied", "Exhausted",
                  "Debilitated", "Incapacitated", "Semi-Conscious", "Comatose", "Dead"]


# ---------------------------------------------------------------------------
# Living world: time keys, agenda clocks, beat scheduling
# ---------------------------------------------------------------------------
#
# The world runs on an ordinal clock so "has this come due yet?" is a integer
# comparison rather than a judgement call. A time key is "<day>/<watch>", where
# the day is signed and usually counts down to a fixed event ("d-3" = three days
# before the tourney, "d0" = the day itself) and the watch is one of four.

WATCHES = ["dawn", "day", "dusk", "night"]

# Day 0 sits at this ordinal so days before it stay non-negative.
_DAY_ZERO = 16

_TIME_KEY = re.compile(r"^\s*d\s*(-?\d+)\s*/\s*([a-z]+)\s*$", re.I)


def parse_time_key(key: str) -> int:
    """'d-3/night' -> ordinal index. Raises ValueError on a malformed key."""
    m = _TIME_KEY.match(key or "")
    if not m:
        raise ValueError(
            f"Bad time key: {key!r} (expected '<day>/<watch>', e.g. 'd-3/night')")
    day = int(m.group(1))
    watch = m.group(2).lower()
    if watch not in WATCHES:
        raise ValueError(f"Bad watch: {watch!r} (expected one of {WATCHES})")
    index = (day + _DAY_ZERO) * len(WATCHES) + WATCHES.index(watch)
    if index < 0:
        raise ValueError(f"Time key too early to represent: {key!r}")
    return index


def format_time_key(index: int) -> str:
    """Inverse of parse_time_key: 61 -> 'd-3/night'."""
    if index < 0:
        raise ValueError(f"Negative time index: {index}")
    day, watch = divmod(int(index), len(WATCHES))
    return f"d{day - _DAY_ZERO}/{WATCHES[watch]}"


# ---------------------------------------------------------------------------
# Adventure templates: relative time and starts
#
# A template is written in time relative to its start ('+2/night'), so it can
# be pinned to any date or left to a trigger. Starting it fixes those times.
# Start conditions reuse the words of the compound-trigger design (2026-09-13):
# `fact`, `knows` and `contact`, ANDed, with `any:` only over `contact`.
# ---------------------------------------------------------------------------

_OFFSET = re.compile(r"^\s*\+(\d+)\s*(?:/\s*([a-z]+)\s*)?$", re.I)
START_KINDS = ("fact", "knows", "contact")


def parse_offset(offset: str) -> tuple[int, str | None]:
    """'+2/night' -> (2, 'night'); '+1' -> (1, None). Raises ValueError."""
    m = _OFFSET.match(offset or "")
    if not m:
        raise ValueError(f"Bad offset: {offset!r} (expected '+<days>/<watch>', e.g. '+2/night')")
    watch = m.group(2).lower() if m.group(2) else None
    if watch is not None and watch not in WATCHES:
        raise ValueError(f"Bad watch: {watch!r} (expected one of {WATCHES})")
    return int(m.group(1)), watch


def resolve_offset(offset: str, anchor_index: int) -> int:
    """The time index an offset falls on, never earlier than the anchor.

    A '+0/dawn' beat in a template started at dusk would otherwise land in the
    past; it fires at once instead of being backdated.
    """
    days, watch = parse_offset(offset)
    day, anchor_watch = divmod(int(anchor_index), len(WATCHES))
    w = WATCHES.index(watch) if watch else anchor_watch
    return max((day + days) * len(WATCHES) + w, int(anchor_index))


def _start_conditions(needs):
    """(conditions, any_form) from a `needs` value, without validating."""
    if isinstance(needs, dict) and set(needs) == {"any"}:
        return needs["any"], True
    return needs, False


def start_errors(start: dict) -> list[str]:
    """What is wrong with a template's start; an empty list means valid."""
    if not isinstance(start, dict):
        return ["start must be a mapping with `at` or `needs`"]
    at, needs = start.get("at"), start.get("needs")
    if (at is None) == (needs is None):
        return ["start needs exactly one of `at` (a time key) or `needs` (conditions)"]
    if at is not None:
        try:
            parse_time_key(at)
        except ValueError as e:
            return [str(e)]
        return []
    conds, any_form = _start_conditions(needs)
    if not isinstance(conds, list) or not conds:
        return ["`needs` must be a non-empty list of conditions, or {any: [contact, ...]}"]
    errors = []
    for c in conds:
        if not isinstance(c, dict) or len(c) != 1 or next(iter(c)) not in START_KINDS:
            errors.append(f"bad condition {c!r}: use one of {', '.join(START_KINDS)}")
            continue
        kind, value = next(iter(c.items()))
        if any_form and kind != "contact":
            errors.append(f"`any:` is only for `contact` conditions, not {kind!r}")
        if kind == "knows":
            if not (isinstance(value, dict) and value.get("who") and value.get("fact")):
                errors.append(f"`knows` needs {{who, fact}}, got {value!r}")
        elif not (isinstance(value, str) and value):
            errors.append(f"`{kind}` needs an id, got {value!r}")
    return errors


def start_targets(start: dict) -> list[str]:
    """Every id a start names, for resolution at import and reachability."""
    if not start or start.get("needs") is None:
        return []
    conds, _ = _start_conditions(start["needs"])
    ids = []
    for c in conds or []:
        for kind, value in c.items():
            ids += [value["who"], value["fact"]] if kind == "knows" else [value]
    return ids


def template_should_start(start: dict, now_index: int, world: dict) -> bool:
    """Has this template's start been met?

    `world` holds established fact ids (`facts`), (knower, fact) pairs
    (`knows`), and the places and people the PCs are in contact with.
    """
    if start.get("at") is not None:
        return now_index >= parse_time_key(start["at"])
    conds, any_form = _start_conditions(start.get("needs"))

    def met(c):
        kind, value = next(iter(c.items()))
        if kind == "fact":
            return value in world.get("facts", ())
        if kind == "knows":
            return (value["who"], value["fact"]) in world.get("knows", ())
        return value in world.get("places", ()) or value in world.get("people", ())

    return any(map(met, conds)) if any_form else all(map(met, conds))


def advance_clock(filled: int, size: int, by: int = 1) -> tuple[int, bool]:
    """Fill clock segments, saturating at size.

    Returns (new_filled, completed) where completed is True only when this
    call is what brought the clock to full -- so a caller can fire the
    consequence exactly once.
    """
    size = max(0, int(size))
    was = max(0, min(int(filled), size))
    now = max(0, min(was + int(by), size))
    return now, (now >= size > 0 and was < size)


_CLOCK_TRIGGER = re.compile(r"^\s*clock\s*>=\s*(\d+)\s*$", re.I)


def beat_is_due(beat: dict, now_index: int, clock_filled: int | None = None) -> bool:
    """Has this beat's trigger condition been met?

    A 'time' trigger (the default) fires once the world clock reaches the
    beat's own time index. A 'clock>=N' trigger fires on the progress of the
    agenda that owns it, regardless of the calendar.
    """
    if (beat.get("status") or "pending") != "pending":
        return False
    trigger = (beat.get("trigger") or "time").strip()
    m = _CLOCK_TRIGGER.match(trigger)
    if m:
        return clock_filled is not None and clock_filled >= int(m.group(1))
    idx = beat.get("time_index")
    return idx is not None and now_index >= idx


def due_beats(beats: list[dict], now_index: int,
              clocks: dict | None = None) -> list[dict]:
    """Every pending beat whose trigger has been met, most urgent first.

    Ordered by the priority of the agenda behind it (descending), then by
    scheduled time, so that when several things come due at once the GM
    resolves the one that matters most to the story first.
    """
    clocks = clocks or {}
    due = [b for b in beats
           if beat_is_due(b, now_index, clocks.get(b.get("agenda")))]
    return sorted(due,
                  key=lambda b: (-(b.get("priority") or 3),
                                 b.get("time_index") if b.get("time_index") is not None else 1 << 30,
                                 b.get("title") or ""))


def beat_staging(beat: dict, pc_location_ids, pc_ids) -> str:
    """'onscreen' if the PCs can witness this beat, else 'offscreen'.

    A beat is onscreen when it happens where a PC is, or when a PC is in its
    cast. This is decided from recorded presence rather than GM preference:
    the same beat plays as a scene or resolves off-camera depending only on
    where the party actually went.
    """
    places = set(pc_location_ids or ())
    people = set(pc_ids or ())
    if beat.get("place") and beat["place"] in places:
        return "onscreen"
    if people.intersection(beat.get("cast") or ()):
        return "onscreen"
    return "offscreen"


# ---------------------------------------------------------------------------
# Epistemics: facts, knowledge, and reconciliation
# ---------------------------------------------------------------------------
#
# Ground truth lives in the fact graph; a character's knowledge is a projection
# of it. These functions are the reconciliation rules -- pure, so the awkward
# cases are testable without a database.

def character_view(facts, edges, knower_id):
    """The facts one character can legitimately act on, newest first.

    A projection, never a stored blob: there is exactly one copy of the truth
    and this is a filtered read of it. `edges` are {knower, fact, certainty,
    source, since} records.
    """
    by_id = {f["id"]: f for f in facts}
    view = []
    for e in edges:
        if e.get("knower") != knower_id:
            continue
        f = by_id.get(e.get("fact"))
        if not f:
            continue
        view.append({**f, "certainty": e.get("certainty") or "knows",
                     "source": e.get("source"), "since": e.get("since")})
    return sorted(view, key=lambda f: (f.get("since") if f.get("since") is not None else -1),
                  reverse=True)


def knowledge_violations(facts, edges):
    """Every way the knowledge graph currently contradicts the fact graph.

    This is the check that would have caught character sheets asserting events
    that had not happened yet.
    """
    by_id = {f["id"]: f for f in facts}
    problems = []
    for e in edges:
        f = by_id.get(e.get("fact"))
        if f is None:
            problems.append({"kind": "dangling-knowledge", "knower": e.get("knower"),
                             "fact": e.get("fact"),
                             "detail": "knowledge edge points at a fact that does not exist"})
            continue
        status = f.get("status") or "established"
        if status == "not-yet-true":
            problems.append({"kind": "knows-unestablished", "knower": e.get("knower"),
                             "fact": f["id"], "statement": f.get("statement"),
                             "detail": "knows something that has not happened yet"})
            continue
        since, when = e.get("since"), f.get("time_index")
        if since is not None and when is not None and since < when:
            problems.append({"kind": "knew-too-early", "knower": e.get("knower"),
                             "fact": f["id"], "statement": f.get("statement"),
                             "detail": f"learned at {since} but only became true at {when}"})
    return problems


def agendas_to_activate(agendas, requirements, edges):
    """Dormant agendas whose holder now knows everything the agenda needs.

    This is what turns "activates the moment the Baron sees that face" from a
    prose note into something the world clock can evaluate.
    """
    known = {}
    for e in edges:
        known.setdefault(e.get("knower"), set()).add(e.get("fact"))
    needed = {}
    for r in requirements:
        needed.setdefault(r.get("agenda"), set()).add(r.get("fact"))
    ready = []
    for a in agendas:
        if a.get("status") != "dormant":
            continue
        req = needed.get(a["id"])
        if not req:
            continue
        if req.issubset(known.get(a.get("holder"), set())):
            ready.append(a)
    return sorted(ready, key=lambda a: (-(a.get("priority") or 3), a.get("title") or ""))


# ---------------------------------------------------------------------------
# Consequence: rewriting intentions and futures when events land
# ---------------------------------------------------------------------------
#
# An established fact can change what people are trying to do. When an agenda
# dies, the beats it was going to produce must die with it, and the futures
# those beats were going to make true must be retired -- otherwise the graph
# keeps believing in a night that can no longer happen.

CONSEQUENCE_EFFECTS = ("thwart", "abandon", "complete", "activate", "stall", "advance")

# An agenda in one of these states is no longer being pursued by anybody.
DEAD_AGENDA_STATUSES = ("thwarted", "abandoned", "achieved")


def apply_consequences(established_fact_ids, consequences, agendas):
    """The agenda changes implied by facts that have just become true.

    Returns a list of {agenda, effect, from_status, to_status, clock_from,
    clock_to}. Pure: the caller performs the writes.
    """
    established = set(established_fact_ids or ())
    by_id = {a["id"]: a for a in agendas}
    changes = []
    for c in consequences:
        if c.get("fact") not in established:
            continue
        a = by_id.get(c.get("agenda"))
        if not a:
            continue
        status = a.get("status")
        if status in DEAD_AGENDA_STATUSES:
            continue                      # already settled; do not disturb it
        effect = c.get("effect")
        clock = a.get("clock") or {}
        filled, size = clock.get("filled") or 0, clock.get("size") or 0
        change = {"agenda": a["id"], "title": a.get("title"), "effect": effect,
                  "from_status": status, "to_status": status,
                  "clock_from": filled, "clock_to": filled, "fact": c["fact"]}
        if effect == "thwart":
            change["to_status"] = "thwarted"
        elif effect == "abandon":
            change["to_status"] = "abandoned"
        elif effect == "complete":
            change["to_status"] = "achieved"
        elif effect == "activate":
            change["to_status"] = "active"
        elif effect in ("stall", "advance"):
            amount = c.get("amount") or 1
            delta = -amount if effect == "stall" else amount
            change["clock_to"] = max(0, min(filled + delta, size)) if size else 0
        else:
            continue
        # reflect the change so several consequences on one agenda compose
        a["status"] = change["to_status"]
        a.setdefault("clock", {})["filled"] = change["clock_to"]
        changes.append(change)
    return changes


def beats_to_cancel(agendas, beats):
    """Pending beats produced by an agenda nobody is pursuing any more."""
    dead = {a["id"] for a in agendas if a.get("status") in DEAD_AGENDA_STATUSES}
    return [b for b in beats
            if (b.get("status") or "pending") == "pending" and b.get("agenda") in dead]


def orphaned_futures(facts, beats):
    """not-yet-true facts that no live beat will ever establish.

    Only facts owned by a beat are considered: a fact with no origin is the
    GM's to establish by hand, and one owned by a journal event has already
    happened.
    """
    beat_ids = {b["id"] for b in beats}
    live = {b["id"] for b in beats if (b.get("status") or "pending") == "pending"}
    return [f for f in facts
            if (f.get("status") == "not-yet-true"
                and f.get("from") in beat_ids and f.get("from") not in live)]
