#!/usr/bin/env python3
"""
mythras_gm.py -- Gamesmaster CLI for Mythras Imperative with TypeDB persistence.

All campaign state lives in TypeDB (namespace: myth-). The pure rules engine
is in mythras_engine.py. Every command prints a single JSON object.

Campaign:
    create-campaign --name N [--description D] [--game-date D]
    get-campaign --campaign ID
    set-scene --campaign ID --scene TEXT [--game-date D] [--opposition TEXT] [--toward TEXT]
    list-campaigns

Characters:
    create-character --campaign ID --name N [--type pc|npc|creature]
        [--species humanoid|avian|winged-quadruped] [--stats JSON] [--roll]
        [--skills JSON] [--combat-styles JSON] [--equipment JSON]
        [--passions JSON] [--armor JSON] [--description D] [--narrative TEXT]
    get-character --id ID [--compact]
    list-characters --campaign ID [--type pc|npc]
    update-character --id ID [--skills JSON] [--equipment JSON] [--passions JSON]
        [--fatigue LEVEL] [--luck N] [--status S]
    apply-damage --id ID --location NAME --damage N [--ignore-armor]
    heal --id ID --location NAME --amount N

Dice & checks:
    roll --dice EXPR
    roll-skill --id ID --skill NAME [--difficulty GRADE] [--augment PASSION]
    roll-opposed --id-a ID --skill-a NAME --id-b ID --skill-b NAME
        [--difficulty-a G] [--difficulty-b G]

Combat:
    start-encounter --campaign ID --name N [--description D]
    add-combatant --encounter ID --character ID
    roll-initiative --encounter ID
    resolve-attack --encounter ID --attacker ID --defender ID
        [--weapon NAME] [--style NAME] [--defense parry|evade|none]
        [--parry-weapon NAME] [--attacker-difficulty G] [--defender-difficulty G]
        [--location NAME] [--no-ap]
    next-round --encounter ID
    get-encounter --encounter ID
    end-encounter --encounter ID [--summary TEXT]

World:
    add-location --campaign ID --name N [--type T] [--description D] [--narrative TEXT]
    add-faction --campaign ID --name N [--description D] [--narrative TEXT]
    add-template --campaign ID --name N --stats JSON [--species S] [--skills JSON]
        [--combat-styles JSON] [--equipment JSON] [--armor JSON] [--description D]
    spawn --template ID --name N [--campaign ID]
    move-character --id ID --location ID
    join-faction --id ID --faction ID

Journal:
    log-event --campaign ID --type T --summary TEXT [--narrative TEXT]
        [--session N] [--involves ID,ID,...]
    get-log --campaign ID [--session N] [--type T] [--limit N]
    get-context --campaign ID [--compact]   # everything needed to resume play

Publishing:
    export-campaign --campaign ID --output DIR   # DB -> publishable file tree
    import-campaign --path DIR [--name N] [--new-ids]   # file tree -> DB

Novelization (see NOVELIZATION.md; separate CLI novelist.py):
    novelist.py extract --campaign ID [--out DIR]
    novelist.py build --manuscript DIR
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import mythras_engine as eng
import mythras_effects as fx
import world_tools as wt
import adventure_tools as at
import template_tools as tt
import storyline_tools as st
import rules_index as ri
from score_tools import deep_merge, validate_score

try:
    from typedb.driver import Credentials, DriverOptions, TransactionType, TypeDB
except ImportError:
    print(json.dumps({"success": False, "error": "typedb-driver not installed"}))
    sys.exit(1)

try:
    _SKILL_DIR = os.path.dirname(os.path.realpath(__file__))
    _PROJECT_ROOT = os.path.abspath(os.path.join(_SKILL_DIR, "..", ".."))
    sys.path.insert(0, _PROJECT_ROOT)
    from src.skillful_alhazen.utils.skill_helpers import escape_string, generate_id, get_timestamp
except ImportError:
    import uuid
    from datetime import datetime, timezone

    def escape_string(s):
        if s is None:
            return ""
        return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "")

    def generate_id(prefix):
        return f"{prefix}-{uuid.uuid4().hex[:12]}"

    def get_timestamp():
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

TYPEDB_HOST = os.getenv("TYPEDB_HOST", "localhost")
TYPEDB_PORT = int(os.getenv("TYPEDB_PORT", "1730"))
# This product runs its own TypeDB, not the Alhazen stack's: container
# mythras-typedb on port 1730, database "mythras" (docker-compose.yml at the
# repo root). Campaign data is a save file for a game and has no business
# sharing a lifecycle with a research notebook.
#
# Older copies live on the Alhazen server at 1729 -- alhazen_notebook and
# alh_mythras -- and remain reachable with TYPEDB_PORT/TYPEDB_DATABASE.
TYPEDB_DATABASE = os.getenv("TYPEDB_DATABASE", "mythras")
TYPEDB_USERNAME = os.getenv("TYPEDB_USERNAME", "admin")
TYPEDB_PASSWORD = os.getenv("TYPEDB_PASSWORD", "password")


def _connect():
    """Raw connection attempt. Raises on failure. Use get_driver() instead."""
    return TypeDB.driver(
        f"{TYPEDB_HOST}:{TYPEDB_PORT}",
        Credentials(TYPEDB_USERNAME, TYPEDB_PASSWORD),
        DriverOptions(is_tls_enabled=False),
    )


def get_driver():
    """Connect, or fail loudly enough that the model cannot miss it.

    This used to raise, and the traceback went to stderr -- which every
    documented invocation of this CLI piped to /dev/null. The model therefore
    saw empty output rather than "cannot connect", and went on GMing from
    memory with nothing persisting. fail() writes JSON to STDOUT and exits 1,
    which survives that.
    """
    try:
        return _connect()
    except Exception as e:
        fail(f"cannot reach TypeDB at {TYPEDB_HOST}:{TYPEDB_PORT} "
             f"(database {TYPEDB_DATABASE}): {e}. The save file and the dice "
             f"tower are both unavailable -- run `doctor` to find out why. Do "
             f"NOT continue play from memory, and do not claim anything "
             f"persisted.")


def out(obj):
    print(json.dumps(obj, default=str))


def fail(msg):
    out({"success": False, "error": msg})
    sys.exit(1)


DEFAULT_CAMPAIGN = os.getenv("MYTHRAS_CAMPAIGN")


def resolve_campaign(campaign_id):
    """Return the campaign to act on.

    Explicit --campaign wins. Otherwise MYTHRAS_CAMPAIGN, otherwise the only
    campaign in the database if there is exactly one. With several and no hint
    we refuse rather than guess, because picking the wrong campaign writes
    plausible-looking data into somebody else's game.
    """
    if campaign_id:
        return campaign_id
    if DEFAULT_CAMPAIGN:
        return DEFAULT_CAMPAIGN
    with get_driver() as driver:
        rows = _fetch(driver, """
            match $c isa myth-campaign, has id $i, has name $n;
            fetch { "id": $i, "name": $n };""")
    if len(rows) == 1:
        return rows[0]["id"]
    if not rows:
        fail(f"No campaigns in database '{TYPEDB_DATABASE}'. "
             f"Check TYPEDB_DATABASE, or create one with create-campaign.")
    listing = "; ".join(f'{r["name"]} ({r["id"]})' for r in sorted(rows, key=lambda r: r["name"]))
    fail(f"{len(rows)} campaigns in '{TYPEDB_DATABASE}' -- pass --campaign or set "
         f"MYTHRAS_CAMPAIGN. Available: {listing}")


# ---------------------------------------------------------------------------
# Generic TypeDB helpers
# ---------------------------------------------------------------------------

def _fetch(driver, query):
    with driver.transaction(TYPEDB_DATABASE, TransactionType.READ) as tx:
        return list(tx.query(query).resolve())


def _write(driver, *queries):
    with driver.transaction(TYPEDB_DATABASE, TransactionType.WRITE) as tx:
        for q in queries:
            tx.query(q).resolve()
        tx.commit()


def _set_attr(driver, entity_type, entity_id, attr, value, quote=True):
    """Delete-then-insert an attribute value on an entity (TypeDB 3.x update)."""
    eid = escape_string(entity_id)
    existing = _fetch(driver, f'''
        match $e isa {entity_type}, has id "{eid}", has {attr} $v;
        fetch {{ "v": $v }};''')
    if existing:
        _write(driver, f'''
            match $e isa {entity_type}, has id "{eid}", has {attr} $v;
            delete has $v of $e;''')
    val = f'"{escape_string(str(value))}"' if quote else value
    _write(driver, f'''
        match $e isa {entity_type}, has id "{eid}";
        insert $e has {attr} {val};''')


_SCHEMA_TYPES = {}


def declared(driver, *type_names):
    """Which of these attribute types the CURRENT database actually declares.

    A query naming an undeclared type does not return nothing -- it fails type
    inference and kills the whole read. So a database written before an
    attribute existed cannot be read by code that mentions it, and adding one
    optional attribute to schema.tql silently breaks every older save.

    That is not hypothetical: merging the world-state work added nine
    attributes (myth-system, myth-canon-status, myth-event-visibility, the
    knowledge quartet...) and the live game database, which predates them,
    stopped answering `get-campaign` and `export-campaign` at all. Requiring a
    schema migration before you can READ your own save is the wrong trade, so
    every optional attribute is filtered through here first and simply comes
    back absent where the database has never heard of it.

    Cached per database per process; the schema does not change under us mid-run.
    """
    db = TYPEDB_DATABASE
    if db not in _SCHEMA_TYPES:
        try:
            text = driver.databases.get(db).schema()
        except Exception:
            return list(type_names)      # cannot tell; assume present
        _SCHEMA_TYPES[db] = {ln.split(",")[0].removeprefix("attribute ").strip()
                             for ln in text.splitlines()
                             if ln.startswith("attribute ")}
    have = _SCHEMA_TYPES[db]
    return [t for t in type_names if t in have]


def _opt(driver, var, *pairs):
    """`try { $x has <attr> $v; }` clauses, but only for attributes this
    database declares. `try` guards a missing VALUE, not a missing TYPE: naming
    an undeclared attribute fails type inference and kills the whole query.
    Fetching a variable that was never bound yields null, which is what the
    callers already expect for an absent optional."""
    have = set(declared(driver, *[a for a, _ in pairs]))
    return "\n              ".join(
        f"try {{ {var} has {a} ${v}; }};" for a, v in pairs if a in have)


def _optf(driver, *triples):
    """Fetch keys matching the clauses _opt emitted. A fetch naming a variable
    no clause bound is an error, so the two must be trimmed together."""
    have = set(declared(driver, *[a for a, _, _ in triples]))
    out = "".join(f', "{key}": ${v}' for a, v, key in triples if a in have)
    return out


def _get_entity(driver, entity_type, entity_id, attrs):
    """Fetch listed attributes for one entity; optional attrs come back None."""
    eid = escape_string(entity_id)
    rows = _fetch(driver, f'''
        match $e isa {entity_type}, has id "{eid}";
        fetch {{ "id": $e.id, "name": $e.name }};''')
    if not rows:
        return None
    result = dict(rows[0])
    # `id` and `name` are on the base type and always there; everything else is
    # optional and may predate this copy of the schema.
    present = set(declared(driver, *[a for a in attrs if a.startswith("myth-")]))
    for a in attrs:
        if a.startswith("myth-") and a not in present:
            result[a] = None
            continue
        r = _fetch(driver, f'''
            match $e isa {entity_type}, has id "{eid}", has {a} $v;
            fetch {{ "v": $v }};''')
        result[a] = r[0]["v"] if r else None
    return result


def _link_to_campaign(driver, campaign_id, element_id, element_type):
    """Link an element to a campaign, refusing silently-orphaning writes.

    If the campaign is absent -- almost always because TYPEDB_DATABASE points at
    the wrong database -- the insert below matches nothing and does nothing, and
    the caller happily reports success while the element dangles unreachable.
    That has cost a whole session of campaign log before. Check first and fail loudly.
    """
    if not _fetch(driver, f'''
            match $c isa myth-campaign, has id "{escape_string(campaign_id)}";
            fetch {{ "id": $c.id }};'''):
        fail(f"No campaign '{campaign_id}' in database '{TYPEDB_DATABASE}'. "
             f"Set TYPEDB_DATABASE to the campaign's database and retry "
             f"(the element was created but is NOT linked).")
    _write(driver, f'''
        match
          $c isa myth-campaign, has id "{escape_string(campaign_id)}";
          $e isa {element_type}, has id "{escape_string(element_id)}";
        insert (campaign: $c, element: $e) isa myth-campaign-membership;''')


CHAR_ATTRS = ["description", "content", "myth-char-type", "myth-status",
              "myth-characteristics-json", "myth-attributes-json", "myth-skills-json",
              "myth-hit-locations-json", "myth-equipment-json", "myth-passions-json",
              "myth-combat-styles-json", "myth-spells-json", "myth-powers-json",
              "myth-extras-json",
              "myth-actor-notes",
              "myth-fatigue", "myth-luck-current",
              "myth-magic-current", "myth-experience-rolls"]


def _load_character(driver, char_id):
    c = _get_entity(driver, "myth-character", char_id, CHAR_ATTRS)
    if not c:
        fail(f"No myth-character with id '{char_id}'")
    for k in list(c):
        if k.endswith("-json") and c[k]:
            c[k] = json.loads(c[k])
    return c


# Attribute keys worth keeping on a combat card (derived stats the GM needs
# mid-fight). Everything else in myth-attributes-json is omitted.
_CARD_ATTR_KEYS = ["action_points", "damage_modifier", "initiative_bonus",
                   "initiative", "movement", "healing_rate"]


def _combat_card(c):
    """Compact projection of a character for in-play context.

    Keeps live combat STATE (hit locations w/ current HP, fatigue, luck, AP,
    damage modifier, combat styles, passions, characteristics) and drops the
    bulky reference data (full skills dict, equipment, spells, extras, prose).
    roll-skill/resolve-attack look skills up from the DB on demand, so the GM
    does not need the skill list in context to adjudicate.
    """
    attrs = c.get("myth-attributes-json") or {}
    card = {
        "id": c.get("id"),
        "name": c.get("name"),
        "type": c.get("myth-char-type"),
        "status": c.get("myth-status"),
        "characteristics": c.get("myth-characteristics-json") or {},
        "attributes": {k: attrs[k] for k in _CARD_ATTR_KEYS if k in attrs},
        "fatigue": c.get("myth-fatigue"),
        "luck_current": c.get("myth-luck-current"),
        "magic_current": c.get("myth-magic-current"),
        "hit_locations": c.get("myth-hit-locations-json") or [],
        "combat_styles": c.get("myth-combat-styles-json") or {},
        "passions": c.get("myth-passions-json") or {},
        # Powers are on the card because Berserk changes every number in a
        # fight. Spells are not: they are looked up when cast.
        "powers": [p.get("name") for p in (c.get("myth-powers-json") or [])],
    }
    return card


# ---------------------------------------------------------------------------
# Campaign commands
# ---------------------------------------------------------------------------

def cmd_create_campaign(args):
    cid = generate_id("myth-campaign")
    ts = get_timestamp()
    q = f'''insert $c isa myth-campaign,
        has id "{cid}", has name "{escape_string(args.name)}",
        has myth-session-number 0, has created-at {ts}'''
    if args.description:
        q += f', has description "{escape_string(args.description)}"'
    if args.game_date:
        q += f', has myth-game-date "{escape_string(args.game_date)}"'
    with get_driver() as driver:
        # A save that predates dual-ruleset support has no myth-system; writing
        # it there fails the insert outright. Mythras is the default anyway.
        if declared(driver, "myth-system"):
            q += f', has myth-system "{escape_string(_campaign_ruleset_arg(args) or ri.DEFAULT_RULESET)}"'
        q += ";"
        _write(driver, q)
    out({"success": True, "id": cid})


def cmd_get_campaign(args):
    with get_driver() as driver:
        c = _get_entity(driver, "myth-campaign", args.campaign,
                        ["myth-system", "description", "content",
                         "myth-game-date", "myth-current-scene",
                         "myth-session-number", "myth-time-index",
                         "myth-staging-notes", "myth-played-pcs",
                         "myth-arc-json"])
    if not c:
        fail(f"No campaign '{args.campaign}'")
    c["myth-system"] = ri.canonical_ruleset(c.get("myth-system"))
    c["ruleset"] = c["myth-system"]
    out({"success": True, "campaign": c})


def _parse_arc_acts(path):
    """Pull the act skeleton out of a story file: name, span, purpose, cost.

    Only the skeleton. The beat tables stay in the file and in the catalog --
    duplicating them here is how story.md and beats/ start disagreeing, which
    story.md's own first section forbids.
    """
    text = open(path, encoding="utf-8").read()
    labels = (("**For:**", "for"), ("**Takes:**", "takes"))
    acts, cur, field = [], None, None
    for line in text.splitlines():
        m = re.match(r"^#\s+ACT\s+([IVXL]+)\s*[-—–]\s*(.*)$", line.strip())
        if m:
            if cur:
                acts.append(cur)
            rest = m.group(2)
            span, sep, title = rest.partition("·")
            # No separator means no span -- the whole heading is the title.
            # Inventing a span from a title gave acts a `when` of "THE NINE".
            cur = {"act": m.group(1),
                   "when": span.replace("`", "").strip() if sep else "",
                   "title": (title.strip() if sep else rest.strip()),
                   "for": "", "takes": ""}
            field = None
            continue
        if not cur:
            continue
        t = line.strip()
        started = next((k for lab, k in labels if t.startswith(lab)), None)
        if started:
            lab = next(l for l, k in labels if k == started)
            cur[started] = t[len(lab):].strip()
            field = started
        elif not t or t.startswith(("|", "#", "-", "**", "`")):
            # Blank line or a new block ends the paragraph being collected.
            field = None
        elif field:
            # A wrapped continuation of **For:** or **Takes:**.
            cur[field] = (cur[field] + " " + t).strip()
        elif not cur["for"]:
            # An act whose purpose is a bare paragraph, with no **For:** label.
            cur["for"] = t
            field = "for"
    if cur:
        acts.append(cur)
    if not acts:
        fail(f"no `# ACT ...` headings found in {path}")
    return acts


def arc_acts_from_file(path):
    """The act skeleton with each act's span resolved to world-clock indices."""
    acts = _parse_arc_acts(path)
    for a in acts:
        span = a["when"].replace("to", " ").split()
        keys = [w for w in span if re.match(r"^d-?\d+(/\w+)?$", w)]
        try:
            a["index_from"] = eng.parse_time_key(
                keys[0] if "/" in keys[0] else keys[0] + "/dawn")
            a["index_to"] = eng.parse_time_key(
                keys[-1] if "/" in keys[-1] else keys[-1] + "/night")
        except (IndexError, ValueError):
            a["index_from"] = a["index_to"] = None
    return acts


def _campaign_arc(driver, cid, now_index=None):
    """The plan, small enough to ride along with everything else.

    It rides on get-context, forecast and tick rather than being read once at
    session start, because read-it-once is how the world's physical laws and
    everybody's pronouns got missed. What must not decay out of context is not
    what happened -- it is what the whole thing is FOR.
    """
    c = _get_entity(driver, "myth-campaign", cid, ["myth-arc-json"])
    acts = (c or {}).get("myth-arc-json") or []
    if isinstance(acts, str):
        acts = json.loads(acts or "[]")
    if not acts:
        return {"acts": [], "now": None,
                "guidance": "NO ARC LOADED. The plan is not in the save, so "
                            "nothing will remind you what this act is for. "
                            "`update-campaign --arc-file <story.md>`."}
    here = None
    if now_index is not None:
        for a in acts:
            lo = a.get("index_from")
            hi = a.get("index_to")
            if lo is not None and hi is not None and lo <= now_index <= hi:
                here = a["act"]
                break
    return {"acts": acts, "now": here}


def cmd_update_campaign(args):
    """Edit campaign-level state. `set-scene` covers the scene; this covers the
    rest -- including the session number and the prose game-date, both of which
    drift away from the numeric world clock if nothing can write them."""
    with get_driver() as driver:
        if not _get_entity(driver, "myth-campaign", args.campaign, []):
            fail(f"No campaign '{args.campaign}'")
        if args.name is not None:
            _set_attr(driver, "myth-campaign", args.campaign, "name", args.name)
        if args.description is not None:
            # get-context loads the description every session, so a stale one
            # quietly feeds the wrong framing into every future game.
            _set_attr(driver, "myth-campaign", args.campaign, "description", args.description)
        if getattr(args, "narrative", None) is not None:
            _set_attr(driver, "myth-campaign", args.campaign, "content", args.narrative)
        if _campaign_ruleset_arg(args):
            _set_attr(driver, "myth-campaign", args.campaign, "myth-system",
                      _campaign_ruleset_arg(args))
        if args.game_date is not None:
            _set_attr(driver, "myth-campaign", args.campaign, "myth-game-date", args.game_date)
        if args.staging_notes is not None:
            _set_attr(driver, "myth-campaign", args.campaign, "myth-staging-notes",
                      args.staging_notes)
        if args.played is not None:
            _set_attr(driver, "myth-campaign", args.campaign, "myth-played-pcs",
                      args.played)
        if args.arc_file is not None:
            _set_attr(driver, "myth-campaign", args.campaign, "myth-arc-json",
                      json.dumps(arc_acts_from_file(args.arc_file)))
        session = args.session_number
        if session is None:
            session = getattr(args, "session", None)
        if session is not None:
            _set_attr(driver, "myth-campaign", args.campaign, "myth-session-number",
                      session, quote=False)
        if args.time_index is not None:
            _set_attr(driver, "myth-campaign", args.campaign, "myth-time-index",
                      args.time_index, quote=False)
    out({"success": True, "id": args.campaign})


def cmd_set_scene(args):
    # First, so a plan with nowhere to live refuses before the scene changes.
    plan = _plan_scene(args)
    with get_driver() as driver:
        _set_attr(driver, "myth-campaign", args.campaign, "myth-current-scene", args.scene)
        if args.game_date:
            _set_attr(driver, "myth-campaign", args.campaign, "myth-game-date", args.game_date)
    out({"success": True, **plan})


def cmd_list_campaigns(args):
    with get_driver() as driver:
        rows = _fetch(driver, '''
            match $c isa myth-campaign, has id $i, has name $n;
            fetch { "id": $i, "name": $n };''')
    out({"success": True, "campaigns": rows})


# ---------------------------------------------------------------------------
# Character commands
# ---------------------------------------------------------------------------

def cmd_create_character(args):
    species = args.species
    if args.stats:
        chars = json.loads(args.stats)
    elif args.roll:
        chars = eng.roll_characteristics(species)
    else:
        fail("Provide --stats JSON or --roll")

    attrs = eng.derive_attributes(chars, species)
    skills = eng.base_skills(chars, species)
    if args.skills:
        skills.update(json.loads(args.skills))
    armor = json.loads(args.armor) if args.armor else {}
    locations = eng.build_hit_locations(chars, species, armor)
    equipment = json.loads(args.equipment) if args.equipment else []
    passions = json.loads(args.passions) if args.passions else {}
    styles = json.loads(args.combat_styles) if args.combat_styles else {}

    cid = generate_id("myth-char")
    ts = get_timestamp()
    q = f'''insert $c isa myth-character,
        has id "{cid}",
        has name "{escape_string(args.name)}",
        has myth-char-type "{escape_string(args.type)}",
        has myth-status "active",
        has myth-characteristics-json "{escape_string(json.dumps(chars))}",
        has myth-attributes-json "{escape_string(json.dumps(attrs))}",
        has myth-skills-json "{escape_string(json.dumps(skills))}",
        has myth-hit-locations-json "{escape_string(json.dumps(locations))}",
        has myth-equipment-json "{escape_string(json.dumps(equipment))}",
        has myth-passions-json "{escape_string(json.dumps(passions))}",
        has myth-combat-styles-json "{escape_string(json.dumps(styles))}",
        has myth-fatigue "Fresh",
        has myth-luck-current {attrs["luck_points"]},
        has myth-magic-current {attrs["magic_points"]},
        has myth-experience-rolls 0,
        has created-at {ts}'''
    if args.description:
        q += f', has description "{escape_string(args.description)}"'
    if args.narrative:
        q += f', has content "{escape_string(args.narrative)}"'
    q += ";"

    with get_driver() as driver:
        _write(driver, q)
        if args.campaign:
            _link_to_campaign(driver, args.campaign, cid, "myth-character")

    out({"success": True, "id": cid, "characteristics": chars,
         "attributes": attrs, "skills": skills, "hit_locations": locations})


def cmd_get_character(args):
    with get_driver() as driver:
        c = _load_character(driver, args.id)
        if getattr(args, "brief", False):
            # What you want before playing a scene: who they are, what they are
            # up to, what has been written about them, and what they have
            # actually been in. NOT a stat block -- that is 2-3k tokens for
            # someone you only intend to talk to.
            extras = c.get("myth-extras-json") or {}
            lore = _lore_about(driver, args.id)
            participants = _event_participants(driver, args.campaign)
            mine = [e for e, ps in participants.items()
                    if any(pid == args.id for pid, _ in ps)]
            hist = _fetch(driver, f'''
                match
                  $e isa myth-game-event, has id $i, has description $d;
                  try {{ $e has myth-session-number $sn; }};
                fetch {{ "id": $i, "summary": $d, "session": $sn }};''')
            hist = [h for h in hist if h["id"] in set(mine)]
            hist.sort(key=lambda h: (h.get("session") or 0))
            brief = {
                "id": c["id"], "name": c["name"],
                "description": c.get("description"),
                "status": c.get("myth-status"),
                "type": c.get("myth-char-type"),
            }
            if extras.get("score"):
                brief["score"] = extras["score"]
            if extras.get("doing"):
                brief["doing"] = extras["doing"]
            if lore:
                brief["lore"] = lore
            if hist:
                brief["recent"] = hist[-5:]
            # What they think is true and how they feel about it. This is the
            # reason to pull a brief at all: score is temperament, doing is
            # agenda, and this is why they are in the scene.
            edges = _subject_knowledge_edges(driver, knower_id=args.id)
            if edges:
                brief["knows"] = [
                    {"subject": (e.get("subject") or (e.get("subject_desc") or "")[:70]),
                     "depth": e.get("depth"), "route": e.get("route"),
                     "reads_it_as": e.get("note"), "attitude": e.get("attitude")}
                    for e in edges]
            out({"success": True, "character": brief})
            return
    if getattr(args, "compact", False):
        c = _combat_card(c)
    out({"success": True, "character": c})


# ---------------------------------------------------------------------------
# Character import (Mythras-family JSON sheet files)
# ---------------------------------------------------------------------------

def _flatten_kv_list(lst):
    """[{'STR': 14}, {'CON': 13}] -> {'STR': 14, 'CON': 13}. Accepts flat dicts too."""
    if isinstance(lst, dict):
        return dict(lst)
    flat = {}
    for item in lst or []:
        flat.update(item)
    return flat


def _parse_range(rng):
    """'01-03' / '19-20' / '07' / [1,3] -> [lo, hi]."""
    if isinstance(rng, (list, tuple)):
        return [int(rng[0]), int(rng[-1])]
    parts = str(rng).split("-")
    lo = int(parts[0])
    hi = int(parts[-1])
    return [lo, hi]


def _transform_sheet(sheet, char_type):
    """Convert an external Mythras-family character sheet (e.g. the
    stats/skills-as-list-of-dicts format) into our storage shape.
    Preserves source values verbatim where given; derives only what is absent."""
    chars = _flatten_kv_list(sheet["stats"])

    # Skills: flatten, then drop entries duplicated in combat_styles
    skills = _flatten_kv_list(sheet.get("skills"))
    styles = {}
    for cs in sheet.get("combat_styles") or []:
        styles[cs.get("name", "Combat Style")] = cs.get("value", 0)
    for style_name in styles:
        skills.pop(style_name, None)

    # Hit locations: honor the file's hp/ap exactly (different Mythras
    # flavors compute HP differently); add current_hp.
    locations = []
    for loc in sheet.get("hit_locations") or []:
        locations.append({
            "name": loc["name"].title(),
            "range": _parse_range(loc.get("range", "01-20")),
            "ap": loc.get("ap", 0),
            "hp": loc["hp"],
            "current_hp": loc.get("current_hp", loc["hp"]),
        })
    if not locations:
        locations = eng.build_hit_locations(chars, "humanoid")

    # Attributes: keep source values, fill gaps from the eng.
    derived = eng.derive_attributes(chars, "humanoid")
    src_attrs = dict(sheet.get("attributes") or {})
    strike_rank = src_attrs.pop("strike_rank", None)
    if strike_rank and "initiative_bonus" not in src_attrs:
        digits = "".join(ch for ch in str(strike_rank).split("(")[0] if ch.isdigit())
        if digits:
            src_attrs["initiative_bonus"] = int(digits)
    attrs = {**derived, **src_attrs}

    # Equipment: combat style weapons (strings or dicts) + explicit equipment
    equipment = []
    for cs in sheet.get("combat_styles") or []:
        for w in cs.get("weapons") or []:
            equipment.append(w if isinstance(w, dict) else {"name": w})
    for w in sheet.get("equipment") or []:
        equipment.append(w if isinstance(w, dict) else {"name": w})

    # Spells by tradition
    spells = {}
    for trad in ("folk", "theism", "sorcery", "mysticism", "windworking"):
        key = f"{trad}_spells"
        if sheet.get(key):
            spells[trad] = sheet[key]

    # Everything else rides along losslessly
    consumed = {"name", "stats", "skills", "combat_styles", "hit_locations",
                "attributes", "equipment", "notes", "passions",
                "folk_spells", "theism_spells", "sorcery_spells",
                "mysticism_spells", "windworking_spells", "powers"}
    extras = {k: v for k, v in sheet.items() if k not in consumed}
    if strike_rank:
        extras["strike_rank"] = strike_rank

    return {
        "name": sheet["name"],
        "type": char_type,
        "characteristics": chars,
        "attributes": attrs,
        "skills": skills,
        "combat_styles": styles,
        "hit_locations": locations,
        "equipment": equipment,
        "passions": _flatten_kv_list(sheet.get("passions")),
        "spells": spells,
        "powers": sheet.get("powers") or [],
        "extras": extras,
        "notes": sheet.get("notes", ""),
    }



def _to_roll20_sheet(c):
    """Convert a stored character back to the Roll20-upload JSON format
    (stats/skills as lists of single-key dicts, zero-padded range strings)."""
    chars = c.get("myth-characteristics-json") or {}
    skills = dict(c.get("myth-skills-json") or {})
    styles = c.get("myth-combat-styles-json") or {}
    extras = c.get("myth-extras-json") or {}
    spells = c.get("myth-spells-json") or {}
    attrs = c.get("myth-attributes-json") or {}
    equipment = c.get("myth-equipment-json") or []

    stat_order = ["STR", "CON", "SIZ", "DEX", "INT", "POW", "CHA"]
    stats_list = [{k: chars[k]} for k in stat_order if k in chars]

    # Roll20 format carries styles inside skills too
    merged_skills = dict(skills)
    merged_skills.update(styles)
    skills_list = [{k: v} for k, v in merged_skills.items()]

    hit_locations = []
    for loc in c.get("myth-hit-locations-json") or []:
        lo, hi = loc.get("range", [1, 20])
        hit_locations.append({
            "name": loc["name"],
            "range": f"{lo:02d}-{hi:02d}",
            "hp": loc["hp"],
            "ap": loc.get("ap", 0),
        })

    weapon_names = [w.get("name", "") for w in equipment if w.get("name")]
    combat_styles = [{"name": n, "value": v, "weapons": weapon_names}
                     for n, v in styles.items()] or                     [{"name": "Combat Style", "value": 0, "weapons": weapon_names}]

    ib = attrs.get("initiative_bonus", 0)
    strike_rank = extras.get("strike_rank", f"{ib}({ib}-0)")

    return {
        "name": c.get("name", ""),
        "cult_rank": extras.get("cult_rank", "None"),
        "stats": stats_list,
        "skills": skills_list,
        "folk_spells": spells.get("folk", []),
        "theism_spells": spells.get("theism", []),
        "sorcery_spells": spells.get("sorcery", []),
        "mysticism_spells": spells.get("mysticism", []),
        "hit_locations": hit_locations,
        "combat_styles": combat_styles,
        "attributes": {
            "action_points": attrs.get("action_points", 2),
            "damage_modifier": attrs.get("damage_modifier", "+0"),
            "magic_points": attrs.get("magic_points", 0),
            "strike_rank": strike_rank,
            "movement": attrs.get("movement", "6m (20')"),
        },
        "notes": c.get("description") or "",
        "features": extras.get("features", []),
        "cults": extras.get("cults", []),
        "spirits": extras.get("spirits", []),
        "natural_armor": extras.get("natural_armor", False),
    }


def cmd_export_characters(args):
    """Export characters to the Roll20-upload JSON format."""
    with get_driver() as driver:
        if args.id:
            ids = [args.id]
        elif args.campaign:
            rows = _fetch(driver, f'''
                match
                  $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
                  (campaign: $camp, element: $c) isa myth-campaign-membership;
                  $c isa myth-character, has id $i, has myth-char-type $t;
                fetch {{ "id": $i, "type": $t }};''')
            ids = [r["id"] for r in rows if not args.type or r["type"] == args.type]
        else:
            fail("Provide --id or --campaign")
        sheets = [_to_roll20_sheet(_load_character(driver, cid)) for cid in ids]

    if args.output:
        with open(args.output, "w") as f:
            json.dump(sheets, f, indent=2)
        out({"success": True, "exported": [s["name"] for s in sheets],
             "file": args.output})
    else:
        print(json.dumps(sheets, indent=2))


def cmd_import_characters(args):
    """Import one or more characters from a Mythras-family JSON sheet file."""
    data = json.load(open(args.file))
    if isinstance(data, dict):
        data = [data]

    imported = []
    with get_driver() as driver:
        for sheet in data:
            t = _transform_sheet(sheet, args.type)
            cid = generate_id("myth-char")
            ts = get_timestamp()
            q = f'''insert $c isa myth-character,
                has id "{cid}",
                has name "{escape_string(t["name"])}",
                has myth-char-type "{escape_string(t["type"])}",
                has myth-status "active",
                has myth-characteristics-json "{escape_string(json.dumps(t["characteristics"]))}",
                has myth-attributes-json "{escape_string(json.dumps(t["attributes"]))}",
                has myth-skills-json "{escape_string(json.dumps(t["skills"]))}",
                has myth-hit-locations-json "{escape_string(json.dumps(t["hit_locations"]))}",
                has myth-equipment-json "{escape_string(json.dumps(t["equipment"]))}",
                has myth-passions-json "{escape_string(json.dumps(t["passions"]))}",
                has myth-combat-styles-json "{escape_string(json.dumps(t["combat_styles"]))}",
                has myth-spells-json "{escape_string(json.dumps(t["spells"]))}",
                has myth-powers-json "{escape_string(json.dumps(t.get("powers") or []))}",
                has myth-extras-json "{escape_string(json.dumps(t["extras"]))}",
                has myth-fatigue "Fresh",
                has myth-luck-current {t["attributes"].get("luck_points", 2)},
                has myth-magic-current {t["attributes"].get("magic_points", 10)},
                has myth-experience-rolls 0,
                has created-at {ts}'''
            if t["notes"]:
                q += f', has description "{escape_string(t["notes"])}"'
            q += ";"
            _write(driver, q)
            if args.campaign:
                _link_to_campaign(driver, args.campaign, cid, "myth-character")
            imported.append({"id": cid, "name": t["name"]})
    out({"success": True, "imported": imported})


