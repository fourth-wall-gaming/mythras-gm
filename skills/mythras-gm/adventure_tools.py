"""Sagas, adventures and fixed history: the structure a storyline is played in.

A storyline's arc holds one act outline at a time, so before this module every
new adventure overwrote the last one and nothing recorded where an adventure
began or ended. Here each storyline keeps:

- a **saga line**, one sentence saying what this protagonist's story is about,
  which every adventure answers to;
- its **adventures**, each moving pitch -> chosen -> prepared -> active ->
  concluded, with the outline kept after the adventure ends;
- **what the player wants**, in their own words, carried to the next adventure;
- each adventure's **run page**, about 150 words on how it should be played;
- the **scene plan** made at each `set-scene`: what the opposition does next;
- a **readiness gate**: a scenario taken from a text is refused play until its
  cast, agendas, timeline, facts and acts are records in the save;
- a **fixed-history** check, because a storyline behind another one is playing
  dates that are already partly written.

Everything lives in the storyline's state document, so exports, imports and
splits carry it without a schema change. No dice or PC decisions are made here.
"""
from __future__ import annotations

import json
import re

from storyline_tools import CURRENT, decode

STATUSES = ('proposed', 'chosen', 'prepared', 'active', 'concluded', 'abandoned', 'declined')
# Where an adventure may go next. Ending states are terminal: a finished
# adventure is history, and a new one is proposed rather than reopened.
NEXT = {'proposed': {'chosen', 'declined'},
        'chosen': {'prepared', 'declined'},
        'prepared': {'active', 'chosen', 'declined'},
        'active': {'concluded', 'abandoned'},
        'declined': {'proposed'},
        'concluded': set(), 'abandoned': set()}
ENDED = ('concluded', 'abandoned')
SHOWN = 8  # fixed-history lines carried on tick; the command gives the rest
RUN_PAGE_LABELS = ('About', 'Dwell on', 'Humor', 'Clues', 'Pressure', "The hero's question")
STILL_AFTER = 3  # scene changes before an unmoved agenda is reported
RUN_PAGE_WORDS = 300  # it is sent with every load, so it has to stay a page


def run_page_from(path):
    """The page's text. ValueError if there is nothing in it, or too much."""
    with open(path, encoding='utf-8') as f:
        text = f.read().strip()
    words = len(text.split())
    if not words:
        raise ValueError(f'The run page {path} is empty')
    if words > RUN_PAGE_WORDS:
        raise ValueError(f'The run page is {words} words and rides on every load: '
                         f'keep it under {RUN_PAGE_WORDS}, about 150 is right')
    return text


def run_page_gaps(a):
    """What an adventure's run page still lacks, as plain lines."""
    if not a.get('run_page'):
        return ['No run page: update-adventure --run-page-file (SCENARIO.md, "How to run this")']
    lines = [re.sub(r'^[\s#*\-]+', '', x).replace('\u2019', "'").lower()
             for x in a['run_page'].splitlines()]
    return [f"Run page has no '{label}' line" for label in RUN_PAGE_LABELS
            if not any(re.match(re.escape(label.lower()) + r'(\W|$)', x) for x in lines)]


def act_check(arc, beats, now):
    """The act in play, once nothing dated in it is still to come. Else None."""
    act = next((a for a in arc['acts'] if a['act'] == arc['now']), None)
    if not act:
        return None
    inside = [b for b in beats if b.get('time_index') is not None
              and act['index_from'] <= b['time_index'] <= act['index_to']]
    waiting = [b for b in inside if b['status'] == 'pending']
    if not inside or any(b['time_index'] >= now for b in waiting):
        return None
    return {'act': act['act'], 'title': act.get('title'),
            'left_over': [b['title'] for b in waiting],
            'guidance': 'Look again at the acts and events still to come: keep, move, rewrite '
                        'or cancel. Has this changed what the major Non-Player Characters want?'}


