"""The rules of Snake for 2-4 snakes on one board, and the computer snakes.

No pygame in here, so this part can be tested on its own, and the state is
plain lists and dicts so the host's device can send it to the others as JSON.
Cells are [x, y]; a body is head first; seats are "1".."4".
"""
import random
from collections import deque

LEVELS = ("easy", "medium", "hard")
SIZE = 30                 # cells a side: room for four snakes to keep going
START_LEN = 3
GROW = 2                  # cells gained per food
TICK = 0.125              # seconds per step
ONLINE_TICK = 0.16       # a little slower online: turns from other devices take a moment to arrive
TIME_LIMIT = 120          # seconds; then the longest snake still alive wins
CLOSE_AFTER, CLOSE_EVERY = 60, 6   # after a minute a ring of wall closes in every 6 seconds...
MAX_RINGS = 10                     # ...until a 10x10 middle is left: rounds end in a showdown
DIRS = ([1, 0], [-1, 0], [0, 1], [0, -1])
STARTS = [([7, 7], [1, 0]), ([22, 22], [-1, 0]), ([22, 7], [0, 1]), ([7, 22], [0, -1])]
PATTERNS = ("solid", "hollow", "striped", "dotted")   # in seat order


def new_game(players, rng=random, walls=(), wrap=False):
    snakes = {}
    for k in range(players):
        (hx, hy), (dx, dy) = STARTS[k]
        body = [[hx - dx * i, hy - dy * i] for i in range(START_LEN)]
        snakes[str(k + 1)] = {"body": body, "dir": [dx, dy], "next": [dx, dy], "alive": True, "grow": 0}
    state = {"size": SIZE, "snakes": snakes, "food": [], "tick": 0, "walls": [list(w) for w in walls],
             "rings": 0, "wrap": wrap}     # rings: how many have closed in; wrap: edges lead round (practice)
    add_food(state, rng)                  # one food at a time, however many snakes
    return state


def walls(state):
    """Wall cells: a level's own, plus the rings that have closed in (worked out, so they never travel online)."""
    cells = {tuple(w) for w in state.get("walls", ())}
    rings, n = state.get("rings", 0), state["size"]
    if rings:
        cells |= {(x, y) for x in range(n) for y in range(n) if min(x, y, n - 1 - x, n - 1 - y) < rings}
    return cells