def cmd_list_characters(args):
    with get_driver() as driver:
        rows = _fetch(driver, f'''
            match
              $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
              (campaign: $camp, element: $c) isa myth-campaign-membership;
              $c isa myth-character, has id $i, has name $n,
                 has myth-char-type $t, has myth-status $s;
            fetch {{ "id": $i, "name": $n, "type": $t, "status": $s }};''')
    chars = rows
    if args.type:
        chars = [r for r in rows if r["type"] == args.type]
    out({"success": True, "characters": chars})


def _brief_location(driver, loc_id):
    """A place, as somewhere to run a scene rather than somewhere to find.

    The gazetteer entry says where a place sits and what happened there. The
    staging notes say what it does to a scene -- and only the second one is
    any use with a player waiting.
    """
    l = _get_entity(driver, "myth-location", loc_id,
                    ["description", "myth-location-type", "myth-staging-notes"])
    if not l:
        fail(f"No myth-location with id '{loc_id}'")

    here = _fetch(driver, f'''
        match
          $l isa myth-location, has id "{escape_string(loc_id)}";
          (located: $c, location: $l) isa myth-presence;
          $c has name $cn;
        fetch {{ "cn": $cn }};''')

    # The world's physical laws ride with every place, because locations do not
    # nest: "there are no roads" is a fact about Purewater and there is nothing
    # to carry it down into the Merchant's Quarter. Narrating a quarter without
    # them is how twenty horsemen came to ride through a canal city.
    laws = _fetch(driver, f'''
        match
          $l isa myth-location, has id "{escape_string(loc_id)}";
          (campaign: $camp, element: $l) isa myth-campaign-membership;
          $camp has myth-staging-notes $sn;
        fetch {{ "sn": $sn }};''')

    projected_here = _storyline_present(driver, loc_id)
    if projected_here is not None:
        here = [{"cn": name} for name in projected_here]
    notes = l.get("myth-staging-notes")
    out({"success": True, "id": loc_id, "kind": "location", "name": l["name"],
         "type": l.get("myth-location-type"),
         "world_constraints": laws[0]["sn"] if laws else
             "NONE RECORDED. Set them with `update-campaign --staging-notes` -- "
             "the handful of physical facts that would break the fiction if "
             "forgotten.",
         "description": l.get("description"),
         "staging_notes": notes,
         "present": sorted({r["cn"] for r in here}),
         "guidance": (None if notes else
                      "NO STAGING NOTES. What is above says where this place is, "
                      "not how to play a scene in it. Describe it from what is "
                      "actually there, then write the card with "
                      "`update-location --staging-notes` so the next scene here "
                      "does not start from nothing.")})


def cmd_list_locations(args):
    """The gazetteer index, and which of it can actually be staged."""
    with get_driver() as driver:
        rows = _fetch(driver, f'''
            match
              $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
              (campaign: $camp, element: $l) isa myth-campaign-membership;
              $l isa myth-location, has id $i, has name $n;
            fetch {{
              "id": $i, "name": $n,
              "type": [ $l.myth-location-type ],
              "staging": [ $l.myth-staging-notes ]
            }};''')

    locs = []
    for r in rows:
        t = r.get("type") or []
        locs.append({"id": r["id"], "name": r["name"],
                     "type": (t[0] if t else None),
                     "staged": bool(r.get("staging"))})
    locs.sort(key=lambda x: x["name"])
    unstaged = [l["name"] for l in locs if not l["staged"]]
    out({"success": True, "locations": locs,
         "unstaged": unstaged,
         "guidance": (None if not unstaged else
                      f"{len(unstaged)} of {len(locs)} places have no staging "
                      "notes. Those are gazetteer entries only -- they say "
                      "where, not how to play there.")})


def _brief_beat(driver, bid):
    """A beat, with the whole of its text and what stands either side of it.

    The rule this exists to serve: you may not narrate toward a beat you have
    not opened. `forecast` gives titles and one-line summaries, which is enough
    to know something is coming and not nearly enough to run it -- and the gap
    between those two is where a GM starts inventing mechanisms that the file
    already had. It cost a session: an entire demonology was improvised for a
    beat whose text specified a stolen scroll in the Baron's own hand.
    """
    b = _beat_record(driver, bid)
    if not b:
        fail(f"No myth-beat with id '{bid}'")

    # What else is scheduled around it, so the beat is read in its thread and
    # not on its own. A beat is a move in an act, never a self-contained scene.
    camp = _fetch(driver, f'''
        match
          $b isa myth-beat, has id "{escape_string(bid)}";
          (campaign: $c, element: $b) isa myth-campaign-membership;
          $c has id $ci;
        fetch {{ "ci": $ci }};''')
    neighbours = []
    if camp:
        idx = b.get("time_index")
        for other in _campaign_beats(driver, camp[0]["ci"]):
            if other["id"] == bid or other.get("time_index") is None or idx is None:
                continue
            if abs(other["time_index"] - idx) <= 2:
                neighbours.append({
                    "when": other.get("when"), "title": other["title"],
                    "status": other.get("status"), "id": other["id"],
                    "summary": other.get("summary")})
        neighbours.sort(key=lambda r: (r["when"] or "", r["title"]))

    out({"success": True, "kind": "beat", **b,
         "around_it": neighbours,
         "guidance": (
             "This is the catalog entry. `story.md` says what this beat is FOR "
             "in the act it belongs to -- read that too before you run it. If "
             "play has moved past what is written here, do not narrate around "
             "the mismatch: `revise-beat` it and rewrite the plan.")})


def cmd_brief(args):
    """Everything needed to SPEAK as somebody, and nothing else.

    Read this before an NPC opens their mouth for the first time in a scene.
    ~200 tokens against the ~1.5k of a full sheet, because what you need in
    order to play a person is not their hit locations.

    If actor notes are absent it falls back to the older ad-hoc extras keys
    (`manner`, `tells`) so nothing written before the field existed is lost --
    and it says so, so the gap is visible and gets filled.
    """
    with get_driver() as driver:
        # A place is briefed the same way and for the same reason as a person.
        if args.id.startswith("myth-loc-"):
            return _brief_location(driver, args.id)
        # A beat is briefed for the same reason as a person or a place: you do
        # not play what you have not read.
        if args.id.startswith("myth-beat-"):
            return _brief_beat(driver, args.id)

        c = _get_entity(driver, "myth-character", args.id,
                        ["description", "myth-status", "myth-actor-notes",
                         "myth-extras-json"])
        if not c:
            fail(f"No myth-character with id '{args.id}'")

        notes = c.get("myth-actor-notes")
        source = "actor-notes"
        if not notes:
            extras = json.loads(c.get("myth-extras-json") or "{}")
            legacy = [extras[k] for k in ("manner", "tells") if extras.get(k)]
            if legacy:
                notes, source = " / ".join(legacy), "legacy extras"
            else:
                notes, source = None, None

        where = _fetch(driver, f"""
            match
              $c isa myth-character, has id "{escape_string(args.id)}";
              (located: $c, location: $l) isa myth-presence;
              $l has name $ln;
            fetch {{ "ln": $ln }};""")
        if _current_storyline():
            loc = _location_at(driver, args.id)
            where = [{"ln": loc["name"]}] if loc else []
        agendas = _fetch(driver, f"""
            match
              $c isa myth-character, has id "{escape_string(args.id)}";
              (agenda: $a, holder: $c) isa myth-agenda-holder;
              $a has name $an, has myth-agenda-status $as;
            fetch {{ "an": $an, "as": $as }};""")
        # What they believe about what they have seen, and how they feel about
        # it. An agenda says what they want; this says what they think is going
        # on, which is what they will actually open their mouth about -- and it
        # may be flatly wrong, which is the good stuff.
        reads = _subject_knowledge_edges(driver, knower_id=args.id)

    # Pronouns ride at the top of the brief because getting them wrong
    # misgenders somebody in the fiction and a name is not evidence. Never
    # infer them from one; if this says nothing, the sheet must be fixed first.
    _ex = json.loads(c.get("myth-extras-json") or "{}") if isinstance(
        c.get("myth-extras-json"), str) else (c.get("myth-extras-json") or {})
    _pron = _ex.get("pronouns")
    out({"success": True, "id": args.id, "name": c["name"],
         "pronouns": _pron or "NOT RECORDED -- do not guess, and do not infer "
                              "from the name. Set extras.pronouns first.",
         "gender_note": _ex.get("gender_note"),
         "status": c.get("myth-status"),
         "description": c.get("description"),
         "location": where[0]["ln"] if where else None,
         "actor_notes": notes,
         "notes_source": source,
         "agendas": [f"{r['an']} ({r['as']})" for r in agendas],
         "believes": [
             {"about": e.get("subject") or (e.get("subject_desc") or "")[:70],
              "reads_it_as": e.get("note"), "attitude": e.get("attitude"),
              "how_sure": e.get("depth"), "how_they_know": e.get("route")}
             for e in reads],
         "guidance": (None if notes else
                      "NO ACTOR NOTES. Give this character one line of business "
                      "and no dialogue, then write them with "
                      "`update-character --actor-notes` before they speak.")})


MERGEABLE_JSON_ATTRS = ("myth-skills-json", "myth-passions-json",
                        "myth-extras-json", "myth-attributes-json")


def _character_passions(driver, char_id):
    """The stored Passions as a dict; {} for none, or for anything unreadable."""
    c = _get_entity(driver, "myth-character", char_id, ["myth-passions-json"]) or {}
    stored = c.get("myth-passions-json") or {}
    if isinstance(stored, str):
        try:
            stored = json.loads(stored)
        except ValueError:
            stored = {}
    return stored if isinstance(stored, dict) else {}


def _merge_json_attr(driver, char_id, attr, incoming):
    """Merge an incoming JSON object into the stored one.

    These attributes are whole-document blobs. Writing a partial document
    replaces the lot, which silently deletes every key you did not mention --
    e.g. awarding experience on three skills used to wipe the other forty.
    Default to merging; --replace-json opts back into the destructive behaviour.
    """
    try:
        new = json.loads(incoming)
    except (TypeError, ValueError):
        return incoming
    if not isinstance(new, dict):
        return incoming
    rows = _fetch(driver, f'''
        match $e isa myth-character, has id "{escape_string(char_id)}", has {attr} $v;
        fetch {{ "v": $v }};''')
    current = {}
    if rows:
        try:
            current = json.loads(rows[0]["v"]) or {}
        except (TypeError, ValueError):
            current = {}
    if not isinstance(current, dict):
        current = {}
    return json.dumps(deep_merge(current, new))


def cmd_update_character(args):
    # String-valued attributes.
    updates = {
        "myth-skills-json": args.skills, "myth-equipment-json": args.equipment,
        "myth-passions-json": args.passions, "myth-spells-json": args.spells,
        "myth-powers-json": args.powers, "myth-extras-json": args.extras,
        "myth-attributes-json": args.attributes,
        "myth-fatigue": args.fatigue, "myth-status": args.status,
        "myth-actor-notes": args.actor_notes,
        "description": args.description, "content": args.narrative,
    }
    # Integer-valued ones must be written unquoted. These are the values that
    # change most often in play -- magic points especially, which are spent on
    # every cast -- so leaving them unsettable made the sheet drift from the
    # fiction within one scene.
    numeric = {
        "myth-magic-current": args.magic_current,
        "myth-luck-current": args.luck,
        "myth-experience-rolls": args.experience_rolls,
    }
    passion_changes = []
    with get_driver() as driver:
        before = _character_passions(driver, args.id) if args.passions else {}
        for attr in MERGEABLE_JSON_ATTRS:
            if updates.get(attr) is None:
                continue
            if getattr(args, "replace_json", False):
                continue
            # --extras-replace is the narrow form of --replace-json. The extras
            # bag is the one people genuinely want to overwrite wholesale, and
            # it stayed write-once-at-import long enough that portrayal notes
            # ended up smeared across description and narrative instead of
            # living in it.
            if attr == "myth-extras-json" and getattr(args, "extras_replace", False):
                continue
            updates[attr] = _merge_json_attr(driver, args.id, attr, updates[attr])
        for attr, val in updates.items():
            if val is not None:
                _set_attr(driver, "myth-character", args.id, attr, val)
        for attr, val in numeric.items():
            if val is not None:
                _set_attr(driver, "myth-character", args.id, attr, val, quote=False)
        if args.passions:
            # The table shows a Passion moving as it happens: both values.
            after = _character_passions(driver, args.id)
            passion_changes = [{"passion": n, "from": before.get(n), "to": after.get(n)}
                               for n in dict.fromkeys([*before, *after])
                               if before.get(n) != after.get(n)]
    # Validate the score as it now STANDS, not the fragment just sent -- else
    # appending one observation reports every other slot as missing.
    warnings = []
    if args.extras:
        try:
            score = json.loads(updates["myth-extras-json"]).get("score")
        except (TypeError, ValueError, AttributeError):
            score = None
        if isinstance(score, dict):
            warnings = validate_score(score)
    payload = {"success": True, "id": args.id}
    if warnings:
        payload["score_warnings"] = warnings
    if passion_changes:
        payload["passion_changes"] = passion_changes
    out(payload)


CANON_TYPES = ["myth-lore", "myth-game-event", "myth-character",
               "myth-location", "myth-faction"]

KNOWLEDGE_SUBJECT_TYPES = ["myth-game-event", "myth-lore", "myth-character",
                           "myth-location", "myth-faction"]


def cmd_set_knowledge(args):
    """Record what a character knows, thinks it meant, and how they feel.

    The journal is the store of facts and participation already means "was
    there, saw it". This records everything else -- told, shown, inferred --
    and above all the NOTE: their reading of it, which may be flatly wrong.
    Neask holds a true event and a false reading of it, and the false reading
    is what drives her next scene.
    """
    with get_driver() as driver:
        if not _fetch(driver, f'''
                match $k isa myth-character, has id "{escape_string(args.knower)}";
                fetch {{ "id": $k.id }};'''):
            fail(f"No myth-character with id '{args.knower}' in database "
                 f"'{TYPEDB_DATABASE}'")
        stype = _resolve_entity_type(driver, args.subject, KNOWLEDGE_SUBJECT_TYPES)
        if not stype:
            fail(f"No knowable subject with id '{args.subject}' in database "
                 f"'{TYPEDB_DATABASE}' (events, lore, characters, locations, factions)")

        session = args.session
        if session is None:
            rows = _fetch(driver, f'''
                match $c isa myth-campaign, has id "{escape_string(args.campaign)}",
                      has myth-session-number $s;
                fetch {{ "s": $s }};''')
            session = rows[0]["s"] if rows else None

        # One edge per (knower, subject): replace rather than accumulate, so a
        # character's understanding can be revised as they learn more.
        _write(driver, f'''
            match
              $k isa myth-character, has id "{escape_string(args.knower)}";
              $s isa {stype}, has id "{escape_string(args.subject)}";
              $r isa myth-knows, links (knower: $k, subject: $s);
            delete $r;''')

        parts = []
        for attr, val in (("myth-knowledge-depth", args.depth),
                          ("myth-knowledge-route", args.route),
                          ("myth-knowledge-note", args.note),
                          ("myth-attitude", args.attitude)):
            if val:
                parts.append(f', has {attr} "{escape_string(val)}"')
        # Mirror the GM vocabulary onto the engine-facing one. An edge written
        # only in depth/route terms would be invisible to require-fact,
        # forecast and check-consistency, which read certainty and source --
        # so a beat would stay gated on knowledge the character demonstrably
        # has. wt.as_certainty/as_source own the mapping.
        certainty = wt.as_certainty(args.depth)
        source = wt.as_source(args.route)
        if certainty:
            parts.append(f', has myth-knowledge-certainty "{certainty}"')
        if source:
            parts.append(f', has myth-knowledge-source "{source}"')
        if session is not None:
            parts.append(f", has myth-session-number {session}")
        if args.since is not None:
            parts.append(f", has myth-knowledge-since {args.since}")
        _write(driver, f'''
            match
              $k isa myth-character, has id "{escape_string(args.knower)}";
              $s isa {stype}, has id "{escape_string(args.subject)}";
            insert $r isa myth-knows (knower: $k, subject: $s){"".join(parts)};''')

    payload = {"success": True, "knower": args.knower, "subject": args.subject,
               "subject_type": stype}
    warnings = wt.validate_knowledge({"depth": args.depth, "route": args.route,
                                      "note": args.note, "attitude": args.attitude})
    if warnings:
        payload["knowledge_warnings"] = warnings
    out(payload)


def _subject_knowledge_edges(driver, knower_id=None, subject_id=None):
    """Fetch SUBJECT-shaped myth-knows edges from either end.

    The fact-shaped half of the same relation is read by _knowledge_edges
    below, which is campaign-scoped and is what the living world gates on.
 Relation attributes must be bound
    in the match -- $rel.attr is not fetchable in TypeDB 3.x."""
    if knower_id:
        anchor = f'$k isa myth-character, has id "{escape_string(knower_id)}";'
    else:
        anchor = f'$s has id "{escape_string(subject_id)}";'
    return _fetch(driver, f'''
        match
          {anchor}
          $r isa myth-knows, links (knower: $k, subject: $s);
          $k has id $ki, has name $kn;
          $s has id $si;
          try {{ $s has name $sn; }};
          try {{ $s has description $sd; }};
          try {{ $r has myth-knowledge-depth $d; }};
          try {{ $r has myth-knowledge-route $ro; }};
          try {{ $r has myth-knowledge-note $no; }};
          try {{ $r has myth-attitude $at; }};
          try {{ $r has myth-session-number $sess; }};
          try {{ $r has myth-knowledge-certainty $ct; }};
          try {{ $r has myth-knowledge-source $src; }};
          try {{ $r has myth-knowledge-since $since; }};
        fetch {{ "since": $since, "knower_id": $ki, "knower": $kn, "subject_id": $si,
                 "subject": $sn, "subject_desc": $sd, "depth": $d, "route": $ro,
                 "note": $no, "attitude": $at, "session": $sess,
                 "certainty": $ct, "source": $src }};''')


def cmd_get_knowledge(args):
    """What a character knows, or who knows about a thing.

    With --knower, also reports what they witnessed directly, since
    participation in an event is implicit knowledge and needs no edge.
    """
    with get_driver() as driver:
        if args.knower:
            edges = _subject_knowledge_edges(driver, knower_id=args.knower)
            participants = _event_participants(driver, args.campaign)
            witnessed = [eid for eid, ps in participants.items()
                         if any(pid == args.knower for pid, _ in ps)]
            if _current_storyline():
                visible = {e["id"] for e in _scope_events(driver, [{"id": eid} for eid in witnessed], args.campaign)}
                witnessed = [eid for eid in witnessed if eid in visible]
            explicit = {e["subject_id"] for e in edges}
            # Only list witnessed events that carry no edge of their own -- an
            # edge means we have recorded their particular reading of it.
            plain = [e for e in witnessed if e not in explicit]
            out({"success": True, "knower": args.knower, "knowledge": edges,
                 "witnessed_without_note": plain})
        else:
            out({"success": True, "subject": args.subject,
                 "known_by": _subject_knowledge_edges(driver, subject_id=args.subject)})


def _resolve_entity_type(driver, entity_id, types):
    """Return the concrete type of an id, or None. The type-probe loop was
    duplicated in log-event, update-event and lore linking."""
    for t in types:
        if _fetch(driver, f'''
                match $x isa {t}, has id "{escape_string(entity_id)}";
                fetch {{ "id": $x.id }};'''):
            return t
    return None


def cmd_retire_canon(args):
    """Mark a record as no longer true, without deleting it.

    Superseded canon keeps its audit trail but stops being read as live. Use
    --status live to un-retire. There is no --reason flag: log-event --type
    gm-note already exists for that.
    """
    with get_driver() as driver:
        etype = _resolve_entity_type(driver, args.id, CANON_TYPES)
        if not etype:
            fail(f"No canon-bearing entity with id '{args.id}' in database "
                 f"'{TYPEDB_DATABASE}'")
        _set_attr(driver, etype, args.id, "myth-canon-status", args.status)
        if args.by:
            _set_attr(driver, etype, args.id, "myth-superseded-by", args.by)
    out({"success": True, "id": args.id, "type": etype, "canon_status": args.status})


def cmd_set_doing(args):
    """Record what an NPC is currently up to, between scenes.

    Merges into myth-extras-json alongside `score`, so a partial write never
    discards the rest. --did appends one line to the log; there is deliberately
    no `advance` verb, because off-camera movement is almost always "they did
    X, so next is now Y", which is this one call.
    """
    with get_driver() as driver:
        if args.clear:
            _set_attr(driver, "myth-character", args.id, "myth-extras-json",
                      json.dumps(deep_merge(_extras(driver, args.id),
                                            {"doing": {}})))
            out({"success": True, "id": args.id, "cleared": True})
            return

        session = args.session
        if session is None:
            rows = _fetch(driver, f'''
                match $c isa myth-campaign, has id "{escape_string(args.campaign)}",
                      has myth-session-number $s;
                fetch {{ "s": $s }};''')
            session = rows[0]["s"] if rows else None

        doing = wt.build_doing(
            session=session, goal=args.goal, next=args.next,
            where=args.where, blocked_by=args.blocked_by,
            **({"with": [w.strip() for w in args.with_.split(",") if w.strip()]}
               if args.with_ else {}))
        if args.did:
            doing["log"] = [args.did]

        merged = deep_merge(_extras(driver, args.id), {"doing": doing})
        _set_attr(driver, "myth-character", args.id, "myth-extras-json",
                  json.dumps(merged))

    payload = {"success": True, "id": args.id, "doing": merged.get("doing")}
    warnings = wt.validate_doing(merged.get("doing"))
    if warnings:
        payload["doing_warnings"] = warnings
    out(payload)


def _extras(driver, char_id):
    rows = _fetch(driver, f'''
        match $c isa myth-character, has id "{escape_string(char_id)}",
              has myth-extras-json $v;
        fetch {{ "v": $v }};''')
    if not rows:
        return {}
    try:
        return json.loads(rows[0]["v"]) or {}
    except (TypeError, ValueError):
        return {}


def _lore_about(driver, subject_id):
    """Lore that points AT this entity. myth-lore-about has only ever been
    traversed lore -> subject; this is the reverse, which is what you want
    when the subject is the thing already on screen."""
    return _fetch(driver, f'''
        match
          $s has id "{escape_string(subject_id)}";
          (lore: $l, subject: $s) isa myth-lore-about;
          $l isa myth-lore, has id $i, has name $n;
        fetch {{ "id": $i, "title": $n }};''')


SKILL_POOLS = ("myth-skills-json", "myth-combat-styles-json",
               "myth-passions-json")


def _locate_skill(char, skill_name):
    """Which pool a resolved skill, style or passion lives in.

    _resolve_skill returns the name and value but not the blob, and improving
    one means writing it back to the right place: a combat style merged into
    the skills blob would create a duplicate and leave the real style untouched.
    """
    name, value = _resolve_skill(char, skill_name)
    for pool in SKILL_POOLS:
        if name in (char.get(pool) or {}):
            return pool, name, value
    fail(f"resolved '{name}' on {char['name']} but cannot find which pool it "
         f"is in (looked in {', '.join(SKILL_POOLS)})")


def cmd_award_experience(args):
    """Add experience rolls to a character.

    Accumulates rather than replacing: a GM awarding after each of two sessions
    must not silently wipe the first award. The rule asks for 1-3 per session
    at a natural break point, but catching up several sessions at once is a
    real thing a GM does, so the count is not capped -- only required to be
    positive, because awarding zero or minus two is a typo rather than an
    intention.
    """
    rolls = 1 if args.rolls is None else args.rolls
    if rolls < 1:
        fail(f"--rolls must be at least 1 (got {rolls}). The rule awards 1-3 "
             "per session at natural break points.")
    with get_driver() as driver:
        char = _load_character(driver, args.id)
        have = char.get("myth-experience-rolls") or 0
        total = have + rolls
        _set_attr(driver, "myth-character", args.id, "myth-experience-rolls",
                  total, quote=False)
    out({"success": True, "id": args.id, "name": char["name"],
         "awarded": rolls, "experience_rolls": total})


def cmd_improve_skill(args):
    """Spend an experience roll on one skill, style or passion.

    From skill/experience: the player rolls 1d100+INT against the skill;
    >= skill gains 1d4+1%, below it gains +1%. Note the direction -- this is
    the opposite of every other check in the game. A LOW skill is easy to beat
    and improves fast; a high one grinds a point at a time, which is the whole
    shape of advancement in Mythras.

    --fumbled takes the free +1% the rule gives a skill fumbled during play. It
    costs no experience roll and makes no check: it is awarded for having
    failed badly, not for having studied.
    """
    with get_driver() as driver:
        char = _load_character(driver, args.id)
        pool, name, before = _locate_skill(char, args.skill)

        if args.fumbled:
            # Free, and deliberately not a check.
            roll = total = None
            beat = False
            gain = 1
            spent = False
            remaining = char.get("myth-experience-rolls") or 0
        else:
            remaining = char.get("myth-experience-rolls") or 0
            if remaining < 1:
                fail(f"{char['name']} has no experience rolls to spend. "
                     "Award some with `award-experience --id <char> --rolls N`, "
                     "or take the free point for a skill fumbled in play with "
                     "`improve-skill --fumbled`.")
            int_score = (char.get("myth-characteristics-json") or {}).get("INT", 0)
            roll = args.roll if args.roll is not None else eng.roll_dice("1d100")["total"]
            total = roll + int_score
            beat = total >= before
            gain = eng.roll_dice("1d4")["total"] + 1 if beat else 1
            spent = True
            remaining -= 1
            _set_attr(driver, "myth-character", args.id,
                      "myth-experience-rolls", remaining, quote=False)

        after = before + gain
        updated = dict(char.get(pool) or {})
        updated[name] = after
        _set_attr(driver, "myth-character", args.id, pool, json.dumps(updated))

    out({"success": True, "id": args.id, "name": char["name"],
         "skill": name, "pool": pool,
         "roll": roll, "total": total, "beat": beat,
         "fumbled": bool(args.fumbled), "spent_a_roll": spent,
         "gain": gain, "from": before, "to": after,
         "experience_rolls": remaining})


def cmd_apply_damage(args):
    with get_driver() as driver:
        c = _load_character(driver, args.id)
        locations = c["myth-hit-locations-json"]
        report = eng.apply_damage(locations, args.location, args.damage,
                                  ignore_armor=args.ignore_armor)
        _set_attr(driver, "myth-character", args.id,
                  "myth-hit-locations-json", json.dumps(locations))
    out({"success": True, "id": args.id, **report})


def cmd_heal(args):
    with get_driver() as driver:
        c = _load_character(driver, args.id)
        locations = c["myth-hit-locations-json"]
        for loc in locations:
            if loc["name"].lower() == args.location.lower():
                loc["current_hp"] = min(loc["hp"], loc["current_hp"] + args.amount)
                _set_attr(driver, "myth-character", args.id,
                          "myth-hit-locations-json", json.dumps(locations))
                out({"success": True, "location": loc["name"],
                     "current_hp": loc["current_hp"], "max_hp": loc["hp"]})
                return
    fail(f"No hit location '{args.location}'")


# ---------------------------------------------------------------------------
# Dice & check commands
# ---------------------------------------------------------------------------

def cmd_roll(args):
    out({"success": True, **eng.roll_dice(args.dice)})


def _norm_skill(s):
    """Fold a skill name to comparable forms.

    Returns (core, full): the name with parentheticals dropped, and the name
    with the parentheses merely flattened. "Piety (Devotion)" gives
    ("piety", "piety devotion") so that both "Piety" and "Piety (Devotion)"
    find it. Combat styles here carry the whole weapon list in the name --
    "Druid (club, dagger, dart, ...)" -- and nobody at a table retypes that.
    """
    s = s or ""
    core = re.sub(r"\([^)]*\)", " ", s)
    core = re.sub(r"[^a-z0-9 ]+", " ", core.lower())
    full = re.sub(r"[^a-z0-9 ]+", " ", s.lower())
    return " ".join(core.split()), " ".join(full.split())


def _resolve_skill(char, skill_name):
    """Find the character's entry for a skill, style or passion.

    Matching, in order: exact, then normalised equality, then prefix in either
    direction, then substring. Ambiguity is reported with the candidates rather
    than guessed at -- silently rolling the wrong skill is worse than an error.
    """
    entries = []
    for pool in ("myth-skills-json", "myth-combat-styles-json", "myth-passions-json"):
        for k, v in (char.get(pool) or {}).items():
            entries.append((k, v))

    want = (skill_name or "").strip()
    for k, v in entries:
        if k.lower() == want.lower():
            return k, v

    qc, qf = _norm_skill(want)
    if qc or qf:
        qs = {x for x in (qc, qf) if x}

        def forms(k):
            c, f = _norm_skill(k)
            return {x for x in (c, f) if x}

        tests = (
            lambda ks: bool(ks & qs),
            # forward first: a longer key completing a shorter query. Reverse
            # only after, or a bare core like "love" swallows every passion
            # that starts with it.
            lambda ks: any(k.startswith(q) for k in ks for q in qs),
            lambda ks: any(q.startswith(k) for k in ks for q in qs),
            lambda ks: any(q in k or k in q for k in ks for q in qs),
        )
        for test in tests:
            hits = [(k, v) for k, v in entries if test(forms(k))]
            if len(hits) == 1:
                return hits[0]
            if len(hits) > 1:
                fail(f"'{skill_name}' is ambiguous on {char['name']}: "
                     + ", ".join(sorted(k for k, _ in hits)))

    fail(f"Character '{char['name']}' has no skill/style/passion '{skill_name}'. "
         "Has: " + ", ".join(sorted(k for k, _ in entries)))


def _skill_value(char, skill_name):
    """Look up a skill (or combat style, or passion) value on a character."""
    return _resolve_skill(char, skill_name)[1]


def cmd_roll_skill(args):
    with get_driver() as driver:
        c = _load_character(driver, args.id)
    name, base = _resolve_skill(c, args.skill)
    skill = base
    # The augment used to vanish into the total, so a 78 that was really a 58
    # plus a passion read as a 78 on the page and nobody could audit it.
    aug = None
    if args.augment:
        aug_name, passion = _resolve_skill(c, args.augment)
        aug_bonus = passion // 5  # +20% of passion value
        skill += aug_bonus
        aug = {"passion": aug_name, "passion_value": passion, "bonus": aug_bonus}
    result = eng.skill_check(skill, args.difficulty)
    out({"success": True, "character": c["name"], "skill_name": name,
         "asked_for": args.skill if args.skill != name else None,
         "base_skill": base, "augment": aug, **result})


def cmd_roll_opposed(args):
    with get_driver() as driver:
        a = _load_character(driver, args.id_a)
        b = _load_character(driver, args.id_b)
    res = eng.opposed_roll(_skill_value(a, args.skill_a), _skill_value(b, args.skill_b),
                           args.difficulty_a, args.difficulty_b)
    winner_name = {"a": a["name"], "b": b["name"], "none": None}[res["winner"]]
    out({"success": True, "a_name": a["name"], "b_name": b["name"],
         "winner": winner_name, **res})


# ---------------------------------------------------------------------------
# Combat commands
# ---------------------------------------------------------------------------

def cmd_start_encounter(args):
    eid = generate_id("myth-enc")
    ts = get_timestamp()
    q = f'''insert $e isa myth-encounter,
        has id "{eid}", has name "{escape_string(args.name)}",
        has myth-encounter-status "active", has myth-round 1,
        has myth-combatants-json "[]", has created-at {ts}'''
    if args.description:
        q += f', has description "{escape_string(args.description)}"'
    q += ";"
    with get_driver() as driver:
        _write(driver, q)
        _link_to_campaign(driver, args.campaign, eid, "myth-encounter")
    out({"success": True, "id": eid})


def _load_encounter(driver, enc_id):
    e = _get_entity(driver, "myth-encounter", enc_id,
                    ["description", "myth-encounter-status", "myth-round",
                     "myth-combatants-json"])
    if not e:
        fail(f"No encounter '{enc_id}'")
    e["combatants"] = json.loads(e["myth-combatants-json"] or "[]")
    e["round"] = e["myth-round"]
    return e


def _save_combatants(driver, enc_id, combatants):
    _set_attr(driver, "myth-encounter", enc_id, "myth-combatants-json",
              json.dumps(combatants))


def cmd_add_combatant(args):
    with get_driver() as driver:
        e = _load_encounter(driver, args.encounter)
        c = _load_character(driver, args.character)
        ap = c["myth-attributes-json"]["action_points"]
        e["combatants"].append({
            "id": c["id"], "name": c["name"], "initiative": None,
            "ap": ap, "max_ap": ap, "conditions": [],
        })
        _save_combatants(driver, args.encounter, e["combatants"])
        _write(driver, f'''
            match
              $e isa myth-encounter, has id "{escape_string(args.encounter)}";
              $c isa myth-character, has id "{escape_string(c["id"])}";
            insert (encounter: $e, combatant: $c) isa myth-participation;''')
    out({"success": True, "combatants": [x["name"] for x in e["combatants"]]})


def cmd_roll_initiative(args):
    import random as _r
    with get_driver() as driver:
        e = _load_encounter(driver, args.encounter)
        for cb in e["combatants"]:
            c = _load_character(driver, cb["id"])
            ib = c["myth-attributes-json"]["initiative_bonus"]
            # armor penalty: highest worn AP subtracts from initiative
            worn = max((loc.get("ap", 0) for loc in c["myth-hit-locations-json"]), default=0)
            cb["initiative"] = _r.randint(1, 10) + ib - worn
            cb["dex"] = c["myth-characteristics-json"]["DEX"]
        e["combatants"].sort(key=lambda x: (x["initiative"], x["dex"]), reverse=True)
        _save_combatants(driver, args.encounter, e["combatants"])
    out({"success": True, "order": [
        {"name": x["name"], "initiative": x["initiative"], "ap": x["ap"]}
        for x in e["combatants"]]})


def _find_weapon(char, name):
    for w in char.get("myth-equipment-json") or []:
        if w.get("name", "").lower() == (name or "").lower():
            return w
    return None


def _spend_ap(combatants, char_id, n=1):
    for cb in combatants:
        if cb["id"] == char_id:
            if cb["ap"] < n:
                return False
            cb["ap"] -= n
            return True
    return None  # not in encounter


def _attack_setup(driver, args):
    """Shared front half of an attack: skills, weapons, AP, the differential.

    Used by `attack-roll`. `resolve-attack` deliberately keeps its own copy --
    it is the path a live campaign is already using, and it is not worth the
    risk of a shared refactor to save twenty lines.
    """
    e = _load_encounter(driver, args.encounter)
    atk = _load_character(driver, args.attacker)
    dfn = _load_character(driver, args.defender)

    styles = atk.get("myth-combat-styles-json") or {}
    if args.style:
        style_val = _skill_value(atk, args.style)
    elif styles:
        style_val = max(styles.values())
    else:
        style_val = _skill_value(atk, "Unarmed")
    weapon = _find_weapon(atk, args.weapon) if args.weapon else None
    if weapon is None:
        equipment = atk.get("myth-equipment-json") or []
        weapon = equipment[0] if equipment else {"name": "Unarmed", "damage": "1d3", "size": "S"}

    defense = args.defense
    if defense == "parry":
        d_styles = dfn.get("myth-combat-styles-json") or {}
        d_val = _skill_value(dfn, args.defender_skill) if args.defender_skill else (
            max(d_styles.values()) if d_styles else _skill_value(dfn, "Unarmed"))
    elif defense == "evade":
        d_val = _skill_value(dfn, args.defender_skill or "Evade")
    else:
        d_val = 0

    if not args.no_ap:
        if _spend_ap(e["combatants"], atk["id"]) is False:
            fail(f"{atk['name']} has no Action Points left this round")
        if defense != "none" and _spend_ap(e["combatants"], dfn["id"]) is False:
            defense = "none"

    diff = eng.differential_roll(style_val, d_val,
                                 args.attacker_difficulty, args.defender_difficulty,
                                 b_auto_fail=(defense == "none"))
    return e, atk, dfn, weapon, defense, diff


