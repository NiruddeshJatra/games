# Safecracker Duel (Guess the Number)

Status: approved 2026-12-23. Two numbers changed in the build, as "Evidence" allows: 7 moves, and a tie-break.
Built after the round card (`2026-12-23-round-card-design.md`).

## Why

The game is for the owner and a friend, who like games of deduction and patterns.
Today everyone shares one 1-100 range and sees every answer, so splitting the range
helps the rival as much as you: worked out exactly, always halving wins 47% of
rounds against random guesses. The Vault is the part they enjoy, because tries run
out and every guess has to count. The Duel is that, against somebody.

## The rules

1. Two players. Each hides a 4-digit code: all digits different, not starting with
   0 (4,536 codes). 20 s to choose; after that you get a random one.
2. Both move at the same time, 25 s a turn. Moves are locked in secretly and shown
   together. In a turn you do one of:
   - **Guess** a code. You get golds (right digit, right place) and silvers (right
     digit, wrong place), as in the Vault.
   - **Ask**: take one of the 3 question cards on the table. You get the true
     answer about the rival's code.
3. You have 7 moves, and at most 3 of them can be questions.
4. The rival sees your guesses and their hints, and which card you took, but not
   its answer. Used cards are replaced. If both take the same card, both get answers.
5. Crack the code and you win the round. If both crack it in the same turn, the one
   who    who asked fewer questions wins.
6. Nobody cracks it in 7: whoever has fewer codes left wins. Codes left counts the
   codes that fit every true answer you were given. If 5 or 6 is level, whoever had
   fewer codes left the turn before wins, or the turn before that, and so on; level
   all the way is a draw.
7. No move in time: the move is lost. Three in a row and you are out of the match.

First to 2 round wins (rooms can pick best of 1, 3 or 5). A drawn round scores for
nobody; after best + 2 rounds, most round wins takes it, else the match is a draw.

### The question cards

sum of all digits · how many are even · how many are 5 or more · highest digit ·
lowest digit · highest minus lowest · first two added · last two added ·
odd/even pattern · up/down pattern · outer two minus inner two

### One trick per round

Each player may use one of these once a round. It is free: it goes with your move.
Nothing tells the rival it was used until the round card.

- **Fake a hint.** The next guess against you gets a false hint. The server picks
  one that is wrong but still fits everything shown so far, close to the true one.
  It cannot hide a cracked code. If the rival asks a question instead, the fake
  waits. If no believable false hint exists, the trick is not used up.
- **Move the lock.** Change your code to any other code that fits every answer and
  hint already given. It counts before this turn's guess lands, so it can dodge.
  Type it or tap "pick one for me". If no other code fits, the button says so.

**Call "liar!"** once a round, on any one hint. Right: you see the true hint and it
costs nothing. Wrong: you lose a move. If your clues contradict each other, a fake
is certain, and the puzzle is which one.

## The screen

    you 1 - 0 munia                    0:18
    +-- your tries -----+-- on your safe ---+
    | 4 8 1 2   G SS    | 5 0 9 3   S       |
    | sum of all: 17    | asked: how many   |
    |                   |        even       |
    +-------------------+-------------------+
    [ sum ]  [ highest ]  [ odd/even ]     2 left
    0 1 2 3 4 5 6 7 8 9     tap to cross out
    [ keypad ]            [ trick ]  [ liar! ]
    moves  * * * * * o o o     your code 7 3 0 5

- Moves left are drawn as tumblers on the safe, always in view.
- The digit strip is a scratch pad only you see.
- The game never shows "codes left" during play: working it out is the game.
- A two-line how-to card the first time, and on "?".

## The round card

- Both codes, who used which trick and when, and codes left after each move for
  both players.
- **Review** of your guesses: "left 41 codes; 5 8 2 0 would have left about 28". The
  comparison is the strongest of a sample of codes, so it says "a stronger guess",
  never "the best guess".
- "One digit away" and similar lines only when they are true.

## Against the computer

Same rules, offline. Three characters replace easy / medium / hard in the Duel:

- **Forgetful**: only uses its last two clues. No tricks.
- **Logical**: uses every clue, picks strong guesses, asks when a card tells it
  more than a guess would.
- **Trickster**: Logical, plus it fakes hints, moves its lock when you are close,
  and calls liar when its clues do not add up.

The computer only uses what a player in its seat could know.

## Where modes live

- Duel is the default for 2 players: quick match, rooms and the computer.
- Classic (1-100) stays, for 2 to 4 players, with the round card. Its turn clock
  drops from 45 s to 20 s; running out skips the turn, and three in a row is out.
- The Vault is unchanged. Rule Locks, Heist Run and the Daily Lock are later work.
- One Guess rating for both modes. The game keeps its name and address.
- Rank, crown, looks, stickers and revenge screens for Guess: a follow-up right after.

## Server: migration 0011

- `matches.mode` accepts `duel` for Guess with 2 seats. No mode sent means classic,
  so old apps keep working and are never matched into a duel.
- Codes, pending moves, armed tricks and question answers stay in the state's
  secret part. Each player's view has only their own, plus who has locked in.
- Turns are simultaneous: a duel has no single player to move, so the shared move,
  clock, timeout and leaving functions each get a duel path. The turn resolves when
  both are in, or at the deadline.
- Two calls at the same instant are safe: each locks the match row first.
- Every rule is checked on the server: code shape, card on the table, questions and
  moves left, one trick, a moved lock that fits.
- No server computer player is needed: a duel only starts with two people.

## Evidence so far

Simulated, 400 matches a pairing, no tricks, no move limit:

| | win | lose | tie |
|---|---|---|---|
| asks questions vs only guesses | 50% | 23% | 27% |
| good questions vs random ones | 68% | 10% | 21% |

A first version, where asking also gave the rival the same answer about your code,
failed: strong play never asked. With the 8-move limit (500 rounds), careful
players crack it on about turn 4 or 5 and never ran out, and 33-39% of rounds were
cracked by both on the same turn, before the fewer-questions rule.

Checked again with the real rules and characters (50 to 260 rounds a pairing):

- **Characters rank in order**: Logical beats Forgetful 92 to 8, Trickster beats
  Logical 68 to 32.
- **Moves**: careful players crack it on turn 4 or 5 and never run out at 8, 7 or 6.
  Loose play (Forgetful against itself) runs out in 10% of rounds at 8 moves, 19% at
  7 and 33% at 6. So 7: it bites when you waste moves.
- **Drawn rounds**: 27-30% between careful players, so rule 6 got its tie-break. After
  it they are close to 0%.
- **Tricks**: between two Tricksters the round's winner had faked a hint about as
  often as not. Moving the lock is a last resort and wins less. About 6 in 10 liar
  calls were right. Neither trick decides a round alone, so both stay.

People have not played it yet; the numbers may move again after that.

## Approaches considered

- **Duel with questions and tricks (chosen).** Private information, a real choice
  each turn, and a rival to read.
- Codes only, no questions: simpler, but careful players end up nearly level.
- Private higher/lower on 1-100: halving is simply right again.

## Done when

- The same rule cases pass in Python and in SQL (rolled back): hints, every card,
  same-turn cracks, running out of moves, each trick, right and wrong liar calls,
  timeouts, leaving, and that no view leaks a code or an answer.
- The computer characters rank in order over simulated matches.
- Screens rendered and checked by eye, then a real two-device match.
- 0011 goes live only on the owner's yes.

## The builder's calls

Exact layout, animations, sounds, wording, and each character's thresholds.
