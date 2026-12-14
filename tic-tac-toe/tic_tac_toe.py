#  PART 1 - libraries and global variables

import os
import sys
import time

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "hide"   # stops pygame printing its hello message
import pygame as pg

pg.init()

# Find the images/sounds folders next to this file, so the game works no
# matter which folder you run it from
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def asset(folder, filename):
    return os.path.join(BASE_DIR, folder, filename)


# window size
width = 520
height = 560            # the paper part (title + board)
status_height = 100     # the strip at the bottom for messages and scores
fps = 30
CLOCK = pg.time.Clock()

# The grid is 420px wide. 420 divides nicely by 3, 4 and 5 (140, 105, 84),
# so every board size fits without leftover pixels.
GRID = 420
BOARD_X = (width - GRID) // 2    # left edge of the grid
BOARD_Y = 98                     # top edge of the grid (title sits above it)

# colours (red, green, blue)
TEXT = (43, 43, 48)
INK = (52, 52, 60)               # grid lines, like a dark felt pen
PENCIL = (125, 118, 108)         # grey text for small hints
KRAFT = (234, 223, 200)          # the brown-paper status bar
KRAFT_DARK = (196, 180, 150)
HIGHLIGHT = (255, 214, 50, 125)  # 4th number = how see-through it is (0-255)

# Player marks, in turn order. "t" is the triangle and "s" is the square -
# they only join in the 3 and 4 player games.
MARKS = ["x", "o", "t", "s"]
NAMES = {"x": "X", "o": "O", "t": "Triangle", "s": "Square"}

# game state (these change while you play)
number_of_players = 2
grid_size = 3              # boxes in one row = players + 1
cell = GRID // grid_size   # size of one box in pixels
board = [[None] * 3 for _ in range(3)]
XO = "x"                   # whose turn it is
starter = "x"              # who started this round (we take turns starting)
winner = None
draw = False
win_cells = []             # the three winning boxes, for the highlighter
win_time = 0               # when the win happened, so we can animate the swipe
round_number = 1
scores = {}

# sounds 
sound_on = pg.mixer.get_init() is not None   # False if the PC has no audio device


def load_sound(filename):
    if not sound_on:
        return None
    return pg.mixer.Sound(asset("sounds", filename))


click_sound = load_sound("click.wav")
error_sound = load_sound("error.wav")
win_sound = load_sound("got_bonus.wav")
draw_sound = load_sound("end.mp3")
menu_sound = load_sound("message_box.mp3")


def play(sound):
    if sound is not None:
        sound.play()


#  PART 2 - the game display

# the icon has to be set before the window opens, otherwise Windows ignores it
pg.display.set_icon(pg.image.load(asset("images", "icon.png")))
screen = pg.display.set_mode((width, height + status_height))
pg.display.set_caption("Tic Tac Toe")

# image.load() gives us the picture at its own size, which won't match our
# window. So we resize with pg.transform. smoothscale() which blends pixels so shrinking looks clean.
paper_img = pg.image.load(asset("images", "paper.png")).convert()
paper_img = pg.transform.smoothscale(paper_img, (width, height))

cover_img = pg.image.load(asset("images", "cover.png")).convert_alpha()
cover_img = pg.transform.smoothscale(cover_img, (460, 280))

x_img = pg.image.load(asset("images", "x.png")).convert_alpha()
o_img = pg.image.load(asset("images", "o.png")).convert_alpha()
triangle_img = pg.image.load(asset("images", "triangle.png")).convert_alpha()
square_img = pg.image.load(asset("images", "square.png")).convert_alpha()
original_marks = {"x": x_img, "o": o_img, "t": triangle_img, "s": square_img}

# Small copies for the status bar and the menu. They never change size.
icon_big = {m: pg.transform.smoothscale(img, (44, 44)) for m, img in original_marks.items()}
icon_small = {m: pg.transform.smoothscale(img, (30, 30)) for m, img in original_marks.items()}

# The board-sized copies depend on how big a box is, so scale_marks()
# fills these in every time a new game mode starts.
mark_images = {}
ghost_images = {}