def _die_faces(expr):
    """Largest die size in a damage expression -- '1d8+1' -> 8."""
    sizes = [int(m) for m in re.findall(r"d(\d+)", expr or "")]
    return max(sizes) if sizes else 3


def _dice_bonus(expr):
    """Flat modifier in a damage expression -- '1d8+1' -> 1."""
    stripped = re.sub(r"\d*d\d+", "", (expr or "").replace(" ", ""))
    return sum(int(m.group(1)) for m in re.finditer(r"([+-]\d+)", stripped))


def cmd_attack_roll(args):
    """Roll the exchange and STOP, so the winner can choose their effects.

    The rules require special effects to be chosen BEFORE the damage roll.
    `resolve-attack` rolls damage and writes hit locations in the same call
    that reports how many effects were earned, which makes Maximize Damage,
    Bypass Armour, Impale and Enhance Parry impossible to apply afterwards.

    So this half rolls no damage and touches no hit locations. It freezes the
    dice onto the encounter -- frozen, because a menu you can re-roll is not a
    choice -- and hands back what the winner may pick from.
    """
    with get_driver() as driver:
        e, atk, dfn, weapon, defense, diff = _attack_setup(driver, args)

        winner = diff["beneficiary"]
        count = diff["special_effects"]
        side = "offense" if winner == "a" else ("defense" if winner == "b" else None)
        w_char = atk if winner == "a" else dfn
        w_weapon = weapon if winner == "a" else (
            _find_weapon(dfn, args.parry_weapon) if args.parry_weapon else None)
        w_level = diff["a"]["level"] if winner == "a" else diff["b"]["level"]
        l_level = diff["b"]["level"] if winner == "a" else diff["a"]["level"]

        options = []
        if side and count:
            options = fx.available(side, w_level, l_level, w_weapon, prone=args.prone)

        pending = {
            "attacker": atk["id"], "defender": dfn["id"],
            "weapon": weapon, "defense": defense,
            "parry_weapon": args.parry_weapon,
            "diff": diff, "side": side, "count": count,
            "winner_id": w_char["id"] if side else None,
            "winner_level": w_level, "loser_level": l_level,
            "prone": bool(args.prone),
        }
        _set_attr(driver, "myth-encounter", args.encounter,
                  "myth-pending-attack-json", json.dumps(pending))
        if not args.no_ap:
            _save_combatants(driver, args.encounter, e["combatants"])

        out({"success": True, "attacker": atk["name"], "defender": dfn["name"],
             "weapon": weapon["name"], "attack_roll": diff["a"],
             "defense": defense, "defense_roll": diff["b"],
             "special_effects": count,
             "effects_to": (w_char["name"] if side else None),
             "available_effects": options,
             "ap_remaining": {cb["name"]: cb["ap"] for cb in e["combatants"]},
             "next": "resolve-effects --encounter " + args.encounter +
                     (" [--effect <id> ...]" if count else "")})


def cmd_resolve_effects(args):
    """Apply the chosen effects, then roll damage and settle the wound."""
    with get_driver() as driver:
        enc = _get_entity(driver, "myth-encounter", args.encounter,
                          ["myth-pending-attack-json"])
        if not enc:
            fail(f"No encounter '{args.encounter}'")
        raw = enc.get("myth-pending-attack-json")
        if not raw:
            fail("No attack is waiting on this encounter -- run attack-roll first")
        p = json.loads(raw)

        chosen = [c for c in (args.effect or []) if c != "none"]
        if chosen and not p["side"]:
            fail("nobody won the differential; there are no effects to take")
        if chosen:
            err = fx.validate(chosen, p["side"], p["winner_level"], p["loser_level"],
                              p["count"],
                              p["weapon"] if p["side"] == "offense" else None,
                              prone=p["prone"])
            if err:
                fail(err)

        atk = _load_character(driver, p["attacker"])
        dfn = _load_character(driver, p["defender"])
        diff, weapon, defense = p["diff"], p["weapon"], p["defense"]
        taken = set(chosen)
        by_attacker = p["side"] == "offense"

        result = {"success": True, "attacker": atk["name"], "defender": dfn["name"],
                  "effects_applied": chosen}

        attacker_hit = diff["a"]["level"] in ("success", "critical")
        defender_parried = defense == "parry" and diff["b"]["level"] in ("success", "critical")
        defender_evaded = defense == "evade" and \
            eng.SUCCESS_LEVELS[diff["b"]["level"]] >= eng.SUCCESS_LEVELS[diff["a"]["level"]] and \
            diff["b"]["level"] in ("success", "critical")

        # A defender's pre-damage effects can stop the blow outright.
        if not by_attacker and "force-failure" in taken:
            attacker_hit = False
            result["note"] = "attack forced to a failure"
        if by_attacker and "circumvent-parry" in taken:
            defender_parried = False

        if attacker_hit and not defender_evaded:
            dmg_expr = weapon.get("damage", "1d3")
            dmg_roll = eng.roll_dice(dmg_expr)
            # Impale rolls the weapon twice and keeps the better.
            if by_attacker and "impale" in taken:
                second = eng.roll_dice(dmg_expr)
                result["impale_rolls"] = [dmg_roll, second]
                dmg_roll = max(dmg_roll, second, key=lambda r: r["total"])
            # Maximize Damage sets one die to its face value, once per stack.
            n_max = chosen.count("maximize-damage") if by_attacker else 0
            if n_max and dmg_roll.get("rolls"):
                faces = _die_faces(dmg_expr)
                rolls = sorted(dmg_roll["rolls"])
                for i in range(min(n_max, len(rolls))):
                    rolls[i] = faces
                dmg_roll = {"expr": dmg_roll["expr"], "rolls": rolls,
                            "total": sum(rolls) + _dice_bonus(dmg_expr)}

            dm = atk["myth-attributes-json"]["damage_modifier"]
            dm_roll = eng.roll_dice(dm) if dm not in ("+0", "0") else {"total": 0}
            damage = max(0, dmg_roll["total"] + dm_roll["total"])

            if defender_parried:
                if not by_attacker and "enhance-parry" in taken:
                    damage = 0
                    result["note"] = "parry enhanced -- all of it taken on the block"
                else:
                    pw = _find_weapon(dfn, p.get("parry_weapon")) if p.get("parry_weapon") else None
                    if pw is None:
                        d_equipment = dfn.get("myth-equipment-json") or []
                        pw = d_equipment[0] if d_equipment else {"size": "S"}
                    damage = eng.parry_reduction(damage, weapon.get("size", "M"),
                                                 pw.get("size", "S"))
                    result["parried_with"] = pw.get("name", "Unarmed")

            if by_attacker and "choose-location" in taken:
                if not args.location:
                    fail("choose-location taken but no --location given")
                hit_loc = {"roll": None, "location": args.location}
            else:
                hit_loc = eng.roll_hit_location(dfn["myth-hit-locations-json"])

            result["damage_roll"] = dmg_roll
            result["damage_modifier_roll"] = dm_roll
            result["hit_location"] = hit_loc
            if damage > 0:
                locations = dfn["myth-hit-locations-json"]
                wound = eng.apply_damage(
                    locations, hit_loc["location"], damage,
                    ignore_armor=(by_attacker and "bypass-armor" in taken))
                _set_attr(driver, "myth-character", dfn["id"],
                          "myth-hit-locations-json", json.dumps(locations))
                result["wound"] = wound
            else:
                result["wound"] = {"net_damage": 0, "wound": "none",
                                   "note": result.get("note", "damage fully absorbed")}
        elif defender_evaded:
            result["wound"] = {"net_damage": 0, "wound": "none",
                               "note": "evaded (defender prone)"}
        else:
            result["wound"] = {"net_damage": 0, "wound": "none",
                               "note": result.get("note", "attack missed")}

        # Contested effects are never resolved silently -- the loser's choice of
        # resisting skill is a player decision like any other.
        followups = []
        for c in chosen:
            e_def = fx.BY_ID[c]
            if e_def["phase"] == "followup":
                loser_id = p["defender"] if by_attacker else p["attacker"]
                contest = e_def.get("contest") or "<skill>"
                # Which skill the loser resists with is THEIR call when the
                # loser is a PC -- ask, the same way defence is always asked.
                resist = ("<" + contest.replace(" or ", "|") + ">"
                          if " or " in contest else contest)
                followups.append({
                    "effect": c, "name": e_def["name"], "contest": contest,
                    "defender_chooses": " or " in contest,
                    "command": ("roll-opposed --id-a " + p["winner_id"] +
                                " --skill-a <skill> --id-b " + loser_id +
                                " --skill-b " + resist)})
        if followups:
            result["followups"] = followups

        _clear_pending_attack(driver, args.encounter)
    out(result)


def _clear_pending_attack(driver, encounter_id):
    eid = escape_string(encounter_id)
    rows = _fetch(driver, "match $e isa myth-encounter, has id " + '"' + eid + '"' +
                  ", has myth-pending-attack-json $v; fetch { \"v\": $v };")
    if rows:
        _write(driver, "match $e isa myth-encounter, has id " + '"' + eid + '"' +
               ", has myth-pending-attack-json $v; delete has $v of $e;")


def cmd_resolve_attack(args):
    with get_driver() as driver:
        e = _load_encounter(driver, args.encounter)
        atk = _load_character(driver, args.attacker)
        dfn = _load_character(driver, args.defender)

        # --- attacker skill & weapon
        styles = atk.get("myth-combat-styles-json") or {}
        if args.style:
            style_val = _skill_value(atk, args.style)
        elif styles:
            style_val = max(styles.values())
        else:
            style_val = _skill_value(atk, "Unarmed")
        weapon = _find_weapon(atk, args.weapon) if args.weapon else None
        if weapon is None:
            equipment = atk.get("myth-equipment-json") or []
            weapon = equipment[0] if equipment else {"name": "Unarmed", "damage": "1d3", "size": "S"}

        # --- defender skill
        defense = args.defense
        if defense == "parry":
            d_styles = dfn.get("myth-combat-styles-json") or {}
            d_val = _skill_value(dfn, args.defender_skill) if args.defender_skill else (
                max(d_styles.values()) if d_styles else _skill_value(dfn, "Unarmed"))
        elif defense == "evade":
            d_val = _skill_value(dfn, args.defender_skill or "Evade")
        else:
            d_val = 0

        # --- AP bookkeeping
        if not args.no_ap:
            if _spend_ap(e["combatants"], atk["id"]) is False:
                fail(f"{atk['name']} has no Action Points left this round")
            if defense != "none" and _spend_ap(e["combatants"], dfn["id"]) is False:
                defense = "none"  # cannot afford to defend

        # --- differential roll
        diff = eng.differential_roll(style_val, d_val,
                                     args.attacker_difficulty, args.defender_difficulty,
                                     b_auto_fail=(defense == "none"))
        result = {"success": True, "attacker": atk["name"], "defender": dfn["name"],
                  "weapon": weapon["name"], "attack_roll": diff["a"],
                  "defense": defense, "defense_roll": diff["b"],
                  "special_effects": diff["special_effects"],
                  "effects_to": {"a": atk["name"], "b": dfn["name"], None: None}[diff["beneficiary"]]}

        # --- damage
        attacker_hit = diff["a"]["level"] in ("success", "critical")
        defender_parried = defense == "parry" and diff["b"]["level"] in ("success", "critical")
        defender_evaded = defense == "evade" and \
            eng.SUCCESS_LEVELS[diff["b"]["level"]] >= eng.SUCCESS_LEVELS[diff["a"]["level"]] and \
            diff["b"]["level"] in ("success", "critical")

        if attacker_hit and not defender_evaded:
            dmg_roll = eng.roll_dice(weapon.get("damage", "1d3"))
            dm = atk["myth-attributes-json"]["damage_modifier"]
            dm_roll = eng.roll_dice(dm) if dm not in ("+0", "0") else {"total": 0}
            damage = max(0, dmg_roll["total"] + dm_roll["total"])
            if defender_parried:
                pw = _find_weapon(dfn, args.parry_weapon) if args.parry_weapon else None
                if pw is None:
                    d_equipment = dfn.get("myth-equipment-json") or []
                    pw = d_equipment[0] if d_equipment else {"size": "S"}
                damage = eng.parry_reduction(damage, weapon.get("size", "M"),
                                             pw.get("size", "S"))
                result["parried_with"] = pw.get("name", "Unarmed")
            if args.location:
                hit_loc = {"roll": None, "location": args.location}
            else:
                hit_loc = eng.roll_hit_location(dfn["myth-hit-locations-json"])
            result["damage_roll"] = dmg_roll
            result["damage_modifier_roll"] = dm_roll
            result["hit_location"] = hit_loc
            if damage > 0:
                locations = dfn["myth-hit-locations-json"]
                wound = eng.apply_damage(locations, hit_loc["location"], damage)
                _set_attr(driver, "myth-character", dfn["id"],
                          "myth-hit-locations-json", json.dumps(locations))
                result["wound"] = wound
            else:
                result["wound"] = {"net_damage": 0, "wound": "none",
                                   "note": "damage fully absorbed"}
        elif defender_evaded:
            result["wound"] = {"net_damage": 0, "wound": "none", "note": "evaded (defender prone)"}
        else:
            result["wound"] = {"net_damage": 0, "wound": "none", "note": "attack missed"}

        if not args.no_ap:
            _save_combatants(driver, args.encounter, e["combatants"])
        result["ap_remaining"] = {cb["name"]: cb["ap"] for cb in e["combatants"]}
    out(result)


def cmd_next_round(args):
    with get_driver() as driver:
        e = _load_encounter(driver, args.encounter)
        for cb in e["combatants"]:
            cb["ap"] = cb["max_ap"]
        new_round = (e["round"] or 1) + 1
        _save_combatants(driver, args.encounter, e["combatants"])
        _set_attr(driver, "myth-encounter", args.encounter, "myth-round",
                  new_round, quote=False)
    out({"success": True, "round": new_round,
         "order": [{"name": x["name"], "initiative": x["initiative"], "ap": x["ap"]}
                   for x in e["combatants"]]})


def cmd_get_encounter(args):
    with get_driver() as driver:
        e = _load_encounter(driver, args.encounter)
        # enrich with live HP per combatant
        for cb in e["combatants"]:
            c = _load_character(driver, cb["id"])
            cb["hit_locations"] = [
                {"name": l["name"], "hp": f'{l["current_hp"]}/{l["hp"]}', "ap": l["ap"]}
                for l in c["myth-hit-locations-json"]]
            cb["fatigue"] = c["myth-fatigue"]
    out({"success": True, "encounter": {
        "id": e["id"], "name": e["name"], "status": e["myth-encounter-status"],
        "round": e["round"], "combatants": e["combatants"]}})


def cmd_end_encounter(args):
    with get_driver() as driver:
        _set_attr(driver, "myth-encounter", args.encounter,
                  "myth-encounter-status", "resolved")
        if args.summary:
            _set_attr(driver, "myth-encounter", args.encounter, "content", args.summary)
    out({"success": True, "id": args.encounter, "status": "resolved"})


# ---------------------------------------------------------------------------
# World commands
# ---------------------------------------------------------------------------

def _create_world_entity(args, entity_type, prefix, extra_attrs=""):
    eid = generate_id(prefix)
    ts = get_timestamp()
    q = f'''insert $e isa {entity_type},
        has id "{eid}", has name "{escape_string(args.name)}",
        has created-at {ts}{extra_attrs}'''
    if getattr(args, "description", None):
        q += f', has description "{escape_string(args.description)}"'
    if getattr(args, "narrative", None):
        q += f', has content "{escape_string(args.narrative)}"'
    q += ";"
    with get_driver() as driver:
        _write(driver, q)
        if args.campaign:
            _link_to_campaign(driver, args.campaign, eid, entity_type)
    return eid


def cmd_add_location(args):
    extra = f', has myth-location-type "{escape_string(args.type)}"' if args.type else ""
    eid = _create_world_entity(args, "myth-location", "myth-loc", extra)
    out({"success": True, "id": eid})


def cmd_add_faction(args):
    eid = _create_world_entity(args, "myth-faction", "myth-faction")
    out({"success": True, "id": eid})


def cmd_update_location(args):
    with get_driver() as driver:
        if not _get_entity(driver, "myth-location", args.id, []):
            fail(f"No location '{args.id}'")
        if args.name is not None:
            _set_attr(driver, "myth-location", args.id, "name", args.name)
        if args.summary is not None:
            _set_attr(driver, "myth-location", args.id, "description", args.summary)
        if args.narrative is not None:
            _set_attr(driver, "myth-location", args.id, "content", args.narrative)
        if args.type is not None:
            _set_attr(driver, "myth-location", args.id, "myth-location-type", args.type)
        if args.staging_notes is not None:
            _set_attr(driver, "myth-location", args.id,
                      "myth-staging-notes", args.staging_notes)
    out({"success": True, "id": args.id})


def cmd_update_faction(args):
    with get_driver() as driver:
        if not _get_entity(driver, "myth-faction", args.id, []):
            fail(f"No faction '{args.id}'")
        if args.name is not None:
            _set_attr(driver, "myth-faction", args.id, "name", args.name)
        if args.summary is not None:
            _set_attr(driver, "myth-faction", args.id, "description", args.summary)
        if args.narrative is not None:
            _set_attr(driver, "myth-faction", args.id, "content", args.narrative)
    out({"success": True, "id": args.id})


def cmd_add_template(args):
    chars = json.loads(args.stats)
    species = args.species
    attrs = eng.derive_attributes(chars, species)
    skills = eng.base_skills(chars, species)
    if args.skills:
        skills.update(json.loads(args.skills))
    armor = json.loads(args.armor) if args.armor else {}
    locations = eng.build_hit_locations(chars, species, armor)
    tid = generate_id("myth-tmpl")
    ts = get_timestamp()
    q = f'''insert $t isa myth-creature-template,
        has id "{tid}", has name "{escape_string(args.name)}",
        has myth-characteristics-json "{escape_string(json.dumps(chars))}",
        has myth-attributes-json "{escape_string(json.dumps(attrs))}",
        has myth-skills-json "{escape_string(json.dumps(skills))}",
        has myth-hit-locations-json "{escape_string(json.dumps(locations))}",
        has myth-equipment-json "{escape_string(args.equipment or "[]")}",
        has myth-combat-styles-json "{escape_string(args.combat_styles or "{}")}",
        has created-at {ts}'''
    if args.description:
        q += f', has description "{escape_string(args.description)}"'
    if args.narrative:
        q += f', has content "{escape_string(args.narrative)}"'
    q += ";"
    with get_driver() as driver:
        _write(driver, q)
        if args.campaign:
            _link_to_campaign(driver, args.campaign, tid, "myth-creature-template")
    out({"success": True, "id": tid})


def cmd_spawn(args):
    """Instantiate a creature template as a live NPC character."""
    with get_driver() as driver:
        t = _get_entity(driver, "myth-creature-template", args.template,
                        ["description", "myth-characteristics-json", "myth-attributes-json",
                         "myth-skills-json", "myth-hit-locations-json",
                         "myth-equipment-json", "myth-combat-styles-json"])
        if not t:
            fail(f"No template '{args.template}'")
        cid = generate_id("myth-char")
        ts = get_timestamp()
        attrs = json.loads(t["myth-attributes-json"])
        q = f'''insert $c isa myth-character,
            has id "{cid}", has name "{escape_string(args.name)}",
            has myth-char-type "npc", has myth-status "active",
            has myth-characteristics-json "{escape_string(t["myth-characteristics-json"])}",
            has myth-attributes-json "{escape_string(t["myth-attributes-json"])}",
            has myth-skills-json "{escape_string(t["myth-skills-json"])}",
            has myth-hit-locations-json "{escape_string(t["myth-hit-locations-json"])}",
            has myth-equipment-json "{escape_string(t["myth-equipment-json"] or "[]")}",
            has myth-passions-json "{{}}",
            has myth-combat-styles-json "{escape_string(t["myth-combat-styles-json"] or "{}")}",
            has myth-fatigue "Fresh",
            has myth-luck-current {attrs.get("luck_points", 2)},
            has myth-magic-current {attrs.get("magic_points", 10)},
            has myth-experience-rolls 0,
            has created-at {ts}'''
        if t.get("description"):
            q += f', has description "{escape_string(t["description"])}"'
        q += ";"
        _write(driver, q)
        _write(driver, f'''
            match
              $t isa myth-creature-template, has id "{escape_string(args.template)}";
              $c isa myth-character, has id "{cid}";
            insert (template: $t, instance: $c) isa myth-template-instance;''')
        if args.campaign:
            _link_to_campaign(driver, args.campaign, cid, "myth-character")
    out({"success": True, "id": cid, "from_template": t["name"]})


def _place_character(driver, cid, loc_id):
    """Put somebody somewhere, replacing wherever they were."""
    _write(driver, f"""
        match
          $c isa myth-character, has id "{escape_string(cid)}";
          $r isa myth-presence, links (located: $c);
        delete $r;""")
    _write(driver, f"""
        match
          $c isa myth-character, has id "{escape_string(cid)}";
          $l isa myth-location, has id "{escape_string(loc_id)}";
        insert (located: $c, location: $l) isa myth-presence;""")


def cmd_move_character(args):
    with get_driver() as driver:
        _place_character(driver, args.id, args.location)
    out({"success": True})


def cmd_join_faction(args):
    with get_driver() as driver:
        _write(driver, f'''
            match
              $c isa myth-character, has id "{escape_string(args.id)}";
              $f isa myth-faction, has id "{escape_string(args.faction)}";
            insert (faction: $f, member: $c) isa myth-faction-membership;''')
    out({"success": True})


# ---------------------------------------------------------------------------
# Journal commands
# ---------------------------------------------------------------------------

def cmd_log_event(args):
    eid = generate_id("myth-event")
    ts = getattr(args, "at", None) or get_timestamp()
    q = f'''insert $e isa myth-game-event,
        has id "{eid}", has name "{escape_string(getattr(args, 'title', None) or args.summary[:80])}",
        has description "{escape_string(args.summary)}",
        has myth-event-type "{escape_string(args.type)}",
        has created-at {ts}'''
    if args.narrative:
        q += f', has content "{escape_string(args.narrative)}"'
    if args.session is not None:
        q += f', has myth-session-number {args.session}'
    q_tail = ";"
    with get_driver() as driver:
        # Only write a non-default camera position; absent means "played". And
        # only where the database declares it: on a save that predates the
        # attribute, writing it would fail the insert and lose the journal
        # entry, which is a far worse outcome than an unrecorded camera.
        if (getattr(args, "visibility", None) and args.visibility != "played"
                and declared(driver, "myth-event-visibility")):
            q += f', has myth-event-visibility "{escape_string(args.visibility)}"'
        q += q_tail
        _write(driver, q)
        _link_to_campaign(driver, args.campaign, eid, "myth-game-event")
        participant_types = ["myth-character", "myth-location", "myth-faction",
                             "myth-encounter"]
        for pid in (args.involves or "").split(","):
            pid = pid.strip()
            if not pid:
                continue
            for ptype in participant_types:
                if _fetch(driver, f'''
                        match $p isa {ptype}, has id "{escape_string(pid)}";
                        fetch {{ "id": $p.id }};'''):
                    _write(driver, f'''
                        match
                          $e isa myth-game-event, has id "{eid}";
                          $p isa {ptype}, has id "{escape_string(pid)}";
                        insert (event: $e, participant: $p) isa myth-event-involvement;''')
                    break
    out({"success": True, "id": eid})


def _event_participants(driver, campaign_id):
    """Map every event in the campaign to its participants, in ONE round trip.

    myth-event-involvement has been written by every `log-event --involves`
    since the beginning and never read by anything, which is why the GM could
    not tell whose story a given scene belonged to. Deliberately not the
    per-event loop used in campaign_io -- that is N+1 over the whole journal.
    """
    rows = _fetch(driver, f'''
        match
          $camp isa myth-campaign, has id "{escape_string(campaign_id)}";
          (campaign: $camp, element: $e) isa myth-campaign-membership;
          $e isa myth-game-event, has id $ei;
          (event: $e, participant: $p) isa myth-event-involvement;
          $p has id $pi, has name $pn;
        fetch {{ "event": $ei, "pid": $pi, "pname": $pn }};''')
    by_event = {}
    for r in rows:
        by_event.setdefault(r["event"], []).append((r["pid"], r["pname"]))
    return by_event


def cmd_update_event(args):
    """Amend an already-logged event in place.

    Journal entries need correcting after the fact: a one-line summary that grew
    into an essay, a missing session number, participants that were never linked,
    or canon that changed after the session was played. Mirrors
    cmd_update_character. --summary rewrites both name and description so the two
    stay in step, since name is capped at 80 characters.
    """
    updates = {
        "description": args.summary,
        "content": args.narrative,
        "myth-event-type": args.type,
        "myth-event-visibility": getattr(args, "visibility", None),
    }
    with get_driver() as driver:
        if getattr(args, "when", None):
            _set_attr(driver, "myth-game-event", args.id, "myth-time-index",
                      eng.parse_time_key(args.when), quote=False)
        if not _fetch(driver, f'''
                match $e isa myth-game-event, has id "{escape_string(args.id)}";
                fetch {{ "id": $e.id }};'''):
            fail(f"No myth-game-event with id '{args.id}'")

        if args.summary is not None:
            _set_attr(driver, "myth-game-event", args.id, "name",
                      args.summary[:80])
        for attr, val in updates.items():
            if val is not None:
                _set_attr(driver, "myth-game-event", args.id, attr, val)
        if args.session is not None:
            _set_attr(driver, "myth-game-event", args.id,
                      "myth-session-number", args.session, quote=False)
        if getattr(args, "at", None) is not None:
            _set_attr(driver, "myth-game-event", args.id, "created-at",
                      args.at, quote=False)

        linked = 0
        participant_types = ["myth-character", "myth-location", "myth-faction",
                             "myth-encounter"]
        for pid in (args.involves or "").split(","):
            pid = pid.strip()
            if not pid:
                continue
            for ptype in participant_types:
                if not _fetch(driver, f'''
                        match $p isa {ptype}, has id "{escape_string(pid)}";
                        fetch {{ "id": $p.id }};'''):
                    continue
                # don't duplicate an existing link
                if _fetch(driver, f'''
                        match
                          $e isa myth-game-event, has id "{escape_string(args.id)}";
                          $p isa {ptype}, has id "{escape_string(pid)}";
                          $r isa myth-event-involvement, links (event: $e, participant: $p);
                        fetch {{ "x": $p.id }};'''):
                    break
                _write(driver, f'''
                    match
                      $e isa myth-game-event, has id "{escape_string(args.id)}";
                      $p isa {ptype}, has id "{escape_string(pid)}";
                    insert (event: $e, participant: $p) isa myth-event-involvement;''')
                linked += 1
                break
    out({"success": True, "id": args.id, "participants_linked": linked})


def cmd_get_log(args):
    """The journal.

    --full adds the event name and the narrative. The narrative is the field
    log-event writes with --narrative, and until now nothing selected it, so
    verbatim dialogue written into the journal was unreachable through the CLI
    -- which rather defeated the point of writing it down.
    """
    with get_driver() as driver:
        rows = _fetch(driver, f'''
            match
              $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
              (campaign: $camp, element: $e) isa myth-campaign-membership;
              $e isa myth-game-event, has id $i, has description $d,
                 has myth-event-type $t, has created-at $ts;
              try {{ $e has myth-session-number $sn; }};
              {_opt(driver, "$e", ("myth-event-visibility", "vis"),
                                 ("myth-canon-status", "cs"))}
            fetch {{ "id": $i, "summary": $d, "type": $t, "at": $ts,
                     "session": $sn{_optf(driver,
                         ("myth-event-visibility", "vis", "visibility"),
                         ("myth-canon-status", "cs", "canon"))} }};''')
        rows = _scope_events(driver, rows, args.campaign)
        participants = _event_participants(driver, args.campaign)
    for r in rows:
        r["who"] = participants.get(r["id"], [])
    # Order by session first so a re-logged session sorts into place rather than
    # onto the end, then by write time within the session.
    events = sorted(rows, key=lambda r: (r.get("session") is None,
                                         r.get("session") or 0, str(r["at"])))
    if args.type:
        events = [e for e in events if e["type"] == args.type]
    if getattr(args, "session", None) is not None:
        events = [e for e in events if e.get("session") == args.session]
    involving = getattr(args, "involving", None)
    events = wt.filter_log(
        events,
        involving=[i.strip() for i in involving.split(",") if i.strip()] if involving else None,
        known_to=getattr(args, "known_to", None),
        visibility=getattr(args, "visibility", None),
        since_session=getattr(args, "since_session", None),
        fiction_only=getattr(args, "fiction_only", False),
        include_retired=getattr(args, "include_retired", False),
    )
    if getattr(args, "full", False):
        # content and session are optional, so they are fetched per event rather
        # than matched -- a missing optional attribute in the match would drop
        # the whole row. Until this existed, verbatim dialogue written into the
        # journal with --narrative was unreachable through the CLI, which rather
        # defeated the point of writing it down.
        with get_driver() as driver:
            for e in events:
                extra = _get_entity(driver, "myth-game-event", e["id"],
                                    ["content", "myth-session-number"])
                if extra:
                    e["title"] = extra.get("name")
                    e["narrative"] = extra.get("content")
    limit = getattr(args, "limit", None)
    if limit and limit > 0:
        events = events[-limit:]
    # Report names rather than ids: the point is legibility at a glance.
    for e in events:
        e["who"] = [n for _, n in e["who"]]
    payload = {"success": True, "events": events}
    # A participation filter silently drops every event whose participants were
    # never recorded. Say so, loudly, or an empty result reads as "this
    # character knows nothing" when it means "we never wrote down who was there".
    if involving or getattr(args, "known_to", None):
        unattributed = wt.count_unattributed(rows)
        if unattributed:
            payload["unattributed"] = unattributed
            payload["warning"] = (
                f"{unattributed} of {len(rows)} events in this campaign have no "
                f"recorded participants and were skipped by this filter. They are "
                f"unattributed, NOT known to be irrelevant. Backfill with "
                f"'update-event --involves' before trusting this result.")
    out(payload)


# ---------------------------------------------------------------------------
# Lore commands (generic worldbuilding)
# ---------------------------------------------------------------------------

LORE_SUBJECT_TYPES = ["myth-character", "myth-location", "myth-faction",
                      "myth-creature-template", "myth-lore"]


def _link_lore_about(driver, lore_id, subject_id):
    """Link a lore entry to any subject entity, resolving its concrete type."""
    for stype in LORE_SUBJECT_TYPES:
        if _fetch(driver, f'''
                match $s isa {stype}, has id "{escape_string(subject_id)}";
                fetch {{ "id": $s.id }};'''):
            _write(driver, f'''
                match
                  $l isa myth-lore, has id "{escape_string(lore_id)}";
                  $s isa {stype}, has id "{escape_string(subject_id)}";
                insert (lore: $l, subject: $s) isa myth-lore-about;''')
            return stype
    return None


def cmd_add_lore(args):
    lid = generate_id("myth-lore")
    ts = get_timestamp()
    q = f'''insert $l isa myth-lore,
        has id "{lid}",
        has name "{escape_string(args.title)}",
        has myth-lore-category "{escape_string(args.category)}",
        has myth-lore-visibility "{escape_string(args.visibility)}",
        has created-at {ts}'''
    if args.summary:
        q += f', has description "{escape_string(args.summary)}"'
    if args.narrative:
        q += f', has content "{escape_string(args.narrative)}"'
    q += ";"
    with get_driver() as driver:
        _write(driver, q)
        _link_to_campaign(driver, args.campaign, lid, "myth-lore")
        linked = []
        for sid in (args.about or "").split(","):
            sid = sid.strip()
            if sid:
                stype = _link_lore_about(driver, lid, sid)
                linked.append({"id": sid, "type": stype})
    out({"success": True, "id": lid, "linked_subjects": linked})


def cmd_list_lore(args):
    with get_driver() as driver:
        rows = _fetch(driver, f'''
            match
              $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
              (campaign: $camp, element: $l) isa myth-campaign-membership;
              $l isa myth-lore, has id $i, has name $n,
                 has myth-lore-category $c, has myth-lore-visibility $v;
              {_opt(driver, "$l", ("myth-canon-status", "cs"))}
            fetch {{ "id": $i, "title": $n, "category": $c, "visibility": $v
                     {_optf(driver, ("myth-canon-status", "cs", "canon"))} }};''')
    if args.category:
        rows = [r for r in rows if r["category"] == args.category]
    if args.visibility:
        rows = [r for r in rows if r["visibility"] == args.visibility]
    # Retired canon is out of the index by default -- that is the whole point.
    if not getattr(args, "include_retired", False):
        rows = [r for r in rows if wt.is_live(r.get("canon"))]
    else:
        for r in rows:
            r.setdefault("canon", "live")
    out({"success": True, "lore": sorted(rows, key=lambda r: (r["category"], r["title"]))})


def cmd_get_lore(args):
    with get_driver() as driver:
        l = _get_entity(driver, "myth-lore", args.id,
                        ["description", "content", "myth-lore-category",
                         "myth-lore-visibility"])
        if not l:
            fail(f"No lore entry '{args.id}'")
        subjects = _fetch(driver, f'''
            match
              $l isa myth-lore, has id "{escape_string(args.id)}";
              (lore: $l, subject: $s) isa myth-lore-about;
              $s has id $si, has name $sn;
            fetch {{ "id": $si, "name": $sn }};''')
    l["about"] = subjects
    out({"success": True, "lore": l})


def cmd_link_lore(args):
    with get_driver() as driver:
        stype = _link_lore_about(driver, args.id, args.subject)
    if not stype:
        fail(f"No linkable entity with id '{args.subject}'")
    out({"success": True, "lore": args.id, "subject": args.subject,
         "subject_type": stype})


def cmd_update_lore(args):
    with get_driver() as driver:
        if not _get_entity(driver, "myth-lore", args.id, []):
            fail(f"No lore entry '{args.id}'")
        if args.narrative is not None:
            _set_attr(driver, "myth-lore", args.id, "content", args.narrative)
        if args.summary is not None:
            _set_attr(driver, "myth-lore", args.id, "description", args.summary)
        if args.visibility is not None:
            _set_attr(driver, "myth-lore", args.id, "myth-lore-visibility", args.visibility)
    out({"success": True, "id": args.id})


# ---------------------------------------------------------------------------
# Living world: agendas, clocks, beats
#
# What the world is doing while the PCs are elsewhere. An agenda is a goal held
# by a character or faction, tracked on a progress clock; a beat is the next
# concrete thing that agenda produces if nobody interferes. `tick` advances
# world time and reports what has come due, staged against where the PCs
# actually are -- so the same beat plays as a scene or resolves off-camera
# depending only on where the party went.
# ---------------------------------------------------------------------------

