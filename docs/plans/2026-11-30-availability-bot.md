# Discord Availability Bot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A quiet Discord bot that posts a daily "Can we play today?" board with slot buttons. It pings only the people in a slot when that slot reaches the group size.

**Architecture:**
- A pure-Python core (`logic.py`) holds all the rules: who is in which slot, when to announce, move up, mark someone dropped, or refill. It returns plain "action" objects and never touches Discord, so it can be tested on its own.
- `store.py` persists state in SQLite.
- A thin discord.py layer (`views.py`, `commands.py`, `scheduler.py`, `main.py`) turns button presses into core calls and actions into Discord messages.

**Tech Stack:** Python 3.12, discord.py 2.x, sqlite3 (stdlib), zoneinfo, pytest. Runs with Docker Compose in the `services` LXC (<server-ip>).

**Spec:** `docs/design.md`

## Global Constraints
- Timezone `America/Toronto`. Defaults: slots `19:30 20:00 21:00`, post time `12:00`, size `5`, day reset `04:00`, move-up cutoff `60` minutes before the announced slot.
- The daily post is sent with `silent=True` and `allowed_mentions=AllowedMentions.none()`. Only announcement or refill messages mention anyone, and they mention only the listed users (`AllowedMentions(users=True, everyone=False, roles=False)`).
- Every button reply is ephemeral.
- No privileged intents (`Intents.default()`, no members or message_content).
- The token comes only from the `DISCORD_TOKEN` env var (`.env`, which git ignores).
- Buttons are persistent: fixed `custom_id`s `avail:slot:HHMM`, `avail:any`, `avail:out`, registered at startup with `timeout=None`.
- Times shown to users use Discord timestamps: `<t:UNIX:t>`.
- Admin commands require the Manage Server permission.
- The project folder is not under version control. Commit steps are skipped unless the user asks for git.

## Review Focus
1. **The bot restarts mid-day.** The board, the buttons and the announcement state must survive. Test: store round-trip in Task 2. Persistent views in Task 4.
2. **A user taps a slot whose time has passed.** They get a private "that slot has started" reply, and nothing changes. Test: `test_toggle_locked_slot` (Task 1).
3. **The admin changes the times or size mid-day.** Changes apply from the next day's post. Today's board is untouched, so signups stay consistent. Test: `test_settings_change_applies_next_day` (Task 3).
4. **The same user double-taps quickly.** The final state matches the number of taps (toggled twice means out), with no duplicate rows. Test: `test_toggle_twice_removes` (Task 1). The store has a unique key on `(day, slot, user)`.
5. **A move-up candidate is past the cutoff, or the announced slot has already started.** There is no move-up, and the announced game stays. Test: `test_no_move_up_after_cutoff` (Task 1).

---

### Task 1: Core rules (`logic.py`)

**Files:**
- Create: `bot/logic.py`, `tests/test_logic.py`, `requirements.txt` (discord.py, pytest), `pyproject.toml` (pytest config, `pythonpath = ["."]`)

**Interfaces:**
- Produces:
  - `@dataclass DayState`:
    - `day: date`
    - `slots: list[time]`
    - `size: int`
    - `tz: ZoneInfo`
    - `signups: dict[time, list[int]]` (in join order)
    - `out: list[int]`
    - `announced: time | None`
    - `roster: list[int]`
    - `board_message_id: int | None`
    - `announce_message_id: int | None`
  - `slot_dt(state, slot) -> datetime`: aware datetime. A slot is on `state.day`, or on the next calendar day if it is before 04:00.
  - `is_open(state, slot, now) -> bool`: `now < slot_dt`.
  - `toggle(state, user, slot, now) -> str`: returns the ephemeral reply text. Joining removes the user from `out`.
  - `set_any(state, user, now) -> str`: joins every open slot. If the user is already in all open slots, it removes them from all of them instead.
  - `set_out(state, user) -> str`: removes the user from every slot and adds them to `out`. Tapping again removes them from `out`.
  - `decide(state, now) -> list[Action]`: mutates `state.announced` and `state.roster`.
  - Action dataclasses: `Announce(slot, users)`, `MoveUp(slot, users)`, `Refill(slot, users)`, `Short(slot, missing: int, dropped: list[int])`, `Restored(slot)`. `Restored` means the board is back to full with no new pings needed.

`decide` rules, applied in this order:
1. **Nothing announced yet:** take the earliest open slot with `>= size` signups and emit `Announce(slot, signups[slot][:size])`. Set the roster to that list.
2. **Move-up:** a slot is announced, and an *earlier* open slot `E` has `>= size` signups, and `now <= slot_dt(announced) - 60min`. Emit `MoveUp(E, signups[E][:size])`. Set `announced=E` and the roster to that list. Stop.
3. **Roster maintenance on the announced slot:** `new = signups[announced][:size]`.
   - Users in `new` but not in the roster: emit `Refill(announced, those users)`.
   - If `len(new) < size`: emit `Short(announced, size-len(new), dropped=[u for u in roster if u not in new])`.
   - If the slot was short before and is full again with no new users: emit `Restored`.
   - Set `roster = new`.
