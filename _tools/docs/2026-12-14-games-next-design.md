# Games: what's next (research, ideas, decisions)

Written 2026-12-14, after the owner's review of the live games. Items 4, 7 (one food, bigger board), 9 and the Dots sound bug are already done; see "Done today" at the end.

---

## 1. One home for the games (repo layout)

**Today**

| Piece | Where it lives | Problem |
|---|---|---|
| Tic Tac Toe, Dots & Boxes, Guess, Snake | 4 separate repos, each on a feature branch | Same engine code copied 4 times (sound, buttons, online, accounts, save file). Fixing one sound bug today took 4 commits. |
| Build tool, web loader, backend SQL | `E:\Projects\web-games`, **local only, no GitHub remote** | If this laptop dies, the build tool and the database scripts are gone. |
| Built games | Copied by hand into the portfolio's `public/games/` (about 10 MB of archives per release) | Every game change is a portfolio PR full of binary files. |
| Old public site | `NiruddeshJatra/games` (GitHub Pages) | Stale; nobody links to it now. |
| ArcZero | Its own repo, its own Vercel project; the portfolio *redirects* there | Different from the other four, and the address bar leaves your domain. |

**Recommendation: one `games` repo (reuse `NiruddeshJatra/games`)**

```
games/
  engine/            shared once: sound mixer, buttons, menus, online client, accounts, save file, loader page
  tic-tac-toe/       logic.py, game.py, look.py, sounds/, tests/   (only what makes this game itself)
  dots-and-boxes/
  guess-the-number/
  snake/
  backend/           Supabase SQL
  build.py           web | exe | shortcut | apk, for one game or all
  .github/workflows/ run every game's tests, build the web versions on each push
```