AGENDA_ATTRS = ["description", "content", "myth-agenda-status",
                "myth-agenda-clock-size", "myth-agenda-clock-filled",
                "myth-agenda-priority"]
BEAT_ATTRS = ["description", "content", "myth-beat-status", "myth-beat-when",
              "myth-beat-trigger", "myth-beat-onscreen-if", "myth-time-index",
              "myth-beat-branches-json", "myth-beat-result", "myth-beat-offset"]

# Anything that can hold or be targeted by an agenda, or be cast in a beat.
AGENDA_HOLDER_TYPES = ["myth-character", "myth-faction"]
AGENDA_TARGET_TYPES = ["myth-character", "myth-faction", "myth-location"]


def _link_relation(driver, rel, role_a, type_a, id_a, role_b, candidate_types, id_b):
    """Insert a binary relation, resolving the second player's concrete type."""
    for tb in candidate_types:
        if _fetch(driver, f'''
                match $b isa {tb}, has id "{escape_string(id_b)}";
                fetch {{ "id": $b.id }};'''):
            _write(driver, f'''
                match
                  $a isa {type_a}, has id "{escape_string(id_a)}";
                  $b isa {tb}, has id "{escape_string(id_b)}";
                insert ({role_a}: $a, {role_b}: $b) isa {rel};''')
            return tb
    return None


def _agenda_record(driver, aid, holder=True):
    """One agenda as a flat dict: clock, status, priority, and its holder."""
    a = _get_entity(driver, "myth-agenda", aid, AGENDA_ATTRS)
    if not a:
        return None
    rec = {
        "id": a["id"], "title": a["name"], "goal": a.get("description"),
        "status": a.get("myth-agenda-status") or "active",
        "clock": {"filled": a.get("myth-agenda-clock-filled") or 0,
                  "size": a.get("myth-agenda-clock-size") or 0},
        "priority": a.get("myth-agenda-priority") or 3,
        "narrative": a.get("content"),
    }
    if holder:
        rows = _fetch(driver, f'''
            match
              $a isa myth-agenda, has id "{escape_string(aid)}";
              (agenda: $a, holder: $h) isa myth-agenda-holder;
              $h has id $hi, has name $hn;
            fetch {{ "id": $hi, "name": $hn }};''')
        rec["holder"] = rows[0] if rows else None
        targets = _fetch(driver, f'''
            match
              $a isa myth-agenda, has id "{escape_string(aid)}";
              (agenda: $a, target: $t) isa myth-agenda-target;
              $t has id $ti, has name $tn;
            fetch {{ "id": $ti, "name": $tn }};''')
        rec["targets"] = targets
    return rec


def _beat_record(driver, bid):
    """One beat as a flat dict, with its agenda, place and cast resolved."""
    b = _get_entity(driver, "myth-beat", bid, BEAT_ATTRS)
    if not b:
        return None
    agenda = _fetch(driver, f'''
        match
          $b isa myth-beat, has id "{escape_string(bid)}";
          (beat: $b, agenda: $a) isa myth-beat-of;
          $a has id $ai, has name $an, has myth-agenda-priority $ap,
             has myth-agenda-clock-filled $af;
        fetch {{ "id": $ai, "name": $an, "priority": $ap, "filled": $af }};''')
    place = _fetch(driver, f'''
        match
          $b isa myth-beat, has id "{escape_string(bid)}";
          (beat: $b, place: $p) isa myth-beat-at;
          $p has id $pi, has name $pn;
        fetch {{ "id": $pi, "name": $pn }};''')
    cast = _fetch(driver, f'''
        match
          $b isa myth-beat, has id "{escape_string(bid)}";
          (beat: $b, member: $m) isa myth-beat-cast;
          $m has id $mi, has name $mn;
        fetch {{ "id": $mi, "name": $mn }};''')
    ag = agenda[0] if agenda else None
    return {
        "id": b["id"], "title": b["name"], "summary": b.get("description"),
        "status": b.get("myth-beat-status") or "pending",
        "when": b.get("myth-beat-when"),
        "time_index": b.get("myth-time-index"),
        "trigger": b.get("myth-beat-trigger") or "time",
        "onscreen_if": b.get("myth-beat-onscreen-if"),
        "branches": b.get("myth-beat-branches-json"),
        "result": b.get("myth-beat-result"),
        "offset": b.get("myth-beat-offset"),
        "narrative": b.get("content"),
        "agenda": ag["id"] if ag else None,
        "agenda_title": ag["name"] if ag else None,
        "priority": ag["priority"] if ag else 3,
        "place": place[0]["id"] if place else None,
        "place_name": place[0]["name"] if place else None,
        "cast": [c["id"] for c in cast],
        "cast_names": [c["name"] for c in cast],
    }


def _campaign_beats(driver, campaign_id):
    ids = _fetch(driver, f'''
        match
          $camp isa myth-campaign, has id "{escape_string(campaign_id)}";
          (campaign: $camp, element: $b) isa myth-campaign-membership;
          $b isa myth-beat, has id $i;
        fetch {{ "id": $i }};''')
    return [_beat_record(driver, r["id"]) for r in ids]


def _campaign_agendas(driver, campaign_id):
    ids = _fetch(driver, f'''
        match
          $camp isa myth-campaign, has id "{escape_string(campaign_id)}";
          (campaign: $camp, element: $a) isa myth-campaign-membership;
          $a isa myth-agenda, has id $i;
        fetch {{ "id": $i }};''')
    return [_agenda_record(driver, r["id"]) for r in ids]


def _pc_presence(driver, campaign_id):
    """(pc ids, location ids the PCs are standing in) for beat staging.

    Only the PCs somebody is actually PLAYING count. A campaign carries four
    or five sheets of type `pc` and most of them are GM-run, and staging
    against all of them marks every beat in the world onscreen -- which is the
    same as marking none of them, and is how a whole act went by with the flag
    telling me nothing. Set it with `update-campaign --played <ids>`.
    """
    camp = _get_entity(driver, "myth-campaign", campaign_id, ["myth-played-pcs"])
    played = (camp or {}).get("myth-played-pcs")
    if isinstance(played, str):
        played = [p.strip() for p in played.split(",") if p.strip()]

    pcs = _fetch(driver, f'''
        match
          $camp isa myth-campaign, has id "{escape_string(campaign_id)}";
          (campaign: $camp, element: $c) isa myth-campaign-membership;
          $c isa myth-character, has id $i, has myth-char-type "pc",
             has myth-status "active";
        fetch {{ "id": $i }};''')
    pc_ids = [r["id"] for r in pcs]
    if played:
        pc_ids = [i for i in pc_ids if i in played]
    places = []
    for pid in pc_ids:
        rows = _fetch(driver, f'''
            match
              $c isa myth-character, has id "{escape_string(pid)}";
              (located: $c, location: $l) isa myth-presence;
              $l has id $li;
            fetch {{ "id": $li }};''')
        places.extend(r["id"] for r in rows)
    return pc_ids, places


def cmd_add_agenda(args):
    aid = generate_id("myth-agenda")
    ts = get_timestamp()
    q = f'''insert $a isa myth-agenda,
        has id "{aid}",
        has name "{escape_string(args.title)}",
        has myth-agenda-status "{escape_string(args.status)}",
        has myth-agenda-clock-size {args.clock},
        has myth-agenda-clock-filled {args.filled},
        has myth-agenda-priority {args.priority},
        has created-at {ts}'''
    if args.goal:
        q += f', has description "{escape_string(args.goal)}"'
    if args.narrative:
        q += f', has content "{escape_string(args.narrative)}"'
    q += ";"
    with get_driver() as driver:
        _write(driver, q)
        _link_to_campaign(driver, args.campaign, aid, "myth-agenda")
        holder_type = _link_relation(driver, "myth-agenda-holder", "agenda",
                                     "myth-agenda", aid, "holder",
                                     AGENDA_HOLDER_TYPES, args.holder)
        if not holder_type:
            fail(f"No character or faction with id '{args.holder}'")
        targets = []
        for tid in (args.target or "").split(","):
            tid = tid.strip()
            if tid and _link_relation(driver, "myth-agenda-target", "agenda",
                                      "myth-agenda", aid, "target",
                                      AGENDA_TARGET_TYPES, tid):
                targets.append(tid)
    out({"success": True, "id": aid, "holder": args.holder,
         "holder_type": holder_type, "targets": targets})


def cmd_list_agendas(args):
    with get_driver() as driver:
        agendas = _campaign_agendas(driver, args.campaign)
    if args.status:
        agendas = [a for a in agendas if a["status"] == args.status]
    if args.holder:
        agendas = [a for a in agendas
                   if a.get("holder") and a["holder"]["id"] == args.holder]
    agendas.sort(key=lambda a: (-a["priority"], a["title"]))
    if args.compact:
        agendas = [{"id": a["id"], "title": a["title"],
                    "holder": (a.get("holder") or {}).get("name"),
                    "clock": f'{a["clock"]["filled"]}/{a["clock"]["size"]}',
                    "status": a["status"], "priority": a["priority"]}
                   for a in agendas]
    out({"success": True, "agendas": agendas})


def cmd_get_agenda(args):
    with get_driver() as driver:
        agenda = _agenda_record(driver, args.id)
        if not agenda:
            fail(f"No agenda '{args.id}'")
        beat_ids = _fetch(driver, f'''
            match
              $a isa myth-agenda, has id "{escape_string(args.id)}";
              (beat: $b, agenda: $a) isa myth-beat-of;
              $b has id $bi;
            fetch {{ "id": $bi }};''')
        agenda["beats"] = sorted(
            [_beat_record(driver, r["id"]) for r in beat_ids],
            key=lambda b: (b["time_index"] if b["time_index"] is not None else 1 << 30))
    out({"success": True, "agenda": agenda})


def cmd_advance_agenda(args):
    with get_driver() as driver:
        agenda = _agenda_record(driver, args.id, holder=False)
        if not agenda:
            fail(f"No agenda '{args.id}'")
        filled, completed = eng.advance_clock(
            agenda["clock"]["filled"], agenda["clock"]["size"], args.by)
        _set_attr(driver, "myth-agenda", args.id,
                  "myth-agenda-clock-filled", filled, quote=False)
        if completed and args.complete_status:
            _set_attr(driver, "myth-agenda", args.id,
                      "myth-agenda-status", args.complete_status)
        # Beats gated on this agenda's clock may now be due.
        beat_ids = _fetch(driver, f'''
            match
              $a isa myth-agenda, has id "{escape_string(args.id)}";
              (beat: $b, agenda: $a) isa myth-beat-of;
              $b has id $bi;
            fetch {{ "id": $bi }};''')
        beats = [_beat_record(driver, r["id"]) for r in beat_ids]
        triggered = [b for b in beats
                     if eng.beat_is_due(b, 1 << 30, clock_filled=filled)
                     and str(b["trigger"]).lower().startswith("clock")]
        if args.note and args.campaign:
            _log_world_note(driver, args.campaign, args.note)
    out({"success": True, "id": args.id,
         "clock": {"filled": filled, "size": agenda["clock"]["size"]},
         "completed": completed, "triggered_beats": triggered})


def _log_world_note(driver, campaign_id, text):
    """A gm-note journal entry recording an off-camera world movement."""
    eid = generate_id("myth-event")
    _write(driver, f'''insert $e isa myth-game-event,
        has id "{eid}", has name "World note",
        has description "{escape_string(text)}",
        has myth-event-type "gm-note",
        has created-at {get_timestamp()};''')
    _link_to_campaign(driver, campaign_id, eid, "myth-game-event")
    return eid


def cmd_update_agenda(args):
    """Edit an agenda in place. Clocks and status have their own verbs
    (advance-agenda, set-agenda-status); this is for everything else -- what
    they want, how they pursue it, how big the clock is, how loudly they act."""
    with get_driver() as driver:
        if not _get_entity(driver, "myth-agenda", args.id, []):
            fail(f"No agenda '{args.id}'")
        if args.title is not None:
            _set_attr(driver, "myth-agenda", args.id, "name", args.title)
        if args.goal is not None:
            _set_attr(driver, "myth-agenda", args.id, "description", args.goal)
        if args.narrative is not None:
            _set_attr(driver, "myth-agenda", args.id, "content", args.narrative)
        if args.clock is not None:
            _set_attr(driver, "myth-agenda", args.id, "myth-agenda-clock-size",
                      args.clock, quote=False)
        if args.filled is not None:
            _set_attr(driver, "myth-agenda", args.id, "myth-agenda-clock-filled",
                      args.filled, quote=False)
        if args.priority is not None:
            _set_attr(driver, "myth-agenda", args.id, "myth-agenda-priority",
                      args.priority, quote=False)
    out({"success": True, "id": args.id})


def cmd_set_agenda_status(args):
    with get_driver() as driver:
        if not _get_entity(driver, "myth-agenda", args.id, []):
            fail(f"No agenda '{args.id}'")
        _set_attr(driver, "myth-agenda", args.id,
                  "myth-agenda-status", args.status)
        if args.note and args.campaign:
            _log_world_note(driver, args.campaign, args.note)
    out({"success": True, "id": args.id, "status": args.status})


def cmd_add_beat(args):
    bid = generate_id("myth-beat")
    ts = get_timestamp()
    time_index = None
    if args.when:
        try:
            time_index = eng.parse_time_key(args.when)
        except ValueError as e:
            fail(str(e))
    trigger = args.trigger or "time"
    if trigger == "time" and time_index is None:
        fail("A time-triggered beat needs --when (e.g. 'd-3/night')")
    q = f'''insert $b isa myth-beat,
        has id "{bid}",
        has name "{escape_string(args.title)}",
        has myth-beat-status "{escape_string(args.status)}",
        has myth-beat-trigger "{escape_string(trigger)}",
        has created-at {ts}'''
    if args.when:
        q += f', has myth-beat-when "{escape_string(args.when)}"'
        q += f', has myth-time-index {time_index}'
    if args.summary:
        q += f', has description "{escape_string(args.summary)}"'
    if args.onscreen_if:
        q += f', has myth-beat-onscreen-if "{escape_string(args.onscreen_if)}"'
    if args.narrative:
        q += f', has content "{escape_string(args.narrative)}"'
    if getattr(args, "branches", None):
        try:
            json.loads(args.branches)
        except ValueError as e:
            fail(f"--branches is not valid JSON: {e}")
        q += f', has myth-beat-branches-json "{escape_string(args.branches)}"'
    q += ";"
    with get_driver() as driver:
        agenda = _get_entity(driver, "myth-agenda", args.agenda, [])
        if not agenda:
            fail(f"No agenda '{args.agenda}'")
        _write(driver, q)
        _link_to_campaign(driver, args.campaign, bid, "myth-beat")
        _write(driver, f'''
            match
              $b isa myth-beat, has id "{bid}";
              $a isa myth-agenda, has id "{escape_string(args.agenda)}";
            insert (beat: $b, agenda: $a) isa myth-beat-of;''')
        if args.at:
            if not _link_relation(driver, "myth-beat-at", "beat", "myth-beat",
                                  bid, "place", ["myth-location"], args.at):
                fail(f"No location '{args.at}'")
        cast = []
        for cid in (args.cast or "").split(","):
            cid = cid.strip()
            if cid and _link_relation(driver, "myth-beat-cast", "beat", "myth-beat",
                                      bid, "member", AGENDA_HOLDER_TYPES, cid):
                cast.append(cid)
    out({"success": True, "id": bid, "when": args.when,
         "time_index": time_index, "cast": cast})


def cmd_list_beats(args):
    with get_driver() as driver:
        beats = _campaign_beats(driver, args.campaign)
        camp = _get_entity(driver, "myth-campaign", args.campaign, ["myth-time-index"])
        now = camp.get("myth-time-index") if camp else None
        clocks = {a["id"]: a["clock"]["filled"]
                  for a in _campaign_agendas(driver, args.campaign)}
    if args.pending:
        beats = [b for b in beats if b["status"] == "pending"]
    if args.at:
        beats = [b for b in beats if b["place"] == args.at]
    if args.involving:
        beats = [b for b in beats if args.involving in b["cast"]]
    if args.due:
        if now is None:
            fail("Campaign has no world clock yet -- run `tick` first")
        beats = [b for b in beats
                 if eng.beat_is_due(b, now, clocks.get(b["agenda"]))]
    beats.sort(key=lambda b: (b["time_index"] if b["time_index"] is not None else 1 << 30,
                              -b["priority"]))
    out({"success": True, "now": eng.format_time_key(now) if now is not None else None,
         "beats": beats})


def cmd_revise_beat(args):
    """Bend a planned beat to match what play has made true."""
    with get_driver() as driver:
        if not _get_entity(driver, "myth-beat", args.id, []):
            fail(f"No beat '{args.id}'")
        if args.when is not None:
            try:
                idx = eng.parse_time_key(args.when)
            except ValueError as e:
                fail(str(e))
            _set_attr(driver, "myth-beat", args.id, "myth-beat-when", args.when)
            _set_attr(driver, "myth-beat", args.id, "myth-time-index", idx, quote=False)
        if args.title is not None:
            _set_attr(driver, "myth-beat", args.id, "name", args.title)
        if args.summary is not None:
            _set_attr(driver, "myth-beat", args.id, "description", args.summary)
        if args.narrative is not None:
            _set_attr(driver, "myth-beat", args.id, "content", args.narrative)
        if args.onscreen_if is not None:
            _set_attr(driver, "myth-beat", args.id,
                      "myth-beat-onscreen-if", args.onscreen_if)
        if getattr(args, "branches", None) is not None:
            try:
                json.loads(args.branches)
            except ValueError as e:
                fail(f"--branches is not valid JSON: {e}")
            _set_attr(driver, "myth-beat", args.id,
                      "myth-beat-branches-json", args.branches)
        if args.trigger is not None:
            _set_attr(driver, "myth-beat", args.id, "myth-beat-trigger", args.trigger)
        if args.status is not None:
            _set_attr(driver, "myth-beat", args.id, "myth-beat-status", args.status)
        if args.at is not None:
            _write(driver, f'''
                match
                  $b isa myth-beat, has id "{escape_string(args.id)}";
                  $r isa myth-beat-at (beat: $b);
                delete $r;''')
            if args.at and not _link_relation(driver, "myth-beat-at", "beat",
                                              "myth-beat", args.id, "place",
                                              ["myth-location"], args.at):
                fail(f"No location '{args.at}'")
        if args.cast is not None:
            _write(driver, f'''
                match
                  $b isa myth-beat, has id "{escape_string(args.id)}";
                  $r isa myth-beat-cast (beat: $b);
                delete $r;''')
            for cid in args.cast.split(","):
                cid = cid.strip()
                if cid:
                    _link_relation(driver, "myth-beat-cast", "beat", "myth-beat",
                                   args.id, "member", AGENDA_HOLDER_TYPES, cid)
        beat = _beat_record(driver, args.id)
    out({"success": True, "beat": beat})


def cmd_fire_beat(args):
    """Resolve a beat: mark how it went and, with --log, journal it."""
    with get_driver() as driver:
        beat = _beat_record(driver, args.id)
        if not beat:
            fail(f"No beat '{args.id}'")
        _set_attr(driver, "myth-beat", args.id, "myth-beat-status", args.outcome)

        # A beat has a place and a cast, and a beat that HAPPENED happened
        # there, to them. Nothing used to consume either: firing one set a
        # status and moved nobody, so two characters sat at a ford for two
        # in-game days while the fiction ran on without them. move-character
        # existed and was manual, which is the same as not existing.
        moved = []
        if args.outcome in ("played", "narrated") and beat.get("place") and not args.no_move:
            for cid in beat["cast"]:
                if _fetch(driver, f"""
                        match $c isa myth-character, has id "{escape_string(cid)}";
                        fetch {{ "id": $c.id }};"""):
                    _place_character(driver, cid, beat["place"])
                    moved.append(cid)

        event_id = None
        if args.log:
            summary = args.summary or beat["summary"] or beat["title"]
            eid = generate_id("myth-event")
            q = (f'insert $e isa myth-game-event, has id "{eid}", '
                 f'has name "{escape_string(beat["title"])}", '
                 f'has description "{escape_string(summary)}", '
                 f'has myth-event-type "{escape_string(args.type)}", '
                 f'has created-at {get_timestamp()}')
            if args.narrative:
                q += f', has content "{escape_string(args.narrative)}"'
            if args.session is not None:
                q += f', has myth-session-number {args.session}'
            q += ";"
            _write(driver, q)
            _link_to_campaign(driver, args.campaign, eid, "myth-game-event")
            _write(driver, f'''
                match
                  $b isa myth-beat, has id "{escape_string(args.id)}";
                  $e isa myth-game-event, has id "{eid}";
                insert (beat: $b, event: $e) isa myth-beat-outcome;''')
            # Everyone in the beat's cast took part in the event it became.
            for cid in beat["cast"]:
                for ptype in AGENDA_HOLDER_TYPES:
                    if _fetch(driver, f'''
                            match $p isa {ptype}, has id "{escape_string(cid)}";
                            fetch {{ "id": $p.id }};'''):
                        _write(driver, f'''
                            match
                              $e isa myth-game-event, has id "{eid}";
                              $p isa {ptype}, has id "{escape_string(cid)}";
                            insert (event: $e, participant: $p) isa myth-event-involvement;''')
                        break
            event_id = eid
        # The beat is what makes its facts true -- or what makes them
        # impossible. Either way its futures stop being pending here.
        beat_facts = _fetch(driver, f'''
            match
              $b isa myth-beat, has id "{escape_string(args.id)}";
              (fact: $f, origin: $b) isa myth-fact-from;
              $f has id $fi, has myth-fact-status $fs;
            fetch {{ "id": $fi, "status": $fs }};''')
        established_now, retired_now = [], []
        if not args.no_facts:
            camp = _get_entity(driver, "myth-campaign", args.campaign,
                               ["myth-time-index"]) if args.campaign else None
            now = camp.get("myth-time-index") if camp else None
            for bf in beat_facts:
                if bf["status"] != "not-yet-true":
                    continue
                if args.outcome in ("played", "narrated"):
                    _set_attr(driver, "myth-fact", bf["id"],
                              "myth-fact-status", "established")
                    if now is not None:
                        _set_attr(driver, "myth-fact", bf["id"],
                                  "myth-time-index", now, quote=False)
                    established_now.append(bf["id"])
                else:
                    _supersede_fact(driver, bf["id"])
                    retired_now.append(bf["id"])
            # whoever was there to see it now knows it
            for wid in (args.witnesses or "").split(","):
                wid = wid.strip()
                if not wid or not established_now:
                    continue
                for kt in KNOWER_TYPES:
                    if _fetch(driver, f'''
                            match $k isa {kt}, has id "{escape_string(wid)}";
                            fetch {{ "id": $k.id }};'''):
                        for fid in established_now:
                            q = (f'match $k isa {kt}, has id "{escape_string(wid)}"; '
                                 f'$f isa myth-fact, has id "{escape_string(fid)}"; '
                                 f'insert $r isa myth-knows (knower: $k, fact: $f), '
                                 f'has myth-knowledge-certainty "knows", '
                                 f'has myth-knowledge-source "witnessed"')
                            if now is not None:
                                q += f", has myth-knowledge-since {now}"
                            _write(driver, q + ";")
                        break

        clock = None
        if args.advance and beat["agenda"]:
            agenda = _agenda_record(driver, beat["agenda"], holder=False)
            filled, completed = eng.advance_clock(agenda["clock"]["filled"],
                                                  agenda["clock"]["size"], args.advance)
            _set_attr(driver, "myth-agenda", beat["agenda"],
                      "myth-agenda-clock-filled", filled, quote=False)
            clock = {"agenda": beat["agenda"], "filled": filled,
                     "size": agenda["clock"]["size"], "completed": completed}
        # A pivot's declared branch is applied BEFORE the cascade, so the
        # futures it opens and closes are part of what the cascade then
        # reconciles rather than something settled behind its back.
        branch = None
        if getattr(args, "branch", None):
            branch = _apply_branch(driver, args.campaign, args.id, args.branch)
        cascade = _cascade(driver, args.campaign,
                           established=established_now) if args.campaign else {}
    out({"success": True, "id": args.id, "outcome": args.outcome,
         "moved_to_place": moved, "place": beat.get("place_name"),
         "event": event_id, "clock": clock, "branch": branch,
         "facts_established": established_now, "facts_retired": retired_now,
         "cascade": cascade})


def _apply_branch(driver, campaign, beat_id, branch_name):
    """Apply a pivot beat's declared branch to the rest of the thread.

    A pivot is a beat whose possible results were written down in advance --
    what each one establishes, which futures it opens, and which it closes.
    Declaring them beforehand is what keeps a branching timeline honest: the
    consequences were fixed while nobody knew which way the dice would fall,
    so they cannot be quietly reshaped afterwards to suit the result.
    """
    rec = _get_entity(driver, "myth-beat", beat_id, ["myth-beat-branches-json"])
    raw = (rec or {}).get("myth-beat-branches-json")
    if not raw:
        fail(f"Beat '{beat_id}' declares no branches")
    try:
        branches = json.loads(raw)
    except ValueError:
        fail(f"Beat '{beat_id}' has unreadable branches")
    if branch_name not in branches:
        fail(f"No branch '{branch_name}' on {beat_id}. Declared: "
             + ", ".join(sorted(branches)))

    branch = branches[branch_name] or {}
    applied = {"branch": branch_name, "activated": [], "cancelled": [],
               "established": [], "advanced": []}

    for bid in branch.get("activates", []):
        _set_attr(driver, "myth-beat", bid, "myth-beat-status", "pending")
        applied["activated"].append(bid)
    for bid in branch.get("cancels", []):
        _set_attr(driver, "myth-beat", bid, "myth-beat-status", "cancelled")
        applied["cancelled"].append(bid)
    for fid in branch.get("establishes", []):
        rec = _fact_record(driver, fid)
        if rec and rec["status"] == "not-yet-true":
            _set_attr(driver, "myth-fact", fid, "myth-fact-status", "established")
            applied["established"].append(fid)
    for spec in branch.get("advances", []):
        aid, _, by = str(spec).partition(":")
        try:
            n = int(by or 1)
        except ValueError:
            n = 1
        cur = _get_entity(driver, "myth-agenda", aid, ["myth-agenda-clock-filled"])
        if cur is not None:
            filled = (cur.get("myth-agenda-clock-filled") or 0) + n
            _set_attr(driver, "myth-agenda", aid, "myth-agenda-clock-filled",
                      filled, quote=False)
            applied["advanced"].append({"agenda": aid, "to": filled})
    for aid in branch.get("thwarts", []):
        _set_attr(driver, "myth-agenda", aid, "myth-agenda-status", "thwarted")
        applied["advanced"].append({"agenda": aid, "to": "thwarted"})

    _set_attr(driver, "myth-beat", beat_id, "myth-beat-result", branch_name)
    return applied


def cmd_timeline(args):
    """Where the projection expects everybody to be, watch by watch.

    A beat already carries a time, a place and a cast, so the placement of the
    whole cast over the whole timeline is derivable rather than something that
    needs storing twice. Characters with no beat in a given watch carry forward
    from where they were last put.

    Pivots are marked. They are the watches where the thread can still go more
    than one way, which is the only part of a projection worth a GM's attention.
    """
    with get_driver() as driver:
        camp = _get_entity(driver, "myth-campaign", args.campaign, ["myth-time-index"])
        if not camp:
            fail(f"No campaign '{args.campaign}'")
        now = camp.get("myth-time-index")
        beats = _campaign_beats(driver, args.campaign)
        agendas = {a["id"]: a for a in _campaign_agendas(driver, args.campaign)}
        _, pc_places = _pc_presence(driver, args.campaign)

    live = [b for b in beats
            if b["status"] in ("pending", "played", "narrated")
            and b.get("time_index") is not None]
    if not args.all and now is not None:
        live = [b for b in live if b["time_index"] >= now]
    live.sort(key=lambda b: b["time_index"])

    watches = {}
    for b in live:
        w = watches.setdefault(b["time_index"], {"when": b["when"], "beats": []})
        branches = []
        if b.get("branches"):
            try:
                branches = sorted(json.loads(b["branches"]))
            except ValueError:
                branches = []
        w["beats"].append({
            "id": b["id"], "title": b["title"], "status": b["status"],
            "place": b.get("place_name"), "cast": b.get("cast_names") or [],
            "agenda": (agendas.get(b["agenda"]) or {}).get("title"),
            "holder": ((agendas.get(b["agenda"]) or {}).get("holder") or {}).get("name"),
            "pivot": bool(branches), "branches": branches,
            "result": b.get("result"),
        })

    # carry each named person forward from the last place a beat put them
    placement, rows = {}, []
    for idx in sorted(watches):
        for b in watches[idx]["beats"]:
            for who in b["cast"]:
                if b["place"]:
                    placement[who] = b["place"]
        rows.append({"time_index": idx, "when": watches[idx]["when"],
                     "beats": watches[idx]["beats"],
                     "placement": dict(sorted(placement.items()))})

    out({"success": True,
         "now": eng.format_time_key(now) if now is not None else None,
         "pc_locations": pc_places,
         "watches": rows,
         "pivots": [{"when": r["when"], "id": b["id"], "title": b["title"],
                     "branches": b["branches"], "result": b["result"]}
                    for r in rows for b in r["beats"] if b["pivot"]]})


ARC_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


def _read_arc(path):
    """Parse an arc document: YAML front matter over prose.

    The prose is the point -- an arc is a story and has to read like one. The
    front matter is the slice of it the machine has to act on, so that `tick`
    has times, places and casts to stage against. One file, rewritten in one
    pass; the beats in the graph are a projection of it and never the source.
    """
    try:
        import yaml
    except ImportError:
        fail("sync-arc needs pyyaml (uv add pyyaml, or run with --with pyyaml)")
    text = pathlib.Path(path).read_text()
    m = ARC_FRONTMATTER.match(text)
    if not m:
        fail(f"{path} has no YAML front matter")
    doc = yaml.safe_load(m.group(1)) or {}
    if "thread" not in doc:
        fail(f"{path} front matter has no 'thread:' list")
    return doc, text, m


def cmd_sync_arc(args):
    """Reconcile the campaign's beats to an arc document.

    Beats present in the document are created or updated; beats the graph holds
    that the document has dropped are cancelled rather than deleted, because
    something may already point at them. Anything already played or narrated is
    left alone -- the past is not the arc's to rewrite.

    Every entry gets its resolved beat id written back into the file, so the
    next sync matches on identity rather than on a title somebody has since
    reworded.
    """
    doc, text, m = _read_arc(args.file)
    entries = doc["thread"] or []
    campaign = args.campaign or doc.get("campaign")
    if not campaign:
        fail("no --campaign, and the document's front matter does not name one")

    plan = {"created": [], "updated": [], "unchanged": [], "cancelled": [],
            "skipped_played": []}

    with get_driver() as driver:
        existing = {b["id"]: b for b in _campaign_beats(driver, campaign)}
        in_doc = set()

        for e in entries:
            title = e.get("title")
            if not title:
                fail("every thread entry needs a title")
            bid = e.get("id")
            if bid and bid in existing:
                in_doc.add(bid)
                cur = existing[bid]
                if cur["status"] in ("played", "narrated"):
                    plan["skipped_played"].append({"id": bid, "title": title})
                    continue
                changes = {}
                if e.get("when") and e["when"] != cur.get("when"):
                    changes["when"] = e["when"]
                if (e.get("summary") or "") != (cur.get("summary") or ""):
                    changes["summary"] = e.get("summary")
                want_status = e.get("status", "pending")
                if want_status != cur.get("status"):
                    changes["status"] = want_status
                if not changes:
                    plan["unchanged"].append({"id": bid, "title": title})
                    continue
                if not args.dry_run:
                    if "when" in changes:
                        try:
                            idx = eng.parse_time_key(changes["when"])
                        except ValueError as exc:
                            fail(str(exc))
                        _set_attr(driver, "myth-beat", bid, "myth-beat-when", changes["when"])
                        _set_attr(driver, "myth-beat", bid, "myth-time-index", idx, quote=False)
                    if "summary" in changes and changes["summary"] is not None:
                        _set_attr(driver, "myth-beat", bid, "description", changes["summary"])
                    if "status" in changes:
                        _set_attr(driver, "myth-beat", bid, "myth-beat-status", changes["status"])
                plan["updated"].append({"id": bid, "title": title,
                                        "changed": sorted(changes)})
                continue

            # not in the graph yet
            if args.dry_run:
                plan["created"].append({"id": "(new)", "title": title,
                                        "when": e.get("when")})
                continue
            bid = generate_id("myth-beat")
            ts = get_timestamp()
            try:
                idx = eng.parse_time_key(e["when"])
            except (KeyError, ValueError) as exc:
                fail(f"{title}: {exc}")
            q = (f'insert $b isa myth-beat, has id "{bid}", '
                 f'has name "{escape_string(title)}", '
                 f'has myth-beat-status "{escape_string(e.get("status", "pending"))}", '
                 f'has myth-beat-trigger "time", '
                 f'has myth-beat-when "{escape_string(e["when"])}", '
                 f'has myth-time-index {idx}, has created-at {ts}')
            if e.get("summary"):
                q += f', has description "{escape_string(e["summary"])}"'
            if e.get("onscreen_if"):
                q += f', has myth-beat-onscreen-if "{escape_string(e["onscreen_if"])}"'
            if e.get("branches"):
                q += (', has myth-beat-branches-json '
                      f'"{escape_string(json.dumps(e["branches"]))}"')
            q += ";"
            _write(driver, q)
            _link_to_campaign(driver, campaign, bid, "myth-beat")
            if e.get("agenda"):
                _link_relation(driver, "myth-beat-of", "beat", "myth-beat", bid,
                               "agenda", ["myth-agenda"], e["agenda"])
            if e.get("at"):
                _link_relation(driver, "myth-beat-at", "beat", "myth-beat", bid,
                               "place", ["myth-location"], e["at"])
            for cid in (e.get("cast") or []):
                _link_relation(driver, "myth-beat-cast", "beat", "myth-beat", bid,
                               "member", AGENDA_HOLDER_TYPES, cid)
            e["id"] = bid
            in_doc.add(bid)
            plan["created"].append({"id": bid, "title": title, "when": e.get("when")})

        # in the graph, dropped from the document
        for bid, b in existing.items():
            if bid in in_doc or b["status"] != "pending":
                continue
            plan["cancelled"].append({"id": bid, "title": b["title"]})
            if not args.dry_run:
                _set_attr(driver, "myth-beat", bid, "myth-beat-status", "cancelled")

    if not args.dry_run:
        # write the resolved ids back, so the next sync matches on identity
        import yaml
        head = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True,
                              default_flow_style=False, width=100)
        pathlib.Path(args.file).write_text(f"---\n{head}---\n" + text[m.end():])

    plan["totals"] = {k: len(v) for k, v in plan.items() if isinstance(v, list)}
    out({"success": True, "file": args.file, "dry_run": args.dry_run, **plan})