def close_in(state, elapsed, rng=random):
    """Close in the rings due `elapsed` seconds into a round. Returns the seats crushed by one."""
    due = 0 if elapsed < CLOSE_AFTER else min(MAX_RINGS, int((elapsed - CLOSE_AFTER) // CLOSE_EVERY) + 1)
    if due <= state.get("rings", 0):
        return []
    state["rings"] = due
    wall = walls(state)
    dead = sorted(k for k, s in state["snakes"].items() if s["alive"] and tuple(s["body"][0]) in wall)
    for k in dead:
        state["snakes"][k]["alive"] = False
    state["food"] = [f for f in state["food"] if tuple(f) not in wall]
    if not state["food"]:
        add_food(state, rng)
    return dead


def blocked(state):
    """Cells taken by living snakes and walls."""
    return {tuple(c) for s in state["snakes"].values() if s["alive"] for c in s["body"]} | walls(state)


def add_food(state, rng=random):
    taken = blocked(state) | {tuple(f) for f in state["food"]}
    free = [[x, y] for x in range(state["size"]) for y in range(state["size"]) if (x, y) not in taken]
    if free:
        state["food"].append(rng.choice(free))


def turn(state, seat, d):
    s = state["snakes"].get(seat)
    if s and s["alive"] and list(d) in DIRS and [-d[0], -d[1]] != s["dir"]:
        s["next"] = list(d)


def step(state, rng=random):
    """Move every living snake one cell at once. Returns the seats that died."""
    n = state["size"]
    live = {k: s for k, s in state["snakes"].items() if s["alive"]}
    heads = {}
    for k, s in live.items():
        s["dir"] = s["next"]
        head = [s["body"][0][0] + s["dir"][0], s["body"][0][1] + s["dir"][1]]
        if state.get("wrap"):
            head = [head[0] % n, head[1] % n]
        heads[k] = head
        s["body"].insert(0, head)
        if s["grow"]:
            s["grow"] -= 1
        else:
            s["body"].pop()
    dead = set()
    wall = walls(state)
    for k, head in heads.items():
        x, y = head
        if not (0 <= x < n and 0 <= y < n) or (x, y) in wall:
            dead.add(k)
            continue
        for j, other in live.items():
            if head in other["body"][1:] or (j != k and heads[j] == head):
                dead.add(k)
                break
    for k in dead:
        live[k]["alive"] = False
    for k, s in live.items():
        if s["alive"] and s["body"][0] in state["food"]:
            state["food"].remove(s["body"][0])
            s["grow"] += GROW
            add_food(state, rng)
    state["tick"] += 1
    return sorted(dead)


def crash(state, seat, names):
    """What a snake that has just died ran into, in a few words. names: {1: "you", 2: "bo", ...}"""
    n, (x, y), body = state["size"], state["snakes"][seat]["body"][0], state["snakes"][seat]["body"][1:]
    if not (0 <= x < n and 0 <= y < n) or [x, y] in state.get("walls", ()):
        return "hit the wall"
    if (x, y) in walls(state):
        return "walls closed in"
    if [x, y] in body:
        return "bit yourself"
    for k, s in sorted(state["snakes"].items(), key=lambda item: not item[1]["alive"]):
        if k != seat and s["body"][0] == [x, y]:
            return "head to head"
        if k != seat and [x, y] in s["body"]:
            return f"hit {names.get(int(k), 'a snake')}"
    return "crashed"


def winner(state, time_up):
    """The seat that won (as a number), 0 for a draw, or None while play goes on."""
    alive = [k for k, s in state["snakes"].items() if s["alive"]]
    if not alive:
        return 0
    if len(alive) == 1 and len(state["snakes"]) > 1:
        return int(alive[0])
    if time_up:
        longest = max(len(state["snakes"][k]["body"]) for k in alive)
        top = [k for k in alive if len(state["snakes"][k]["body"]) == longest]
        return int(top[0]) if len(top) == 1 else 0
    return None


# ---------------------------------------------------------------- computer snakes

def _free_cells(state, seat):
    """Cells a snake may move into next step (tails that will move count as free)."""
    taken = walls(state)
    for s in state["snakes"].values():
        if s["alive"]:
            body = s["body"] if s["grow"] else s["body"][:-1]
            taken.update(tuple(c) for c in body)
    return taken


def _inside(state, c):
    return 0 <= c[0] < state["size"] and 0 <= c[1] < state["size"]


def _room(state, start, taken, limit):
    """How many cells can be reached from `start` (stops counting at `limit`)."""
    seen, todo = {start}, deque([start])
    while todo and len(seen) < limit:
        x, y = todo.popleft()
        for dx, dy in DIRS:
            c = (x + dx, y + dy)
            if c not in seen and c not in taken and _inside(state, c):
                seen.add(c)
                todo.append(c)
    return len(seen)


def _path_step(state, head, taken):
    """The first step of a shortest path to the nearest food, or None."""
    food = {tuple(f) for f in state["food"]}
    first = {}
    todo = deque()
    for dx, dy in DIRS:
        c = (head[0] + dx, head[1] + dy)
        if c not in taken and _inside(state, c) and c not in first:
            first[c] = [dx, dy]
            todo.append(c)
    while todo:
        c = todo.popleft()
        if c in food:
            return first[c]
        for dx, dy in DIRS:
            nxt = (c[0] + dx, c[1] + dy)
            if nxt not in first and nxt not in taken and _inside(state, nxt):
                first[nxt] = first[c]
                todo.append(nxt)
    return None


def bot_dir(state, seat, level, rng=random):
    s = state["snakes"][seat]
    if not s["alive"]:
        return s["dir"]
    head = s["body"][0]
    taken = _free_cells(state, seat)
    options = []
    for d in DIRS:
        if d == [-s["dir"][0], -s["dir"][1]]:
            continue
        c = (head[0] + d[0], head[1] + d[1])
        if _inside(state, c) and c not in taken:
            options.append(d)
    if not options:
        return s["dir"]
    if level == "easy" and rng.random() < 0.3:
        return rng.choice(options)
    if level != "easy":                       # keep away from squares another head could take
        others = [o["body"][0] for k, o in state["snakes"].items() if k != seat and o["alive"]]
        calm = [d for d in options
                if all(abs(head[0] + d[0] - x) + abs(head[1] + d[1] - y) > 1 for x, y in others)]
        options = calm or options
    need = len(s["body"]) + 2
    step_to = _path_step(state, head, taken)
    if step_to in options:
        c = (head[0] + step_to[0], head[1] + step_to[1])
        if level != "hard" or _room(state, c, taken | {c}, need) >= need:
            return step_to
    return max(options, key=lambda d: _room(state, (head[0] + d[0], head[1] + d[1]), taken, 200))