def install(ns):
    """Register the commands. Must run before storyline_tools.install wraps them."""

    def store():
        return ns['_storyline_store']

    def selected(command):
        s = CURRENT.get()
        if not s:
            ns['fail'](f'{command} needs a storyline: select --pc ID or --storyline NAME/ID '
                       '(create-storyline first; a single PC gets one too)')
        return s

    def key(index):
        return ns['eng'].format_time_key(index) if index is not None else None

    def save(driver, s, state):
        store().save_state(driver, s, state)

    def find(state, aid):
        hits = [a for a in state.get('adventures', []) if aid in (a['id'], a['title'])]
        if len(hits) != 1:
            ns['fail'](f'No unique adventure {aid!r} in this storyline; list-adventures shows them')
        return hits[0]

    def span(acts):
        lo = [a['index_from'] for a in acts if a.get('index_from') is not None]
        hi = [a['index_to'] for a in acts if a.get('index_to') is not None]
        return (min(lo) if lo else None, max(hi) if hi else None)

    def arc_from(path):
        return store().parse_arc(path)

    def page_from(path):
        try:
            return run_page_from(path)
        except (OSError, ValueError) as e:
            ns['fail'](str(e))

    # -- fixed history --------------------------------------------------------
    def fixed(driver, s, lo_minute, hi_minute):
        """What other storylines have already made true in (lo, hi]."""
        st = store()
        esc = ns['escape_string']
        others = [o for o in st.list(driver, s['campaign']) if o['id'] != s['id']]
        lineage = {h['id'] for h in st.state(s).get('history_storylines', [])}
        result = []
        for o in others:
            if o['id'] in lineage:
                continue  # its past up to the split is this party's own history
            o_minute = st.minute(o)
            if o_minute <= lo_minute:
                continue
            rows = ns['_fetch'](driver, f'''match
              $e isa myth-game-event, has id $i, has description $d,
                 has myth-storyline-id "{esc(o['id'])}", has myth-time-index $ti;
              try {{ $e has myth-clock-minutes $mi; }};
              try {{ $e has myth-event-visibility $v; }};
              try {{ $e has myth-canon-status $cs; }};
              fetch {{ "id": $i, "summary": $d, "time_index": $ti, "clock_minutes": $mi,
                       "visibility": $v, "canon": $cs }};''')
            events = []
            for r in rows:
                m = r['clock_minutes'] if r.get('clock_minutes') is not None else r['time_index'] * 360
                if not (lo_minute < m <= hi_minute):
                    continue
                if r.get('canon') not in (None, 'live') or r.get('visibility') == 'meta':
                    continue
                events.append({'id': r['id'], 'when': key(m // 360), 'minute': m,
                               'visibility': r.get('visibility') or 'played', 'summary': r['summary']})
            events.sort(key=lambda e: e['minute'])
            overlapping = []
            for a in st.state(o).get('adventures', []):
                if a['status'] not in ('active',) + ENDED or a.get('started_minute') is None:
                    continue
                end = a.get('ended_minute', o_minute)
                if a['started_minute'] <= hi_minute and end > lo_minute:
                    overlapping.append({'title': a['title'], 'status': a['status'],
                                        'from': key(a['started_minute'] // 360), 'to': key(end // 360),
                                        'outcome': a.get('outcome')})
            if events or overlapping:
                result.append({'storyline': o['name'], 'id': o['id'], 'now': key(o['myth-time-index']),
                               'pcs': o.get('myth-played-pcs'), 'adventures': overlapping,
                               'events': events})
        return result

    def fixed_summary(found):
        return [{'storyline': f['storyline'], 'now': f['now'], 'adventures': f['adventures'],
                 'events': len(f['events']), 'first': [e['summary'] for e in f['events'][:SHOWN]]}
                for f in found]

    # -- the readiness gate ---------------------------------------------------
    def readiness(driver, s, a):
        """What a published scenario still lacks in the save, as plain lines.

        A book's stat blocks, agendas and timeline do nothing until they are
        records: an NPC created from characteristics alone rolls the default
        sheet, and the GM plays the default person.
        """
        gaps = []
        campaign, now = s['campaign'], s['myth-time-index']
        esc = ns['escape_string']
        if not a.get('arc'):
            gaps.append('No act outline: update-adventure --arc-file')
        if not a.get('plan'):
            gaps.append('No Games Master plan lore: update-adventure --plan LORE_ID')
        gaps += run_page_gaps(a)
        agendas = [x for x in ns['_campaign_agendas'](driver, campaign) if x['status'] == 'active']
        if not agendas:
            gaps.append('No active agendas: nobody in the book wants anything yet')
        gaps += [f"Agenda without a clock: {x['title']}" for x in agendas if not x['clock']['size']]
        gaps += [f"Agenda without a holder: {x['title']}" for x in agendas if not x.get('holder')]
        beats = [b for b in ns['_campaign_beats'](driver, campaign) if b['status'] == 'pending']
        dated = [b for b in beats if b['time_index'] is not None]
        if not dated:
            gaps.append("No dated beats: the book's timeline is not loaded")
        elif not any(now <= b['time_index'] < now + 4 for b in dated):
            gaps.append('Nothing is dated in the first day of play')
        gaps += [f"Beat is already in the past: {b['title']} ({b['when']})"
                 for b in dated if b['time_index'] < now]
        if not ns['_campaign_facts'](driver, campaign):
            gaps.append('No facts: what is true, and what people wrongly believe')
        if not ns['_knowledge_edges'](driver, campaign):
            gaps.append('Nobody knows anything: record who knows which facts')
        rows = ns['_fetch'](driver, f'''match
          $camp isa myth-campaign, has id "{esc(campaign)}";
          (campaign: $camp, element: $c) isa myth-campaign-membership;
          $c isa myth-character, has id $i, has name $n, has myth-char-type $t,
             has myth-status "active";
          fetch {{ "id": $i, "name": $n, "type": $t }};''')
        cast = {r['id'] for r in rows if r['type'] != 'pc'}
        if a.get('cast'):
            # Whoever a beat or an agenda uses is in the scenario, listed or not.
            used = {i for b in beats for i in b['cast'] or []}
            used |= {x['holder']['id'] for x in agendas if x.get('holder')}
            cast &= set(a['cast']) | used
        if not cast:
            gaps.append('No Non-Player Characters in the save')
        for r in sorted((r for r in rows if r['id'] in cast), key=lambda r: r['name']):
            c = ns['_load_character'](driver, r['id'])
            if default_sheet(c):
                gaps.append(f"Default skills, stat block not entered: {r['name']} ({r['id']})")
            if not (c.get('myth-actor-notes') or '').strip():
                gaps.append(f"No actor notes: {r['name']} ({r['id']})")
        return gaps

    def default_sheet(c):
        """True if every skill is still what create-character computed."""
        chars = c.get('myth-characteristics-json') or {}
        eng = ns['eng']
        for name, value in (c.get('myth-skills-json') or {}).items():
            if name in eng.STANDARD_SKILL_BASES:
                (x, y), extra = eng.STANDARD_SKILL_BASES[name], 0
            elif name in eng.PLUS_40:
                (x, y), extra = eng.PLUS_40[name], 40
            else:
                return False
            if value != chars.get(x, 0) + chars.get(y, 0) + extra:
                return False
        return True

    def check_readiness(args):
        s = selected('check-readiness')
        with ns['get_driver']() as driver:
            a = find(store().state(s), args.id)
            gaps = readiness(driver, s, a)
        ns['out']({'success': True, 'id': a['id'], 'title': a['title'], 'source': a.get('source'),
                   'read_back': a.get('read_back'), 'ready': not gaps and bool(a.get('read_back')),
                   'gaps': gaps,
                   'guidance': 'These are the gaps the engine can see. It cannot open the book: '
                               'compare each saved record with the text, then record what you '
                               'compared with update-adventure --read-back.'})

    # -- what rides on get-context, forecast and tick -------------------------
    def summary(driver, s):
        """The saga line and the adventure in play, carried with the arc.

        For the same reason as the arc: what this protagonist's story is FOR
        must not decay out of context between sessions.
        """
        st = store()
        state = st.state(s)
        saga = state.get('saga') or {}
        advs = state.get('adventures', [])
        active = next((a for a in advs if a['status'] == 'active'), None)
        payload = {'saga': saga.get('line') or
                   'NO SAGA LINE. Agree one sentence with the player on what this '
                   "protagonist's story is about: `set-saga --line ...`.",
                   'player_wants': (state.get('player_wants') or {}).get('text') or
                   'NOT ASKED. Ask before the next adventure starts (SCENARIO.md, the '
                   'interview), then `set-player-wants --text ...`.'}
        if state.get('scene_plan'):
            payload['scene_plan'] = state['scene_plan']
        if active:
            payload['adventure'] = {'id': active['id'], 'title': active['title'],
                                    'since': key(active['started_minute'] // 360),
                                    'pitch': active.get('pitch'),
                                    'run_page': active.get('run_page') or
                                    'NO RUN PAGE. Write about 150 words on how to run this '
                                    '(SCENARIO.md, "How to run this") and '
                                    '`update-adventure --run-page-file`.'}
            if active.get('template'):
                t = ns['_template_record'](driver, active['template'])
                if t and t['status'] == 'spent':
                    payload['adventure']['template_spent'] = True
                    payload['adventure']['guidance'] = (
                        'Resolved in the world: conclude with --outcome saying what it settled.')
        else:
            last = next((a for a in reversed(advs) if a['status'] in ENDED), None)
            waiting = [a['title'] for a in advs if a['status'] in ('proposed', 'chosen', 'prepared')]
            payload['adventure'] = {
                'status': 'between adventures',
                'last': {'title': last['title'], 'outcome': last.get('outcome')} if last else None,
                'waiting': waiting,
                'guidance': 'Downtime, then pitch the next adventure (BRAINSTORMING.md), '
                            'let the player choose, prepare it (SCENARIO.md) and '
                            '`update-adventure --status active`. Do not improvise a new '
                            'plot into the gap.'}
        unready = [a['title'] for a in advs
                   if a.get('source') and a['status'] in ('chosen', 'prepared')]
        if unready:
            payload['not_ready'] = {
                'adventures': unready,
                'guidance': 'Published scenarios not yet through the readiness gate. Open no '
                            'scene of one until `check-readiness` is clear and '
                            '`update-adventure --status active` accepts it.'}
        ahead = [{'storyline': o['name'], 'now': key(o['myth-time-index'])}
                 for o in st.list(driver, s['campaign'])
                 if o['id'] != s['id'] and st.minute(o) > st.minute(s)]
        if ahead:
            payload['clocks_ahead'] = {
                'storylines': ahead,
                'guidance': 'These protagonists have already played dates after yours. '
                            'What they made true is fixed: run `fixed-history` before '
                            'preparing an adventure or ticking into their dates.'}
        return payload
    ns['_adventure_summary'] = summary
    ns['_fixed_history'] = fixed
    ns['_fixed_summary'] = fixed_summary

    # -- commands -------------------------------------------------------------
    def replace_line(command, name, field, value):
        """Set one dated line of the storyline's state; returns the ones before it."""
        s = selected(command)
        with ns['get_driver']() as driver:
            state = store().state(s)
            old = state.get(name)
            history = (old or {}).get('history', [])
            if old and old.get(field):
                history.append({field: old[field], 'set': old.get('set'),
                                'replaced': ns['get_timestamp'](), 'at': key(s['myth-time-index'])})
            state[name] = {field: value, 'set': ns['get_timestamp'](),
                           'at': key(s['myth-time-index']), 'history': history}
            save(driver, s, state)
        return [h[field] for h in history]

    def set_saga(args):
        previous = replace_line('set-saga', 'saga', 'line', args.line)
        ns['out']({'success': True, 'saga': args.line, 'previous': previous})

    def plan_scene(args):
        """Keep the plan made for a scene change; without one, say what is waiting."""
        opposition, toward = ((getattr(args, f, None) or '').strip() for f in ('opposition', 'toward'))
        planned = bool(opposition or toward)
        s = selected('set-scene --opposition/--toward') if planned else CURRENT.get()
        if not s:
            return {}
        campaign, now, reply = s['campaign'], s['myth-time-index'], {}
        with ns['get_driver']() as driver:
            state = store().state(s)
            old = state.pop('scene_plan', None)
            if planned:
                state['scene_plan'] = {'opposition': opposition or None, 'toward': toward or None,
                                       'at': key(now)}
            seen, watch, still = state.get('agenda_watch', {}), {}, []
            for ag in ns['_campaign_agendas'](driver, campaign):
                if ag['status'] != 'active' or not ag['clock']['size']:
                    continue
                last, filled = seen.get(ag['id']), ag['clock']['filled']
                scenes = last['scenes'] + 1 if last and last['filled'] == filled else 0
                watch[ag['id']] = {'filled': filled, 'scenes': scenes}
                if scenes >= STILL_AFTER:
                    still.append({'id': ag['id'], 'title': ag['title'], 'holder': ag['holder'],
                                  'clock': ag['clock'], 'scenes': scenes})
            state['agenda_watch'] = watch
            beats = ns['_campaign_beats'](driver, campaign)
            done = act_check(ns['_campaign_arc'](driver, campaign, now), beats, now)
            told = state.pop('act_reported', None)
            if done:
                state['act_reported'] = done['act']
            save(driver, s, state)
        if done and done['act'] != told:  # once, or it becomes noise
            reply['act_finished'] = done
        if not planned:
            if old:
                reply['dropped_plan'] = old
            coming = sorted((b for b in beats if b['status'] == 'pending'
                             and b.get('time_index') is not None and b['time_index'] >= now),
                            key=lambda b: b['time_index'])
            reply['still'] = still
            reply['next_events'] = [{'id': b['id'], 'title': b['title'], 'when': key(b['time_index'])}
                                    for b in coming[:3]]
        return reply
    ns['_plan_scene'] = plan_scene

    def set_player_wants(args):
        if not args.text.strip():
            ns['fail']('--text is empty: write down what the player said')
        previous = replace_line('set-player-wants', 'player_wants', 'text', args.text.strip())
        ns['out']({'success': True, 'player_wants': args.text.strip(), 'previous': previous})

    def interview(state):
        wants = (state.get('player_wants') or {}).get('text')
        if wants:
            return (f'Last time the player asked for: {wants} Ask what is different '
                    'this time, then set-player-wants if anything is.')
        return ('Ask the player the four questions in SCENARIO.md, skipping what they '
                'have already answered, then set-player-wants.')

    def add_adventure(args):
        s = selected('add-adventure')
        status = args.status
        # Read before anything is written: taking up a template starts its clock.
        page = page_from(args.run_page_file) if args.run_page_file else None
        if args.from_template:
            return take_up(args, s, page)
        if not args.title:
            ns['fail']('add-adventure needs --title, or --from-template to take up a prepared adventure')
        if status not in ('proposed', 'active') + ENDED:
            ns['fail']('add-adventure records a new pitch (proposed), adopts the adventure '
                       'already in play (active), or backfills a finished one (concluded/abandoned)')
        if args.source and status == 'active':
            ns['fail']('A published scenario cannot be adopted in play: record it as a pitch, '
                       'load it, and pass check-readiness before --status active')
        with ns['get_driver']() as driver:
            st = store()
            state = st.state(s)
            advs = state.setdefault('adventures', [])
            if any(a['title'] == args.title for a in advs):
                ns['fail']('An adventure with that title already exists in this storyline')
            now = st.minute(s)
            a = {'id': ns['generate_id']('myth-adventure'), 'title': args.title,
                 'pitch': args.pitch, 'status': status, 'proposed': ns['get_timestamp'](),
                 'plan': [x.strip() for x in (args.plan or '').split(',') if x.strip()],
                 'arc': arc_from(args.arc_file) if args.arc_file else [],
                 'history': [{'status': status, 'real': ns['get_timestamp'](), 'at': key(s['myth-time-index'])}]}
            if args.source:
                a['source'] = args.source
            if page:
                a['run_page'] = page
            if status == 'active':
                if any(x['status'] == 'active' for x in advs):
                    ns['fail']('This storyline already has an adventure in play; conclude it first')
                if not args.started:
                    ns['fail']('Adopting the adventure in play needs --started (the game date it began)')
                a['started_minute'] = ns['eng'].parse_time_key(args.started) * 360
                # Adopt the outline already loaded rather than demand a new one.
                if not a['arc']:
                    a['arc'] = decode(s.get('myth-arc-json'), [])
                else:
                    st.raw_set(driver, 'myth-storyline', s['id'], 'myth-arc-json', json.dumps(a['arc']))
                    s['myth-arc-json'] = json.dumps(a['arc'])
            if status in ENDED:
                if not (args.started and args.ended and args.outcome):
                    ns['fail']('Backfilling a finished adventure needs --started, --ended and --outcome')
                a['started_minute'] = ns['eng'].parse_time_key(args.started) * 360
                a['ended_minute'] = ns['eng'].parse_time_key(args.ended) * 360
                if a['ended_minute'] > now:
                    ns['fail']("An adventure cannot have ended after this storyline's own date")
                a['outcome'] = args.outcome
            if a.get('started_minute') is not None and a['started_minute'] > now:
                ns['fail']("An adventure cannot have started after this storyline's own date")
            advs.append(a)
            # Keep the record in play order; proposals sort after everything played.
            advs.sort(key=lambda x: (x.get('started_minute') is None, x.get('started_minute') or 0))
            save(driver, s, state)
        ns['out']({'success': True, 'id': a['id'], 'title': a['title'], 'status': status})

    def take_up(args, s, page):
        """A storyline takes up a template: it becomes this protagonist's adventure.

        The template's clock does not restart. A waiting one starts now; a
        running one is joined where it stands, so a second storyline shares it.
        """
        if args.status != 'proposed':
            ns['fail']('--from-template records the adventure as chosen; leave --status off')
        with ns['get_driver']() as driver:
            t = ns['_template_record'](driver, args.from_template)
            if not t:
                ns['fail'](f"No adventure template '{args.from_template}'")
            if t['status'] == 'spent':
                ns['fail'](f"'{t['title']}' is spent: it has already resolved in this world")
            st = store()
            state = st.state(s)
            advs = state.setdefault('adventures', [])
            title = args.title or t['title']
            if any(a['title'] == title for a in advs):
                ns['fail']('An adventure with that title already exists in this storyline')
            started = None
            if t['status'] == 'waiting':
                started = ns['_start_template'](driver, s['campaign'], t['id'], s['myth-time-index'])
            plan = list(dict.fromkeys(t['plan'] + [x.strip() for x in (args.plan or '').split(',') if x.strip()]))
            a = {'id': ns['generate_id']('myth-adventure'), 'title': title,
                 'pitch': args.pitch or t['summary'], 'status': 'chosen',
                 'proposed': ns['get_timestamp'](), 'plan': plan, 'template': t['id'],
                 'arc': arc_from(args.arc_file) if args.arc_file else [],
                 'history': [{'status': 'chosen', 'real': ns['get_timestamp'](),
                              'at': key(s['myth-time-index']), 'template': t['id']}]}
            if page:
                a['run_page'] = page
            advs.append(a)
            advs.sort(key=lambda x: (x.get('started_minute') is None, x.get('started_minute') or 0))
            save(driver, s, state)
        result = {'success': True, 'id': a['id'], 'title': title, 'status': 'chosen',
                  'interview': interview(state),
                  'template': t['id'], 'joined': t['status'] if not started else 'started now'}
        if started:
            result['started'] = started
        ns['out'](result)

    def update_adventure(args):
        s = selected('update-adventure')
        page = page_from(args.run_page_file) if args.run_page_file else None
        with ns['get_driver']() as driver:
            st = store()
            state = st.state(s)
            advs = state.setdefault('adventures', [])
            a = find(state, args.id)
            for field in ('pitch', 'outcome'):
                if getattr(args, field) is not None:
                    a[field] = getattr(args, field)
            for field in ('source', 'read_back'):
                if getattr(args, field) is not None:
                    a[field] = getattr(args, field).strip()
            if page:
                a['run_page'] = page
            if args.cast is not None:
                a['cast'] = [x.strip() for x in args.cast.split(',') if x.strip()]
            if args.title is not None:
                a['title'] = args.title
            if args.plan is not None:
                a['plan'] = list(dict.fromkeys(a.get('plan', []) + [x.strip() for x in args.plan.split(',') if x.strip()]))
            if args.arc_file:
                a['arc'] = arc_from(args.arc_file)
                if a['status'] == 'active':
                    st.raw_set(driver, 'myth-storyline', s['id'], 'myth-arc-json', json.dumps(a['arc']))
            result = {'success': True, 'id': a['id'], 'title': a['title']}
            to = args.status
            if to and to != a['status']:
                if to not in NEXT[a['status']]:
                    ns['fail'](f"An adventure that is {a['status']} cannot become {to}; "
                               f"next: {', '.join(sorted(NEXT[a['status']])) or 'nothing (it has ended)'}")
                now = st.minute(s)
                if to == 'chosen':
                    result['interview'] = interview(state)
                if to == 'prepared':
                    if not a.get('arc'):
                        ns['fail']('Preparing needs the act outline: --arc-file (SCENARIO.md section 5)')
                    lo, hi = span(a['arc'])
                    if hi is not None and hi * 360 + 359 > now:
                        result['fixed_history'] = fixed_summary(
                            fixed(driver, s, max(now, (lo or 0) * 360 - 1), hi * 360 + 359))
                    if a.get('template'):
                        # What the template has already done in the world is canon.
                        t = ns['_template_record'](driver, a['template']) or {'beats': []}
                        fired = [ns['_beat_record'](driver, b) for b in t['beats']]
                        result['template_history'] = sorted(
                            ({'id': b['id'], 'title': b['title'], 'when': b['when'], 'status': b['status']}
                             for b in fired if b and b['status'] in ('played', 'narrated')),
                            key=lambda b: b['when'] or '')
                    result['readiness'] = ('Run the readiness check (SCENARIO.md section 9) and '
                                           'read the saved records back before activating.')
                    if a.get('source'):
                        result['gaps'] = readiness(driver, s, a)
                    else:
                        result['readiness'] += (' If this comes from a published or written '
                                                'text, set --source: the gate is required.')
                if to in ('prepared', 'active') and not a.get('source') and run_page_gaps(a):
                    result['run_page'] = run_page_gaps(a)
                if to == 'active':
                    if not (state.get('saga') or {}).get('line'):
                        ns['fail']('Set the saga line first (set-saga): an adventure answers to it')
                    if any(x['status'] == 'active' for x in advs if x is not a):
                        ns['fail']('This storyline already has an adventure in play; conclude it first')
                    if a.get('source'):
                        gaps = readiness(driver, s, a)
                        if not a.get('read_back'):
                            gaps.append('No read-back: compare the save with the text, then --read-back '
                                        'saying what was compared')
                        if gaps:
                            ns['fail'](f"Not ready to play, {len(gaps)} gaps against {a['source']}: "
                                       + '; '.join(gaps))
                    a['started_minute'] = now
                    st.raw_set(driver, 'myth-storyline', s['id'], 'myth-arc-json', json.dumps(a['arc']))
                if to in ENDED:
                    if not a.get('outcome'):
                        ns['fail']('Ending an adventure needs --outcome: what it settled, in a sentence or two')
                    # Keep the outline as it stood at the end, revisions included.
                    a['arc'] = decode(s.get('myth-arc-json'), []) or a.get('arc', [])
                    a['ended_minute'] = now
                    state.pop('scene_plan', None)
                    state.pop('act_reported', None)
                    st.raw_set(driver, 'myth-storyline', s['id'], 'myth-arc-json', '[]')
                    result['saga'] = (state.get('saga') or {}).get('line')
                    result['next'] = ('Downtime, then pitch the next adventure. Ask whether the '
                                      'saga line still holds; set-saga revises it and keeps the old one.')
                    result['review'] = ('With the player: which Passions moved, how the hero answered '
                                        "the adventure's question, whether the saga line still holds.")
                a['status'] = to
                a.setdefault('history', []).append({'status': to, 'real': ns['get_timestamp'](),
                                                    'at': key(now // 360)})
                result['status'] = to
            advs.sort(key=lambda x: (x.get('started_minute') is None, x.get('started_minute') or 0))
            save(driver, s, state)
        ns['out'](result)

    def list_adventures(args):
        s = selected('list-adventures')
        state = store().state(s)
        rows = []
        for a in state.get('adventures', []):
            row = {k: a.get(k) for k in ('id', 'title', 'status', 'pitch', 'outcome', 'plan', 'template', 'source')}
            row['from'] = key(a['started_minute'] // 360) if a.get('started_minute') is not None else None
            row['to'] = key(a['ended_minute'] // 360) if a.get('ended_minute') is not None else None
            if args.full:
                row['run_page'] = a.get('run_page')
            row['acts'] = (a.get('arc') if args.full else
                           [f"{x['act']}. {x['title']}" for x in a.get('arc', [])])
            rows.append(row)
        saga = state.get('saga') or {}
        ns['out']({'success': True, 'saga': saga.get('line'),
                   'player_wants': (state.get('player_wants') or {}).get('text'),
                   'earlier_sagas': [h['line'] for h in saga.get('history', [])],
                   'adventures': rows})

    def fixed_history(args):
        s = selected('fixed-history')
        st = store()
        with ns['get_driver']() as driver:
            if args.through:
                hi = ns['eng'].parse_time_key(args.through) * 360 + 359
            else:
                hi = max([st.minute(o) for o in st.list(driver, s['campaign'])] + [st.minute(s)])
            found = fixed(driver, s, st.minute(s), hi)
        ns['out']({'success': True, 'from': key(s['myth-time-index']), 'through': key(hi // 360),
                   'fixed': found,
                   'guidance': 'GM eyes only: this grants no knowledge. These outcomes are '
                               'canon. Play into them, or reconcile explicitly; never '
                               'contradict them silently.'})

    ns['cmd_set_saga'] = set_saga
    ns['cmd_set_player_wants'] = set_player_wants
    ns['cmd_add_adventure'] = add_adventure
    ns['cmd_update_adventure'] = update_adventure
    ns['cmd_check_readiness'] = check_readiness
    ns['cmd_list_adventures'] = list_adventures
    ns['cmd_fixed_history'] = fixed_history


def add_parsers(sub):
    """Before storyline_tools.add_parsers, which adds --pc/--storyline to every command."""
    def campaign(p):
        p.add_argument('--campaign', help='defaults to $MYTHRAS_CAMPAIGN, or the only campaign in the database')
        return p
    p = campaign(sub.add_parser('set-saga', help="Set this storyline's saga line; the old one is kept"))
    p.add_argument('--line', required=True, help="One sentence: what this protagonist's story is about")
    p = campaign(sub.add_parser('set-player-wants', help='Keep what the player asked for in the interview; the old answer is kept'))
    p.add_argument('--text', required=True, help='Their answers, in their words')
    p = campaign(sub.add_parser('add-adventure', help='Record a pitch, adopt the adventure in play, or backfill a finished one'))
    p.add_argument('--title', help='Required unless --from-template (which defaults it to the template name)')
    p.add_argument('--from-template', help='Take up a prepared adventure template (starts it if waiting)')
    p.add_argument('--pitch', help='The public premise, as pitched to the player')
    p.add_argument('--status', default='proposed', choices=('proposed', 'active') + ENDED)
    p.add_argument('--arc-file', help='Act outline (# ACT headings), as for update-storyline')
    p.add_argument('--plan', help='Comma-separated GM lore IDs holding the preparation')
    p.add_argument('--source', help='The published or written text it comes from; makes the readiness gate required')
    p.add_argument('--run-page-file', help='How to run this: about 150 words (SCENARIO.md); rides on every load')
    p.add_argument('--started', help='Game date it began (adopting or backfilling)')
    p.add_argument('--ended', help='Game date it ended (backfilling)')
    p.add_argument('--outcome', help='What it settled (backfilling)')
    p = campaign(sub.add_parser('update-adventure', help='Move an adventure through pitch, choice, preparation, play and conclusion'))
    p.add_argument('--id', required=True, help='Adventure ID or exact title')
    p.add_argument('--status', choices=STATUSES)
    p.add_argument('--title')
    p.add_argument('--pitch')
    p.add_argument('--arc-file')
    p.add_argument('--plan', help='Comma-separated GM lore IDs to add')
    p.add_argument('--outcome', help='Required to conclude or abandon')
    p.add_argument('--source', help='The published or written text it comes from; makes the readiness gate required')
    p.add_argument('--run-page-file', help='How to run this: about 150 words (SCENARIO.md); rides on every load')
    p.add_argument('--cast', help='Comma-separated character IDs in this scenario (default: every active NPC)')
    p.add_argument('--read-back', help='What was compared with the text, record by record; required to play a --source')
    p = campaign(sub.add_parser('check-readiness', help='What a published scenario still lacks in the save before play'))
    p.add_argument('--id', required=True, help='Adventure ID or exact title')
    p = campaign(sub.add_parser('list-adventures', help="This storyline's saga line and every adventure, past and pending"))
    p.add_argument('--full', action='store_true', help='Include each kept act outline and run page')
    p = campaign(sub.add_parser('fixed-history', help='What other storylines have already made true in dates this one has not reached'))
    p.add_argument('--through', help='Look as far as this date (default: the furthest storyline clock)')