def cmd_forecast(args):
    """The canonical thread: what happens if nobody interferes.

    Every pending beat on a live agenda, in time order, ending in whatever the
    world arrives at on its own. This is the campaign's default future -- the
    version where the party does nothing and the people with plans carry them
    out.

    It exists to make the living world cheap to run. Simulating twenty agendas
    every watch is how a session turns into administration; authoring the
    default once and then playing only the DEVIATIONS from it costs almost
    nothing per scene. The forecast is what you deviate from.

    It is emphatically NOT a plot. A beat is an attempt, and attempts are
    rolled. `revise-beat` and `cascade` exist precisely so this changes the
    moment play makes it stale -- a forecast that survives contact with the
    players unchanged was never a forecast, it was a rail.

    `silent` lists live agendas with nothing scheduled. Those are the holes in
    the thread: somebody wants something and the world has no idea what they
    are going to do about it, which is how a character stops existing without
    anybody noticing.
    """
    with get_driver() as driver:
        camp = _get_entity(driver, "myth-campaign", args.campaign,
                           ["myth-time-index", "myth-game-date"])
        if not camp:
            fail(f"No campaign '{args.campaign}'")
        now = camp.get("myth-time-index")
        arc = _campaign_arc(driver, args.campaign, now)
        agendas = _campaign_agendas(driver, args.campaign)
        beats = _campaign_beats(driver, args.campaign)
        pc_ids, pc_places = _pc_presence(driver, args.campaign)
        templates = _templates_near(driver, args.campaign)

    live = {a["id"]: a for a in agendas if a["status"] in ("active", "pending")}
    pending = [b for b in beats
               if b["status"] == "pending"
               and (b["agenda"] is None or b["agenda"] in live)]
    if not args.all and now is not None:
        pending = [b for b in pending
                   if b.get("time_index") is None or b["time_index"] >= now]
    pending.sort(key=lambda b: (b.get("time_index") is None,
                                b.get("time_index") or 0,
                                -(b.get("priority") or 0)))

    thread = []
    for b in pending:
        agenda = live.get(b["agenda"]) or {}
        thread.append({
            "when": b.get("when"), "time_index": b.get("time_index"),
            "id": b["id"], "title": b["title"],
            "agenda": agenda.get("title"),
            "holder": (agenda.get("holder") or {}).get("name"),
            "place": b.get("place_name"),
            "cast": b.get("cast_names"),
            "staging": eng.beat_staging(b, pc_places, pc_ids),
            "summary": b.get("summary"),
        })

    scheduled = {b["agenda"] for b in beats if b["status"] == "pending"}
    silent = [{"id": a["id"], "title": a["title"],
               "holder": (a.get("holder") or {}).get("name"),
               "clock": a.get("clock"), "goal": a.get("goal")}
              for a in agendas
              if a["id"] in live and a["id"] not in scheduled]

    out({"success": True,
         "now": eng.format_time_key(now) if now is not None else None,
         "time_index": now,
         "horizon": thread[-1]["when"] if thread else None,
         "beats": len(thread),
         "arc": arc,
         "thread": thread,
         "silent_agendas": silent,
         "silent_count": len(silent),
         "templates": templates})


def cmd_tick(args):
    """Advance world time and report what has come due, staged against the PCs.

    This is the GM's between-scenes move: the world does not wait for the
    party. Every beat whose trigger has been met comes back flagged `onscreen`
    (the PCs are there to witness or interrupt it) or `offscreen` (it happens
    regardless, and becomes something they may discover later).
    """
    with get_driver() as driver:
        camp = _get_entity(driver, "myth-campaign", args.campaign,
                           ["myth-time-index", "myth-game-date"])
        if not camp:
            fail(f"No campaign '{args.campaign}'")
        was = camp.get("myth-time-index")
        try:
            now = eng.parse_time_key(args.to)
        except ValueError as e:
            fail(str(e))
        if was is not None and now < was and not args.rewind:
            fail(f"Refusing to move the clock backwards "
                 f"({eng.format_time_key(was)} -> {args.to}); pass --rewind to force")
        _set_attr(driver, "myth-campaign", args.campaign,
                  "myth-time-index", now, quote=False)
        if args.set_date:
            _set_attr(driver, "myth-campaign", args.campaign,
                      "myth-game-date", args.set_date)

        agendas = _campaign_agendas(driver, args.campaign)

        # Re-settle the world before reading it: wake knowledge-gated agendas,
        # cancel beats whose agenda has died, retire futures that cannot happen.
        settle = _cascade(driver, args.campaign)
        activated = settle["activated_agendas"]
        if (settle["activated_agendas"] or settle["cancelled_beats"]
                or settle["retired_facts"] or settle["started_templates"]
                or settle["spent_templates"]):
            agendas = _campaign_agendas(driver, args.campaign)

        clocks = {a["id"]: a["clock"]["filled"] for a in agendas}
        active = {a["id"] for a in agendas
                  if a["status"] in ("active", "pending")}
        beats = [b for b in _campaign_beats(driver, args.campaign)
                 if b["agenda"] is None or b["agenda"] in active]
        due = eng.due_beats(beats, now, clocks)
        pc_ids, pc_places = _pc_presence(driver, args.campaign)
        for b in due:
            b["staging"] = eng.beat_staging(b, pc_places, pc_ids)

        # An active agenda with nothing scheduled is indistinguishable from one
        # being pursued, so a character can quietly stop existing while their
        # agenda still reads "active". That is exactly how a GM-run PC went
        # eight watches without acting. Report them; do not guess for them.
        scheduled = {b["agenda"] for b in _campaign_beats(driver, args.campaign)
                     if b["status"] == "pending"}
        silent = [{"id": a["id"], "title": a["title"],
                   "holder": (a.get("holder") or {}).get("name"),
                   "clock": a.get("clock")}
                  for a in agendas
                  if a["id"] in active and a["id"] not in scheduled]

    with get_driver() as driver:
        arc = _campaign_arc(driver, args.campaign, now)

    out({"success": True,
         "from": eng.format_time_key(was) if was is not None else None,
         "now": args.to, "time_index": now,
         "activated_agendas": activated,
         "started_templates": settle["started_templates"],
         "spent_templates": settle["spent_templates"],
         "unreachable_templates": settle["unreachable_templates"],
         "cancelled_beats": settle["cancelled_beats"],
         "retired_facts": settle["retired_facts"],
         "pc_locations": pc_places,
         "arc": arc,
         "due_beats": due,
         "onscreen": [b["id"] for b in due if b["staging"] == "onscreen"],
         "offscreen": [b["id"] for b in due if b["staging"] == "offscreen"],
         "silent_agendas": silent})


# ---------------------------------------------------------------------------
# Epistemics: facts, knowledge, and reconciliation
#
# Situational truth lives in ONE place -- the fact graph -- and what a character
# knows is a projection of it (myth-knows edges), never a separate store. That
# is what makes per-character knowledge reconcilable: two views cannot disagree
# when there is only one source and everything else is a query into it.
#
# Character prose describes CHARACTER. Facts carry SITUATION.
# ---------------------------------------------------------------------------

FACT_ATTRS = ["description", "content", "myth-fact-status", "myth-fact-truth",
              "myth-time-index"]
FACT_SUBJECT_TYPES = ["myth-character", "myth-location", "myth-faction",
                      "myth-agenda", "myth-beat"]
KNOWER_TYPES = ["myth-character", "myth-faction"]
FACT_ORIGIN_TYPES = ["myth-beat", "myth-game-event"]


def _fact_record(driver, fid):
    f = _get_entity(driver, "myth-fact", fid, FACT_ATTRS)
    if not f:
        return None
    about = _fetch(driver, f'''
        match
          $f isa myth-fact, has id "{escape_string(fid)}";
          (fact: $f, subject: $s) isa myth-fact-about;
          $s has id $si, has name $sn;
        fetch {{ "id": $si, "name": $sn }};''')
    origin = _fetch(driver, f'''
        match
          $f isa myth-fact, has id "{escape_string(fid)}";
          (fact: $f, origin: $o) isa myth-fact-from;
          $o has id $oi, has name $on;
        fetch {{ "id": $oi, "name": $on }};''')
    return {
        "id": f["id"], "title": f["name"], "statement": f.get("description"),
        "status": f.get("myth-fact-status") or "established",
        "truth": f.get("myth-fact-truth") or "true",
        "time_index": f.get("myth-time-index"),
        "when": (eng.format_time_key(f["myth-time-index"])
                 if f.get("myth-time-index") is not None else None),
        "narrative": f.get("content"),
        "about": [a["id"] for a in about], "about_names": [a["name"] for a in about],
        "from": origin[0]["id"] if origin else None,
        "from_name": origin[0]["name"] if origin else None,
    }


def _campaign_facts(driver, campaign_id):
    rows = _fetch(driver, f'''
        match
          $camp isa myth-campaign, has id "{escape_string(campaign_id)}";
          (campaign: $camp, element: $f) isa myth-campaign-membership;
          $f isa myth-fact, has id $i;
        fetch {{ "id": $i }};''')
    return [_fact_record(driver, r["id"]) for r in rows]


def _knowledge_edges(driver, campaign_id):
    """Every (knower, fact) edge in the campaign, with how and when."""
    return _fetch(driver, f'''
        match
          $camp isa myth-campaign, has id "{escape_string(campaign_id)}";
          (campaign: $camp, element: $f) isa myth-campaign-membership;
          $f isa myth-fact, has id $fi;
          $r isa myth-knows (knower: $k, fact: $f);
          $k has id $ki, has name $kn;
          $r has myth-knowledge-certainty $c;
        fetch {{
          "knower": $ki, "knower_name": $kn, "fact": $fi, "certainty": $c,
          "source": [ $r.myth-knowledge-source ],
          "since": [ $r.myth-knowledge-since ]
        }};''')


def _flatten_edges(rows):
    """The fetch above returns list-valued optional attributes; flatten them."""
    out = []
    for r in rows:
        e = dict(r)
        for k in ("source", "since"):
            v = e.get(k)
            e[k] = (v[0] if isinstance(v, list) and v else (None if isinstance(v, list) else v))
        out.append(e)
    return out


def _agenda_requirements(driver, campaign_id):
    return _fetch(driver, f'''
        match
          $camp isa myth-campaign, has id "{escape_string(campaign_id)}";
          (campaign: $camp, element: $a) isa myth-campaign-membership;
          $a isa myth-agenda, has id $ai;
          (agenda: $a, fact: $f) isa myth-agenda-requires;
          $f has id $fi;
        fetch {{ "agenda": $ai, "fact": $fi }};''')


def cmd_add_fact(args):
    fid = generate_id("myth-fact")
    ts = get_timestamp()
    time_index = None
    if args.when:
        try:
            time_index = eng.parse_time_key(args.when)
        except ValueError as e:
            fail(str(e))
    if args.status == "established" and time_index is None:
        fail("An established fact needs --when (when it became true)")
    q = f'''insert $f isa myth-fact,
        has id "{fid}",
        has name "{escape_string(args.title or args.statement[:60])}",
        has description "{escape_string(args.statement)}",
        has myth-fact-status "{escape_string(args.status)}",
        has myth-fact-truth "{escape_string(args.truth)}",
        has created-at {ts}'''
    if time_index is not None:
        q += f", has myth-time-index {time_index}"
    if args.narrative:
        q += f', has content "{escape_string(args.narrative)}"'
    q += ";"
    with get_driver() as driver:
        _write(driver, q)
        _link_to_campaign(driver, args.campaign, fid, "myth-fact")
        about = []
        for sid in (args.about or "").split(","):
            sid = sid.strip()
            if sid and _link_relation(driver, "myth-fact-about", "fact", "myth-fact",
                                      fid, "subject", FACT_SUBJECT_TYPES, sid):
                about.append(sid)
        origin = None
        if args.origin:
            origin = _link_relation(driver, "myth-fact-from", "fact", "myth-fact",
                                    fid, "origin", FACT_ORIGIN_TYPES, args.origin)
            if not origin:
                fail(f"No beat or event with id '{args.origin}'")
        learned = _ids(getattr(args, "learned_by", None))
        if learned and args.status != "established":
            fail("--learned-by needs --status established: nobody can know a "
                 "fact that has not happened yet")
        for kid in learned:
            _write_knowledge(driver, kid, fid, args.certainty, args.source, time_index)
    out({"success": True, "id": fid, "status": args.status, "truth": args.truth,
         "when": args.when, "about": about, "from": args.origin,
         "learned_by": learned})


def cmd_list_facts(args):
    with get_driver() as driver:
        facts = _campaign_facts(driver, args.campaign)
        edges = _flatten_edges(_knowledge_edges(driver, args.campaign))
    if args.status:
        facts = [f for f in facts if f["status"] == args.status]
    if args.truth:
        facts = [f for f in facts if f["truth"] == args.truth]
    if args.about:
        facts = [f for f in facts if args.about in f["about"]]
    if args.known_by:
        known = {e["fact"] for e in edges if e["knower"] == args.known_by}
        facts = [f for f in facts if f["id"] in known]
    knowers = {}
    for e in edges:
        knowers.setdefault(e["fact"], []).append(e["knower_name"])
    for f in facts:
        f["known_by"] = sorted(knowers.get(f["id"], []))
    facts.sort(key=lambda f: (f["time_index"] if f["time_index"] is not None else 1 << 30))
    out({"success": True, "facts": facts})


def cmd_get_fact(args):
    with get_driver() as driver:
        f = _fact_record(driver, args.id)
        if not f:
            fail(f"No fact '{args.id}'")
        edges = _flatten_edges(_knowledge_edges(driver, args.campaign)) if args.campaign else []
        f["known_by"] = [e for e in edges if e["fact"] == args.id]
    out({"success": True, "fact": f})


def cmd_establish_fact(args):
    """Flip a fact from not-yet-true to established at a point in world time."""
    with get_driver() as driver:
        f = _fact_record(driver, args.id)
        if not f:
            fail(f"No fact '{args.id}'")
        try:
            idx = eng.parse_time_key(args.when)
        except ValueError as e:
            fail(str(e))
        _set_attr(driver, "myth-fact", args.id, "myth-fact-status", "established")
        _set_attr(driver, "myth-fact", args.id, "myth-time-index", idx, quote=False)
        if args.truth:
            _set_attr(driver, "myth-fact", args.id, "myth-fact-truth", args.truth)
        # A fact landing can change what people are trying to do, which can
        # cancel futures that were only ever going to happen because of them.
        report = _cascade(driver, args.campaign, established=[args.id]) if args.campaign else {}
    out({"success": True, "id": args.id, "status": "established", "when": args.when,
         "cascade": report})


def _consequences(driver, campaign_id):
    return _fetch(driver, f'''
        match
          $camp isa myth-campaign, has id "{escape_string(campaign_id)}";
          (campaign: $camp, element: $a) isa myth-campaign-membership;
          $a isa myth-agenda, has id $ai;
          $r isa myth-consequence (fact: $f, agenda: $a);
          $f has id $fi;
          $r has myth-consequence-effect $e;
        fetch {{ "fact": $fi, "agenda": $ai, "effect": $e,
                 "amount": [ $r.myth-consequence-amount ] }};''')


def _supersede_fact(driver, fid, by=None):
    """Retire a future that can no longer happen, keeping the trail."""
    _set_attr(driver, "myth-fact", fid, "myth-fact-status", "superseded")
    if by:
        _write(driver, f'''
            match
              $new isa myth-fact, has id "{escape_string(by)}";
              $old isa myth-fact, has id "{escape_string(fid)}";
            insert (superseding: $new, superseded: $old) isa myth-fact-supersedes;''')


def _cascade(driver, campaign_id, established=()):
    """Propagate an event through intentions and the futures they promised.

        fact established
          -> consequences change agendas      (thwart/abandon/stall/advance)
          -> dead agendas cancel their beats  (the future is rewritten)
          -> those beats' futures are retired (no orphaned not-yet-true facts)
          -> knowledge-gated agendas activate
          -> and any agenda that just died cancels its beats too

    Everything except the consequence step is convergent, so this is safe to
    run on every tick. Consequences fire only for facts named in `established`
    -- the moment of transition -- because stall/advance are not idempotent.
    """
    report = {"agenda_changes": [], "cancelled_beats": [], "retired_facts": [],
              "activated_agendas": []}

    agendas = _campaign_agendas(driver, campaign_id)
    flat = [{"id": a["id"], "title": a["title"], "status": a["status"],
             "clock": dict(a["clock"]), "priority": a["priority"],
             "holder": (a.get("holder") or {}).get("id")} for a in agendas]

    if established:
        cons = []
        for c in _consequences(driver, campaign_id):
            amount = c.get("amount")
            cons.append({"fact": c["fact"], "agenda": c["agenda"],
                         "effect": c["effect"],
                         "amount": (amount[0] if isinstance(amount, list) and amount
                                    else amount)})
        for ch in eng.apply_consequences(established, cons, flat):
            if ch["to_status"] != ch["from_status"]:
                _set_attr(driver, "myth-agenda", ch["agenda"],
                          "myth-agenda-status", ch["to_status"])
            if ch["clock_to"] != ch["clock_from"]:
                _set_attr(driver, "myth-agenda", ch["agenda"],
                          "myth-agenda-clock-filled", ch["clock_to"], quote=False)
            report["agenda_changes"].append(ch)

    # adventure templates: start what is due, spend what has finished
    camp = _get_entity(driver, "myth-campaign", campaign_id, ["myth-time-index"])
    report.update(_template_settle(driver, campaign_id, (camp or {}).get("myth-time-index")))
    if report["started_templates"] or report["spent_templates"]:
        flat = [{"id": a["id"], "title": a["title"], "status": a["status"],
                 "clock": dict(a["clock"]), "priority": a["priority"],
                 "holder": (a.get("holder") or {}).get("id")}
                for a in _campaign_agendas(driver, campaign_id)]

    # knowledge-gated activations (idempotent). An agenda belonging to a
    # template that has not started sleeps until the template does.
    asleep = {aid for t in _campaign_templates(driver, campaign_id)
              if t["status"] == "waiting" for aid in t["agendas"]}
    edges = _flatten_edges(_knowledge_edges(driver, campaign_id))
    reqs = _agenda_requirements(driver, campaign_id)
    for a in eng.agendas_to_activate([f for f in flat if f["id"] not in asleep], reqs, edges):
        _set_attr(driver, "myth-agenda", a["id"], "myth-agenda-status", "active")
        for f in flat:
            if f["id"] == a["id"]:
                f["status"] = "active"
        report["activated_agendas"].append({"id": a["id"], "title": a["title"]})

    # dead agendas cancel the beats they were going to produce
    beats = _campaign_beats(driver, campaign_id)
    for b in eng.beats_to_cancel(flat, beats):
        _set_attr(driver, "myth-beat", b["id"], "myth-beat-status", "cancelled")
        b["status"] = "cancelled"
        report["cancelled_beats"].append({"id": b["id"], "title": b["title"]})

    # and futures no live beat will ever make true are retired
    facts = _campaign_facts(driver, campaign_id)
    for f in eng.orphaned_futures(facts, beats):
        _supersede_fact(driver, f["id"])
        report["retired_facts"].append({"id": f["id"], "statement": f["statement"]})
    return report


def cmd_add_consequence(args):
    """Say what an established fact does to somebody's intentions."""
    with get_driver() as driver:
        if not _get_entity(driver, "myth-fact", args.fact, []):
            fail(f"No fact '{args.fact}'")
        if not _get_entity(driver, "myth-agenda", args.agenda, []):
            fail(f"No agenda '{args.agenda}'")
        q = (f'match $f isa myth-fact, has id "{escape_string(args.fact)}"; '
             f'$a isa myth-agenda, has id "{escape_string(args.agenda)}"; '
             f'insert $r isa myth-consequence (fact: $f, agenda: $a), '
             f'has myth-consequence-effect "{escape_string(args.effect)}"')
        if args.amount is not None:
            q += f", has myth-consequence-amount {args.amount}"
        q += ";"
        _write(driver, q)
    out({"success": True, "fact": args.fact, "agenda": args.agenda,
         "effect": args.effect, "amount": args.amount})


def cmd_supersede_fact(args):
    with get_driver() as driver:
        if not _fact_record(driver, args.id):
            fail(f"No fact '{args.id}'")
        if args.by and not _fact_record(driver, args.by):
            fail(f"No fact '{args.by}'")
        _supersede_fact(driver, args.id, args.by)
        report = _cascade(driver, args.campaign) if args.campaign else {}
    out({"success": True, "id": args.id, "superseded_by": args.by,
         "cascade": report})


def cmd_cascade(args):
    """Re-settle the world: cancel dead futures, wake what should be awake."""
    with get_driver() as driver:
        report = _cascade(driver, args.campaign)
    out({"success": True, **report})


def cmd_revise_fact(args):
    """Correct a fact's wording, truth or subjects.

    A proposition must never assert who knows it -- ignorance lives in the
    myth-knows edges. Restating a fact keeps its id, so agenda gates and
    knowledge edges pointing at it stay valid.
    """
    with get_driver() as driver:
        if not _get_entity(driver, "myth-fact", args.id, []):
            fail(f"No fact '{args.id}'")
        if args.statement is not None:
            _set_attr(driver, "myth-fact", args.id, "description", args.statement)
        if args.title is not None:
            _set_attr(driver, "myth-fact", args.id, "name", args.title)
        if args.truth is not None:
            _set_attr(driver, "myth-fact", args.id, "myth-fact-truth", args.truth)
        if args.status is not None:
            _set_attr(driver, "myth-fact", args.id, "myth-fact-status", args.status)
        if args.narrative is not None:
            _set_attr(driver, "myth-fact", args.id, "content", args.narrative)
        if args.about is not None:
            _write(driver, f'''
                match
                  $f isa myth-fact, has id "{escape_string(args.id)}";
                  $r isa myth-fact-about (fact: $f);
                delete $r;''')
            for sid in args.about.split(","):
                sid = sid.strip()
                if sid:
                    _link_relation(driver, "myth-fact-about", "fact", "myth-fact",
                                   args.id, "subject", FACT_SUBJECT_TYPES, sid)
        fact = _fact_record(driver, args.id)
    out({"success": True, "fact": fact})


def _write_knowledge(driver, knower_id, fact_id, certainty, source, since):
    """One edge per (knower, fact) -- replace rather than duplicate."""
    ktype = None
    for kt in KNOWER_TYPES:
        if _fetch(driver, 'match $k isa %s, has id "%s"; fetch { "id": $k.id };'
                  % (kt, escape_string(knower_id))):
            ktype = kt
            break
    if not ktype:
        fail("No character or faction with id '%s'" % knower_id)
    _write(driver, '''
        match
          $k isa %s, has id "%s";
          $f isa myth-fact, has id "%s";
          $r isa myth-knows (knower: $k, fact: $f);
        delete $r;''' % (ktype, escape_string(knower_id), escape_string(fact_id)))
    q = ('match $k isa %s, has id "%s"; $f isa myth-fact, has id "%s"; '
         'insert $r isa myth-knows (knower: $k, fact: $f), '
         'has myth-knowledge-certainty "%s"'
         % (ktype, escape_string(knower_id), escape_string(fact_id),
            escape_string(certainty)))
    if source:
        q += ', has myth-knowledge-source "%s"' % escape_string(source)
    if since is not None:
        q += ", has myth-knowledge-since %d" % since
    q += ";"
    _write(driver, q)
    return ktype


def _ids(raw):
    """Split a comma-separated id list. Writing one edge should not need a
    shell loop -- that is how edges end up not written at all."""
    return [x.strip() for x in (raw or "").split(",") if x.strip()]


def cmd_learn(args):
    """Record that someone learned something -- the knowledge edge.

    --knower takes a list, because tonight's session wrote five of these in a
    shell loop and the sixth never got written at all.
    """
    knowers = _ids(args.knower)
    if not knowers:
        fail("--knower needs at least one character or faction id")
    with get_driver() as driver:
        f = _fact_record(driver, args.fact)
        if not f:
            fail(f"No fact '{args.fact}'")
        if f["status"] == "not-yet-true" and not args.force:
            fail(f"Fact '{args.fact}' has not happened yet "
                 f"(status not-yet-true) -- establish it first, or pass --force")
        since = None
        if args.at:
            try:
                since = eng.parse_time_key(args.at)
            except ValueError as e:
                fail(str(e))
        elif getattr(args, "campaign", None):
            camp = _get_entity(driver, "myth-campaign", args.campaign, ["myth-time-index"])
            since = camp.get("myth-time-index") if camp else None
        for kid in knowers:
            _write_knowledge(driver, kid, args.fact, args.certainty, args.source, since)
    out({"success": True, "knowers": knowers, "fact": args.fact,
         "certainty": args.certainty, "source": args.source, "since": since})


def cmd_forget(args):
    with get_driver() as driver:
        for kt in KNOWER_TYPES:
            _write(driver, f'''
                match
                  $k isa {kt}, has id "{escape_string(args.knower)}";
                  $f isa myth-fact, has id "{escape_string(args.fact)}";
                  $r isa myth-knows (knower: $k, fact: $f);
                delete $r;''')
    out({"success": True, "knower": args.knower, "fact": args.fact, "forgotten": True})


def cmd_who_knows(args):
    with get_driver() as driver:
        edges = _flatten_edges(_knowledge_edges(driver, args.campaign))
    rows = [e for e in edges if e["fact"] == args.fact]
    for e in rows:
        e["since_key"] = (eng.format_time_key(e["since"]) if e.get("since") is not None else None)
    rows.sort(key=lambda e: (e["since"] if e.get("since") is not None else 1 << 30))
    out({"success": True, "fact": args.fact, "knowers": rows})


def cmd_character_view(args):
    """Everything this character can legitimately act on. A projection."""
    with get_driver() as driver:
        camp_id = args.campaign
        facts = _campaign_facts(driver, camp_id)
        edges = _flatten_edges(_knowledge_edges(driver, camp_id))
        who = _get_entity(driver, "myth-character", args.id, ["myth-char-type"])
        # The other half of myth-knows: what they were told or shown about a
        # thing, and what they made of it. Facts are what they can ACT on;
        # these are what they BELIEVE about an event, a place or a person. A
        # view that showed only the first reported a character who had just
        # been given a reading of a scene as knowing nothing at all.
        reads = _subject_knowledge_edges(driver, knower_id=args.id)
    view = eng.character_view(facts, edges, args.id)
    for f in view:
        f["since_key"] = (eng.format_time_key(f["since"]) if f.get("since") is not None else None)
    reads = [{"subject": e.get("subject") or (e.get("subject_desc") or "")[:70],
              "subject_id": e.get("subject_id"), "depth": e.get("depth"),
              "route": e.get("route"), "reads_it_as": e.get("note"),
              "attitude": e.get("attitude")} for e in reads]
    if args.compact:
        view = [{"statement": f["statement"], "certainty": f["certainty"],
                 "source": f.get("source"), "since": f.get("since_key"),
                 "truth": f["truth"]} for f in view]
        reads = [{"subject": r["subject"], "reads_it_as": r["reads_it_as"]}
                 for r in reads]
    out({"success": True, "character": args.id,
         "name": who["name"] if who else None, "knows": view,
         "reads": reads})


def cmd_require_fact(args):
    """Gate an agenda on its holder knowing something."""
    with get_driver() as driver:
        if not _get_entity(driver, "myth-agenda", args.agenda, []):
            fail(f"No agenda '{args.agenda}'")
        if not _get_entity(driver, "myth-fact", args.fact, []):
            fail(f"No fact '{args.fact}'")
        _write(driver, f'''
            match
              $a isa myth-agenda, has id "{escape_string(args.agenda)}";
              $f isa myth-fact, has id "{escape_string(args.fact)}";
            insert (agenda: $a, fact: $f) isa myth-agenda-requires;''')
    out({"success": True, "agenda": args.agenda, "requires": args.fact})


def cmd_check_consistency(args):
    """Reconcile the knowledge graph against the fact graph and the agendas."""
    with get_driver() as driver:
        facts = _campaign_facts(driver, args.campaign)
        edges = _flatten_edges(_knowledge_edges(driver, args.campaign))
        agendas = _campaign_agendas(driver, args.campaign)
        reqs = _agenda_requirements(driver, args.campaign)
        all_beats = _campaign_beats(driver, args.campaign)
        camp = _get_entity(driver, "myth-campaign", args.campaign, ["myth-time-index"])
    now = camp.get("myth-time-index") if camp else None
    problems = eng.knowledge_violations(facts, edges)
    # a fact scheduled in the past that never got established
    for f in facts:
        if (f["status"] == "not-yet-true" and f["time_index"] is not None
                and now is not None and f["time_index"] <= now):
            problems.append({"kind": "overdue-fact", "fact": f["id"],
                             "statement": f["statement"],
                             "detail": "due by the world clock but still not-yet-true"})
    # An established fact nobody holds is usually a missed edge rather than a
    # secret: the graph only knows what the GM remembered to write, and after
    # a long scene that is not everything. Reported separately from problems,
    # because GM-side truths that genuinely nobody has discovered are legal.
    known_fact_ids = {e.get("fact") for e in edges}
    unheld = [f for f in facts
              if f["status"] == "established" and f["id"] not in known_fact_ids]

    beats = all_beats
    for f in eng.orphaned_futures(facts, beats):
        problems.append({"kind": "orphaned-future", "fact": f["id"],
                         "statement": f["statement"],
                         "detail": "no live beat will ever establish this -- "
                                   "run `cascade` to retire it"})
    for b in eng.beats_to_cancel(
            [{"id": a["id"], "status": a["status"]} for a in agendas], beats):
        problems.append({"kind": "beat-on-dead-agenda", "beat": b["id"],
                         "statement": b["title"],
                         "detail": "still pending, but its agenda is no longer "
                                   "being pursued -- run `cascade`"})
    holders = {a["id"]: (a.get("holder") or {}).get("id") for a in agendas}
    for a in agendas:
        a["holder_id"] = holders.get(a["id"])
    ready = eng.agendas_to_activate(
        [{"id": a["id"], "title": a["title"], "status": a["status"],
          "holder": a["holder_id"], "priority": a["priority"]} for a in agendas],
        reqs, edges)
    out({"success": True, "facts": len(facts), "knowledge_edges": len(edges),
         "problems": problems, "ok": not problems,
         "established_but_unheld": [{"id": f["id"], "statement": f["statement"]}
                                    for f in unheld],
         "agendas_ready_to_activate": [{"id": a["id"], "title": a["title"]} for a in ready]})


# ---------------------------------------------------------------------------
# Rules graph (global, faceted, queryable -- mirrors the lore pattern)
# ---------------------------------------------------------------------------

RULES_DIR = os.path.join(_SKILL_DIR, "rules")
RULE_ATTRS = ["description", "content", "myth-rule-system", "myth-rule-category",
              "myth-rule-kind", "myth-rule-domain", "myth-rule-topic"]


def _get_or_create_facet(driver, dim, value):
    """Return the id of the myth-rule-facet for (dim, value); create if absent."""
    rows = _fetch(driver, f'''
        match $f isa myth-rule-facet, has name "{escape_string(value)}",
              has myth-facet-dim "{escape_string(dim)}";
        fetch {{ "id": $f.id }};''')
    if rows:
        return rows[0]["id"]
    fid = generate_id("myth-facet")
    _write(driver, f'''insert $f isa myth-rule-facet,
        has id "{fid}", has name "{escape_string(value)}",
        has myth-facet-dim "{escape_string(dim)}";''')
    return fid


def _rule_facets(driver, rule_id):
    """All (dim, value) facets tagged on a rule."""
    return _fetch(driver, f'''
        match
          $r isa myth-rule, has id "{escape_string(rule_id)}";
          $rel isa myth-rule-tagged, links (rule: $r, facet: $f);
          $f has myth-facet-dim $d, has name $v;
        fetch {{ "dim": $d, "value": $v }};''')


def _rule_links(driver, rule_id):
    """One hop of linked rules in both directions (id + title)."""
    fwd = _fetch(driver, f'''
        match
          $r isa myth-rule, has id "{escape_string(rule_id)}";
          $rel isa myth-rule-link, links (rule: $r, linked: $o);
          $o has id $i, has name $n;
        fetch {{ "id": $i, "title": $n }};''')
    rev = _fetch(driver, f'''
        match
          $r isa myth-rule, has id "{escape_string(rule_id)}";
          $rel isa myth-rule-link, links (rule: $o, linked: $r);
          $o has id $i, has name $n;
        fetch {{ "id": $i, "title": $n }};''')
    seen, out_links = set(), []
    for r in fwd + rev:
        if r["id"] not in seen:
            seen.add(r["id"])
            out_links.append(r)
    return out_links


# ---------------------------------------------------------------------------
# Provisioning -- the database and the schema
#
# These two used to live in the alhazen-core plugin, which meant this skill
# could not stand up its own database and had to locate another marketplace's
# Python file with a `find` glob over the plugin cache. That glob was fragile,
# it failed silently, and when it failed the schema was never loaded and every
# query came back empty on a fresh machine. Both operations are small and both
# are idempotent, so they belong here.
# ---------------------------------------------------------------------------

COMPOSE_FILE = os.path.join(_PROJECT_ROOT, "docker-compose.yml")
# A plugin cannot resolve a sibling plugin's root, so a campaign package finds
# this engine by reading a pointer file rather than by searching for it. Two
# locations, written in this order and read in this order:
#
#   ~/.mythras-gm/engine-root        host-neutral; what a campaign should read
#   ~/.claude/mythras-gm/engine-root the original; what every campaign already
#                                    shipped reads, and the only one they read
#
# The second is not a statement that Claude Code is installed -- it is simply
# where this was first put, and it keeps working under Codex untouched. But a
# campaign author reading that path cannot know it is host-neutral, and a
# campaign is a separately versioned plugin that may not be updated for
# months, so both are written until the campaigns have moved.
ENGINE_POINTERS = (
    os.path.expanduser("~/.mythras-gm/engine-root"),
    os.path.expanduser("~/.claude/mythras-gm/engine-root"),
)
ENGINE_POINTER = ENGINE_POINTERS[1]   # cited in docs and by installed campaigns


def _write_engine_pointers(root, paths=ENGINE_POINTERS):
    """Record this engine's location at every pointer path.

    Returns a list of (path, ok, detail). Each location is attempted
    independently and a failure is reported rather than raised: a sandboxed
    host may permit one and refuse the other, and `init-db` must still come up
    either way. The pointer is how a campaign avoids searching -- it is a
    convenience, never a precondition.
    """
    results = []
    for path in paths:
        try:
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(path, "w") as fh:
                fh.write(root + "\n")
            results.append((path, True, ""))
        except Exception as e:
            results.append((path, False, str(e)[:120]))
    return results
TYPEDB_IMAGE = "typedb/typedb:3.8.0"   # docker path, kept for people who already run it

# --- native TypeDB, no Docker -----------------------------------------------
#
# TypeDB 3.x is a Rust rewrite: the server is a single native binary with no
# JVM and no runtime dependency beyond the OS's own libraries (confirmed by
# inspecting the mac-arm64 build: it links only system frameworks). Docker was
# never load-bearing here -- it was just the easiest way to supervise a long-
# running process when this was written. That made every player who wanted to
# try the game need Docker Desktop installed and running first, which is a
# heavier ask than the game itself.
#
# So this is now the DEFAULT path: download the ~25MB self-contained build for
# this platform once, and run it as a detached background process with a PID
# file, the same way `restart: unless-stopped` kept the container alive across
# sessions. `--docker` opts back into the old compose-managed path for anyone
# who already has it set up -- and if something is already listening on
# TYPEDB_HOST:TYPEDB_PORT, neither path runs at all, so an existing Docker
# install (this developer's own live database included) is untouched.
TYPEDB_VERSION = "3.8.0"               # kept in step with TYPEDB_IMAGE's tag
# Where the server, its PID file, its log AND its data live. All four move
# together, deliberately: a data directory that survives next to a binary that
# does not is just a different way to lose the save.
#
# The default is under ~/.claude, which is fine on a laptop and wrong in a
# Claude Code cloud container, where the home directory does not survive an
# idle restart. MYTHRAS_TYPEDB_HOME points all of it somewhere that does --
# a directory inside the repo checkout, typically -- and a campaign repo's
# SessionStart hook is the natural place to export it.
NATIVE_HOME = os.getenv("MYTHRAS_TYPEDB_HOME") or os.path.expanduser("~/.claude/mythras-gm/typedb")
NATIVE_PID_FILE = os.path.join(NATIVE_HOME, "typedb.pid")
NATIVE_LOG_FILE = os.path.join(NATIVE_HOME, "server.log")
NATIVE_DATA_DIR = os.path.join(NATIVE_HOME, "data")