def scale_marks():
    size = int(cell * 0.72)        # leave a little air around the mark inside its box
    for mark, img in original_marks.items():
        mark_images[mark] = pg.transform.smoothscale(img, (size, size))
        ghost = mark_images[mark].copy()
        ghost.set_alpha(70)        # see-through version for the hover preview
        ghost_images[mark] = ghost


# fonts
def load_font(filename, size):
    return pg.font.Font(asset("fonts", filename), size)


title_font = load_font("CaveatBrush-Regular.ttf", 48)
number_font = load_font("CaveatBrush-Regular.ttf", 64)
text_font = load_font("PatrickHand-Regular.ttf", 30)
label_font = load_font("PatrickHand-Regular.ttf", 24)
small_font = load_font("PatrickHand-Regular.ttf", 19)


#  Opening window - cover picture + choose how many players

NOTE_W, NOTE_H = 136, 168
NOTE_COLOURS = {2: (255, 233, 125), 3: (255, 184, 200), 4: (170, 218, 255)}
NOTE_TILT = {2: -4, 3: 3, 4: -2}     # degrees, so they look stuck on by hand


def note_rect(players):
    # three notes side by side, 22px apart, clear of the red margin line
    x = 52 + (players - 2) * (NOTE_W + 22)
    return pg.Rect(x, 312, NOTE_W, NOTE_H)


