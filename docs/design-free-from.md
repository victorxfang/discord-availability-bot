# "Free from" availability — design

_2026-11-30 · status: awaiting approval · changes the live bot described in `docs/design.md`_

## Why
The fixed time buttons (7:30 / 8:00 / 9:00) look cluttered and make people pick times that don't fit their evening.
Instead, each person says the earliest time they're **free from**. The bot then finds the **earliest time 5 people are free**,
and pings only those 5. An end time was considered and rejected: many people don't know when they'll stop, and it adds a
second choice and a "game length" setting.

## Goals
- One choice per person: "I'm free from 8:00 PM". Change it any time by picking again.
- The bot finds the earliest start where `size` (5) people are free and announces it, exactly once, silently otherwise.
- A cleaner board: one summary line, then who is free from when.

## Non-goals
- End times, game length, or "free until".
- Multiple windows per person (e.g. free 6–7, then again 9+).

## Anti-goals
- More pings than today. The ping rules must stay exactly as quiet as they are now.
- Buttons/menus that stop working after a restart.
- Times that confuse people in other timezones.

## Behaviour

**Choosing a time**
- The board has a dropdown, **"I'm free from…"**, listing every 30-minute start in the window
  (default **6:00 PM – 1:00 AM ET**, 15 options). Only times that haven't started yet are listed; the board refresh
  that already runs every minute keeps the list current.
- Picking a time means "I'm free from this time onward, for the rest of the night".
- Picking again replaces your previous time. Picking an earlier time adds you to the earlier starts, a later one removes
  you from the earlier starts. Starts that have already begun are never changed (a game in progress keeps its players).
- If a stale menu offers a time that has since started, the pick is treated as the earliest time that hasn't started,
  and the reply says so.
- Picking a time clears "Can't today".
- Private reply, e.g. "Got it — you're free from 8:00 PM. Pick again to change."
- **Can't today** button stays as now: removes you from all starts that haven't begun and lists you as out; tap again to undo
  (undoing leaves you with no time set).
- The "Any time" button and the per-time buttons are removed.

**How the bot finds the time** (builder detail, but this is the agreed mechanism)
- Internally the window becomes a grid of 30-minute starts. "Free from T" = signed up to every start ≥ T.
  The existing slot rules then run unchanged on that grid: earliest start with 5 wins; move-up to an earlier start
  up to 1 hour before the announced time; 6th+ are backups; a drop edits the announcement with no ping; a refill pings
  only the new person; the roster freezes once the game starts.
- Who the 5 are, when more than 5 are free at that start: in the order people first said they were free for that start
  (same as today's sign-up order). Changing your time keeps your place for starts you were already in.
- A roster member who moves their time later than the announced start counts as a drop.

**Board layout** (embed, edited in place; names are mentions that never ping)
```
🎮 Can we play today?   Mon, Dec 1
Earliest with 5: not yet — 4 free from 8:30 PM, need 1 more
Free from
 7:30 PM  Alex
 8:00 PM  Sam, Jo
 8:30 PM  Kai
Can't today: Ben
[ I'm free from… ▾ ]
[ Can't today ]
```
- When a game is announced the summary becomes "⭐ Game on at 8:30 PM — Alex, Sam, Jo, Kai, Lee · Backup: Mia" and the
  embed turns green, as now.
- Before 5: show the start with the most people free (earliest one if tied) and how many more are needed.
  With nobody yet: "Nobody's picked a time yet."
- Times in the embed and pings use Discord timestamps (each viewer sees local time).
  Dropdown labels can't use timestamps, so they read "8:00 PM ET".

**Pings** — unchanged wording apart from the time: "🎮 We can play at 8:30 PM! @A @B @C @D @E", plus the existing
move-up, refill and "dropped — need N more" edits.

**Admin commands**
- `/avail times` is replaced by **`/avail window 18:00 01:00`**: first and last start, every 30 minutes, at most 25 starts
  (Discord's dropdown limit). The end may be after midnight (before 04:00). Applies from the next daily post.
- `/avail channel`, `/avail post-time`, `/avail size`, `/avail post-now` are unchanged.

**Upgrade of the live bot** _(builder's call, decided by the designer)_
- The saved settings still hold the old 3 fixed times. On upgrade they are replaced by the default window
  (6:00 PM – 1:00 AM).
- Today's stored day, if it still has the old fixed times, is converted at startup: its starts become the grid,
  each person becomes "free from" the earliest old time they had picked, and an announced time is kept (7:30, 8:00 and
  9:00 are all on the default grid). The bot then re-renders today's board in place with the new layout. Old button
  ids do not need to keep working.

**Details** _(builder's calls, decided by the designer)_
- The grid is the single source of truth. A person's "free from" time is the earliest start they hold, including
  starts that have begun. Nothing is stored separately.
- The summary line and "earliest with 5" count only starts that haven't begun, as `decide` does today. The "Free from"
  list shows everyone with a time, including times that have begun.
- "Most free" is the start with the most people. Because counts only grow with later starts, ties go to the earliest one.
- Picking when no start is left, or picking a time later than the last start: reply "No times left today." and change
  nothing.
- Picking the same time you already have: no change, same "Got it" reply. Picking while marked "Can't today" clears it.
- `/avail window START END`: HH:MM, any minute value; starts run every 30 min from START up to and including END
  (an END not on the 30-minute step is rounded down to the last step). START must be 04:00 or later; END is after START in
  bot-day order (an END before 04:00 means after midnight). Fewer than 2 or more than 25 starts are rejected with a
  private error. Applies from the next daily post; today's board is unchanged.

## Constraints
- Same stack and hosting: Python, discord.py 2.7, SQLite, Docker in the `services` container; the dropdown must be a
  persistent component (works after restart), like the current buttons.
- Timezone America/Toronto; day still resets at 04:00 ET and posts at 12:00 ET.

## Approaches considered
1. **Rework the current bot in place, mapping "free from" onto a hidden 30-minute grid — chosen.** Reuses the tested ping
   rules unchanged; the board, the dropdown, the window command and an upgrade step are what change.
2. **Rewrite the logic around per-person start times.** Simpler data model in theory, but throws away tested, live ping
   logic (move-up, backups, retries) and would need it re-proven.
3. **Option B: from–until ranges with a minimum game length.** More accurate, but the user rejected it: people often don't
   know when they'll stop, and it adds a second choice and a setting.

## Left to the builder
- Code structure, how the grid and each person's "free from" are stored, the exact wording and emoji.
- Tests for: picking/changing/earlier/later times, started starts untouched, stale pick, drop by moving later,
  window parsing (after-midnight end, 25-option cap), board summary lines, upgrade of old settings.