4. **Nothing else** produces actions. In particular, a later slot reaching the size causes nothing.

- [ ] **Step 1: Write failing tests** in `tests/test_logic.py`. Use a fixture state on 2026-11-30 with slots 19:30/20:00/21:00, size 5 and tz Toronto. Users are ints 1..8. `now` is 12:00 unless stated.
  - `test_toggle_join_and_reply`: the reply contains "You're in for" and `signups[20:00] == [1]`.
  - `test_toggle_twice_removes`: `signups[20:00] == []`, and the reply contains "dropped".
  - `test_toggle_locked_slot`: at now=19:45, toggling 19:30 changes nothing, and the reply contains "already started".
  - `test_any_time_joins_open_slots_only`: at now=19:45, user 1 is in 20:00 and 21:00 only. A second `set_any` removes them from both.
  - `test_cant_today_clears_and_marks_out`: user 1 is in two slots, `set_out` empties both, and `out == [1]`. Toggling a slot afterwards removes them from `out`.
  - `test_four_signups_no_action`: `decide` returns `[]`.
  - `test_fifth_signup_announces_those_five`: the result is `[Announce(time(20,0), [1,2,3,4,5])]`, and calling `decide` again returns `[]`.
  - `test_sixth_is_backup_no_ping`: after the announce, user 6 joins. `decide` is `[]` and the roster is unchanged.
  - `test_drop_emits_short_then_backup_refills`: with users 1-6, user 2 drops. The result is `[Refill(20:00,[6])]` and the roster is `[1,3,4,5,6]`. With users 1-5 and no backup, user 2 drops and the result is `[Short(20:00,1,[2])]`. User 7 then joins, and the result is `[Refill(20:00,[7])]`.
  - `test_later_slot_full_no_ping`: 20:00 is announced. 21:00 reaches 5, and `decide` is `[]`.
  - `test_earlier_slot_moves_up_before_cutoff`: 21:00 is announced at 14:00. Users 1-5 fill 20:00 at 15:00, and the result is `[MoveUp(20:00,[1,2,3,4,5])]` with `announced == 20:00`.
  - `test_no_move_up_after_cutoff`: 21:00 is announced. 19:30 fills at now=20:05; it isn't open anyway, so `[]`. Also, with 21:00 announced, 20:00 fills at 20:01 (inside the cutoff): `[]`.
  - `test_earliest_full_slot_wins_on_first_announce`: 19:30 and 21:00 both have 5 before the first `decide`, and the result is `Announce(19:30, ...)`.
- [ ] **Step 2:** Run `pytest tests/test_logic.py -q`. Expected: it fails with an ImportError.
- [ ] **Step 3:** Implement `bot/logic.py` with the signatures above. The reply copy:
  - join: `"You're in for {label} · tap again to drop."`
  - drop: `"You dropped {label}."`
  - locked: `"{label} has already started."`
  - `{label}` is the `<t:UNIX:t>` timestamp.
- [ ] **Step 4:** Run `pytest tests/test_logic.py -q`. Expected: all pass.

### Task 2: Persistence (`store.py`)

**Files:**
- Create: `bot/store.py`, `tests/test_store.py`

**Interfaces:**
- Consumes: `DayState` (Task 1).
- Produces:
  - `class Store(path: str)`
  - `.get_settings() -> Settings`
  - `.save_settings(Settings)`
  - `.load_day(day: date, tz) -> DayState | None`
  - `.save_day(state: DayState)`
  - `@dataclass Settings(channel_id: int | None, slots: list[time], post_time: time, size: int)`, with the defaults from Global Constraints.
- Schema:
  - `settings(k TEXT PRIMARY KEY, v TEXT)`
  - `day(day TEXT PRIMARY KEY, slots TEXT, size INT, announced TEXT, roster TEXT, out TEXT, board_msg INT, announce_msg INT)`
  - `signup(day TEXT, slot TEXT, user INT, seq INT, PRIMARY KEY(day, slot, user))`
  - Signup order is by `seq`.

- [ ] **Step 1: Failing tests:**
  - `test_settings_defaults`: a fresh DB returns the defaults.
  - `test_settings_round_trip`
  - `test_day_round_trip_preserves_order_and_announcement`: save a state with signups in the order [3,1,2], `announced=20:00`, a roster and message ids. A new `Store` on the same file loads an equal state.
  - `test_load_missing_day_returns_none`