def make_note(players, lifted):
    # Builds one sticky note as its own small picture (a Surface), then tilts it.
    # "lifted" = the mouse is on it, so we straighten it and make the shadow bigger.
    note = pg.Surface((NOTE_W + 8, NOTE_H + 10), pg.SRCALPHA)
    colour = NOTE_COLOURS[players]
    glue = tuple(int(c * 0.93) for c in colour)    # slightly darker strip on top

    shadow_offset = 9 if lifted else 5
    pg.draw.rect(note, (0, 0, 0, 35), (shadow_offset - 1, shadow_offset, NOTE_W, NOTE_H), border_radius=6)
    pg.draw.rect(note, colour, (0, 0, NOTE_W, NOTE_H), border_radius=6)
    pg.draw.rect(note, glue, (0, 0, NOTE_W, 18), border_top_left_radius=6, border_top_right_radius=6)

    number = number_font.render(str(players), True, TEXT)
    note.blit(number, number.get_rect(center=(NOTE_W // 2, 50)))
    label = label_font.render("players", True, TEXT)
    note.blit(label, label.get_rect(center=(NOTE_W // 2, 85)))

    # show which marks will be playing
    marks = MARKS[:players]
    start_x = NOTE_W // 2 - len(marks) * 31 // 2
    for i, mark in enumerate(marks):
        note.blit(icon_small[mark], (start_x + i * 31, 104))

    size = players + 1
    board_text = small_font.render(f"{size} × {size} board", True, PENCIL)
    note.blit(board_text, board_text.get_rect(center=(NOTE_W // 2, 150)))

    # rotozoom = rotate, but with smooth edges
    angle = 0 if lifted else NOTE_TILT[players]
    return pg.transform.rotozoom(note, angle, 1)


def paint_status_bar():
    screen.fill(KRAFT, (0, height, width, status_height))
    # dashed line along the top, like a "cut here" line
    for x in range(0, width, 14):
        pg.draw.line(screen, KRAFT_DARK, (x, height), (x + 7, height), 2)


def draw_menu():
    # paper first, then the cover on top of it (blit = stick one picture onto another)
    screen.blit(paper_img, (0, 0))
    screen.blit(cover_img, (42, 10))

    mouse = pg.mouse.get_pos()
    for players in (2, 3, 4):
        rect = note_rect(players)
        lifted = rect.collidepoint(mouse)
        note = make_note(players, lifted)
        centre = (rect.centerx, rect.centery - (6 if lifted else 0))
        screen.blit(note, note.get_rect(center=centre))

    hint = small_font.render("click a note, or press 2, 3 or 4", True, PENCIL)
    screen.blit(hint, hint.get_rect(center=(width // 2 + 12, 522)))

    paint_status_bar()
    question = text_font.render("Who's playing today?", True, TEXT)
    screen.blit(question, question.get_rect(center=(width // 2, height + 40)))
    esc = small_font.render("Esc to quit", True, PENCIL)
    screen.blit(esc, esc.get_rect(center=(width // 2, height + 76)))


def game_initiating_window():
    # Shows the cover and waits until someone picks how many players. Then it sets up a fresh game.
    play(menu_sound)
    choice = None
    while choice is None:
        for event in pg.event.get():
            if event.type == pg.QUIT:
                pg.quit()
                sys.exit()
            if event.type == pg.KEYDOWN:
                if event.key == pg.K_ESCAPE:
                    pg.quit()
                    sys.exit()
                if event.unicode in ("2", "3", "4"):
                    choice = int(event.unicode)
            if event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
                for players in (2, 3, 4):
                    if note_rect(players).collidepoint(event.pos):
                        choice = players

        draw_menu()
        pg.display.update()
        CLOCK.tick(fps)

    play(click_sound)
    time.sleep(0.2)     # tiny pause so the click feels like it "landed"
    setup_new_game(choice)


def setup_new_game(players):
    # Everything that depends on the number of players gets set here:
    # board size, box size, picture sizes, and a clean scoreboard.
    global number_of_players, grid_size, cell, board, XO, starter
    global winner, draw, win_cells, round_number, scores

    number_of_players = players
    grid_size = players + 1
    cell = GRID // grid_size
    scale_marks()

    board = [[None] * grid_size for _ in range(grid_size)]
    XO = "x"
    starter = "x"
    winner = None
    draw = False
    win_cells = []
    round_number = 1
    scores = {mark: 0 for mark in MARKS[:players]}
    scores["draw"] = 0
    pg.event.clear()


#  The board itself

def cell_center(row, col):
    # the little bit of coordinate geometry: which pixel is the middle of a box
    x = BOARD_X + col * cell + cell // 2
    y = BOARD_Y + row * cell + cell // 2
    return x, y


def draw_grid():
    line_width = 6 if grid_size == 3 else 5
    for i in range(1, grid_size):
        # vertical line
        x = BOARD_X + i * cell
        pg.draw.line(screen, INK, (x, BOARD_Y + 8), (x, BOARD_Y + GRID - 8), line_width)
        # horizontal line
        y = BOARD_Y + i * cell
        pg.draw.line(screen, INK, (BOARD_X + 8, y), (BOARD_X + GRID - 8, y), line_width)

        # round off the line ends so they look like pen strokes
        r = line_width // 2
        for point in ((x, BOARD_Y + 8), (x, BOARD_Y + GRID - 8), (BOARD_X + 8, y), (BOARD_X + GRID - 8, y)):
            pg.draw.circle(screen, INK, point, r)


def draw_highlighter():
    # A yellow highlighter swipe across the winning three.
    # It "grows" from the first box to the last over 0.4 seconds.
    progress = min(1, (pg.time.get_ticks() - win_time) / 400)

    (r1, c1), (r3, c3) = win_cells[0], win_cells[2]
    step_r = (r3 - r1) / 2      # how far we move per box (-1, 0 or 1)
    step_c = (c3 - c1) / 2
    x1, y1 = cell_center(r1, c1)
    x3, y3 = cell_center(r3, c3)

    # start a bit before the first box and end a bit after the last one
    extra = cell * 0.3
    sx, sy = x1 - step_c * extra, y1 - step_r * extra
    ex, ey = x3 + step_c * extra, y3 + step_r * extra
    # how far the swipe has got so far
    tip_x, tip_y = sx + (ex - sx) * progress, sy + (ey - sy) * progress

    # A thick pg.draw.line() gets slanted ends on diagonals, so we draw the
    # swipe as a 4-cornered polygon instead. (side_x, side_y) points sideways
    # from the line, half the highlighter's width long.
    length = max(1, ((ex - sx) ** 2 + (ey - sy) ** 2) ** 0.5)
    half = cell * 0.2
    side_x = -(ey - sy) / length * half
    side_y = (ex - sx) / length * half
    corners = [(sx + side_x, sy + side_y), (tip_x + side_x, tip_y + side_y),
               (tip_x - side_x, tip_y - side_y), (sx - side_x, sy - side_y)]

    # draw on a see-through layer first, then put that layer on the screen
    layer = pg.Surface((width, height), pg.SRCALPHA)
    pg.draw.polygon(layer, HIGHLIGHT, corners)
    screen.blit(layer, (0, 0))


def draw_header():
    title = title_font.render("Tic Tac Toe", True, TEXT)
    screen.blit(title, (50, 14))

    round_text = label_font.render(f"Round {round_number}", True, TEXT)
    screen.blit(round_text, round_text.get_rect(topright=(width - 26, 20)))
    mode = small_font.render(f"{number_of_players} players · {grid_size} × {grid_size} · 3 in a row wins",
                             True, PENCIL)
    screen.blit(mode, mode.get_rect(topright=(width - 26, 54)))

    # keyboard hints along the bottom of the page: key in dark ink, meaning in pencil
    hints = [("R", "new round"), ("M", "menu"), ("Esc", "quit")]
    pieces = []
    for key, meaning in hints:
        pieces.append(small_font.render(key, True, TEXT))
        pieces.append(small_font.render(" " + meaning + "       ", True, PENCIL))
    x = width // 2 - sum(p.get_width() for p in pieces) // 2 + 12
    for p in pieces:
        screen.blit(p, (x, height - 32))
        x += p.get_width()


def draw_board():
    # The whole paper is redrawn every frame (30 times a second).
    # That's what lets the preview follow the mouse around.
    screen.blit(paper_img, (0, 0))
    draw_header()
    draw_grid()

    if winner:
        draw_highlighter()       # under the marks, so the marks stay crisp

    for row in range(grid_size):
        for col in range(grid_size):
            if board[row][col] is not None:
                drawXO(row, col, board[row][col])

    # faint preview of your mark in the box under the mouse
    if winner is None and not draw:
        x, y = pg.mouse.get_pos()
        box = get_cell(x, y)
        if box is not None and board[box[0]][box[1]] is None:
            drawXO(box[0], box[1], XO, see_through=True)


def draw_status():
    # The 100px strip under the board: whose turn it is / who won, and the scores.
    paint_status_bar()

    if winner:
        message, icon = f"{NAMES[winner]} wins this round!", winner
    elif draw:
        message, icon = "It's a draw!", None
    else:
        message, icon = f"{NAMES[XO]}'s turn", XO

    text = text_font.render(message, True, TEXT)
    if icon is None:
        screen.blit(text, text.get_rect(center=(width // 2, height + 36)))
    else:
        # icon and text side by side, centred together
        total = 44 + 8 + text.get_width()
        left = width // 2 - total // 2
        screen.blit(icon_big[icon], (left, height + 14))
        screen.blit(text, text.get_rect(midleft=(left + 52, height + 36)))

    # scoreboard:  [X] 2    [O] 1    draws 0
    pieces = []
    for mark in MARKS[:number_of_players]:
        pieces.append((icon_small[mark], label_font.render(str(scores[mark]), True, TEXT)))
    pieces.append((None, label_font.render(f"draws {scores['draw']}", True, PENCIL)))

    gap = 26
    total = sum((30 + 4 if ic else 0) + t.get_width() for ic, t in pieces) + gap * (len(pieces) - 1)
    x = width // 2 - total // 2
    y = height + 76
    for ic, t in pieces:
        if ic:
            screen.blit(ic, ic.get_rect(midleft=(x, y)))
            x += 34
        screen.blit(t, t.get_rect(midleft=(x, y)))
        x += t.get_width() + gap


#  PART 3 - main algorithm: win and draw

def three_in_a_row(cells):
    # True if all three boxes have the same mark (and aren't empty)
    (r1, c1), (r2, c2), (r3, c3) = cells
    mark = board[r1][c1]
    return mark is not None and board[r2][c2] == mark and board[r3][c3] == mark


def check_win():
    # You win by getting 3 of your marks in a line: row-wise, column-wise
    # or diagonally. On a 3x3 board that's just the usual 8 lines. On 4x4
    # and 5x5 there are more places a line of three can fit, so we slide
    # along with loops instead of writing every line out by hand.
    global winner, draw, win_cells, win_time
    n = grid_size
    lines = []

    # row-wise:  (r, c) (r, c+1) (r, c+2)
    for r in range(n):
        for c in range(n - 2):
            lines.append([(r, c), (r, c + 1), (r, c + 2)])

    # column-wise:  (r, c) (r+1, c) (r+2, c)
    for r in range(n - 2):
        for c in range(n):
            lines.append([(r, c), (r + 1, c), (r + 2, c)])

    # diagonal going down-right  \
    for r in range(n - 2):
        for c in range(n - 2):
            lines.append([(r, c), (r + 1, c + 1), (r + 2, c + 2)])

    # diagonal going down-left  /
    for r in range(n - 2):
        for c in range(2, n):
            lines.append([(r, c), (r + 1, c - 1), (r + 2, c - 2)])

    for line in lines:
        if three_in_a_row(line):
            r, c = line[0]
            winner = board[r][c]
            win_cells = line
            win_time = pg.time.get_ticks()
            scores[winner] += 1
            play(win_sound)
            return

    # nobody won - if there's no empty box left, it's a draw
    if all(board[r][c] is not None for r in range(n) for c in range(n)):
        draw = True
        scores["draw"] += 1
        play(draw_sound)


#  PART 4 - user input and drawing the X / O

def drawXO(row, col, mark, see_through=False):
    # Puts the picture of a mark in the middle of box (row, col).
    # The same function draws the faint hover preview, just with the
    # see-through copy of the picture.
    image = ghost_images[mark] if see_through else mark_images[mark]
    image_rect = image.get_rect(center=cell_center(row, col))
    screen.blit(image, image_rect)


def get_cell(x, y):
    # Turns a mouse position into (row, col). None if it's off the grid.
    if not (BOARD_X <= x < BOARD_X + GRID and BOARD_Y <= y < BOARD_Y + GRID):
        return None
    col = (x - BOARD_X) // cell
    row = (y - BOARD_Y) // cell
    return row, col


def next_player(mark):
    # x -> o -> triangle -> square -> back to x (only the marks that are playing)
    playing = MARKS[:number_of_players]
    return playing[(playing.index(mark) + 1) % number_of_players]


def user_click():
    global XO
    if winner or draw:
        return              # round is over, ignore clicks until it resets

    x, y = pg.mouse.get_pos()
    box = get_cell(x, y)
    if box is None:
        return              # clicked on the title or the margin

    row, col = box
    if board[row][col] is not None:
        play(error_sound)   # that box is already taken
        return

    board[row][col] = XO
    play(click_sound)
    check_win()
    if winner is None and not draw:
        XO = next_player(XO)


#  PART 5 - resetting and the infinite game loop

def reset_game(pause=True):
    # Clears the board for the next round. The scores stay.
    global board, XO, starter, winner, draw, win_cells, round_number
    if pause:
        time.sleep(2)       # give everyone a moment to see the result

    board = [[None] * grid_size for _ in range(grid_size)]
    starter = next_player(starter)    # the next player gets to start this time
    XO = starter
    winner = None
    draw = False
    win_cells = []
    round_number += 1
    pg.event.clear()        # forget any clicks made during the pause


def round_finished():
    if draw:
        return True
    # for a win, wait until the highlighter has finished its swipe
    return winner is not None and pg.time.get_ticks() - win_time > 450


if __name__ == "__main__":
    game_initiating_window()

    while True:
        for event in pg.event.get():
            if event.type == pg.QUIT:
                pg.quit()
                sys.exit()
            elif event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
                user_click()
            elif event.type == pg.KEYDOWN:
                if event.key == pg.K_r:
                    reset_game(pause=False)
                elif event.key == pg.K_m:
                    game_initiating_window()
                elif event.key == pg.K_ESCAPE:
                    pg.quit()
                    sys.exit()

        draw_board()
        draw_status()
        pg.display.update()

        if round_finished():
            reset_game()

        CLOCK.tick(fps)