def _native_platform():
    """The `typedb-all-<platform>` suffix for this machine, or None if there is
    no native build for it (in which case --docker is the only path)."""
    import platform
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = ("arm64" if machine in ("arm64", "aarch64") else
           "x86_64" if machine in ("x86_64", "amd64") else None)
    if arch is None:
        return None
    if system == "darwin":
        return f"mac-{arch}"
    if system == "linux":
        return f"linux-{arch}"
    if system == "windows" and arch == "x86_64":
        return "windows-x86_64"
    return None


def _native_dist_dir(version):
    plat = _native_platform()
    return os.path.join(NATIVE_HOME, f"typedb-all-{plat}-{version}") if plat else None


def _native_server_bin(version):
    """Path to the already-downloaded server binary, or None if it is not
    there yet (either never fetched, or an unsupported platform)."""
    import platform
    d = _native_dist_dir(version)
    if not d:
        return None
    exe = "typedb_server_bin.exe" if platform.system() == "Windows" else "typedb_server_bin"
    p = os.path.join(d, "server", exe)
    return p if os.path.isfile(p) else None


TYPEDB_DIST_CDN = "https://repo.typedb.com/public/public-release/raw/names"


def _native_dist_url(plat, version, ext):
    """Where the server archive comes from.

    The default is TypeDB's own CDN, whose layout nests the archive under
    typedb-all-<platform>/versions/<version>/. TYPEDB_DIST_BASE names any
    directory URL that holds the archive FLAT, by filename -- a GitHub release
    page, an internal mirror -- for environments whose egress policy refuses
    repo.typedb.com. (Claude Code cloud containers do; GitHub release assets
    are reachable from them, verified end to end.)
    """
    filename = f"typedb-all-{plat}-{version}.{ext}"
    base = os.getenv("TYPEDB_DIST_BASE")
    if base:
        return f"{base.rstrip('/')}/{filename}"
    return f"{TYPEDB_DIST_CDN}/typedb-all-{plat}/versions/{version}/{filename}"


