# Discord availability bot — design

_2026-11-30 · status: awaiting approval_

## Why
The group needs to know each day whether 5 people can play, and at what time. It has to be as quiet as possible: no pings unless a game is actually happening.

## Goals
- One silent daily post: "Can we play today?" with a button for each time slot.
- Tapping a slot toggles you in or out. You can pick several slots.
- Ping only when a slot reaches 5, and ping only those 5 people.
- Clean, readable message that shows live counts and names.

## Non-goals
- A general calendar or event scheduler. Multiple servers. A web dashboard.

## Anti-goals (failure even if it "works")
- Extra pings, or new messages for every click, that clutter the channel.
- Buttons that stop working after the server reboots.
- Confusing times for anyone in another timezone.

## Behaviour
**Daily post**
- Posted at **12:00 ET** in one configured channel, as a silent message with no mentions.
- If yesterday's post is still there, it is replaced (deleted) so the channel stays tidy.
- The day resets at **04:00 ET**, so a late game isn't wiped mid-session.

**Message layout** (an embed that the bot edits in place):
```
🎮  Can we play today?   Mon, Nov 30
7:30 PM  ▰▰▰▱▱  3/5  Alex, Sam, Jo
8:00 PM  ▰▰▰▰▱  4/5  Alex, Sam, Jo, Kai
9:00 PM  ▱▱▱▱▱  0/5
Can't today: Ben
[7:30 PM] [8:00 PM] [9:00 PM] [Any time] [Can't today]
```
- Times are shown with Discord timestamps, so everyone sees them in their own local time.
- Slot buttons light up green once a slot has 5.
- A slot locks when its start time passes.

**Buttons**
- **Slot:** toggles you in or out of that slot.
- **Any time:** adds you to every slot that hasn't started yet. Tap it again to remove yourself.
- **Can't today:** removes you from all slots and lists you as out.
- Each tap gets a private reply that only you see, e.g. "You're in for 8:00 PM · tap again to drop." Nothing new appears in the channel.

**When a slot reaches 5**
- The bot posts **one** message pinging exactly those 5 people: "We can play at 8:00 PM! @A @B @C @D @E".
- **Earliest slot wins:** if a later slot already fired and an earlier one now reaches 5, the bot sends one "Moved up to 8:00 PM" ping to the new group only. This only happens up to **1 hour before** the announced time. After that the plan is locked.
- A later slot reaching 5 after an earlier one fired causes no ping. It just shows on the board.
- **Someone drops:** no ping. The announcement is edited to say "Sam dropped, need 1 more." If someone refills the spot, only that new person is pinged.
- **6th or later person:** listed as backup, with no ping. If someone drops, the first backup moves in and gets one ping.
- At most one "game on" announcement per day, plus the rare move-up or replacement pings described above.

**Admin commands** (people with Manage Server permission only; replies are private):
- `/avail channel #channel`
- `/avail times 19:30 20:00 21:00`
- `/avail post-time 12:00`
- `/avail size 5`
- `/avail post-now` — post today's message immediately, e.g. for the first run or testing.

## Constraints
- Runs in the Proxmox `services` container (<server-ip>) under Docker. It restarts automatically.
- Timezone: America/Toronto (ET).
- The bot token is created by the user in the Discord Developer Portal. It is stored only in a `.env` file on the server and never in code or chat.
- Bot permissions needed: Send Messages, Embed Links, Read Message History, Manage Messages (to remove its own old post), Use Application Commands. No privileged intents.

## Approaches considered
1. **Existing scheduling bot (Sesh, Apollo):** no hosting needed, but it can't do the "ping at 5" or "move up to earliest slot" rules. Rejected.
2. **Python + discord.py + SQLite — chosen.** Easy to read and change. Persistent buttons keep working across restarts. A single-file database.
3. **JavaScript + discord.js:** works equally well. No reason to prefer it here.

## Left to the builder
- Code structure, the database schema, and the exact wording and emoji.
- Tests for the slot logic (threshold, move-up, drop/backup), independent of Discord.
