# Magneto Aim Tracker

Privacy-first aim analytics for **Valorant** and **CS2**. Everything runs and
stays on your machine: OS-level input capture merged with each game's own data
feed. No injection, no overlays, no game memory — VAC/Vanguard-clean by
construction.

Part of the [Magneto](https://github.com/calebrisc/magneto) haptic-mouse
project; this repo is the standalone tracker so you don't need the hardware
project to use it.

## What you get

- **Automatic match detection** — capture arms only while you're in a match
  (Valorant: Riot client presence; CS2: Game State Integration)
- **Input analytics per match** — movement discipline (counter-strafe
  detection with Val-vs-CS framing), shot timing windows, flick quality
  (undershoot/overshoot/clean), ability-cast conversion (did anyone play off
  your util?)
- **Round context per match** (Valorant) — auto-fetched from Riot with your
  own login after each game: death taxonomy (traded / outnumbered / anchor /
  clutch), first bloods vs first deaths, per-fight input
- **Cross-match review** — verdict per match (carried / standard /
  did-your-job-lost / no-show), HS%, ACS, damage-delta, RR, session-position
  effects, per-role and per-map splits
- **Duo analysis** — when two players both track, partner trade rates per
  shared match

## Easiest: the desktop app (Windows)

Download **magneto-tracker.exe** from
**https://magneto-tracker.cale-briscoe.workers.dev** and run it. A dashboard
opens in your browser: pick your game, click through the setup checklist, hit
Start, play. Reports show up in the Matches tab. Updates are offered in-app.

From source: `pip install -r requirements.txt && python magneto_ui.py`
(`--fake` drives the UI with a simulated session on any OS).
Releases are built by GitHub Actions on tag push (`git tag v0.1.1 && git push --tags`).

## Valorant quickstart (Windows, scripts only)

1. Install Python 3.12: `winget install Python.Python.3.12`
2. Sign into VALORANT (Riot client running), then one-time:
   ```
   python fetch_binds.py
   ```
   Auto-reads your keybinds + sensitivity from your own Riot cloud settings.
   Re-run after rebinding.
3. Each play session:
   ```
   python val_session.py 12
   ```
   Leave it running and play. After every match, two HTML reports appear in
   `reports\` on their own (Riot's indexer can lag a couple of minutes).

Aggregate review any time: `python val_review.py <your-puuid>` — the puuid is
the "player" field in `sessions\binds.json`.

## CS2 quickstart

1. Copy `gamestate_integration_magneto.cfg` into
   `...\Counter-Strike Global Offensive\game\csgo\cfg\`
2. Run `python magneto_session.py 12`, play; reports appear per match.
3. Turn OFF "Enhance pointer precision" in Windows mouse settings.

## Honest notes

- The Valorant side uses the unofficial Riot Client local API (read-only,
  localhost, lockfile auth) — the category of tool Riot has historically
  tolerated, but it can break without notice on client updates.
- Input capture is foreground-gated (only records while the game owns the
  screen) and chat-gated (drops keys while an in-game chat line is open).
- If `fetch_binds.py` warns about "uncaptured ability keys", your binds use
  keys the tap doesn't record yet; casts on those keys won't be tracked.
- Reports are data with a few computed judgments (match verdicts, targets),
  not a coach. Feed the repo + your `sessions/` to your favorite AI assistant
  for the narrative layer, or read the tables — the rows are chosen to be
  legible on their own.

MIT-style: use it, break it, PR it.