def _sha256_of(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _fetch_native_archive(url, dest, timeout):
    """Stream `url` to `dest`. Returns (ok, message)."""
    import urllib.error
    import urllib.parse
    import urllib.request
    # The CDN 403s a bare urllib request (no User-Agent at all); any UA at
    # all satisfies it, confirmed against a plain "curl/8.0" string.
    req = urllib.request.Request(url, headers={"User-Agent": "mythras-gm/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, \
                open(dest, "wb") as fh:
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                fh.write(chunk)
        return True, url
    except Exception as e:
        host = urllib.parse.urlsplit(url).hostname or url
        text = str(e)
        # An egress proxy refusing the CONNECT surfaces as a 403/407 on the
        # tunnel, not on the resource. That is a policy, not a bug, and no
        # change here gets past it -- but a whole session was once spent
        # finding that out, so say so, name the host, and name the way around.
        code = getattr(e, "code", None)
        refused = code in (403, 407) or "Tunnel connection failed" in text \
            or "403" in text or "407" in text
        if refused:
            return False, (
                f"the egress proxy refused the download from {host} ({text}). "
                f"This is a network policy, not something init-db can fix: "
                f"either allowlist {host}, or set TYPEDB_DIST_BASE to a mirror "
                f"that IS reachable (a GitHub release holding the same archive), "
                f"or set TYPEDB_DIST_ARCHIVE to a copy of the archive already on "
                f"disk. Pin TYPEDB_DIST_SHA256 if you use a mirror.")
        return False, f"could not download TypeDB from {url}: {text}"


def _unpack_native_archive(archive, ext, version):
    """Unpack into NATIVE_HOME and make sure the binary is runnable."""
    try:
        if ext == "zip":
            import zipfile
            with zipfile.ZipFile(archive) as z:
                z.extractall(NATIVE_HOME)
        else:
            import tarfile
            with tarfile.open(archive) as t:
                t.extractall(NATIVE_HOME)
    except Exception as e:
        return False, f"could not unpack {archive}: {e}"
    # zipfile.extractall does not restore the executable bit (tarfile does,
    # which is why this only bites mac/windows, whose archives are zips) --
    # confirmed against a real extraction, which left the binary at mode 644
    # and Popen refusing it with EACCES.
    binp = _native_server_bin(version)
    if binp and not os.access(binp, os.X_OK):
        os.chmod(binp, 0o755)
    if binp is None:
        return False, "unpacked, but the server binary was not where expected"
    return True, binp


def _download_native(version, timeout=90):
    """Fetch and unpack the self-contained server build for this platform.

    Streamed with an explicit socket timeout, so a dead network fails within
    `timeout` seconds rather than hanging the session -- the same worry that
    kept the old Docker image pull out of the session-start hook, except this
    download is ~25MB rather than several hundred, so it is fast enough to
    belong in the ordinary path instead of a separate slow command.

    Three environment hooks, each independent, for containers that cannot
    reach the vendor CDN or cannot reach anything at all:

      TYPEDB_DIST_BASE     directory URL holding the archive flat by filename
      TYPEDB_DIST_ARCHIVE  path to the archive already on disk; no network
      TYPEDB_DIST_SHA256   pinned digest the archive must match before unpack

    A user-supplied archive is theirs and is never deleted; one this function
    downloaded is removed once unpacked.
    """
    import platform as _plat
    plat = _native_platform()
    if not plat:
        return False, (f"no native TypeDB build for {_plat.system()}/{_plat.machine()}; "
                       f"pass --docker to use docker-compose.yml instead")
    os.makedirs(NATIVE_HOME, exist_ok=True)
    ext = "tar.gz" if plat.startswith("linux") else "zip"

    local = os.getenv("TYPEDB_DIST_ARCHIVE")
    if local:
        if not os.path.isfile(local):
            return False, f"TYPEDB_DIST_ARCHIVE={local} is not a file"
        archive, downloaded, source = local, False, local
    else:
        url = _native_dist_url(plat, version, ext)
        archive = os.path.join(NATIVE_HOME, f"download.{ext}")
        ok, msg = _fetch_native_archive(url, archive, timeout)
        if not ok:
            try:
                os.remove(archive)
            except OSError:
                pass
            return False, msg
        downloaded, source = True, url

    try:
        pinned = os.getenv("TYPEDB_DIST_SHA256")
        if pinned:
            actual = _sha256_of(archive)
            if actual.lower() != pinned.strip().lower():
                return False, (f"sha256 mismatch for {source}: expected "
                               f"{pinned.strip()}, got {actual}. Nothing was unpacked.")
        ok, msg = _unpack_native_archive(archive, ext, version)
        return ok, (source if ok else msg)
    finally:
        if downloaded:
            try:
                os.remove(archive)
            except OSError:
                pass


def _native_pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _native_running():
    """Is the server WE started still alive? Read from the PID file we wrote,
    not from scanning for the binary name -- a stale PID reused by an
    unrelated process must read as not-ours."""
    if not os.path.isfile(NATIVE_PID_FILE):
        return False
    try:
        pid = int(open(NATIVE_PID_FILE).read().strip())
    except (ValueError, OSError):
        return False
    return _native_pid_alive(pid)


def _start_native_server():
    """Launch the native server as a detached background process, downloading
    it first if this is the first run on this machine. `start_new_session`
    detaches it from this process group so it outlives this CLI invocation and
    this Claude session, the way the Docker container did."""
    import subprocess
    if _native_running():
        return True, "already running"
    binp = _native_server_bin(TYPEDB_VERSION)
    if not binp:
        ok, msg = _download_native(TYPEDB_VERSION)
        if not ok:
            return False, msg
        binp = _native_server_bin(TYPEDB_VERSION)
        if not binp:
            return False, "downloaded but the server binary was not where expected"
    os.makedirs(NATIVE_DATA_DIR, exist_ok=True)
    log_dir = os.path.join(NATIVE_HOME, "logs")
    os.makedirs(log_dir, exist_ok=True)
    kwargs = {}
    if hasattr(subprocess, "DETACHED_PROCESS"):   # Windows: no start_new_session
        kwargs["creationflags"] = (subprocess.CREATE_NEW_PROCESS_GROUP
                                   | subprocess.DETACHED_PROCESS)
    else:
        kwargs["start_new_session"] = True
    try:
        with open(NATIVE_LOG_FILE, "a") as logf:
            proc = subprocess.Popen(
                [binp,
                 "--server.address", f"0.0.0.0:{TYPEDB_PORT}",
                 "--server.http.enabled", "false",
                 "--diagnostics.monitoring.enabled", "false",
                 "--storage.data-directory", NATIVE_DATA_DIR,
                 "--logging.directory", log_dir],
                stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                **kwargs)
    except Exception as e:
        return False, f"could not launch the native TypeDB server: {e}"
    with open(NATIVE_PID_FILE, "w") as f:
        f.write(str(proc.pid))
    return True, f"started (pid {proc.pid})"


def _stop_native_server():
    if not os.path.isfile(NATIVE_PID_FILE):
        return False, "not running (no pid file)"
    try:
        pid = int(open(NATIVE_PID_FILE).read().strip())
    except (ValueError, OSError):
        return False, "pid file is unreadable"
    if not _native_pid_alive(pid):
        os.remove(NATIVE_PID_FILE)
        return False, "not running (stale pid file removed)"
    import signal
    os.kill(pid, signal.SIGTERM)
    os.remove(NATIVE_PID_FILE)
    return True, f"stopped (was pid {pid})"


def _sh(*cmd, timeout=30):
    return _sh_env(None, *cmd, timeout=timeout)


def _sh_env(env, *cmd, timeout=30):
    """Run a command, returning (ok, output). `env` is merged over os.environ."""
    import subprocess
    try:
        e = None
        if env:
            e = dict(os.environ)
            e.update(env)
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout, env=e)
        return r.returncode == 0, (r.stdout or r.stderr).strip()
    except Exception as ex:
        return False, str(ex)


def _quiet(fn, args):
    """Run another cmd_* function without letting its JSON reach stdout.

    Returns (ok, payload). These functions are written as CLI entry points --
    they print one JSON object and call sys.exit on failure -- so calling one
    from inside another would emit two objects and make the output unparseable.
    """
    import contextlib
    import io
    buf, ok = io.StringIO(), True
    try:
        with contextlib.redirect_stdout(buf):
            fn(args)
    except SystemExit:
        ok = False
    payload, text = None, buf.getvalue().strip()
    if text:
        try:
            payload = json.loads(text.splitlines()[-1])
        except Exception:
            payload = {"raw": text[:200]}
    return ok, payload


def _wait_for_port(seconds=40):
    """Is anything listening? Cheap, and NOT sufficient -- see _wait_for_server."""
    import socket
    import time
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            with socket.create_connection((TYPEDB_HOST, TYPEDB_PORT), timeout=2):
                return True
        except OSError:
            time.sleep(1)
    return False


def _wait_for_server(seconds=60):
    """Wait until the server will actually answer a driver connection.

    TypeDB binds its port several seconds before it can serve, so a TCP check
    passes and the very next query dies with "operation was canceled". That made
    a restart look successful and then fail, which is precisely the flakiness a
    fresh install cannot afford.
    """
    import time
    deadline, last = time.time() + seconds, ""
    while time.time() < deadline:
        try:
            with _connect() as d:
                d.databases.all()
            return True, ""
        except Exception as e:
            last = str(e)
            time.sleep(1)
    return False, last


def cmd_init_db(args):
    """Bring the whole install up, idempotently, and report every step.

    This is the one thing the session-start hook calls. By DEFAULT it manages
    a native TypeDB server: no Docker, no JVM, nothing to install by hand.
    TypeDB 3.x is a Rust binary with no runtime dependency, so a first run
    downloads a ~25MB self-contained build for this platform and launches it
    detached; every run after that just confirms it is still there. That is
    fast enough to belong in the ordinary path -- unlike the old several-
    hundred-megabyte Docker image pull, which is why THAT still needs --pull
    and a separate slow command, but this does not.

    --docker opts back into the old docker-compose.yml-managed path, for
    anyone who already has that workflow (this developer's own live database
    included -- and it is never touched, because if anything is already
    listening on TYPEDB_HOST:TYPEDB_PORT neither path runs at all). --no-docker
    manages nothing and assumes a TypeDB you already run will be there.
    """
    import shutil

    name = args.database or TYPEDB_DATABASE
    steps = []

    def note(what, ok, detail=""):
        steps.append({"step": what, "ok": bool(ok), "detail": detail})
        return ok

    def bail(code, message):
        out({"success": False, "error": message, "database": name,
             "steps": steps, "remedy": message})
        sys.exit(code)

    # --- a server, unless something is already listening --------------------
    already_up = _wait_for_port(seconds=1)
    if already_up:
        note("server process", True, "already listening")
    elif args.no_docker:
        note("server process", False,
             "none managed (--no-docker); expecting an external TypeDB")
    elif args.docker:
        if not shutil.which("docker"):
            bail(3, "Docker is not installed, so there is nowhere to run the "
                    "save file. Install Docker Desktop, drop --docker to use "
                    "the built-in native server instead, or point TYPEDB_HOST/"
                    "TYPEDB_PORT at a TypeDB you already run.")
        ok, msg = _sh("docker", "info", "--format", "{{.ServerVersion}}")
        if not note("docker running", ok, msg):
            bail(3, "Docker is installed but not running. Start Docker Desktop "
                    "and begin a new session.")
        if not os.path.isfile(COMPOSE_FILE):
            bail(5, f"no docker-compose.yml at {COMPOSE_FILE}")

        have_image, _ = _sh("docker", "image", "inspect", TYPEDB_IMAGE)
        if not have_image and not args.pull:
            bail(4, f"first run needs the {TYPEDB_IMAGE} image, which is a "
                    f"several-hundred-megabyte download. Run "
                    f"/mythras-gm:setup once and it will fetch it, or drop "
                    f"--docker to use the built-in native server instead.")
        note("image present", True, TYPEDB_IMAGE if have_image else "will pull")

        # A container of this name may already exist without compose knowing
        # about it -- on the machine this was written, the original was created
        # by hand, and `compose up` against it fails with a name conflict rather
        # than adopting it. So: start what exists, and only compose what doesn't.
        container = os.getenv("MYTHRAS_CONTAINER", "mythras-typedb")
        _, existing = _sh("docker", "ps", "-a", "--filter", f"name=^{container}$",
                          "--format", "{{.State}}")
        if existing.strip() == "running":
            note("container up", True, f"{container} already running")
        elif existing.strip():
            ok, msg = _sh("docker", "start", container, timeout=120)
            if not note("container up", ok, f"started existing {container}" if ok else msg):
                bail(5, f"a container named {container} exists but would not "
                        f"start: {msg}")
        else:
            # Keep compose's published port in step with where the CLI is
            # actually looking, or the two silently diverge.
            env = {"MYTHRAS_PORT": str(TYPEDB_PORT), "MYTHRAS_CONTAINER": container}
            ok, msg = _sh_env(env, "docker", "compose", "-p",
                              os.getenv("MYTHRAS_PROJECT", "mythras"),
                              "-f", COMPOSE_FILE, "up", "-d",
                              timeout=900 if args.pull else 120)
            if not note("container up", ok, msg):
                bail(5, f"could not start the TypeDB container: {msg}")
    else:
        # The default path. No Docker, no separate slow command: download (if
        # needed) and launch a detached native process.
        ok, msg = _start_native_server()
        if not note("server process", ok, msg):
            bail(3, f"could not start the native TypeDB server: {msg}. Pass "
                    f"--docker to use docker-compose.yml instead, or point "
                    f"TYPEDB_HOST/TYPEDB_PORT at a TypeDB you already run.")

    ready, why = _wait_for_server(seconds=5 if already_up else 60)
    if not note("server ready", ready,
               f"{TYPEDB_HOST}:{TYPEDB_PORT}" if ready else why[:160]):
        bail(5, f"nothing is answering on {TYPEDB_HOST}:{TYPEDB_PORT} after "
                f"waiting: {why[:160]}")

    # --- the database ------------------------------------------------------
    try:
        with _connect() as driver:
            created = not driver.databases.contains(name)
            if created:
                driver.databases.create(name)
            note(f"database {name}", True, "created" if created else "present")
    except Exception as e:
        bail(5, f"cannot reach TypeDB at {TYPEDB_HOST}:{TYPEDB_PORT}: {e}")

    # --- the schema and the rules, via our own commands -------------------
    class _A:
        pass

    a = _A()
    a.file, a.database = None, name
    ok, payload = _quiet(cmd_load_schema, a)
    if not ok:
        bail(5, f"schema load failed into {name}: "
                f"{(payload or {}).get('error', 'unknown')}. Run `doctor`.")
    note("schema", True, ", ".join(
        os.path.basename(f) for f in (payload or {}).get("applied", [])) or "already current")

    # Both systems. rules/ holds Mythras and Classic Fantasy side by side and
    # load-rules is scoped to one at a time, so loading only the default left a
    # database with no CFI spells in it -- which is most of the spell library.
    loaded, rules_ok = {}, True
    # Every shipped ruleset's skeleton plus our pieces; mythras-imperative first
    # so CFI pieces linking into its skeleton find their targets.
    for system in ("mythras-imperative", "cfi"):
        a2 = _A()
        a2.dir, a2.system, a2.ruleset = None, system, system
        ok, payload = _quiet(cmd_load_rules, a2)
        rules_ok = rules_ok and ok
        loaded[system] = (payload or {}).get("rules_loaded", "?") if ok else "failed"
    note("rules graph", rules_ok,
         ", ".join(f"{v} {k}" for k, v in loaded.items()) + " pieces" if rules_ok
         else "load-rules failed; query-rules will return nothing")

    # --- leave a breadcrumb so a campaign plugin can find this engine ------
    # A plugin cannot resolve a sibling plugin's root, so the campaign package
    # has no way to locate this CLI except by searching for it. Writing the path
    # here turns that search into a file read.
    for path, ok, detail in _write_engine_pointers(_PROJECT_ROOT):
        note(f"engine pointer {path}", ok, detail)

    out({"success": True, "database": name,
         "host": f"{TYPEDB_HOST}:{TYPEDB_PORT}", "steps": steps,
         # Where the save actually lives. In a disposable container this is
         # the line to read: if it is under a home directory that gets wiped,
         # so is the game.
         "native_home": NATIVE_HOME if _native_running() else None,
         "verdict": "Ready."})


def cmd_stop_db(args):
    """Stop the native server this CLI started. No effect on a --docker setup
    or on a TypeDB somebody else runs -- there is no PID file for those, and
    this refuses to guess at killing a process it did not start."""
    ok, msg = _stop_native_server()
    out({"success": ok, "detail": msg})


BASE_SCHEMA = os.path.join(_SKILL_DIR, "schema-base.tql")
MYTH_SCHEMA = os.path.join(_SKILL_DIR, "schema.tql")


def _define(driver, database, tql):
    with driver.transaction(database, TransactionType.SCHEMA) as tx:
        tx.query(tql).resolve()
        tx.commit()


def _has_base_types(driver, database):
    """Is an alh- base ontology already present? See schema-base.tql for why.

    Some databases carry the full Alhazen ontology from when alhazen-core was a
    dependency, and its shape is richer than our minimal base. Defining ours on
    top of theirs is an error, so we look first.
    """
    try:
        schema = driver.databases.get(database).schema() or ""
    except Exception:
        return False
    return "alh-identifiable-entity" in schema


def cmd_load_schema(args):
    """Define the myth- schema into the database. Idempotent.

    With no --file this loads the minimal base ontology (only where it is
    absent) and then schema.tql. TypeDB's `define` is declarative, so
    re-running against an already-migrated database is a no-op rather than an
    error -- which is what makes this safe on every session start.
    """
    name = args.database or TYPEDB_DATABASE
    paths = [args.file] if args.file else [BASE_SCHEMA, MYTH_SCHEMA]
    for p in paths:
        if not os.path.isfile(p):
            fail(f"no schema file at {p}")

    applied, skipped = [], []
    try:
        with get_driver() as driver:
            if not driver.databases.contains(name):
                fail(f"database {name} does not exist -- run init-db first")
            for p in paths:
                if p == BASE_SCHEMA and _has_base_types(driver, name):
                    skipped.append({"file": p, "why": "alh- base ontology already present"})
                    continue
                with open(p) as fh:
                    tql = fh.read()
                if not tql.strip():
                    fail(f"schema file is empty: {p}")
                _define(driver, name, tql)
                applied.append(p)
    except SystemExit:
        raise
    except Exception as e:
        fail(f"schema load failed into {name} -- {e}")
    out({"success": True, "database": name,
         "applied": applied, "skipped": skipped})


def cmd_doctor(args):
    """Check the install end to end and say, in order, what is wrong.

    Exists because the failure this game is prone to is the SILENT one: a
    database that isn't there, a schema that never loaded, and a CLI whose
    errors were being swallowed -- so the model saw empty results and carried on
    narrating as though the save were fine. One command, one answer.
    """
    import shutil
    import subprocess

    steps, fatal = [], []

    def step(name, ok, detail="", fatal_if_bad=False):
        steps.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok and fatal_if_bad:
            fatal.append(name)
        return ok

    def sh(*cmd):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            return r.returncode == 0, (r.stdout or r.stderr).strip()
        except Exception as e:
            return False, str(e)

    # --- the machine -------------------------------------------------------
    # Two ways a server can be running: the default native process this CLI
    # manages itself, or Docker for anyone who opted into --docker. Report
    # both without treating either as required -- what matters lower down is
    # whether something answers on TYPEDB_HOST:TYPEDB_PORT, not how it got
    # there.
    # Where the engine and its data live is the first thing to know in a
    # disposable container: if this is under a home directory that gets
    # wiped, the save goes with it, and the answer is MYTHRAS_TYPEDB_HOME.
    step("native TypeDB home", True,
         NATIVE_HOME + (" (MYTHRAS_TYPEDB_HOME)" if os.getenv("MYTHRAS_TYPEDB_HOME")
                        else " (default; set MYTHRAS_TYPEDB_HOME to move it)"))
    step("native data directory", os.path.isdir(NATIVE_DATA_DIR),
         NATIVE_DATA_DIR if os.path.isdir(NATIVE_DATA_DIR)
         else f"{NATIVE_DATA_DIR} -- not there yet, or wiped since last run")
    dist = {k: os.getenv(k) for k in ("TYPEDB_DIST_BASE", "TYPEDB_DIST_ARCHIVE",
                                      "TYPEDB_DIST_SHA256") if os.getenv(k)}
    if dist:
        step("native download overrides", True,
             ", ".join(f"{k}={v}" for k, v in dist.items()))
    binp = _native_server_bin(TYPEDB_VERSION)
    step("native TypeDB downloaded", bool(binp),
         binp or f"not yet -- init-db will fetch it ({_native_platform() or 'unsupported platform'})")
    if _native_running():
        pid = open(NATIVE_PID_FILE).read().strip()
        step("native server process", True, f"pid {pid}")

    have_docker = shutil.which("docker") is not None
    step("docker installed", have_docker,
         "" if have_docker else "not installed -- fine unless you pass --docker")
    if have_docker:
        ok, msg = sh("docker", "info", "--format", "{{.ServerVersion}}")
        step("docker running", ok, msg if not ok else f"server {msg}")
        ok, msg = sh("docker", "ps", "--filter", "name=mythras-typedb",
                     "--format", "{{.Names}} {{.Status}}")
        # `ok and`, not bare `bool(msg)`: when the daemon is down `docker ps`
        # fails and msg holds the ERROR text, which is non-empty -- so the old
        # check reported the container as up precisely when Docker was dead.
        step("container mythras-typedb up", ok and bool(msg.strip()),
             msg.strip() or "not running")

    step("uv available", shutil.which("uv") is not None)

    # --- the database ------------------------------------------------------
    name = TYPEDB_DATABASE
    try:
        with _connect() as driver:
            step("typedb reachable", True, f"{TYPEDB_HOST}:{TYPEDB_PORT}")
            exists = driver.databases.contains(name)
            step(f"database {name} exists", exists,
                 "" if exists else "run init-db", fatal_if_bad=True)
            if exists:
                schema = driver.databases.get(name).schema() or ""
                has_base = "alh-identifiable-entity" in schema
                has_myth = "myth-campaign" in schema
                step("base ontology present", has_base,
                     "" if has_base else "run load-schema", fatal_if_bad=True)
                step("myth- schema loaded", has_myth,
                     "" if has_myth else "run load-schema", fatal_if_bad=True)
                try:
                    rules = _fetch(driver, 'match $r isa myth-rule, has id $i; fetch { "id": $i };')
                    step("rules graph loaded", len(rules) > 0,
                         f"{len(rules)} pieces" if rules else "run load-rules")
                except Exception as e:
                    step("rules graph loaded", False, str(e)[:120])
                try:
                    camps = _fetch(driver, 'match $c isa myth-campaign, has id $i, has name $n; fetch { "id": $i, "name": $n };')
                    step("campaigns", True,
                         f"{len(camps)} found" if camps else "none yet -- import or create one")
                except Exception as e:
                    step("campaigns", False, str(e)[:120])
    except SystemExit:
        raise
    except Exception as e:
        step("typedb reachable", False,
             f"{TYPEDB_HOST}:{TYPEDB_PORT} -- {e}", fatal_if_bad=True)

    # --- optional extras ---------------------------------------------------
    for tool, what in (("pandoc", "novelization PDFs"), ("typst", "novelization PDFs")):
        have = shutil.which(tool) is not None
        step(f"{tool} (optional)", have,
             "" if have else f"brew install {tool} -- only needed for {what}")

    ok = not fatal
    result = {"success": True, "ok": ok, "database": name,
              "host": f"{TYPEDB_HOST}:{TYPEDB_PORT}", "checks": steps}
    if not ok:
        result["blocking"] = fatal
        result["verdict"] = ("The game CANNOT run: " + ", ".join(fatal) +
                             ". Do not narrate, do not roll, and do not claim "
                             "anything persisted until this is fixed.")
    else:
        result["verdict"] = "Ready."
    out(result)
    if not ok:
        sys.exit(1)


def _piece_system(meta):
    """The ruleset a rule piece belongs to. Frontmatter `system` wins.

    Nothing in rules/ carries that key, because the tree predates system
    scoping and marks the boundary a different way: the ORC licence. Every
    Classic Fantasy piece was adapted from the vendored CFI SRD and so carries
    `licence: orc`, a `source` naming it, and a `cfi/` segment in its id. Those
    signals are the ones that actually exist on disk, so read them rather than
    asking 271 files to repeat themselves -- and rather than shipping a second
    copy of the CFI rules under a directory that has the key but no attribution.
    """
    explicit = meta.get("system")
    if explicit:
        return ri.canonical_ruleset(str(explicit))
    rid = str(meta.get("id", ""))
    if rid.startswith("cfi/") or "/cfi/" in rid:
        return "cfi"
    facets = meta.get("facets") or {}
    sources = facets.get("source") or [] if isinstance(facets, dict) else []
    if any("classic-fantasy" in str(x).lower() for x in sources):
        return "cfi"
    if "classic fantasy" in str(meta.get("source", "")).lower():
        return "cfi"
    return ri.DEFAULT_RULESET


def cmd_load_rules(args):
    """(Re)build the curated graph for ONE ruleset: its skeleton entries (shipped
    rulesets only) plus our own pieces in <dir>/*.md that belong to it.
    Idempotent per ruleset: clears only that ruleset's myth-rule pieces, their
    tags, and their links, then reloads. Shared facets are reused, never deleted.
    Rules are GLOBAL (no campaign). The books themselves are not here -- they
    are in the rules index (search-rules); this graph is the map and our powers.
    """
    import campaign_io
    system = ri.canonical_ruleset(getattr(args, "ruleset", None) or args.system)
    if args.dir:
        rules_dir = args.dir if os.path.isabs(args.dir) else os.path.join(_SKILL_DIR, args.dir)
    else:
        rules_dir = RULES_DIR
    if not os.path.isdir(rules_dir):
        fail(f"No rules directory: {rules_dir}")

    pieces = []
    try:
        rs = ri.load_ruleset(system)
    except ri.RulesetError as exc:
        fail(str(exc))
    if rs["origin"] == "shipped" and rs.get("skeleton") == system:
        pieces += ri.skeleton_pieces(system)
    for root, _dirs, files in os.walk(rules_dir):
        for fn in sorted(files):
            if not fn.endswith(".md"):
                continue
            meta, body = campaign_io._parse_md(os.path.join(root, fn))
            if not meta.get("id"):
                continue
            if _piece_system(meta) != system:
                continue
            meta["content"] = body
            pieces.append(meta)

    if not pieces:
        fail(f"No skeleton and no rule files for ruleset '{system}' under {rules_dir}")

    with get_driver() as driver:
        # Migration: v1.2 and earlier tagged pieces "mythras" / "classic-fantasy",
        # and older saves left them untagged. Those pieces are retired (their ids
        # answer through rulesets/retired-aliases.json), so clear them on any load.
        for legacy in ("mythras", "classic-fantasy"):
            for role in ("rule", "linked"):
                _write(driver, f'''
                    match $r isa myth-rule, has myth-rule-system "{legacy}";
                          $rel isa myth-rule-link, links ({role}: $r);
                    delete $rel;''')
            _write(driver, f'''
                match $r isa myth-rule, has myth-rule-system "{legacy}";
                      $rel isa myth-rule-tagged, links (rule: $r);
                delete $rel;''')
            _write(driver, f'''
                match $r isa myth-rule, has myth-rule-system "{legacy}";
                delete $r;''')
        # Clear ONLY this ruleset's graph. Delete tags/links that touch a rule of
        # this ruleset, then the rule entities. Leave facets (shared) in place.
        _write(driver, f'''
            match $r isa myth-rule, has myth-rule-system "{escape_string(system)}";
                  $rel isa myth-rule-tagged, links (rule: $r);
            delete $rel;''')
        # Delete outbound links (this system's rule is the source role).
        _write(driver, f'''
            match $r isa myth-rule, has myth-rule-system "{escape_string(system)}";
                  $rel isa myth-rule-link, links (rule: $r);
            delete $rel;''')
        # Delete inbound links (this system's rule is the target role).
        # Accepted behaviour: reloading system S drops inbound links FROM other
        # systems into S; those are rebuilt when the other system is reloaded.
        # This ensures NO dangling myth-rule-link relation survives.
        _write(driver, f'''
            match $r isa myth-rule, has myth-rule-system "{escape_string(system)}";
                  $rel isa myth-rule-link, links (linked: $r);
            delete $rel;''')
        _write(driver, f'''
            match $r isa myth-rule, has myth-rule-system "{escape_string(system)}";
            delete $r;''')
        if True:
            # Migration: remove legacy rules that have no myth-rule-system attribute.
            _write(driver, '''
                match $r isa myth-rule; not { $r has myth-rule-system $s; };
                      $rel isa myth-rule-tagged, links (rule: $r);
                delete $rel;''')
            # Delete outbound links for untagged legacy rules.
            _write(driver, '''
                match $r isa myth-rule; not { $r has myth-rule-system $s; };
                      $rel isa myth-rule-link, links (rule: $r);
                delete $rel;''')
            # Delete inbound links for untagged legacy rules (target role).
            _write(driver, '''
                match $r isa myth-rule; not { $r has myth-rule-system $s; };
                      $rel isa myth-rule-link, links (linked: $r);
                delete $rel;''')
            _write(driver, '''
                match $r isa myth-rule; not { $r has myth-rule-system $s; };
                delete $r;''')

        ts = get_timestamp()
        for p in pieces:
            rid = p["id"]
            q = f'''insert $r isa myth-rule,
                has id "{escape_string(rid)}",
                has name "{escape_string(p.get("title", rid))}",
                has myth-rule-system "{escape_string(system)}",
                has myth-rule-category "{escape_string(p.get("category", p.get("domain", "core")))}",
                has myth-rule-kind "{escape_string(p.get("kind", "reference"))}",
                has myth-rule-domain "{escape_string(p.get("domain", p.get("category", "core")))}",
                has myth-rule-topic "{escape_string(p.get("topic", ""))}",
                has created-at {ts}'''
            if p.get("summary"):
                q += f', has description "{escape_string(p["summary"])}"'
            if p.get("content"):
                q += f', has content "{escape_string(p["content"])}"'
            q += ";"
            _write(driver, q)

            for dim, values in (p.get("facets") or {}).items():
                for value in (values if isinstance(values, list) else [values]):
                    fid = _get_or_create_facet(driver, dim, str(value))
                    _write(driver, f'''
                        match
                          $r isa myth-rule, has id "{escape_string(rid)}";
                          $f isa myth-rule-facet, has id "{escape_string(fid)}";
                        insert (rule: $r, facet: $f) isa myth-rule-tagged;''')

        # Links in a second pass. A CFI piece may link to a Mythras piece, so do
        # not constrain target system here; just require the target to exist.
        link_count = 0
        for p in pieces:
            rid = p["id"]
            for target in (p.get("links") or []):
                if _fetch(driver, f'''
                        match $t isa myth-rule, has id "{escape_string(target)}";
                        fetch {{ "id": $t.id }};'''):
                    _write(driver, f'''
                        match
                          $r isa myth-rule, has id "{escape_string(rid)}";
                          $t isa myth-rule, has id "{escape_string(target)}";
                        insert (rule: $r, linked: $t) isa myth-rule-link;''')
                    link_count += 1

    out({"success": True, "system": system, "ruleset": system,
         "rules_loaded": len(pieces), "links_loaded": link_count})


def cmd_list_rules(args):
    """Lean rule index -- a TOC by domain/topic. Cheap; load once for orientation.

    By default each entry is just id/title/domain/topic/kind (no facets), so the
    whole 100+-piece index stays small (~1k tokens). Pass --facets to include
    each piece's facet tags (heavier), or --dim/--value to filter by a facet.
    """
    want_facets = args.facets or (args.dim and args.value)
    with get_driver() as driver:
        rows = _fetch(driver, '''
            match $r isa myth-rule, has id $i, has name $n,
                  has myth-rule-system $sys,
                  has myth-rule-domain $dm,
                  has myth-rule-topic $tp, has myth-rule-kind $k;
            fetch { "id": $i, "title": $n, "system": $sys,
                    "domain": $dm, "topic": $tp, "kind": $k };''')
        if args.system:
            rows = [r for r in rows if r["system"] == args.system]
        # category == domain by construction, so it isn't emitted; filter on domain.
        if args.category:
            rows = [r for r in rows if r["domain"] == args.category]
        if want_facets:
            for r in rows:
                facets = {}
                for f in _rule_facets(driver, r["id"]):
                    facets.setdefault(f["dim"], []).append(f["value"])
                r["facets"] = facets
    if args.dim and args.value:
        rows = [r for r in rows
                if args.value in (r["facets"].get(args.dim) or [])]
    out({"success": True, "count": len(rows),
         "rules": sorted(rows, key=lambda r: (r["domain"], r["topic"], r["title"]))})


_RETIRED = None


def _retired_alias(rule_id):
    """Where a retired curated rule id now lives. Sheets, the spell registry
    and old journals still cite the v1.2 ids; they must keep resolving."""
    global _RETIRED
    if _RETIRED is None:
        p = os.path.join(ri.SHIPPED_RULESETS, "retired-aliases.json")
        _RETIRED = json.load(open(p)).get("aliases", {}) if os.path.isfile(p) else {}
    return _RETIRED.get(rule_id)


def cmd_get_rule(args):
    """One rule piece in full; with --linked, append its linked neighbours.
    A retired id answers with the SRD passage that replaced it."""
    alias = _retired_alias(args.id)
    if alias and alias.get("rule"):
        args.id = alias["rule"]
    elif alias:
        p = _rules_call(ri.get_passage, alias["id"], alias["ruleset"])
        out({"success": True, "retired": True,
             "note": f"'{args.id}' was retired in v1.3.0; this is the {alias['ruleset']} "
                     f"passage that replaced it. Use search-rules for more.",
             "rule": {"id": args.id, "see": p["id"], "ruleset": alias["ruleset"],
                      "name": p["citation"], "content": p["text"]}})
        return
    with get_driver() as driver:
        r = _get_entity(driver, "myth-rule", args.id, RULE_ATTRS)
        if not r:
            fail(f"No rule '{args.id}'. Rules are in the books now: try "
                 f"search-rules \"{args.id.rsplit('/', 1)[-1].replace('-', ' ')}\"")
        facets = {}
        for f in _rule_facets(driver, args.id):
            facets.setdefault(f["dim"], []).append(f["value"])
        r["facets"] = facets
        if args.linked:
            neighbours = []
            for nb in _rule_links(driver, args.id):
                full = _get_entity(driver, "myth-rule", nb["id"], RULE_ATTRS)
                if full:
                    neighbours.append(full)
            r["linked"] = neighbours
    out({"success": True, "rule": r})


def _facet_vocabulary(driver):
    """Every facet dimension in the rules graph and the values it takes."""
    vocab = {}
    for row in _fetch(driver, 'match $f isa myth-rule-facet, has myth-facet-dim $d, '
                              'has name $v; fetch { "dim": $d, "value": $v };'):
        vocab.setdefault(row["dim"], set()).add(row["value"])
    return {d: sorted(vs) for d, vs in sorted(vocab.items())}


def cmd_list_facets(args):
    """The facet vocabulary, so a query can be composed without guessing.

    query-rules used to accept any dim=value at all: an unknown facet simply
    matched nothing and the call returned success with an empty list, which
    reads exactly like "no such rule exists" and is how `effect=bypass-armour`
    (with a u) looked like a settled question for a while.
    """
    with get_driver() as driver:
        vocab = _facet_vocabulary(driver)
    if getattr(args, "dim", None):
        if args.dim not in vocab:
            fail("No facet dimension '%s'. Dimensions: %s"
                 % (args.dim, ", ".join(vocab)))
        out({"success": True, "dim": args.dim, "values": vocab[args.dim]})
    out({"success": True,
         "dimensions": {d: len(v) for d, v in vocab.items()},
         "facets": vocab})


def cmd_query_rules(args):
    """Live faceted fetch: pass --facet dim=value (repeatable). Rules matching
    more of the situation's facets rank first; --linked adds one link hop."""
    wanted = []
    for spec in (args.facet or []):
        if "=" not in spec:
            fail(f"Bad --facet '{spec}' (expected dim=value)")
        dim, _, value = spec.partition("=")
        wanted.append((dim.strip(), value.strip()))
    if not wanted:
        fail("Provide at least one --facet dim=value")

    with get_driver() as driver:
        # An unknown dim or value used to match nothing and return success,
        # which is indistinguishable from "there is no such rule". Check the
        # vocabulary first and say which half was wrong.
        vocab = _facet_vocabulary(driver)
        for dim, value in wanted:
            if dim not in vocab:
                fail("No facet dimension '%s'. Dimensions: %s"
                     % (dim, ", ".join(vocab)))
            if value not in vocab[dim]:
                fail("No value '%s' in facet dimension '%s'. Values: %s"
                     % (value, dim, ", ".join(vocab[dim])))

        scores = {}
        for dim, value in wanted:
            for row in _fetch(driver, f'''
                    match
                      $f isa myth-rule-facet, has name "{escape_string(value)}",
                          has myth-facet-dim "{escape_string(dim)}";
                      $rel isa myth-rule-tagged, links (rule: $r, facet: $f);
                      $r has id $i;
                    fetch {{ "id": $i }};'''):
                scores[row["id"]] = scores.get(row["id"], 0) + 1

        # Matching is ANY by default, ranked by how many facets a rule hits --
        # which is what the code has always done, whatever the docs said.
        # --match all narrows it to rules carrying every facet asked for.
        if getattr(args, "match", "any") == "all":
            scores = {rid: n for rid, n in scores.items() if n == len(wanted)}
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        if args.system:
            keep = set()
            for rid, _ in ranked:
                row = _fetch(driver, f'''
                    match $r isa myth-rule, has id "{escape_string(rid)}",
                          has myth-rule-system "{escape_string(args.system)}";
                    fetch {{ "id": $r.id }};''')
                if row:
                    keep.add(rid)
            ranked = [(rid, sc) for rid, sc in ranked if rid in keep]
        if args.limit and args.limit > 0:
            ranked = ranked[:args.limit]

        results = []
        seen = set(rid for rid, _ in ranked)
        for rid, score in ranked:
            full = _get_entity(driver, "myth-rule", rid, RULE_ATTRS)
            if not full:
                continue
            full["match_score"] = score
            facets = {}
            for f in _rule_facets(driver, rid):
                facets.setdefault(f["dim"], []).append(f["value"])
            full["facets"] = facets
            results.append(full)

        linked = []
        if args.linked:
            for rid, _ in ranked:
                for nb in _rule_links(driver, rid):
                    if nb["id"] not in seen:
                        seen.add(nb["id"])
                        full = _get_entity(driver, "myth-rule", nb["id"], RULE_ATTRS)
                        if full:
                            linked.append(full)

    out({"success": True, "facets": [f"{d}={v}" for d, v in wanted],
         "match": getattr(args, "match", "any"),
         "count": len(results), "rules": results, "linked": linked})


# ---------------------------------------------------------------------------
# The rules index -- full text of every book in a ruleset, searched by keyword
# and by meaning, always within ONE ruleset. See rules_index.py; the curated
# graph above holds the skeleton and our own powers, this holds the books.
# ---------------------------------------------------------------------------

def _campaign_ruleset():
    """The active campaign's declared ruleset, or None when there is no single
    campaign to ask (or no database). Never fails: rules lookups must work
    without a game in progress."""
    try:
        cid = os.getenv("MYTHRAS_CAMPAIGN") or DEFAULT_CAMPAIGN
        with get_driver() as driver:
            if not cid:
                rows = _fetch(driver, 'match $c isa myth-campaign, has id $i; fetch { "id": $i };')
                if len(rows) != 1:
                    return None
                cid = rows[0]["id"]
            rows = _fetch(driver, f'''match $c isa myth-campaign, has id "{escape_string(cid)}",
                                        has myth-system $s; fetch {{ "s": $s }};''')
        return rows[0]["s"] if rows else None
    except SystemExit:
        return None
    except Exception:
        return None


def _rules_ruleset(args):
    """(ruleset id, where it came from): --ruleset, else the campaign's, else
    the shipped default."""
    if getattr(args, "ruleset", None):
        return ri.canonical_ruleset(args.ruleset), "flag"
    camp = _campaign_ruleset()
    if camp:
        return ri.canonical_ruleset(camp), "campaign"
    return ri.DEFAULT_RULESET, "default"


def _campaign_ruleset_arg(args):
    """--ruleset (or the old --system) on a campaign command, checked against
    the installed rulesets; None when neither was given."""
    given = getattr(args, "ruleset", None) or getattr(args, "system", None)
    if not given:
        return None
    rid = ri.canonical_ruleset(given)
    known = [r["id"] for r in ri.list_rulesets()]
    if rid not in known:
        fail(f"No ruleset '{rid}'. Known rulesets: {', '.join(known)}. "
             "An owned ruleset appears once ingest-book has built it.")
    return rid


def _rules_call(fn, *a, **k):
    try:
        return fn(*a, **k)
    except (ri.RulesetError, ri.RulesHomeError, ri.IndexMissing, ri.IndexLocked) as exc:
        fail(str(exc))


def cmd_list_rulesets(args):
    rows = []
    for rs in _rules_call(ri.list_rulesets):
        state, why = _rules_call(ri.index_state, rs["id"])
        m = ri._manifest(rs["id"]) or {}
        rows.append({"id": rs["id"], "title": rs.get("title"), "licence": rs.get("licence"),
                     "origin": rs["origin"], "skeleton": rs.get("skeleton"),
                     "books": [b["id"] for b in rs["books"]],
                     "index": {"state": state, "why": why, "chunks": m.get("chunks"),
                               "built_at": m.get("built_at")}})
    out({"success": True, "rules_home": ri.rules_home(), "rulesets": rows})


def cmd_build_index(args):
    rid = ri.canonical_ruleset(args.ruleset)
    m = _rules_call(ri.build_index, rid, rebuild=bool(getattr(args, "rebuild", False)))
    out({"success": True, "ruleset": rid, "index": ri.index_dir(rid), "manifest": m})


def cmd_search_rules(args):
    query = " ".join((args.terms or []) + ([args.query] if args.query else [])).strip()
    if not query:
        fail("search-rules needs a query: search-rules \"can I add DEX to sling damage\"")
    rid, source = _rules_ruleset(args)
    hits, mode, why = _rules_call(ri.search_with_mode, query, rid, limit=args.limit or 5,
                                  book=args.book, facets=args.facet)
    res = {"success": True, "ruleset": rid, "ruleset_from": source, "query": query,
           "mode": mode, "count": len(hits), "results": hits}
    if args.facet:
        res["facets"] = args.facet
    if why:
        res["note"] = (f"keyword-only search ({why}). Paraphrases match less well: "
                       "search the rule's own words, or get-passage a hit's id.")
    out(res)


def cmd_browse_rules(args):
    """Where in play the rules apply. No --facet: every facet in the ruleset
    with its section count. With --facet (repeatable, all must match): those
    sections' headings, pages and ids -- get-passage reads one."""
    rid, source = _rules_ruleset(args)
    r = _rules_call(ri.browse_facets, rid, args.facet, limit=args.limit or 50)
    out({"success": True, "ruleset_from": source, **r})


def cmd_ingest_book(args):
    """An owner's PDF into their own rules home: extract, add the book to an
    owned ruleset, build its index. --check shows the section tree and writes
    nothing. The text never leaves this machine."""
    import pdf_ingest
    pdf = os.path.expanduser(args.pdf)
    if not os.path.isfile(pdf):
        fail(f"No such PDF: {pdf}")
    r = _rules_call(pdf_ingest.ingest_book, pdf, args.book_id, args.title or args.book_id,
                    args.ruleset, skeleton=args.skeleton, check=bool(args.check))
    if r.get("check"):
        # The section tree is for the owner's eyes: headings and pages, no text.
        r["sections"] = r["sections"][: args.show or 80]
    else:
        r.pop("sections", None)
    out({"success": True, **r})


def cmd_get_skeleton(args):
    """The bare bones of the active ruleset and where the detail lives. Load it
    once at session start; drill down with get-passage or search-rules."""
    rid, source = _rules_ruleset(args)
    sk = _rules_call(ri.resolve_skeleton, rid)
    out({"success": True, "ruleset": rid, "ruleset_from": source,
         "skeleton": sk["skeleton"], "borrowed": sk["borrowed"],
         "entries": sk["entries"], "text": ri.render_skeleton(sk)})


def cmd_get_passage(args):
    rid, source = _rules_ruleset(args)
    p = _rules_call(ri.get_passage, args.id, rid)
    out({"success": True, "ruleset": rid, "ruleset_from": source, "passage": p})


# Pacing. A game that has stopped rolling dice has usually stopped being a game,
# and the drift is gradual enough that no written rule catches it: one scene in a
# room is fine, the second is justified by the first, the third is a
# continuation. Nothing is wrong at any single step and nobody has rolled for
# forty minutes.
#
# The data was always in the journal. Every event carries a type, so a run of
# talking scenes with no skill-roll or combat between them is the signal.
PACING_WARN_AT = 3
PACING_PHYSICAL = {"skill-roll", "combat"}
# Bookkeeping is not a scene and must not inflate the streak, or every session
# boundary would read as drift.
PACING_IGNORED = {"gm-note", "session-start", "session-end"}


def pacing_streak(events):
    """How many scenes have run, most recent first, since anything was rolled.

    Counts only what happened at the table: `played` and `reported` events.
    Offscreen beats are world movement, not scenes.
    """
    streak = 0
    for e in reversed(list(events)):
        if (e.get("visibility") or "played") not in ("played", "reported"):
            continue
        kind = e.get("type")
        if kind in PACING_IGNORED:
            continue
        if kind in PACING_PHYSICAL:
            break
        streak += 1
    return streak


# The companion signal, and it measures something the streak above cannot see:
# whether the player character is doing anything or merely attending.
#
# A scene with three or more NPCs in it is a committee. Rolls keep happening in
# a committee -- they are just rolls to persuade somebody -- so the dice do not
# redeem it, and the PC quietly becomes a courier of narrative between people
# who hold all the insights.
COMMITTEE_AT = 3
COMMITTEE_CAST = 3


def committee_streak(events):
    """Consecutive recent scenes with a cast of three or more.

    Counts what happened at the table, same as pacing_streak. Bookkeeping is
    skipped; a scene with a small cast breaks the run.
    """
    streak = 0
    for e in reversed(list(events)):
        if (e.get("visibility") or "played") not in ("played", "reported"):
            continue
        if e.get("type") in PACING_IGNORED:
            continue
        if len(e.get("who") or []) >= COMMITTEE_CAST:
            streak += 1
        else:
            break
    return streak


def committee_warning(streak):
    """The nudge. Asks the question rather than naming the fault."""
    if streak < COMMITTEE_AT:
        return None
    return (f"{streak} scenes in a row with three or more NPCs present. Ask "
            "what the player character can do here that nobody else in the "
            "room can -- and if the answer is 'walk to the next room', cut.")


def pacing_warning(streak):
    """The nudge, or None. Says what to do rather than what went wrong."""
    if streak < PACING_WARN_AT:
        return None
    return (f"{streak} scenes since anything was rolled. Consider cutting to "
            "something physical, with jeopardy, happening to somebody they "
            "care about -- a scene where nothing can go wrong is a summary, "
            "not a scene.")


def cmd_get_context(args):
    """Everything needed to resume a campaign: campaign state, PCs (full sheets),
    NPCs (names), locations, factions, active encounters, recent events."""
    with get_driver() as driver:
        camp = _get_entity(driver, "myth-campaign", args.campaign,
                           ["myth-system", "description", "content",
                            "myth-game-date", "myth-current-scene",
                            "myth-session-number", "myth-time-index"])
        if not camp:
            fail(f"No campaign '{args.campaign}'")
        camp["myth-system"] = ri.canonical_ruleset(camp.get("myth-system"))
        camp["ruleset"] = camp["myth-system"]

        def members(entity_type, extra=""):
            return _fetch(driver, f'''
                match
                  $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
                  (campaign: $camp, element: $e) isa myth-campaign-membership;
                  $e isa {entity_type}, has id $i, has name $n{extra};
                fetch {{ "id": $i, "name": $n }};''')

        chars = _fetch(driver, f'''
            match
              $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
              (campaign: $camp, element: $c) isa myth-campaign-membership;
              $c isa myth-character, has id $i, has name $n,
                 has myth-char-type $t, has myth-status $s;
            fetch {{ "id": $i, "name": $n, "type": $t, "status": $s }};''')
        if _current_storyline():
            for row in chars:
                temporal = _get_entity(driver, "myth-character", row["id"], ["myth-status"])
                row["status"] = temporal.get("myth-status") if temporal else row["status"]
        compact = getattr(args, "compact", False)
        active_pcs = [r for r in chars if r["type"] == "pc" and r["status"] == "active"]
        if _current_storyline():
            selected_ids = set(st.csv(_current_storyline().get("myth-played-pcs")))
            active_pcs = [r for r in active_pcs if r["id"] in selected_ids]
        if compact:
            pcs = [_combat_card(_load_character(driver, r["id"])) for r in active_pcs]
        else:
            pcs = [_load_character(driver, r["id"]) for r in active_pcs]

        # Where each PC is standing. Carried on the combat card because staging
        # is decided by presence: a PC whose location never changes is a PC the
        # GM has stopped running, and that has to be visible every scene rather
        # than discoverable only by asking.
        for card in pcs:
            rows = _fetch(driver, f"""
                match
                  $c isa myth-character, has id "{escape_string(card['id'])}";
                  (located: $c, location: $l) isa myth-presence;
                  $l has id $li, has name $ln;
                fetch {{ "id": $li, "name": $ln }};""")
            location = _location_at(driver, card["id"])
            card["location"] = location["id"] if location else None
            card["location_name"] = location["name"] if location else None
        # Only NPCs still in play. Without the status filter every NPC ever
        # spawned -- the dead, the one-scene guards -- stays in the save file
        # for good, which is both a token leak and a canon-confusion source.
        npcs = [r for r in chars if r["type"] != "pc" and r["status"] == "active"]
        # One line each for what the NPCs are up to. Without this the save file
        # is a list of names and the world cannot be described as moving --
        # only as standing still.
        cur_session = camp.get("myth-session-number")
        for n in npcs:
            line = wt.doing_line(_extras(driver, n["id"]).get("doing"),
                                 current_session=cur_session)
            if line:
                n["doing"] = line
        # Retired and dead PCs, NAMED. They used to be filtered out entirely
        # while their events stayed in the log with no visible owner, which is
        # exactly how one crew's history gets attributed to the crew on screen.
        former_pcs = [r for r in chars
                      if r["type"] == "pc" and r["status"] != "active"]

        encounters = _fetch(driver, f'''
            match
              $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
              (campaign: $camp, element: $e) isa myth-campaign-membership;
              $e isa myth-encounter, has id $i, has name $n, has myth-encounter-status $s;
            fetch {{ "id": $i, "name": $n, "status": $s }};''')

        if _current_storyline():
            scoped = _current_storyline()
            kept = []
            for encounter in encounters:
                meta = _storyline_store.raw_get(driver, "myth-encounter", encounter["id"],
                                                ["myth-storyline-id", "myth-time-index"]) or {}
                if meta.get("myth-storyline-id") in (None, scoped["id"]) and st.at_or_before(meta.get("myth-time-index"), scoped["myth-time-index"]):
                    kept.append(encounter)
            encounters = kept
        events = _fetch(driver, f'''
            match
              $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
              (campaign: $camp, element: $e) isa myth-campaign-membership;
              $e isa myth-game-event, has id $i, has description $d,
                 has myth-event-type $t, has created-at $ts;
              try {{ $e has myth-session-number $sn; }};
              {_opt(driver, "$e", ("myth-event-visibility", "vis"),
                                 ("myth-canon-status", "cs"))}
            fetch {{ "id": $i, "summary": $d, "type": $t, "at": $ts,
                     "session": $sn{_optf(driver,
                         ("myth-event-visibility", "vis", "visibility"),
                         ("myth-canon-status", "cs", "canon"))} }};''')
        events = _scope_events(driver, events, args.campaign)
        participants = _event_participants(driver, args.campaign)
        recent_n = 5 if compact else 15
        # Bookkeeping notes are not play. Three of the last five events were GM
        # corrections at one point, which buried the actual fiction.
        fiction = wt.filter_log(events, fiction_only=True)
        recent = sorted(fiction, key=lambda r: str(r["at"]))[-recent_n:]
        # Offscreen developments the party has not met yet -- the GM's own
        # standing reminder of what is moving. Never player-facing.
        offscreen = [e for e in wt.filter_log(events, visibility="offscreen")
                     if (e.get("session") or 0) >= (camp.get("myth-session-number") or 0) - 1]
        offscreen = sorted(offscreen, key=lambda r: str(r["at"]))[-5:]
        # Pacing: surfaced here because this is what a GM loads at the start of
        # a session and again mid-play.
        ordered = sorted(wt.filter_log(events), key=lambda r: str(r["at"]))
        for e in ordered:
            e.setdefault("who", [n for _, n in participants.get(e["id"], [])])
        streak = pacing_streak(ordered)
        committee = committee_streak(ordered)
        pacing = {"scenes_since_a_roll": streak,
                  "warning": pacing_warning(streak),
                  "committee_scenes": committee,
                  "committee_warning": committee_warning(committee)}

        # Whose scene was this. The cheapest guard in the system against
        # attributing one crew's history to another.
        for e in recent:
            who = [n for _, n in participants.get(e["id"], [])]
            if who:
                e["who"] = who

        # Date each former PC by the last session they actually appear in, so a
        # retired crew reads as a closed chapter rather than a list of names.
        last_seen = {}
        for e in events:
            for pid, _ in participants.get(e["id"], []):
                s = e.get("session")
                if s is not None and s > last_seen.get(pid, 0):
                    last_seen[pid] = s
        former = [{"id": r["id"], "name": r["name"], "status": r["status"],
                   "last_session": last_seen.get(r["id"])}
                  for r in former_pcs][:6]

        result = {"success": True, "campaign": camp, "player_characters": pcs,
                  "npcs": npcs, "locations": members("myth-location"),
                  "factions": members("myth-faction"),
                  "encounters": [e for e in encounters if e["status"] == "active"],
                  "recent_events": recent,
                  "pacing": pacing}
        if former:
            result["former_player_characters"] = former
        if offscreen:
            result["offscreen_since"] = [
                {"summary": e["summary"], "session": e.get("session")}
                for e in offscreen]

        # The living world: what is in motion, and what is already due. Kept
        # small enough for compact mode -- a resumed session must know what the
        # world is mid-way through doing, not just where the party is standing.
        agendas = [a for a in _campaign_agendas(driver, args.campaign)
                   if a["status"] in ("active", "pending")]
        agendas.sort(key=lambda a: (-a["priority"], a["title"]))
        result["agendas"] = [
            {"id": a["id"], "title": a["title"],
             "holder": (a.get("holder") or {}).get("name"),
             "clock": f'{a["clock"]["filled"]}/{a["clock"]["size"]}',
             "priority": a["priority"], "status": a["status"]}
            for a in agendas]
        now = camp.get("myth-time-index")
        if now is not None:
            clocks = {a["id"]: a["clock"]["filled"] for a in agendas}
            active_ids = {a["id"] for a in agendas}
            pending = [b for b in _campaign_beats(driver, args.campaign)
                       if b["agenda"] is None or b["agenda"] in active_ids]
            pc_ids, pc_places = _pc_presence(driver, args.campaign)
            result["world_clock"] = eng.format_time_key(now)
            # The plan rides on the save file. Read-it-once is how the world's
            # physical laws and everybody's pronouns got missed, and the thing
            # that must never decay out of context is not what happened but
            # what the whole of it is FOR.
            result["arc"] = _campaign_arc(driver, args.campaign, now)
            result["due_beats"] = [
                {"id": b["id"], "title": b["title"], "when": b["when"],
                 "place": b["place_name"], "agenda": b["agenda_title"],
                 "staging": eng.beat_staging(b, pc_places, pc_ids)}
                for b in eng.due_beats(pending, now, clocks)]

        # Prepared adventures within the players' reach: what to pitch first,
        # and what may start the moment they step into it.
        result["templates"] = _templates_near(driver, args.campaign)

        # The lore index is a big static block. In compact mode skip it
        # entirely (use list-lore on demand); only emit it for full context.
        if not compact:
            lore = _fetch(driver, f'''
                match
                  $camp isa myth-campaign, has id "{escape_string(args.campaign)}";
                  (campaign: $camp, element: $l) isa myth-campaign-membership;
                  $l isa myth-lore, has id $i, has name $n,
                     has myth-lore-category $c, has myth-lore-visibility $v;
                  {_opt(driver, "$l", ("myth-canon-status", "cs"))}
                fetch {{ "id": $i, "title": $n, "category": $c, "visibility": $v
                         {_optf(driver, ("myth-canon-status", "cs", "canon"))} }};''')
            result["lore_index"] = sorted(lore, key=lambda r: (r["category"], r["title"]))

    out(result)


# ---------------------------------------------------------------------------
# Campaign publishing (export / import file trees) -- see campaign_io.py
# ---------------------------------------------------------------------------

def cmd_export_campaign(args):
    import campaign_io
    campaign_io.cmd_export(args)


def cmd_import_campaign(args):
    import campaign_io
    campaign_io.cmd_import(args)


# Everything linked into a campaign by myth-campaign-membership. Deleting these
# also removes the relations they play a role in, since a relation with no
# remaining roleplayers does not survive.
CAMPAIGN_MEMBER_TYPES = [
    "myth-storyline",
    "myth-game-event", "myth-encounter", "myth-beat", "myth-agenda", "myth-fact",
    "myth-lore", "myth-character", "myth-creature-template", "myth-location",
    "myth-faction",
]


def cmd_delete_campaign(args):
    """Permanently remove a campaign and everything linked to it."""
    with get_driver() as driver:
        camp = _get_entity(driver, "myth-campaign", args.campaign,
                           ["myth-game-date", "myth-session-number"])
        if not camp:
            fail(f"No campaign '{args.campaign}'")

        cid = escape_string(args.campaign)
        counts = {}
        for etype in CAMPAIGN_MEMBER_TYPES:
            rows = _fetch(driver, f"""
                match
                  $c isa myth-campaign, has id "{cid}";
                  (campaign: $c, element: $e) isa myth-campaign-membership;
                  $e isa {etype}, has id $ei;
                fetch {{ "ei": $ei }};""")
            counts[etype] = len(rows)

        if not args.yes:
            fail(f"Refusing to delete '{camp['name']}' ({sum(counts.values())} elements, "
                 f"{counts.get('myth-game-event', 0)} journal events) without --yes")

        for etype in CAMPAIGN_MEMBER_TYPES:
            if not counts[etype]:
                continue
            _write(driver, f"""
                match
                  $c isa myth-campaign, has id "{cid}";
                  (campaign: $c, element: $e) isa myth-campaign-membership;
                  $e isa {etype};
                delete $e;""")
        _write(driver, f'match $c isa myth-campaign, has id "{cid}"; delete $c;')

    out({"success": True, "deleted": args.campaign, "name": camp["name"],
         "elements": {k: v for k, v in counts.items() if v}})


# ---------------------------------------------------------------------------
# Argparse
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Flag ergonomics
# ---------------------------------------------------------------------------
# The CLI grew one command at a time and the flag names drifted: a fact is
# --id in get-fact and --fact in who-knows; a location is --location in
# move-character and --at in add-beat; and --at means an ISO timestamp in
# log-event but a location id in list-beats. Rather than rename anything and
# break the campaign package, every canonical flag gains the alias somebody
# will actually reach for, and the alias is folded onto the canonical name
# before dispatch.

ALIASES = {
    # command: {alias: canonical dest}
    "get-character":     {"--character": "id"},
    "update-character":  {"--character": "id"},
    "brief":             {"--character": "id"},
    "roll-skill":        {"--character": "id"},
    "apply-damage":      {"--character": "id"},
    "award-experience":  {"--character": "id"},
    "improve-skill":     {"--character": "id"},
    "heal":              {"--character": "id"},
    "move-character":    {"--character": "id", "--to": "location"},
    "character-view":    {"--character": "id"},
    "join-faction":      {"--character": "id"},
    "get-fact":          {"--fact": "id"},
    "establish-fact":    {"--fact": "id"},
    "supersede-fact":    {"--fact": "id"},
    "revise-fact":       {"--fact": "id"},
    "get-agenda":        {"--agenda": "id"},
    "advance-agenda":    {"--agenda": "id"},
    "update-agenda":     {"--agenda": "id"},
    "set-agenda-status": {"--agenda": "id"},
    "revise-beat":       {"--beat": "id", "--place": "at"},
    "fire-beat":         {"--beat": "id"},
    "add-beat":          {"--place": "at"},
    "list-beats":        {"--place": "at"},
    "get-lore":          {"--lore": "id"},
    "link-lore":         {"--lore": "id"},
    "update-lore":       {"--lore": "id"},
    "update-location":   {"--location": "id"},
    "update-faction":    {"--faction": "id"},
    "log-event":         {"--when": "at"},
    "learn":             {"--character": "knower"},
    "forget":            {"--character": "knower"},
    "who-knows":         {"--id": "fact"},
    "add-consequence":   {"--id": "fact"},
    "require-fact":      {"--id": "fact"},
    "tick":              {"--when": "to"},
}

# Commands that genuinely need a campaign. Held as a set rather than
# required=True on each parser, so that inference gets a chance to run first.
NEEDS_CAMPAIGN = {
    "get-campaign", "set-scene", "update-campaign", "create-character",
    "import-characters", "export-characters", "list-characters", "add-location",
    "list-locations",
    "add-faction", "add-template", "spawn", "log-event", "add-lore", "list-lore",
    "add-agenda", "list-agendas", "advance-agenda", "set-agenda-status",
    "add-beat", "list-beats", "fire-beat", "tick", "add-fact", "list-facts",
    "get-fact", "establish-fact", "who-knows", "character-view", "supersede-fact",
    "cascade", "check-consistency", "get-log", "get-context", "export-campaign",
    # forecast and timeline were the only campaign-scoped commands that still
    # demanded --campaign, so `gm timeline` errored where every neighbour
    # defaulted. Their help already promised the default.
    "forecast", "timeline",
    "delete-campaign", "start-encounter",
}


# Canonical flags relaxed from required=True because an alias may supply them.
# main() enforces them again once aliases have been folded in.
RELAXED_REQUIRED = {}


def _install_aliases(sub):
    """Add the alias flags, hidden from --help so the canonical name stays the
    one people learn.

    Adding an alias means the canonical flag can no longer be required by
    argparse -- it would reject the call before the alias is ever read -- so
    it is relaxed here and re-enforced after resolution.
    """
    for cmd, mapping in ALIASES.items():
        parser = sub.choices.get(cmd)
        if parser is None:
            continue
        existing = {o for a in parser._actions for o in a.option_strings}
        for alias, canonical in mapping.items():
            if alias in existing:
                continue
            parser.add_argument(alias, dest="_alias_" + canonical.replace("-", "_"),
                                help=argparse.SUPPRESS)
            for action in parser._actions:
                if action.dest == canonical and action.required:
                    action.required = False
                    RELAXED_REQUIRED.setdefault(cmd, set()).add(canonical)


def _resolve_aliases(args):
    """Fold any alias value onto its canonical attribute, and complain if both
    were given and disagree."""
    for key in [k for k in vars(args) if k.startswith("_alias_")]:
        canonical = key[len("_alias_"):]
        val = getattr(args, key)
        delattr(args, key)
        if val is None:
            continue
        current = getattr(args, canonical, None)
        if current is not None and current != val:
            fail("--%s and its alias were both given and they disagree: %r vs %r"
                 % (canonical, current, val))
        setattr(args, canonical, val)
    # --system is the pre-1.3 name of --ruleset, and its values (mythras,
    # classic-fantasy) are the old names of rulesets. Fold both onto one
    # canonical ruleset id so every command sees the same thing.
    if hasattr(args, "system") or hasattr(args, "ruleset"):
        given = getattr(args, "ruleset", None) or getattr(args, "system", None)
        if given:
            canon = ri.canonical_ruleset(given)
            if hasattr(args, "system"):
                args.system = canon
            if hasattr(args, "ruleset"):
                args.ruleset = canon


CAMPAIGN_LIST_QUERY = (
    "match $c isa myth-campaign, has id $i, has name $n; "
    'fetch { "id": $i, "name": $n };'
)


def _resolve_campaign(args):
    """Fill --campaign in from MYTH_CAMPAIGN, or from the only campaign there
    is. A GM running one game should never have to type the id."""
    if not hasattr(args, "campaign") or getattr(args, "campaign", None):
        return
    env = os.environ.get("MYTH_CAMPAIGN")
    if env:
        args.campaign = env
        return
    with get_driver() as driver:
        rows = _fetch(driver, CAMPAIGN_LIST_QUERY)
    if len(rows) == 1:
        args.campaign = rows[0]["id"]
        return
    if not rows:
        fail("--campaign is required and there are no campaigns yet")
    listing = "; ".join("%s (%s)" % (r["id"], r["name"]) for r in rows)
    fail("--campaign is required. Set MYTH_CAMPAIGN, or pass one of: " + listing)



def build_parser():
    p = argparse.ArgumentParser(prog="mythras-gm",
                                description="Mythras Imperative GM engine with TypeDB persistence")
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("create-campaign")
    s.add_argument("--name", required=True)
    s.add_argument("--description")
    s.add_argument("--game-date")
    s.add_argument("--ruleset", help="ruleset for this campaign: see list-rulesets "
                                     "(default: mythras-imperative)")
    s.add_argument("--system", help="old name for --ruleset (mythras, classic-fantasy)")

    s = sub.add_parser("get-campaign")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")

    s = sub.add_parser("set-scene")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--scene", required=True)
    s.add_argument("--game-date")
    s.add_argument("--opposition", help="GM only: what the opposition does next, and what it wants")
    s.add_argument("--toward", help="GM only: the prepared scene or event this heads for")

    s = sub.add_parser("update-campaign",
                       help="Edit campaign name, premise, ruleset, game-date, "
                            "session number or world clock")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--name")
    s.add_argument("--description", help="the premise; get-context loads this every session")
    s.add_argument("--narrative", help="long-form notes (stored as content)")
    s.add_argument("--ruleset", help="the campaign's ruleset: see list-rulesets")
    s.add_argument("--system", help="old name for --ruleset (mythras, classic-fantasy)")
    s.add_argument("--game-date", help="prose date shown at the top of the save")
    s.add_argument("--session-number", type=int)
    s.add_argument("--session", type=int, dest="session",
                   help="alias for --session-number")
    s.add_argument("--time-index", type=int, help="numeric world clock; prefer tick in play")
    s.add_argument("--staging-notes", help="the world's physical laws -- the few "
                   "facts that would break the fiction if forgotten. Shown with "
                   "EVERY place brief, because locations do not nest")
    s.add_argument("--arc-file", help="path to the campaign's story.md; parses "
                   "the act skeleton (what each act is FOR and what it TAKES) "
                   "into the save, so the plan rides on get-context, forecast "
                   "and tick instead of being read once and forgotten")
    s.add_argument("--played", help="comma-separated ids of the PCs somebody is "
                   "actually playing. Beat staging counts only these -- a "
                   "campaign full of GM-run PCs otherwise marks every beat in "
                   "the world onscreen, which tells you nothing")

    s = sub.add_parser("set-knowledge",
                       help="Record what a character knows, thinks it meant, and feels")
    s.add_argument("--knower", required=True, help="character id")
    s.add_argument("--subject", required=True,
                   help="id of an event, lore entry, character, location or faction")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--depth", choices=["glimpsed", "knows", "can-prove"])
    s.add_argument("--route",
                   choices=["witnessed", "told", "shown", "inferred", "bought", "rumour"])
    s.add_argument("--note", help="THEIR reading of it -- may be flatly wrong")
    s.add_argument("--attitude", help="how they feel about it / what it makes them want")
    s.add_argument("--session", type=int, help="defaults to the campaign's current session")
    s.add_argument("--since", type=int,
                   help="world-clock index when they learned it; sets "
                        "myth-knowledge-since, which forecast and tick read")

    s = sub.add_parser("get-knowledge",
                       help="What a character knows, or who knows about a thing")
    s.add_argument("--knower", help="character id -- what do they know")
    s.add_argument("--subject", help="entity id -- who knows about this")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")

    s = sub.add_parser("retire-canon",
                       help="Mark a record no longer true, without deleting it")
    s.add_argument("--id", required=True)
    s.add_argument("--status", required=True,
                   choices=["live", "superseded", "retracted"])
    s.add_argument("--by", help="id of the record that replaces this one")

    sub.add_parser("list-campaigns")

    s = sub.add_parser("create-character")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--name", required=True)
    s.add_argument("--type", default="pc", choices=["pc", "npc", "creature"])
    # `humanoid` is the baseline body plan, not `avian`. This engine was
    # written for Veilwrack, a sky realm of winged Alar, so its body plan
    # became everyone's default -- and every other campaign produced winged
    # characters unless the GM remembered the flag. The sheet is valid, just
    # wrong, so nothing complains. A setting that wants wings asks for them.
    s.add_argument("--species", default="humanoid",
                   choices=["avian", "humanoid", "winged-quadruped"])
    s.add_argument("--stats", help='JSON {"STR":11,...}')
    s.add_argument("--roll", action="store_true")
    s.add_argument("--skills", help="JSON skill overrides/additions")
    s.add_argument("--combat-styles", help='JSON {"Style name": value}')
    s.add_argument("--equipment", help="JSON weapon/gear list")
    s.add_argument("--passions", help="JSON passions")
    s.add_argument("--armor", help='JSON {"Chest":4,...} AP by location')
    s.add_argument("--description")
    s.add_argument("--narrative")

    s = sub.add_parser("get-character")
    s.add_argument("--id", required=True)
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--compact", action="store_true",
                   help="Combat-card projection (state only; omits skills, "
                        "equipment, spells, prose)")
    s.add_argument("--brief", action="store_true",
                   help="Read this BEFORE playing a scene: score, doing, lore "
                        "written about them, and the last 5 events they were in. "
                        "No stat block.")

    s = sub.add_parser("set-doing", help="Record what an NPC is currently up to")
    s.add_argument("--id", required=True)
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--goal", help="one line: what they are trying to bring about")
    s.add_argument("--next", help="the very next concrete thing they will do")
    s.add_argument("--where")
    s.add_argument("--with", dest="with_", help="comma-separated character ids")
    s.add_argument("--blocked-by")
    s.add_argument("--did", help="append one line to the log (off-camera movement)")
    s.add_argument("--session", type=int, help="defaults to the campaign's current session")
    s.add_argument("--clear", action="store_true", help="empty the doing block")

    s = sub.add_parser("import-characters",
                       help="Import characters from a Mythras-family JSON sheet file")
    s.add_argument("--file", required=True,
                   help="JSON file: a sheet object or list of sheets "
                        "(stats/skills as list-of-dicts or flat dicts)")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--type", default="pc", choices=["pc", "npc", "creature"])

    s = sub.add_parser("export-characters",
                       help="Export characters to Roll20-upload JSON format")
    s.add_argument("--id", help="single character id")
    s.add_argument("--campaign", help="export all characters in a campaign")
    s.add_argument("--type", help="filter by pc/npc/creature when exporting a campaign")
    s.add_argument("--output", help="write to file instead of stdout")

    s = sub.add_parser("list-characters")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--type")

    s = sub.add_parser("list-locations",
                       help="The gazetteer index, and which places can be staged")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")

    s = sub.add_parser("brief",
                       help="How to play a person or a place. Read it before they speak, or before you describe it.")
    s.add_argument("--id", required=True)

    s = sub.add_parser("update-character")
    s.add_argument("--id", required=True)
    s.add_argument("--skills", help="JSON object; MERGED into the stored skills")
    s.add_argument("--equipment", help="JSON list; replaces the stored equipment")
    s.add_argument("--passions", help="JSON object; MERGED into the stored passions")
    s.add_argument("--extras", help="JSON object; MERGED into myth-extras-json "
                                    "(character scores live under the 'score' key)")
    s.add_argument("--attributes", help="JSON object; MERGED into myth-attributes-json "
                                        "(derived attributes: action_points, damage_modifier, ...)")
    s.add_argument("--replace-json", action="store_true",
                   help="replace --skills/--passions/--extras wholesale instead of merging "
                        "(destructive: deletes any key you do not supply)")
    s.add_argument("--fatigue")
    s.add_argument("--luck", type=int)
    s.add_argument("--magic-current", type=int, help="current magic points")
    s.add_argument("--experience-rolls", type=int)
    s.add_argument("--actor-notes",
                   help="how to PLAY them: bearing, speech, tell | wants, won't, because")
    s.add_argument("--extras-replace", action="store_true",
                   help="replace the extras bag instead of merging into it "
                        "(the narrow form of --replace-json)")
    s.add_argument("--status")
    s.add_argument("--description", help="one-line description (e.g. pronouns, role)")
    s.add_argument("--narrative", help="full rich-text backstory (stored as content)")
    s.add_argument("--spells", help="JSON spell lists, e.g. {\"binding\": [...], \"arcane\": [...]}")
    s.add_argument("--powers", help="JSON list of powers, e.g. "
                   "[{\"name\": \"Berserk\", \"rule\": \"magic/powers/berserk\"}]. "
                   "Powers carry everything the CFI spell list has no entry for")

    s = sub.add_parser("award-experience",
                       help="Add experience rolls to a character (1-3 per "
                            "session at a natural break point)")
    s.add_argument("--id", required=True)
    s.add_argument("--rolls", type=int,
                   help="how many to add; accumulates, default 1")

    s = sub.add_parser("improve-skill",
                       help="Spend an experience roll: 1d100+INT vs the skill, "
                            ">= gains 1d4+1%%, below gains +1%%")
    s.add_argument("--id", required=True)
    s.add_argument("--skill", required=True,
                   help="skill, combat style or passion; partial names resolve")
    s.add_argument("--roll", type=int,
                   help="use this d100 instead of rolling, for a table that "
                        "rolls its own dice")
    s.add_argument("--fumbled", action="store_true",
                   help="take the free +1%% for a skill fumbled in play; costs "
                        "no experience roll and makes no check")

    s = sub.add_parser("apply-damage")
    s.add_argument("--id", required=True)
    s.add_argument("--location", required=True)
    s.add_argument("--damage", type=int, required=True)
    s.add_argument("--ignore-armor", action="store_true")

    s = sub.add_parser("heal")
    s.add_argument("--id", required=True)
    s.add_argument("--location", required=True)
    s.add_argument("--amount", type=int, required=True)

    s = sub.add_parser("roll")
    s.add_argument("--dice", required=True)

    s = sub.add_parser("roll-skill")
    s.add_argument("--id", required=True)
    s.add_argument("--skill", required=True)
    s.add_argument("--difficulty", default="standard")
    s.add_argument("--augment", help="passion name to augment with (+20%% of value)")

    s = sub.add_parser("roll-opposed")
    s.add_argument("--id-a", required=True)
    s.add_argument("--skill-a", required=True)
    s.add_argument("--id-b", required=True)
    s.add_argument("--skill-b", required=True)
    s.add_argument("--difficulty-a", default="standard")
    s.add_argument("--difficulty-b", default="standard")

    s = sub.add_parser("start-encounter")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--name", required=True)
    s.add_argument("--description")

    s = sub.add_parser("add-combatant")
    s.add_argument("--encounter", required=True)
    s.add_argument("--character", required=True)

    s = sub.add_parser("roll-initiative")
    s.add_argument("--encounter", required=True)

    s = sub.add_parser("resolve-attack")
    s.add_argument("--encounter", required=True)
    s.add_argument("--attacker", required=True)
    s.add_argument("--defender", required=True)
    s.add_argument("--weapon")
    s.add_argument("--style")
    s.add_argument("--defense", default="parry", choices=["parry", "evade", "none"])
    s.add_argument("--defender-skill")
    s.add_argument("--parry-weapon")
    s.add_argument("--attacker-difficulty", default="standard")
    s.add_argument("--defender-difficulty", default="standard")
    s.add_argument("--location", help="override hit location (Choose Location effect)")
    s.add_argument("--no-ap", action="store_true", help="skip Action Point accounting")

    s = sub.add_parser("attack-roll",
                       help="Roll an attack and STOP so the winner can choose special effects")
    s.add_argument("--encounter", required=True)
    s.add_argument("--attacker", required=True)
    s.add_argument("--defender", required=True)
    s.add_argument("--weapon")
    s.add_argument("--style")
    s.add_argument("--defense", default="parry", choices=["parry", "evade", "none"])
    s.add_argument("--defender-skill")
    s.add_argument("--parry-weapon")
    s.add_argument("--attacker-difficulty", default="standard")
    s.add_argument("--defender-difficulty", default="standard")
    s.add_argument("--prone", action="store_true", help="winner is prone (gates Arise)")
    s.add_argument("--no-ap", action="store_true")

    s = sub.add_parser("resolve-effects",
                       help="Apply the chosen special effects, then roll damage")
    s.add_argument("--encounter", required=True)
    s.add_argument("--effect", action="append",
                   help="effect id; repeat for each taken ('none' for no effects)")
    s.add_argument("--location", help="required when choose-location is taken")

    s = sub.add_parser("next-round")
    s.add_argument("--encounter", required=True)

    s = sub.add_parser("get-encounter")
    s.add_argument("--encounter", required=True)

    s = sub.add_parser("end-encounter")
    s.add_argument("--encounter", required=True)
    s.add_argument("--summary")

    s = sub.add_parser("add-location")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--name", required=True)
    s.add_argument("--type")
    s.add_argument("--description")
    s.add_argument("--narrative")

    s = sub.add_parser("add-faction")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--name", required=True)
    s.add_argument("--description")
    s.add_argument("--narrative")

    s = sub.add_parser("update-location",
                       help="Update a location's text, name, type or staging notes")
    s.add_argument("--id", required=True)
    s.add_argument("--name")
    s.add_argument("--summary")
    s.add_argument("--narrative")
    s.add_argument("--type")
    s.add_argument("--staging-notes",
                   help="how to PLAY here: sense, shape, lives, hands, costs, turns")

    s = sub.add_parser("update-faction", help="Update a faction's text or name")
    s.add_argument("--id", required=True)
    s.add_argument("--name")
    s.add_argument("--summary")
    s.add_argument("--narrative")

    s = sub.add_parser("add-template")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--name", required=True)
    s.add_argument("--stats", required=True)
    # `humanoid` is the baseline body plan, not `avian`. This engine was
    # written for Veilwrack, a sky realm of winged Alar, so its body plan
    # became everyone's default -- and every other campaign produced winged
    # characters unless the GM remembered the flag. The sheet is valid, just
    # wrong, so nothing complains. A setting that wants wings asks for them.
    s.add_argument("--species", default="humanoid",
                   choices=["avian", "humanoid", "winged-quadruped"])
    s.add_argument("--skills")
    s.add_argument("--combat-styles")
    s.add_argument("--equipment")
    s.add_argument("--armor")
    s.add_argument("--description")
    s.add_argument("--narrative")

    s = sub.add_parser("spawn")
    s.add_argument("--template", required=True)
    s.add_argument("--name", required=True)
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")

    s = sub.add_parser("move-character")
    s.add_argument("--id", required=True)
    s.add_argument("--location", required=True)

    s = sub.add_parser("join-faction")
    s.add_argument("--id", required=True)
    s.add_argument("--faction", required=True)

    s = sub.add_parser("log-event")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--type", required=True,
                   choices=["scene", "combat", "skill-roll", "decision",
                            "gm-note", "session-start", "session-end"])
    s.add_argument("--summary", required=True)
    s.add_argument("--title", help="event name; defaults to the first 80 "
                                   "characters of --summary")
    s.add_argument("--narrative")
    s.add_argument("--session", type=int)
    s.add_argument("--visibility",
                   choices=["played", "reported", "offscreen", "meta"],
                   default="played",
                   help="where the camera was. offscreen = the party was not "
                        "there and learns of it only through consequences; "
                        "meta = bookkeeping about the game, not an event in it")
    s.add_argument("--involves", help="comma-separated entity ids")
    s.add_argument("--at", help="ISO timestamp (YYYY-MM-DDTHH:MM:SS) to record the "
                               "event at; defaults to now. Use to place an event in "
                               "story order rather than wall-clock order.")

    s = sub.add_parser("update-event", help="Amend an already-logged event in place")
    s.add_argument("--when", help="actual game date for temporal journal backfill")
    s.add_argument("--id", required=True)
    s.add_argument("--summary", help="one-line summary; also rewrites the name")
    s.add_argument("--narrative", help="full account (stored in content)")
    s.add_argument("--type",
                   choices=["scene", "combat", "skill-roll", "decision",
                            "gm-note", "session-start", "session-end"])
    s.add_argument("--session", type=int)
    s.add_argument("--visibility",
                   choices=["played", "reported", "offscreen", "meta"],
                   help="where the camera was; default played. offscreen = the party was not there and learns of it only through consequences")
    s.add_argument("--involves",
                   help="comma-separated entity ids to link (existing links kept)")
    s.add_argument("--at", help="ISO timestamp (YYYY-MM-DDTHH:MM:SS) to move the "
                               "event to. created-at is second-granular, so events "
                               "logged in one batch tie and get-log returns them in "
                               "arbitrary order; this is how story order is restored")

    s = sub.add_parser("add-lore", help="Add a worldbuilding lore entry to a campaign")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--title", required=True)
    s.add_argument("--category", required=True,
                   help="free-form: cosmology, species, culture, magic-system, careers, "
                        "history, religion, economy, bestiary, house-rules, ...")
    s.add_argument("--summary", help="one-line description")
    s.add_argument("--narrative", help="full rich-text content (markdown welcome)")
    s.add_argument("--visibility", default="player", choices=["player", "gm"])
    s.add_argument("--about", help="comma-separated entity ids this lore concerns")

    s = sub.add_parser("list-lore", help="Index of lore entries for a campaign")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--category")
    s.add_argument("--visibility", choices=["player", "gm"])
    s.add_argument("--include-retired", action="store_true",
                   help="include superseded/retracted entries")

    s = sub.add_parser("get-lore", help="Full text of one lore entry")
    s.add_argument("--id", required=True)

    s = sub.add_parser("link-lore", help="Link a lore entry to another entity")
    s.add_argument("--id", required=True)
    s.add_argument("--subject", required=True)

    s = sub.add_parser("update-lore", help="Update a lore entry's text or visibility")
    s.add_argument("--id", required=True)
    s.add_argument("--narrative")
    s.add_argument("--summary")
    s.add_argument("--visibility", choices=["player", "gm"])

    # --- Living world (agendas, clocks, beats) ---
    s = sub.add_parser("add-agenda",
                       help="Create a goal held by an NPC or faction, with a progress clock")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--holder", required=True,
                   help="character or faction id that wants this")
    s.add_argument("--title", required=True)
    s.add_argument("--goal", help="one-line statement of what they want")
    s.add_argument("--clock", type=int, default=6, help="segments to completion")
    s.add_argument("--filled", type=int, default=0, help="segments already filled")
    s.add_argument("--priority", type=int, default=3,
                   help="1-5; who acts first when agendas collide")
    s.add_argument("--status", default="active",
                   choices=["pending", "active", "achieved", "thwarted",
                            "abandoned", "dormant"])
    s.add_argument("--target", help="comma-separated ids this agenda is aimed at")
    s.add_argument("--narrative",
                   help="how they pursue it, and what would change their mind")

    s = sub.add_parser("list-agendas", help="Who wants what, and how close they are")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--holder")
    s.add_argument("--status")
    s.add_argument("--compact", action="store_true")

    s = sub.add_parser("get-agenda", help="One agenda in full, with its beats")
    s.add_argument("--id", required=True)

    s = sub.add_parser("advance-agenda", help="Fill clock segments toward completion")
    s.add_argument("--id", required=True)
    s.add_argument("--by", type=int, default=1)
    s.add_argument("--campaign", help="required with --note")
    s.add_argument("--note", help="journal a gm-note recording the movement")
    s.add_argument("--complete-status", default="achieved",
                   help="status to set when the clock fills (default: achieved)")

    s = sub.add_parser("update-agenda",
                       help="Edit an agenda's text, clock size or priority")
    s.add_argument("--id", required=True)
    s.add_argument("--title")
    s.add_argument("--goal", help="one-line statement of what they want")
    s.add_argument("--narrative", help="how they pursue it, and what would change their mind")
    s.add_argument("--clock", type=int, help="new clock size")
    s.add_argument("--filled", type=int, help="new filled segments")
    s.add_argument("--priority", type=int, help="1-5; who acts first when agendas collide")

    s = sub.add_parser("set-agenda-status", help="Mark an agenda achieved/thwarted/etc")
    s.add_argument("--id", required=True)
    s.add_argument("--status", required=True,
                   choices=["pending", "active", "achieved", "thwarted",
                            "abandoned", "dormant"])
    s.add_argument("--campaign", help="required with --note")
    s.add_argument("--note")

    s = sub.add_parser("add-beat",
                       help="Schedule the next concrete thing an agenda produces")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--agenda", required=True)
    s.add_argument("--title", required=True)
    s.add_argument("--when", help="time key, e.g. 'd-3/night' (day/watch)")
    s.add_argument("--trigger", default="time",
                   help="'time' (default) or 'clock>=N' to fire on agenda progress")
    s.add_argument("--at", help="location id where it happens")
    s.add_argument("--cast", help="comma-separated character/faction ids involved")
    s.add_argument("--onscreen-if", dest="onscreen_if",
                   help="prose note on what would put the PCs in the scene")
    s.add_argument("--summary")
    s.add_argument("--narrative")
    s.add_argument("--status", default="pending",
                   choices=["pending", "played", "narrated", "preempted",
                            "rewritten", "cancelled"])
    s.add_argument("--branches",
                   help="JSON declaring a PIVOT beat's possible outcomes and "
                        "what each does to the rest of the thread. Keys per "
                        "branch: activates, cancels (beat ids); establishes "
                        "(fact ids); advances (agenda-id:N); thwarts (agenda ids)")

    s = sub.add_parser("list-beats", help="What is about to happen, and where")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--pending", action="store_true")
    s.add_argument("--due", action="store_true", help="only beats already triggered")
    s.add_argument("--at", help="filter by location id")
    s.add_argument("--involving", help="filter by character id in the cast")

    s = sub.add_parser("revise-beat",
                       help="Bend a planned beat to match what play has made true")
    s.add_argument("--id", required=True)
    s.add_argument("--title")
    s.add_argument("--when")
    s.add_argument("--trigger")
    s.add_argument("--at", help="new location id ('' to clear)")
    s.add_argument("--cast", help="replacement cast ids ('' to clear)")
    s.add_argument("--onscreen-if", dest="onscreen_if")
    s.add_argument("--summary")
    s.add_argument("--narrative")
    s.add_argument("--status",
                   choices=["pending", "played", "narrated", "preempted",
                            "rewritten", "cancelled"])
    s.add_argument("--branches",
                   help="JSON declaring a PIVOT beat's possible outcomes and "
                        "what each does to the rest of the thread. Keys per "
                        "branch: activates, cancels (beat ids); establishes "
                        "(fact ids); advances (agenda-id:N); thwarts (agenda ids)")

    s = sub.add_parser("fire-beat", help="Resolve a beat and optionally journal it")
    s.add_argument("--id", required=True)
    s.add_argument("--outcome", required=True,
                   choices=["played", "narrated", "preempted", "rewritten",
                            "cancelled"])
    s.add_argument("--campaign", help="required with --log")
    s.add_argument("--log", action="store_true",
                   help="write a linked journal event for what happened")
    s.add_argument("--type", default="scene",
                   help="event type for --log (default: scene)")
    s.add_argument("--summary")
    s.add_argument("--narrative")
    s.add_argument("--session", type=int)
    s.add_argument("--advance", type=int,
                   help="also fill N segments on the parent agenda's clock")
    s.add_argument("--witnesses",
                   help="comma-separated ids who saw it and now know its facts")
    s.add_argument("--no-facts", dest="no_facts", action="store_true",
                   help="do not establish or retire this beat's facts")
    s.add_argument("--branch",
                   help="which declared outcome happened; applies that branch's "
                        "effects to the rest of the thread")
    s.add_argument("--no-move", action="store_true",
                   help="do NOT move the beat's cast to the beat's place. A "
                        "beat that happened, happened somewhere, to somebody, "
                        "so moving them is the default -- use this only when "
                        "the cast were demonstrably elsewhere")

    s = sub.add_parser("timeline",
                       help="Where the projection expects everybody to be, watch by watch")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--all", action="store_true", help="include past watches")

    s = sub.add_parser("sync-arc",
                       help="Reconcile the campaign's beats to an arc document")
    s.add_argument("--file", required=True, help="the arc markdown file")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--dry-run", action="store_true",
                   help="show the diff, change nothing")

    s = sub.add_parser("forecast",
                       help="The canonical thread: what happens if nobody interferes")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--all", action="store_true",
                   help="include beats already in the past")

    s = sub.add_parser("tick",
                       help="Advance world time; report what came due, onscreen or off")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    group = s.add_mutually_exclusive_group(required=True)
    group.add_argument("--to", help="time key, e.g. 'd-2/dawn'")
    group.add_argument("--minutes", type=int, help="advance the selected storyline by minutes")
    s.add_argument("--set-date", dest="set_date",
                   help="also update the campaign's prose game-date")
    s.add_argument("--rewind", action="store_true",
                   help="allow moving the world clock backwards")

    # --- Epistemics (facts, knowledge, reconciliation) ---
    s = sub.add_parser("add-fact",
                       help="Record one proposition about the world")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--statement", required=True,
                   help="the proposition, e.g. 'Santo carved Emmeralda'")
    s.add_argument("--title", help="short label (defaults to the statement)")
    s.add_argument("--status", default="not-yet-true",
                   choices=["not-yet-true", "established", "superseded"])
    s.add_argument("--truth", default="true", choices=["true", "false", "partial"],
                   help="a believed falsehood is still a fact node")
    s.add_argument("--when", help="time key it became true, e.g. 'd-3/night'")
    s.add_argument("--about", help="comma-separated ids this fact is about")
    s.add_argument("--origin", dest="origin",
                   help="id of the beat or event that produces it")
    s.add_argument("--narrative")
    s.add_argument("--learned-by", dest="learned_by",
                   help="comma-separated knower ids; only valid with "
                        "--status established, since nobody can know a future")
    s.add_argument("--certainty", default="knows",
                   choices=["knows", "believes", "suspects", "wrong"],
                   help="certainty for --learned-by")
    s.add_argument("--source", choices=["witnessed", "told", "deduced", "rumor"],
                   help="source for --learned-by")

    s = sub.add_parser("list-facts", help="The fact graph: what is true, and who knows")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--status")
    s.add_argument("--truth")
    s.add_argument("--about", help="filter to facts about this entity id")
    s.add_argument("--known-by", dest="known_by", help="filter to what this id knows")

    s = sub.add_parser("get-fact", help="One fact, with its knowers")
    s.add_argument("--id", required=True)
    s.add_argument("--campaign", help="include the list of who knows it")

    s = sub.add_parser("establish-fact",
                       help="Flip a fact from not-yet-true to established")
    s.add_argument("--id", required=True)
    s.add_argument("--campaign", help="run the consequence cascade after establishing")
    s.add_argument("--when", required=True, help="time key it became true")
    s.add_argument("--truth", choices=["true", "false", "partial"])
    s.add_argument("--learned-by", dest="learned_by",
                   help="comma-separated knower ids who learn this the moment "
                        "it becomes true -- the edge belongs in this call, not "
                        "a later one")
    s.add_argument("--certainty", default="knows",
                   choices=["knows", "believes", "suspects", "wrong"],
                   help="certainty for --learned-by")
    s.add_argument("--source", choices=["witnessed", "told", "deduced", "rumor"],
                   help="source for --learned-by")

    s = sub.add_parser("revise-fact",
                       help="Correct a fact's wording, truth or subjects (keeps its id)")
    s.add_argument("--id", required=True)
    s.add_argument("--statement")
    s.add_argument("--title")
    s.add_argument("--truth", choices=["true", "false", "partial"])
    s.add_argument("--status", choices=["not-yet-true", "established", "superseded"])
    s.add_argument("--narrative")
    s.add_argument("--about", help="replacement comma-separated subject ids")

    s = sub.add_parser("learn", help="Record that someone learned something")
    s.add_argument("--knower", required=True,
                   help="character or faction id, or a comma-separated list")
    s.add_argument("--fact", required=True)
    s.add_argument("--certainty", default="knows",
                   choices=["knows", "believes", "suspects", "wrong"])
    s.add_argument("--source", choices=["witnessed", "told", "deduced", "rumor"])
    s.add_argument("--at", help="time key learned (defaults to the world clock)")
    s.add_argument("--campaign", help="used to default --at to the world clock")
    s.add_argument("--force", action="store_true",
                   help="allow knowing a fact that has not been established")

    s = sub.add_parser("forget", help="Remove a knowledge edge")
    s.add_argument("--knower", required=True)
    s.add_argument("--fact", required=True)

    s = sub.add_parser("who-knows", help="Everyone who holds a given fact")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--fact", required=True)

    s = sub.add_parser("character-view",
                       help="What one character can legitimately act on")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--id", required=True)
    s.add_argument("--compact", action="store_true")

    s = sub.add_parser("add-consequence",
                       help="What an established fact does to somebody's intentions")
    s.add_argument("--fact", required=True)
    s.add_argument("--agenda", required=True)
    s.add_argument("--effect", required=True,
                   choices=list(eng.CONSEQUENCE_EFFECTS))
    s.add_argument("--amount", type=int, help="clock segments for stall/advance")

    s = sub.add_parser("supersede-fact",
                       help="Retire a fact, optionally naming what replaced it")
    s.add_argument("--id", required=True)
    s.add_argument("--by", help="id of the fact that replaces it")
    s.add_argument("--campaign", help="run the cascade afterwards")

    s = sub.add_parser("cascade",
                       help="Re-settle intentions and futures without moving time")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")

    s = sub.add_parser("require-fact",
                       help="Gate an agenda on its holder knowing something")
    s.add_argument("--agenda", required=True)
    s.add_argument("--fact", required=True)

    s = sub.add_parser("check-consistency",
                       help="Reconcile knowledge against facts, agendas and the clock")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")

    # --- Provisioning (no campaign; safe to run on session start) ---
    s = sub.add_parser("init-db",
                       help="Bring the install up: server, database, schema, rules (idempotent)")
    s.add_argument("--database", help="database name (default: $TYPEDB_DATABASE)")
    s.add_argument("--docker", action="store_true",
                   help="manage docker-compose.yml instead of the built-in native server")
    s.add_argument("--pull", action="store_true",
                   help="with --docker: allow a first-run image pull (slow; used by "
                        "/mythras-gm:setup, never by the hook). No effect otherwise -- "
                        "the native server's ~25MB download always runs inline.")
    s.add_argument("--no-docker", action="store_true",
                   help="manage nothing; assume a TypeDB you already run will be listening "
                        "(despite the name, this also skips the native server -- it predates it)")

    s = sub.add_parser("stop-db",
                       help="Stop the native TypeDB server this CLI started (no effect on --docker)")

    s = sub.add_parser("load-schema",
                       help="Define the myth- schema into the database (idempotent)")
    s.add_argument("--file", help="path to a .tql file (default: skill's schema.tql)")
    s.add_argument("--database", help="database name (default: $TYPEDB_DATABASE)")

    s = sub.add_parser("doctor",
                       help="Check the install end to end and say what is wrong")
    s.add_argument("--json", action="store_true",
                   help="machine-readable output only (no summary line)")

    # --- Rules graph (global, faceted) ---
    s = sub.add_parser("load-rules",
                       help="(Re)build the curated graph (skeleton + our powers) for one ruleset")
    s.add_argument("--dir", help="rules directory (default: skill's rules/)")
    s.add_argument("--ruleset", help="the ruleset to load (default: mythras-imperative)")
    s.add_argument("--system", help="old name for --ruleset")

    s = sub.add_parser("list-rules",
                       help="Lean rule index (id/title/domain/topic); the orientation TOC")
    s.add_argument("--category")
    s.add_argument("--ruleset", help="restrict to one ruleset (default: all)")
    s.add_argument("--system", help="old name for --ruleset")
    s.add_argument("--facets", action="store_true",
                   help="include each piece's facet tags (heavier output)")
    s.add_argument("--dim", help="filter by facet dimension (with --value)")
    s.add_argument("--value", help="filter by facet value (with --dim)")

    s = sub.add_parser("get-rule", help="Full text of one rule piece")
    s.add_argument("--id", required=True)
    s.add_argument("--linked", action="store_true",
                   help="also return one hop of linked rule pieces")

    s = sub.add_parser("list-facets",
                       help="The facet vocabulary: every dimension and its values")
    s.add_argument("--dim", help="just this dimension's values")

    s = sub.add_parser("query-rules",
                       help="Live faceted fetch: --facet dim=value (repeatable)")
    s.add_argument("--facet", action="append",
                   help="dim=value; repeat to AND/rank across facets")
    s.add_argument("--ruleset", help="restrict to one ruleset (default: all)")
    s.add_argument("--system", help="old name for --ruleset")
    s.add_argument("--linked", action="store_true",
                   help="append one hop of myth-rule-link neighbours")
    s.add_argument("--limit", type=int, default=0,
                   help="cap the number of ranked rules returned (0 = all)")
    s.add_argument("--match", choices=["any", "all"], default="any",
                   help="any (default): rules matching at least one facet, "
                        "ranked by how many they hit. all: only rules "
                        "carrying every facet asked for")

    # --- Rules index (full text, per ruleset) ---
    s = sub.add_parser("list-rulesets",
                       help="Shipped and owned rulesets, their books, and index state")

    s = sub.add_parser("build-index",
                       help="Build or refresh one ruleset's search index")
    s.add_argument("--ruleset", required=True)
    s.add_argument("--rebuild", action="store_true",
                   help="rebuild even if the index is current")

    s = sub.add_parser("search-rules",
                       help="Search a ruleset's full text by keyword and meaning; "
                            "cited snippets (default: the campaign's ruleset)")
    s.add_argument("terms", nargs="*", default=[], help="the question, in plain words")
    s.add_argument("--query", help="the question (alternative to positional words)")
    s.add_argument("--ruleset", help="default: the active campaign's, else mythras-imperative")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--book", help="only this book id within the ruleset")
    s.add_argument("--facet", action="append",
                   help="only sections tagged with it, e.g. phase=combat-round; repeat to AND")

    s = sub.add_parser("browse-rules",
                       help="The ruleset's facets with counts, or the sections that carry "
                            "every --facet given (headings and ids, no text)")
    s.add_argument("--ruleset", help="default: the active campaign's, else mythras-imperative")
    s.add_argument("--facet", action="append", help="e.g. phase=chargen; repeat to AND")
    s.add_argument("--limit", type=int, default=50)

    s = sub.add_parser("ingest-book",
                       help="Index a rulebook PDF you own, locally, into an owned ruleset "
                            "(needs: uv sync --extra ingest)")
    s.add_argument("--pdf", required=True)
    s.add_argument("--book-id", required=True, help="short id, e.g. classic-fantasy")
    s.add_argument("--title", help="the book's title, used in citations")
    s.add_argument("--ruleset", required=True, help="owned ruleset to add it to, e.g. cf")
    s.add_argument("--skeleton", help="ORC skeleton a NEW ruleset borrows: cfi or mythras-imperative")
    s.add_argument("--check", action="store_true",
                   help="show the section tree and chunk count; write nothing")
    s.add_argument("--show", type=int, default=80, help="sections to list with --check")

    s = sub.add_parser("get-skeleton",
                       help="The ruleset's bare bones and where to look; load once per session")
    s.add_argument("--ruleset", help="default: the active campaign's, else mythras-imperative")

    s = sub.add_parser("get-passage", help="Full text of one search result, with its citation")
    s.add_argument("--id", required=True)
    s.add_argument("--ruleset", help="default: the active campaign's, else mythras-imperative")

    s = sub.add_parser("get-log")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--session", type=int)
    s.add_argument("--type")
    s.add_argument("--limit", type=int, default=15,
                   help="Return only the last N events (default 15; 0 = all)")
    s.add_argument("--full", action="store_true",
                   help="include the event name and the narrative "
                        "(verbatim dialogue), not just the summary")
    s.add_argument("--involving", help="comma-separated entity ids; events any of "
                                       "them took part in (OR)")
    s.add_argument("--known-to", help="character id; events this character took part "
                                      "in AND could know about. Use this before "
                                      "giving a PC a fact.")
    s.add_argument("--since-session", type=int, help="events from session N onwards")
    s.add_argument("--visibility", choices=["played", "reported", "offscreen", "meta"],
                   help="filter by where the camera was")
    s.add_argument("--fiction-only", action="store_true",
                   help="exclude meta bookkeeping notes")
    s.add_argument("--include-retired", action="store_true",
                   help="include superseded/retracted records")

    s = sub.add_parser("get-context")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--compact", action="store_true",
                   help="Combat cards instead of full PC sheets, drop lore "
                        "index, last 5 events. ~13k -> ~1.5k tokens.")

    s = sub.add_parser("export-campaign",
                       help="Export a campaign to a publishable file tree")
    s.add_argument("--campaign", help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--output", required=True, help="directory to write")

    s = sub.add_parser("import-campaign",
                       help="Load a published campaign file tree into the database")
    s.add_argument("--path", required=True, help="campaign directory")
    s.add_argument("--name", help="override the campaign name")
    s.add_argument("--new-ids", action="store_true",
                   help="remap all entity ids (load alongside the original)")

    s = sub.add_parser("delete-campaign",
                       help="Permanently delete a campaign and everything in it")
    s.add_argument("--campaign", required=True,
                   help="defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database")
    s.add_argument("--yes", action="store_true",
                   help="required; without it the command reports what would be lost and stops")

    for name, parser_ in sub.choices.items():
        if name not in NEEDS_CAMPAIGN:
            continue
        for action in parser_._actions:
            if "--campaign" in action.option_strings:
                action.required = False
    at.add_parsers(sub)
    tt.add_parsers(sub)
    st.add_parsers(sub)
    _install_aliases(sub)
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    # Unconditional on purpose. Gating this on the command name shipped once and
    # silently handed campaign=None to six commands that take an optional
    # --campaign -- escape_string(None) is "", so they matched no campaign and
    # answered emptily instead of erroring, and Store.select bailed out before
    # the storyline guard could refuse.
    if hasattr(args, "campaign"):
        args.campaign = resolve_campaign(args.campaign)
    if not args.command:
        parser.print_help()
        sys.exit(1)
    _resolve_aliases(args)
    for dest in RELAXED_REQUIRED.get(args.command, ()):
        if getattr(args, dest, None) is None:
            alternatives = " or ".join(sorted(
                a for a, c in ALIASES.get(args.command, {}).items() if c == dest))
            fail("%s needs --%s (or %s)" % (args.command, dest, alternatives))
    if args.command in NEEDS_CAMPAIGN:
        _resolve_campaign(args)
    fn = globals().get("cmd_" + args.command.replace("-", "_"))
    if fn is None:
        fail(f"Unknown command: {args.command}")
    fn(args)


at.install(globals())
tt.install(globals())
st.install(globals())

if __name__ == "__main__":
    main()