- The four repos' full history is brought in (git subtree), then the old repos get a README "moved to games/…" and are archived. Nothing is lost.
- The games repo gets its own Vercel project. The portfolio *rewrites* `/games/<slug>/` to it, the same way it should treat ArcZero, so the address bar stays on niruddeshjatra.space and the portfolio holds no game files.
- Adding a game later = a new folder + one line in `build.py`. Fixing the engine fixes all games at once.
- ArcZero stays its own repo (different language and toolchain, and it's a bigger product), served through the same rewrite.

Alternative (less change): keep the 4 repos, just push `web-games` to GitHub and add a workflow that copies builds into the portfolio. Safer short-term, but the copied engine code stays copied.

---

## 2. Loading screen

**What the research says**

- An *uncertain* wait feels longer than a known one, and an *occupied* wait feels shorter than an empty one (Maister's "psychology of waiting", the base of most UX advice on this).
- For waits over ~10 seconds, a percent-done bar beats a spinner or a clock: people can judge how much is left ([NN/g, progress indicators](https://nngroup.com/articles/progress-indicators)).
- A bar that moves steadily or speeds up near the end is judged faster than one that stalls, even at the same real duration ([Harrison et al., CMU](https://www.chrisharrison.net/index.php/Research/ProgressBars2); [Bayesian follow-up](https://arxiv.org/pdf/2211.13909)).
- A seconds counter does the opposite: it points at time passing and has no end in sight. **You were right; drop it.**
- Nobody needs to know it's "Python" or "pygame". They need: how much is left, that it's only the first time, and something to look at.
- Browsers don't let a page play sound until the visitor taps or clicks ([Chrome autoplay policy](https://developer.chrome.com/blog/autoplay)). So music can't start by itself on the loader.

**Proposal**

- **Real progress bar.** The game's own archive and the engine files are fetched by the page, so their downloaded bytes can be counted. Each part gets a weight. The bar never goes backwards, and it eases into 100% at the end.
- **Words that matter:** "Setting up the board · first visit only, next time it opens straight away" (in the game's own voice: chalk, notebook, LCD…).
- **Something to do while waiting:** the "how to play" cards for that game, flipping every few seconds. This teaches the rules before the first move, which helps Guess the Number most of all. A small toy is an option too: doodle on the chalkboard, or a snake that follows the pointer.
- **Music only when asked:** a small "♪ sound on" button on the loader. Tapping it starts a short, quiet loop in the game's style. The same tap also unlocks the game's sound, so the game doesn't need a second tap later.
- **Second visit:** the files are cached (and with the APK work's service worker, kept offline), so the loader just flashes by.

---

## 3. Sound design

**Why the classics sound worse than ArcZero**

| | ArcZero | The four classics |
|---|---|---|
| Source | ~26 recorded, designed sound files | Every sound made in code from beeps and filtered noise. One synth, copy-pasted into all 4 games. Tic Tac Toe's "chalk" is literal noise, which is the sound you muted. |
| Mixing | 3 channels (master, effects, music), each with its own slider | One on/off switch |
| Music | Menu ambience; an in-game bed; a second, tenser bed that cross-fades in at the peak of a wave | Snake has an old background loop file; the others have none |
| Polish | Music dips under big hits; small pitch changes on repeated sounds so they don't grate; caps on overlapping copies | None |
| Menus | Click + confirm sounds | Only a "tap" in some places |
| Bug | – | Dots & Boxes asked for a sound that didn't exist, so drawing a line was silent (**fixed today**) |

**Proposal: ArcZero's sound system in the shared engine, with a sound palette per game**

- **Every menu:** hover tick, click, back, toggle. Short and soft, the same for all games but pitched to each world.
- **Per game:**
  - Tic Tac Toe: soft chalk tap (not scrape), dusting eraser, a slate knock for a blocked move.
  - Dots & Boxes: pencil tick per line, a page "thup" per box, rising notes for a chain of boxes.
  - Guess the Number: dial clicks, tumbler clunk when a guess narrows it, the vault door opening.
  - Snake: classic LCD beeps, pitch rising as the snake grows.
- **Music:** a menu loop, a calm in-game bed, a tense layer when it gets close (last box, last few numbers, final 20 seconds or the last two snakes), and short win and lose stings.
- **Settings:** master / effects / music sliders, saved per device.

**Where the sounds come from (your call):**
- (a) Free CC0 packs (e.g. Kenney's interface and UI audio): good for menus, needs your OK to download.
- (b) Generated to order with the ElevenLabs connector you have (sound effects and short music loops in each game's style); costs credits.
- (c) A mix: CC0 for the menus, generated sounds for each game's signature moments.

---

## 5. Keeping players coming back (all games)

What ArcZero does that the classics don't: 10 levels that each add a twist, a daily challenge, leaderboards, endless mode, combos, milestones, waves that build to a peak and then give you a breather, and "juice" (shake, flashes, particles).

**Shared across all games (built once in the engine)**

- **One player profile:** XP and a rank across all games, shown on the portfolio /games page.
- **Daily challenge per game:** the same puzzle for everyone that day, with its own leaderboard. The backend already has leaderboards.
- **Stars per level** (win / win fast / win perfectly), and a streak for days played in a row.
- **Unlocks that only change looks:** chalk colours, notebook paper, safe skins, snake patterns.
- **Pacing:** short rounds (best of 3), a 2–3 s round summary between rounds, a pause you can take, and tension music only near the end.
- **Juice:** a small shake on big moments, phone vibration on mobile, a particle burst on wins.

**Tic Tac Toe: "Chalk School"**
- A 10-step ladder, each teacher bringing one twist: classic, 4×4 four-in-a-row, blocked squares, *misère* (making three loses), gravity (marks fall), timed turns, and **Ultimate** (nine small boards) as the final exam.
- Daily puzzle: "win in two moves from here".
- Juice: chalk dust on each mark, the winning line swept in, a sponge wipe between rounds.

**Dots & Boxes: "Notebook"**
- Levels on new board shapes: L-shapes, holes, hex-ish doodles, small to big.
- Gold boxes worth 2 and "inked" lines already drawn as obstacles.
- A combo counter for chains ("chain ×5!") with rising notes.
- Daily puzzle: "take as many boxes as you can in one turn"; this teaches chain strategy without a lecture.
- Blitz: 5 seconds a move.

**Snake: "Pocket LCD"**
- A solo arcade campaign: each level has a new wall layout, and the speed steps up every 5 foods.
- Bonus food that only stays for a few seconds, and a shrink pill.
- Wrap-around and portal levels later.
- Multiplayer: after 60 s the walls start closing in, so rounds end in a showdown instead of a timer.
- Juice: LCD ghost trails, a screen flash on a crash, vibration on phones.

**Guess the Number**: see 6.

---

## 6. Guess the Number for kids

**Why it's hard now:** four ideas land at once. Everyone guesses inside *one shared range*, other people's guesses change your range, it's a race to crack three safes, and the "safe" wording hides the plain idea of higher or lower.

**Question for you:** the old version in your repo (`Guess_The_Number.py` on `main`) was *not* higher/lower. It was "guess my 3- to 5-digit number": each guess got **gold** (right digit, right place) and **silver** (right digit, wrong place), and fewest guesses wins. That's a code-breaker, which is fun but hard for kids. Which did you mean by "the old version"?

- **If higher/lower:** the basic mode is "I'm thinking of a number from 1 to 20". Each player gets *their own* number and their own range bar, and an arrow plus a word says "bigger" or "smaller". Fewest guesses wins. Big buttons with numbers to tap, so no typing.
- **If gold/silver:** the basic mode is a 3-digit code with gold and silver hints shown as coloured dots under each digit, the way the old version worked. Fewest guesses wins.

**Levels and progression (either way)**
1. 1–10 → 1–20 → 1–50 → 1–100 (higher/lower), or 2 → 3 → 4 → 5 digits (code).
2. Fewer guesses allowed per level, each with a star target ("in 7 or fewer").
3. Twists later: a "warmer / colder" mode, a number that moves by one every few guesses, and a "liar" round where one hint per game is false (for older players).
4. The race mode we have now moves to an "online race" mode, where it fits.

---

## 7. Snake (rest)

Done today: one food at a time, a 30×30 board, and snakes starting well clear of the walls. For kids and long games:
- Speed presets: *slow* (default for new players), *classic*, *fast*.
- A "practice" toggle: walls wrap around instead of killing you.
- The rest is in section 5.

---

## 8. Installable Android apps (APK)

The plan we agreed: **wrap each web game as an Android app with PWABuilder (a "Trusted Web Activity")**. The app is the live web game in a full-screen shell, so every web fix reaches the app with no app update. The `.apk` files the build makes today are *not* Android apps; that's pygbag's own name for its game archive.

Steps:
1. Make each game page installable: a web manifest, icons, and a service worker that caches the game so it works offline after the first open. This also makes the second visit instant (section 2).
2. Publish a `/.well-known/assetlinks.json` on niruddeshjatra.space, which proves the app and the site belong together.
3. Generate the APKs with PWABuilder: either on pwabuilder.com (you paste the URL and download), or locally with Google's Bubblewrap. The local route needs Java and the Android SDK downloaded, so it needs your OK.
4. One signing key for all your apps. Keep it backed up: losing it means you can't update the apps.
5. Then either share the APK files directly (sideload) or publish on Google Play ($25 one-time developer fee, your account).

---

## 10. ArcZero is down

`arczero.vercel.app` answers `DEPLOYMENT_NOT_FOUND`, so the portfolio's `/games/arczero` sends people to nothing. GitHub shows the last production deploy was on 2026-08-06, made by the *old* Vercel project. The new project in team **niruddeshwork-5563** has never built production because nothing has been pushed to ArcZero's `main` since it was connected. I can't see that team: my Vercel connection is a different account.

Fix (in the new project on the Vercel dashboard):
1. **Deployments → Create Deployment →** branch `main` (or push any commit to ArcZero's `main`).
2. **Settings → Domains:** make sure `arczero.vercel.app` (or whatever domain it gives) is assigned. If the domain is different, tell me and I'll update the portfolio's rewrite.
3. **Settings → Environment Variables:** copy over what the old project had. ArcZero reads `VITE_SHARE_URL`, `VITE_CG_LEADERBOARD_KEY` and `VITE_DEBUG_LEADERBOARD`; its Supabase settings too, if they came from the old project's env.
4. Build command `yarn build`, output `dist`.

---

## Done today

- Desktop shortcuts for all four games are in **`E:\Projects\Game Shortcuts`**; copy them to the desktop. `build.py --shortcut <game>` now puts new ones there.
- Playing against the computer is always one-on-one in Dots & Boxes, Guess the Number and Snake (2–4 players stays for online).
- Snake: one food at a time, and a 30×30 board (was 24×24, same size on screen) with snakes starting further apart.
- Dots & Boxes: drawing a line makes its sound again. All four games now have a test that every sound they play exists.
- Portfolio PR with the rebuilt games: NiruddeshJatra/niruddeshjatra#27.
