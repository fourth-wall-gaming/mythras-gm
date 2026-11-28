"""Adventure templates: prepared adventures that belong to no storyline.

A template is a thin record -- its start, its status and its preparation --
linked to ordinary agendas and beats. While it waits, its agendas are dormant
and its beats carry only an offset from the start ('+2/night'), so nothing in
it can fire. Starting it, on a pinned date or when its conditions are met,
gives every beat a real time and wakes the agendas; from then on the world
clock runs it like everything else, whether or not anybody is there.

Touching a running template needs nothing here: its beats stage onscreen or
offscreen from presence like any beat. Taking one up is `add-adventure
--from-template` in adventure_tools. See STORYLINES.md.
"""
from __future__ import annotations

import json

from storyline_tools import LOCAL_CASCADE

FINAL = ('achieved', 'thwarted', 'abandoned')
PART_TYPES = ('myth-agenda', 'myth-beat', 'myth-character', 'myth-location', 'myth-lore')


def install(ns):
    """Register the commands and the helpers _cascade and adventure_tools call."""
    eng = ns['eng']
    esc = ns['escape_string']

    def available(driver):
        return bool(ns['declared'](driver, 'myth-adventure-template-status'))

    def parts(driver, tid):
        found = {}
        for etype in PART_TYPES:
            rows = ns['_fetch'](driver, f'''
                match
                  $t isa myth-adventure-template, has id "{esc(tid)}";
                  (template: $t, part: $p) isa myth-adventure-template-part;
                  $p isa {etype}, has id $pi;
                fetch {{ "pi": $pi }};''')
            found[etype] = sorted(r['pi'] for r in rows)
        return found

    def record(driver, tid):
        t = ns['_get_entity'](driver, 'myth-adventure-template', tid,
                              ['description', 'content', 'myth-adventure-template-status',
                               'myth-adventure-template-start-json', 'myth-time-index'])
        if not t:
            return None
        p = parts(driver, tid)
        idx = t.get('myth-time-index')
        return {'id': tid, 'title': t['name'], 'summary': t.get('description'),
                'status': t.get('myth-adventure-template-status') or 'waiting',
                'start': json.loads(t.get('myth-adventure-template-start-json') or '{}'),
                'started_at': eng.format_time_key(idx) if idx is not None else None,
                'agendas': p['myth-agenda'], 'beats': p['myth-beat'],
                'cast': p['myth-character'], 'places': p['myth-location'],
                'plan': p['myth-lore'], 'preparation': t.get('content')}

    def campaign_templates(driver, cid):
        if not available(driver):
            return []
        rows = ns['_fetch'](driver, f'''
            match
              $camp isa myth-campaign, has id "{esc(cid)}";
              (campaign: $camp, element: $t) isa myth-campaign-membership;
              $t isa myth-adventure-template, has id $i;
            fetch {{ "i": $i }};''')
        return [record(driver, r['i']) for r in rows]

    def world(driver, cid):
        """What a start can wait on: true facts, who knows them, and PC contact."""
        facts = {f['id'] for f in ns['_campaign_facts'](driver, cid) if f['status'] == 'established'}
        knows = {(e.get('knower'), e.get('fact'))
                 for e in ns['_flatten_edges'](ns['_knowledge_edges'](driver, cid))}
        pc_ids, places = ns['_pc_presence'](driver, cid)
        people = set()
        for lid in places:
            rows = ns['_fetch'](driver, f'''
                match
                  $l isa myth-location, has id "{esc(lid)}";
                  (located: $c, location: $l) isa myth-presence;
                  $c isa myth-character, has id $ci;
                fetch {{ "ci": $ci }};''')
            people |= {r['ci'] for r in rows}
        return {'facts': facts, 'knows': knows, 'places': set(places),
                'people': people - set(pc_ids)}

    def start(driver, cid, tid, anchor):
        t = record(driver, tid)
        if not t:
            ns['fail'](f"No adventure template '{tid}'")
        if t['status'] != 'waiting':
            ns['fail'](f"'{t['title']}' is {t['status']}; a template starts once")
        gated = {r['agenda'] for r in ns['_agenda_requirements'](driver, cid)}
        clamped = []
        for bid in t['beats']:
            b = ns['_beat_record'](driver, bid)
            if not b.get('offset') or b.get('time_index') is not None:
                continue
            idx = eng.resolve_offset(b['offset'], anchor)
            days, watch = eng.parse_offset(b['offset'])
            if days == 0 and watch and eng.WATCHES.index(watch) < anchor % len(eng.WATCHES):
                clamped.append(bid)     # it would have been in the past: fires at once
            ns['_set_attr'](driver, 'myth-beat', bid, 'myth-time-index', idx, quote=False)
            ns['_set_attr'](driver, 'myth-beat', bid, 'myth-beat-when', eng.format_time_key(idx))
        woken = []
        for aid in t['agendas']:
            a = ns['_agenda_record'](driver, aid)
            if a and a['status'] == 'dormant' and aid not in gated:
                ns['_set_attr'](driver, 'myth-agenda', aid, 'myth-agenda-status', 'active')
                woken.append(aid)
        ns['_set_attr'](driver, 'myth-adventure-template', tid,
                        'myth-adventure-template-status', 'running')
        ns['_set_attr'](driver, 'myth-adventure-template', tid, 'myth-time-index', anchor, quote=False)
        eid = ns['generate_id']('myth-event')
        summary = f"Template started: {t['title']} at {eng.format_time_key(anchor)}"
        q = (f'insert $e isa myth-game-event, has id "{eid}", '
             f'has name "{esc(summary[:80])}", has description "{esc(summary)}", '
             f'has myth-event-type "gm-note", has created-at {ns["get_timestamp"]()}')
        if ns['declared'](driver, 'myth-event-visibility'):
            q += ', has myth-event-visibility "meta"'
        ns['_write'](driver, q + ';')
        ns['_link_to_campaign'](driver, cid, eid, 'myth-game-event')
        return {'id': tid, 'title': t['title'], 'started_at': eng.format_time_key(anchor),
                'clamped': clamped, 'woken_agendas': woken}

    def unreachable(driver, t):
        """Ids a waiting start names that can no longer be met."""
        dead = []
        for i in eng.start_targets(t['start']):
            if i.startswith('myth-char'):
                c = ns['_get_entity'](driver, 'myth-character', i, ['myth-status'])
                if not c or c.get('myth-status') == 'dead':
                    dead.append(i)
            elif i.startswith('myth-fact'):
                f = ns['_get_entity'](driver, 'myth-fact', i, ['myth-fact-status'])
                if not f or f.get('myth-fact-status') == 'superseded':
                    dead.append(i)
            elif not any(ns['_get_entity'](driver, ty, i, []) for ty in
                         ('myth-location', 'myth-character', 'myth-fact')):
                dead.append(i)
        return dead

    def settle(driver, cid, now):
        """Start what is due, spend what is finished, report what never can start.

        Called from _cascade on every tick; idempotent.
        """
        report = {'started_templates': [], 'spent_templates': [], 'unreachable_templates': []}
        templates = campaign_templates(driver, cid)
        if not templates or now is None:
            return report
        # A storyline behind the others is replaying dates the world has
        # passed. Starting a shared template there would give every beat a
        # time in the leaders' past; leave starts to the clock at the front.
        historical = LOCAL_CASCADE.get()
        w = None
        for t in templates:
            if t['status'] == 'waiting' and not historical:
                if t['start'].get('needs') is not None and w is None:
                    w = world(driver, cid)
                if eng.template_should_start(t['start'], now, w or {}):
                    # A pinned template starts at its pin even when the clock
                    # jumped past it, so its timetable does not slide.
                    pinned = t['start'].get('at')
                    s = start(driver, cid, t['id'], eng.parse_time_key(pinned) if pinned else now)
                    report['started_templates'].append(
                        {'id': t['id'], 'title': t['title'], 'when': s['started_at'],
                         'clamped': s['clamped']})
                    continue
                gone = unreachable(driver, t)
                if gone:
                    report['unreachable_templates'].append(
                        {'id': t['id'], 'title': t['title'], 'cannot_happen': gone})
            elif t['status'] == 'running' and t['agendas']:
                statuses = [(ns['_agenda_record'](driver, a) or {}).get('status') for a in t['agendas']]
                if all(s in FINAL for s in statuses):
                    ns['_set_attr'](driver, 'myth-adventure-template', t['id'],
                                    'myth-adventure-template-status', 'spent')
                    report['spent_templates'].append({'id': t['id'], 'title': t['title']})
        return report

    def summary(t):
        return {k: t[k] for k in ('id', 'title', 'status', 'summary', 'start', 'started_at')}

    def near(driver, cid, pc=None):
        """Waiting and running templates whose places, cast or start touch the players.

        With `pc`, near that one character; otherwise near the played PCs.
        """
        templates = [t for t in campaign_templates(driver, cid) if t['status'] != 'spent']
        if not templates:
            return []
        if pc:
            rows = ns['_fetch'](driver, f'''
                match
                  $c isa myth-character, has id "{esc(pc)}";
                  (located: $c, location: $l) isa myth-presence;
                  $l has id $li;
                fetch {{ "li": $li }};''')
            places = {r['li'] for r in rows}
            people = set()
            for lid in places:
                people |= {r['ci'] for r in ns['_fetch'](driver, f'''
                    match
                      $l isa myth-location, has id "{esc(lid)}";
                      (located: $c, location: $l) isa myth-presence;
                      $c isa myth-character, has id $ci;
                    fetch {{ "ci": $ci }};''')} - {pc}
        else:
            w = world(driver, cid)
            places, people = w['places'], w['people']
        reach = places | people
        return [summary(t) for t in templates
                if reach & (set(t['places']) | set(t['cast']) | set(eng.start_targets(t['start'])))]

    ns['_templates_near'] = near
    ns['_campaign_templates'] = campaign_templates
    ns['_template_record'] = record
    ns['_template_world'] = world
    ns['_start_template'] = start
    ns['_template_settle'] = settle

    # -- commands -------------------------------------------------------------
    def now_of(driver, cid):
        camp = ns['_get_entity'](driver, 'myth-campaign', cid, ['myth-time-index'])
        if not camp:
            ns['fail'](f"No campaign '{cid}'")
        return camp.get('myth-time-index')

    def start_template(args):
        with ns['get_driver']() as driver:
            if not available(driver):
                ns['fail']('This database predates adventure templates: run load-schema')
            if args.at:
                anchor = eng.parse_time_key(args.at)
            else:
                t = record(driver, args.id)
                pinned = (t or {}).get('start', {}).get('at')
                anchor = eng.parse_time_key(pinned) if pinned else now_of(driver, args.campaign)
            result = start(driver, args.campaign, args.id, anchor)
        ns['out']({'success': True, **result,
                   'guidance': 'It runs on the clock now. Tick to play it; its beats stage '
                               'onscreen or offscreen from presence like any other.'})

    def list_templates(args):
        with ns['get_driver']() as driver:
            if args.near:
                rows = near(driver, args.campaign, args.near)
            else:
                rows = [summary(t) for t in campaign_templates(driver, args.campaign)]
        if args.status:
            rows = [r for r in rows if r['status'] == args.status]
        ns['out']({'success': True, 'templates': rows})

    def get_template(args):
        with ns['get_driver']() as driver:
            t = record(driver, args.id) if available(driver) else None
            if not t:
                ns['fail'](f"No adventure template '{args.id}'")

            def named(etype, ids):
                return [{'id': i, 'name': (ns['_get_entity'](driver, etype, i, []) or {}).get('name')}
                        for i in ids]
            agendas = [ns['_agenda_record'](driver, a) for a in t['agendas']]
            beats = [ns['_beat_record'](driver, b) for b in t['beats']]
            t.update({
                'agendas': [{'id': a['id'], 'title': a['title'], 'status': a['status'],
                             'clock': a.get('clock')} for a in agendas if a],
                'beats': sorted(({k: b.get(k) for k in ('id', 'title', 'status', 'when', 'offset',
                                                         'trigger', 'place_name', 'summary')}
                                 for b in beats if b),
                                key=lambda b: (b['when'] is None, b['when'] or '', b['offset'] or '')),
                'cast': named('myth-character', t['cast']),
                'places': named('myth-location', t['places']),
                'plan': named('myth-lore', t['plan'])})
        ns['out']({'success': True, **t})

    ns['cmd_start_template'] = start_template
    ns['cmd_list_templates'] = list_templates
    ns['cmd_get_template'] = get_template


def add_parsers(sub):
    def campaign(p):
        p.add_argument('--campaign', help='defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database')
        return p
    p = campaign(sub.add_parser('start-template',
                                help='Start a waiting adventure template: fix its times and wake its agendas'))
    p.add_argument('--id', required=True, help='the template id')
    p.add_argument('--at', help="anchor time key (default: the pinned `at`, else now), e.g. 'd5/day'")
    p = campaign(sub.add_parser('list-templates',
                                help='Prepared adventure templates: waiting, running or spent'))
    p.add_argument('--status', choices=('waiting', 'running', 'spent'))
    p.add_argument('--near', help='a character id: only templates whose places, cast or start are near them')
    p = campaign(sub.add_parser('get-template',
                                help='One adventure template in full: start, agendas, beats, cast, places, plan'))
    p.add_argument('--id', required=True, help='the template id')