- [ ] **Step 2:** Run `pytest tests/test_store.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. `save_day` replaces the signup rows for that day inside one transaction.
- [ ] **Step 4:** Run `pytest -q`. Expected: all pass.

### Task 3: Board rendering and the day clock (`render.py`, `clock.py`)

**Files:**
- Create: `bot/render.py`, `bot/clock.py`, `tests/test_render.py`, `tests/test_clock.py`

**Interfaces:**
- Consumes: `DayState`, `slot_dt`, `is_open`, the action classes, `Settings`.
- Produces:
  - `board_embed_data(state, now) -> dict`, with:
    - `title = "🎮 Can we play today?"`
    - `description`: a header line with the date (`Mon, Nov 30`), then one line per slot: `"<t:..:t>  ▰▰▰▱▱  3/5  <@1>, <@2>, <@3>"`. A full slot shows `✅`; a started slot shows `🔒`; the announced slot is marked `⭐`. Then `Can't today: <@..>` if anyone is out.
    - `color`
  - `button_specs(state, now) -> list[tuple[custom_id, label, style, disabled]]`:
    - slot buttons have the label `7:30 PM`, style green when full and grey otherwise, and are disabled when started
    - then `("avail:any","Any time",blurple,False)` and `("avail:out","Can't today",red,False)`
  - `action_text(action) -> str`:
    - `Announce`/`MoveUp`/`Refill`: `"🎮 We can play at <t:..:t>! <@a> <@b> ..."`
    - `MoveUp` is prefixed with `"⏫ Moved up — "`
    - `Refill`: `"<@x> you're in — we play at <t:..:t>."`
  - `announcement_status(state, action) -> str`: the text of the edited announcement for `Short` ("⚠️ <@2> dropped — need 1 more.") and for `Restored`.
  - In `clock.py`:
    - `day_for(now: datetime) -> date`: `(now - 4h).date()` in the bot's tz.
    - `post_due(now, settings, posted_day: date | None) -> bool`: true when `now.time() >= post_time`, `day_for(now) != posted_day`, and `now` is after 04:00.
    - `new_day_state(day, settings, tz) -> DayState`: snapshots the slots and size from settings.

- [ ] **Step 1: Failing tests:**
  - `test_board_shows_counts_names_and_locks`
  - `test_full_slot_button_green_and_started_disabled`
  - `test_announce_text_mentions_exact_users`: only `<@1>`..`<@5>` appear.
  - `test_day_for_before_4am_is_previous_day`: 2026-12-01 02:00 → 2026-11-30.
  - `test_post_due_once_per_day`
  - `test_settings_change_applies_next_day`: an existing `DayState` keeps its slots, and `new_day_state` uses the new settings.
- [ ] **Step 2:** Run `pytest -q`. Expected: the new tests fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `pytest -q`. Expected: all pass.

### Task 4: Discord layer (`views.py`, `commands.py`, `scheduler.py`, `main.py`)

**Files:**
- Create: `bot/views.py`, `bot/commands.py`, `bot/scheduler.py`, `bot/main.py`, `bot/app.py` (an `AvailBot(commands.Bot)` holding the store, tz, and a per-process `asyncio.Lock` around every state change)

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `AvailBot.apply(interaction_or_none, mutate: Callable[[DayState, datetime], str | None])`: under the lock, it loads today's state, mutates it, runs `decide`, saves, edits the board, sends any action messages, and returns the reply text.
  - `BoardView(bot)`, a persistent view whose buttons are built from `button_specs` and are matched by `custom_id` prefix in `interaction_check`/callbacks.
  - The slash group `/avail` with `channel`, `times`, `post-time`, `size` and `post-now`. All are `default_permissions(manage_guild=True)` with ephemeral replies. `times` validates `HH:MM` values, 1–5 slots, sorted. `size` must be 2–10.
  - `scheduler.tick()`, a `tasks.loop(minutes=1)`:
    - if `post_due`, delete yesterday's board message (ignore NotFound), post a new board (silent, no mentions) and save it
    - if any slot has started since the last tick, re-render the board so locks show

**How actions become messages:**
- `Announce`/`MoveUp`: send a new channel message with `action_text` and only those users allowed to be mentioned. Store its id as `announce_message_id`.
- `Refill`: send a short message mentioning only the new users.
- `Short`/`Restored`: **edit** the announcement message; never send a new message.
- The board message is always edited, never re-sent.

- [ ] **Step 1:** Implement the files.
- [ ] **Step 2:** Run `python -c "import bot.main"` inside the container image. Expected: no import errors.
- [ ] **Step 3:** Run `pytest -q`. Expected: all pass.

### Task 5: Packaging and deploy

**Files:**
- Create: `Dockerfile` (python:3.12-slim, non-root user, `CMD ["python","-m","bot.main"]`), `compose.yml`, `.env.example` (`DISCORD_TOKEN=`), `.gitignore` (`.env`, `data/`), `README.md`

**`compose.yml`:**
- the `bot` service with `restart: unless-stopped`
- `env_file: .env`
- volume `./data:/app/data` (SQLite at `/app/data/avail.db`)
- `TZ=America/Toronto`

**`README.md`:** create the Discord application, invite it with the permissions from the spec, then `/avail channel` and `/avail post-now`.

- [ ] **Step 1:** Copy the project to `/opt/bots/availability` on <server-ip> and run `docker compose build`. Expected: the build succeeds.
- [ ] **Step 2:** Run `docker compose run --rm bot pytest -q`. Expected: all pass.
- [ ] **Step 3:** After the user puts the token in `.env`, run `docker compose up -d` and then `docker compose logs`. Expected: "Logged in as" and synced commands.
- [ ] **Step 4:** Live check with the user:
  - `/avail post-now` posts a silent board
  - a tap gives an ephemeral reply and the board updates
  - `docker compose restart` leaves the buttons still working
