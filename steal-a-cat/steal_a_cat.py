"""Steal a Cat - sneak up the flying platforms, grab the cats and bring them home.

Controls
    Left / Right arrows   run
    Up arrow              jump
    Down arrow            drop down through a platform
    Space                 swing your sword
    P or Esc              pause

Every cat sits on a flying platform guarded by knights. Climb the smaller
platforms to reach it, take out the guards with your sword (one hit does it -
but one hit from their swords gets you too), run into a cat to pick it up and
carry it back down to your house on the ground. You can carry a whole stack of cats,
but if you get caught they all run back to their platforms.

Spikes on the ground and on some platforms get you if you touch them, so jump
over them. You have 3 lives for the whole game. There are 100 levels, and each
one is a taller climb, with more cats and tougher guards.

When the game ends you type a name and your score joins the ranking shared by
every player.
"""
import asyncio
import json
import math
import os
import random
import sys
import threading
import urllib.request

import pygame

WEB = sys.platform == "emscripten"     # running in a browser through pygbag

W, H = 960, 600
FPS = 60
HUD_H = 56
GROUND_Y = 556         # top of the grass
LAST_LEVEL = 100
LIVES = 3

PW, PH = 28, 44        # player size
SPEED = 270
JUMP = 640             # jumps about 124 pixels high
GRAVITY = 1650
STEP_RISE = 90         # height between one platform and the next one up
PLAT_H = 18
DROP_TIME = 0.25       # how long Down lets you fall through platforms
SAFE_TIME = 1.5        # nothing can hurt you this long after coming back to life
DYING_TIME = 1.4

SWORD_TIME = 0.16      # how long your swing can hit
SWORD_COOLDOWN = 0.34
SWORD_REACH = 62       # a bit further than a guard can reach, so strike first

GUARD_W, GUARD_H = 30, 46
GUARD_SIGHT = 90       # a guard starts swinging when you get this close (centre to centre)
GUARD_REACH = 50
GUARD_SWING = 0.18
GUARD_REST = 0.5

CAT_W, CAT_H = 30, 24
HOME_X, HOME_W, HOME_H = 20, 170, 150
MAP_W = 36             # the map of the climb on the right edge of the screen
PLAY_RIGHT = W - MAP_W - 30   # platforms stay left of the map

CAT_POINTS = 100
STACK_BONUS = 50       # extra for every cat after the first one brought home together
GUARD_POINTS = 25
LEVEL_POINTS = 50      # times the level just cleared
LEVEL_BREAK = 2.4

SCORE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "steal_a_cat_scores.json")
SCORE_KEY = "steal-a-cat-scores"   # browser localStorage key used instead of the file
MAX_RANKINGS = 20
VISIBLE_RANKINGS = 5   # rows shown at once on the game-over screen; the rest scroll
RANKING_POOL = 100     # rows pulled from the database before keeping one per name
MAX_NAME_LEN = 16
NAME_KEY_DELAY = 0.8   # keys mashed while getting caught are ignored this long
# Shared online ranking (Firebase Realtime Database, the same one Alien Boom Boom uses).
# Leave the address empty to keep rankings on this device only.
LEADERBOARD_URL = "https://alien-boom-boom-default-rtdb.firebaseio.com"
LEADERBOARD_PATH = "/steal-a-cat-scores.json"
LEADERBOARD_TIMEOUT_S = 5
FUN_NAMES = [
    "Sneaky Socks", "Cat Burglar", "Whisker Thief", "Captain Purr", "Ninja Noodle",
    "Sir Meows-a-Lot", "Tuna Bandit", "Kitty Snatcher", "Fluffy Rescuer", "Midnight Paws",
]

INK = (24, 20, 46)
WHITE = (250, 248, 240)
GOLD = (255, 214, 90)
GREEN = (130, 236, 120)
RED = (240, 80, 80)
SKIN = (250, 214, 180)
CAT_COLORS = [
    (240, 150, 60), (150, 150, 160), (60, 56, 64), (245, 240, 230),
    (200, 140, 90), (250, 200, 120), (110, 90, 80), (225, 120, 40),
]


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def lerp(a, b, t):
    return a + (b - a) * clamp(t, 0, 1)


def mix(c1, c2, t):
    return tuple(int(lerp(a, b, t)) for a, b in zip(c1, c2))


def http(method, url, body=None):
    """Send one web request and return the reply text, or None if it failed."""
    if WEB:
        # in a browser, ask the page's own JavaScript to make the request
        from platform import window
        script = (
            "(function(){try{var x=new XMLHttpRequest();"
            f"x.open({json.dumps(method)},{json.dumps(url)},false);"
            f"x.send({json.dumps(body) if body is not None else 'null'});"
            "return x.status+'\\n'+x.responseText;}catch(e){return '0\\n';}})()"
        )
        status, _, text = str(window.eval(script)).partition("\n")
        return text if status == "200" else None
    try:
        data = body.encode() if body is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        with urllib.request.urlopen(request, timeout=LEADERBOARD_TIMEOUT_S) as reply:
            return reply.read().decode()
    except (OSError, ValueError):
        return None


def best_per_name(rankings):
    """One row per player, their best, so there can never be two Bobs on the board.

    Names are matched ignoring case and spacing, and rows are (score, level, name),
    so the plain tuple comparison keeps the highest score.
    """
    best = {}
    for row in rankings:
        key = " ".join(row[2].split()).lower()
        if key not in best or row > best[key]:
            best[key] = row
    return sorted(best.values(), reverse=True)


def fetch_online_rankings():
    """Top (score, level, name) rows from the shared ranking, best first, or None if it can't be reached."""
    query = f"?orderBy=%22score%22&limitToLast={RANKING_POOL}"
    try:
        rows = json.loads(http("GET", LEADERBOARD_URL + LEADERBOARD_PATH + query) or "")
    except ValueError:
        return None
    if rows is None:
        return []  # reachable, but nobody has a score yet
    if not isinstance(rows, dict):
        return None
    rankings = []
    for row in rows.values():
        if isinstance(row, dict) and isinstance(row.get("score"), int) and isinstance(row.get("level"), int):
            rankings.append((row["score"], row["level"], str(row.get("name", "?"))[:MAX_NAME_LEN]))
    return best_per_name(rankings)[:MAX_RANKINGS]


# ------------------------------------------------------------ level pieces


class Platform:
    def __init__(self, x, y, w, kind="step", amp=0, speed=0.0, phase=0.0):
        self.x = x
        self.base_y = y
        self.y = float(y)
        self.prev_y = float(y)     # where it was last frame, so you can't fall through it
        self.w = w
        self.kind = kind           # "step" or "cat"
        self.amp = amp             # flying platforms drift up and down this far
        self.speed = speed
        self.phase = phase
        self.spikes = None         # (x offset, width) of spikes on top, if any

    def move(self, t):
        self.prev_y = self.y
        if self.amp:
            self.y = self.base_y + self.amp * math.sin(t * self.speed + self.phase)

    @property
    def rect(self):
        return pygame.Rect(self.x, round(self.y), self.w, PLAT_H)

    def spike_rect(self):
        if not self.spikes:
            return None
        off, width = self.spikes
        return pygame.Rect(self.x + off, round(self.y) - 12, width, 12)


class Guard:
    def __init__(self, plat, x, facing, speed, windup):
        self.plat = plat
        self.x = float(x)
        self.facing = facing
        self.speed = speed
        self.windup = windup
        self.state = "walk"        # walk, windup, swing, rest
        self.t = 0.0
        self.alive = True
        self.step = random.random() * 6

    def rect(self):
        return pygame.Rect(round(self.x), self.plat.y - GUARD_H, GUARD_W, GUARD_H)

    def sword_rect(self):
        r = self.rect()
        x = r.right - 6 if self.facing > 0 else r.left + 6 - GUARD_REACH
        return pygame.Rect(x, r.top + 6, GUARD_REACH, 32)


class Cat:
    def __init__(self, plat, x, color):
        self.plat = plat
        self.x = x                 # spot on the platform, measured from its left edge
        self.color = color
        self.state = "sitting"     # sitting, carried, home
        self.facing = -1
        self.wiggle = random.random() * 6

    def rect(self):
        return pygame.Rect(round(self.plat.x) + self.x, self.plat.y - CAT_H, CAT_W, CAT_H)


def make_sky():
    sky = pygame.Surface((W, H))
    top, bottom = (14, 12, 48), (86, 56, 128)
    for y in range(H):
        pygame.draw.line(sky, mix(top, bottom, y / H), (0, y), (W, y))
    rng = random.Random(3)
    for _ in range(110):
        x, y = rng.randint(0, W), rng.randint(HUD_H, GROUND_Y - 120)
        shade = rng.randint(150, 255)
        sky.set_at((x, y), (shade, shade, shade))
        if rng.random() < 0.2:
            pygame.draw.circle(sky, (shade, shade, 230), (x, y), 1)
    pygame.draw.circle(sky, (255, 250, 214), (W - 150, 130), 40)
    pygame.draw.circle(sky, (236, 228, 190), (W - 162, 120), 8)
    pygame.draw.circle(sky, (236, 228, 190), (W - 138, 146), 6)
    return sky


def make_hills(color, base, tall, waves, seed):
    """A strip of hills twice the screen wide that joins up with itself when repeated."""
    width = W * 2
    surf = pygame.Surface((width, H), pygame.SRCALPHA)
    rng = random.Random(seed)
    phases = [rng.random() * 6.28 for _ in waves]
    points = [(0, H)]
    for x in range(0, width + 1, 12):
        y = base
        for (k, amount), p in zip(waves, phases):
            y -= tall * amount * (0.5 + 0.5 * math.sin(x / width * math.tau * k + p))
        points.append((x, int(y)))
    points.append((width, H))
    pygame.draw.polygon(surf, color, points)
    return surf


# ----------------------------------------------------------------- the game


class Game:
    def __init__(self, screen):
        self.screen = screen
        self.sky = make_sky()
        self.far_hills = make_hills((52, 40, 96), GROUND_Y - 40, 170, [(2, 0.6), (5, 0.4)], 1)
        self.near_hills = make_hills((34, 58, 70), GROUND_Y + 4, 110, [(3, 0.5), (7, 0.5)], 2)
        self.fonts = {}
        self.time = 0.0
        self.state = "title"           # title, play, won, name, dead
        self.scroll = 0                # first leaderboard row shown
        self.scroll_follow = True      # keep your own row in view until you scroll yourself
        self.saved = False
        self.name = ""
        self.name_fresh = False
        self.name_time = 0.0
        self.mine = None
        self.online = None
        self.scores = self.load_scores()
        self.new_game()
        self.refresh_online()

    # ---------------------------------------------------------------- set up

    def new_game(self):
        self.score = 0
        self.lives = LIVES
        self.paused = False
        self.new_best = False
        self.saved = False
        self.particles = []
        self.popups = []
        self.build_level(1)

    def build_level(self, n):
        """Lay out level n: your house on the ground, and a climb of platforms going up the screen.

        On the way up, every few rows there is a wide platform with a cat and its guards.
        """
        self.level = n
        rng = random.Random(n * 7919 + 17)
        self.plats, self.guards, self.cats, self.spikes = [], [], [], []
        self.path = []                 # the platforms of the way up, bottom to top
        n_cats = 1 + (n - 1) // 4
        guard_speed = min(150, 55 + n * 1.0)
        windup = max(0.22, 0.5 - n * 0.003)
        # rows of small platforms to climb before each cat
        climbs = [rng.randint(3, 4 + min(3, n // 12)) for _ in range(n_cats)]
        climbs[0] += 2                 # a longer climb to the first cat, so even level 1 goes up off the screen
        rows = sum(climbs) + n_cats
        if n > 1:                      # every level is taller than the one before
            extra = max(0, getattr(self, "rows", 0) + 1 - rows)
            climbs[0] += extra
            rows += extra
        self.rows = rows
        k = 0                          # which row we are on
        prev = None                    # the last platform on the way up
        for i in range(n_cats):
            for _ in range(climbs[i]):
                k += 1
                width = rng.randint(110, 150) - min(30, n // 4)
                spiky = n >= 30 and rng.random() < min(0.5, (n - 25) * 0.01)
                moving = not spiky and n >= 12 and rng.random() < min(0.6, 0.15 + n * 0.005)
                if spiky:
                    width += 70
                x = self.next_x(rng, prev, width)
                plat = self.add_step(rng, x, k, width, spiky, moving)
                self.path.append(plat)
                self.add_extra(rng, n, k, plat)
                prev = plat
            # the cat's platform and its guards
            k += 1
            n_guards = 1 if n < 10 else rng.choice((1, 2)) if n < 40 else 2 if n < 70 else rng.choice((2, 3))
            width = 250 + 90 * n_guards
            x = self.next_x(rng, prev, width)
            plat = Platform(x, GROUND_Y - STEP_RISE * k, width, "cat")
            self.plats.append(plat)
            self.path.append(plat)
            # the cat sits at the far end from where you climb up
            came_from_left = prev is None or prev.x + prev.w / 2 < x + width / 2
            cat_x = width - CAT_W - 12 if came_from_left else 12
            for g in range(n_guards):
                gx = x + 50 + (width - 130) * (g + 0.5) / n_guards
                self.guards.append(Guard(plat, gx, rng.choice((-1, 1)),
                                         guard_speed * rng.uniform(0.85, 1.15), windup))
            self.cats.append(Cat(plat, cat_x, rng.choice(CAT_COLORS)))
            prev = plat
        self.world_top = GROUND_Y - STEP_RISE * k - 170
        self.world_w = W
        # spikes on the ground to jump over
        pos = HOME_X + HOME_W + 70
        for _ in range(min(3, 1 + n // 20)):
            width = rng.randint(30, min(80, 40 + n // 2))
            if pos + width > PLAY_RIGHT:
                break
            sx = rng.randint(pos, max(pos, min(PLAY_RIGHT - width, pos + 160)))
            self.spikes.append(pygame.Rect(sx, GROUND_Y - 14, width, 14))
            pos = sx + width + 150
        self.cy = 0.0
        self.level_t = 0.0
        self.clear_t = 0.0
        self.banner_t = 2.6
        self.banner = f"LEVEL {n}"
        if n == 1:
            self.sub_banner = "Climb up, grab the cat and bring it home!"
        else:
            self.sub_banner = f"{n_cats} cats to steal" if n_cats > 1 else "1 cat to steal"
        self.respawn()

    def next_x(self, rng, prev, width):
        """Where the next platform up goes: off to one side of the last one, but close enough to jump to."""
        if prev is None:
            return rng.randint(HOME_X + HOME_W + 40, PLAY_RIGHT - width)
        centre = prev.x + prev.w / 2
        far = (prev.w + width) / 2 + 100     # leaves a gap of at most 100 pixels to jump
        shift = rng.uniform(min(70, far), far)
        side = rng.choice((-1, 1))
        lo, hi = 10 + width / 2, PLAY_RIGHT - width / 2
        if not lo <= centre + side * shift <= hi:
            side = -side
        return round(clamp(centre + side * shift, lo, hi) - width / 2)

    def add_step(self, rng, x, k, width, spiky=False, moving=False):
        if moving:
            # wait for it to come down, then hop on and ride it up
            plat = Platform(x, GROUND_Y - STEP_RISE * k, width, "step",
                            rng.randint(30, 45), rng.uniform(1.0, 1.6), rng.random() * 6.28)
        else:
            plat = Platform(x, GROUND_Y - STEP_RISE * k, width)
        if spiky:
            plat.spikes = (plat.w // 2 - 17, 34)
        self.plats.append(plat)
        return plat

    def add_extra(self, rng, n, k, beside):
        """Sometimes put a second platform in the same row, so there is more than one way up."""
        if rng.random() > 0.45:
            return
        width = rng.randint(90, 130)
        spots = []
        if beside.x - 70 - width >= 10:
            spots.append(rng.randint(10, beside.x - 70 - width))
        if beside.x + beside.w + 70 <= PLAY_RIGHT - width:
            spots.append(rng.randint(beside.x + beside.w + 70, PLAY_RIGHT - width))
        if spots:
            moving = n >= 12 and rng.random() < 0.3
            self.add_step(rng, rng.choice(spots), k, width, moving=moving)

    def respawn(self):
        self.px = float(HOME_X + HOME_W - 40)
        self.py = float(GROUND_Y - PH)
        self.vx = 0.0
        self.vy = 0.0
        self.facing = 1
        self.standing = "ground"
        for cat in getattr(self, "carrying", []):
            if cat.state == "carried":
                cat.state = "sitting"
        self.carrying = []
        self.swing_t = 0.0
        self.cool_t = 0.0
        self.drop_t = 0.0
        self.jump_buf = 0.0
        self.dying = 0.0
        self.cy = 0.0
        self.safe_t = SAFE_TIME
        self.run_t = 0.0

    # ------------------------------------------------------------- rankings

    @property
    def best(self):
        return max((row[0] for row in self.scores), default=0)

    def load_scores(self):
        """This device's top scores as (score, level, name), plus the last name used."""
        try:
            if WEB:
                from platform import window
                data = json.loads(window.localStorage.getItem(SCORE_KEY) or "[]")
            else:
                with open(SCORE_FILE) as f:
                    data = json.load(f)
            if isinstance(data, dict):
                self.name = str(data.get("name", ""))[:MAX_NAME_LEN]
                data = data["scores"]
            return [(int(row[0]), int(row[1]), str(row[2]) if len(row) > 2 else "") for row in data]
        except Exception:
            return []

    def ask_name(self):
        self.mine = None
        if not self.name:
            self.name = random.choice(FUN_NAMES)
        self.name_fresh = True
        self.name_time = self.time
        self.state = "name"

    def save_score(self):
        """Add this game to this device's top scores and to the shared ranking."""
        self.name = self.name.strip() or random.choice(FUN_NAMES)
        level = clamp(self.level, 1, 999)       # the database keeps this between 1 and 999
        self.mine = (self.score, level, self.name)
        self.new_best = self.score > self.best
        self.scores = best_per_name(self.scores + [self.mine])[:MAX_RANKINGS]
        try:
            save = json.dumps({"scores": self.scores, "name": self.name})
            if WEB:
                from platform import window
                window.localStorage.setItem(SCORE_KEY, save)
            else:
                with open(SCORE_FILE, "w") as f:
                    f.write(save)
        except Exception:
            pass       # a high score is never worth crashing over
        self.refresh_online({"name": self.name, "score": self.score, "level": level})
        self.saved = True
        self.scroll = 0
        self.scroll_follow = True
        self.state = "dead"

    def refresh_online(self, new_entry=None):
        """Upload new_entry (if any) and download the shared ranking."""
        if not LEADERBOARD_URL:
            return

        def work():
            rankings = None
            if not new_entry or http("POST", LEADERBOARD_URL + LEADERBOARD_PATH,
                                     json.dumps(new_entry)) is not None:
                rankings = fetch_online_rankings()
            self.online = rankings
            print("online ranking:", "unavailable" if rankings is None else f"{len(rankings)} scores")

        if WEB:
            work()  # browsers have no threads here; the request is quick
        else:
            threading.Thread(target=work, daemon=True).start()

    def rankings(self):
        """The shared ranking when it is available, otherwise this device's own."""
        return self.scores if self.online is None else self.online

    # ----------------------------------------------------------------- input

    def on_key(self, key, char=""):
        confirm = key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
        enter = key in (pygame.K_RETURN, pygame.K_KP_ENTER)
        if self.state == "title":
            if confirm:
                self.new_game()
                self.state = "play"
        elif self.state == "play":
            if key in (pygame.K_ESCAPE, pygame.K_p):
                self.paused = not self.paused
            elif self.paused:
                if enter:
                    self.paused = False
                    self.ask_name()
            elif key == pygame.K_UP:
                self.jump_buf = 0.12
            elif key == pygame.K_SPACE:
                self.swing()
            elif key == pygame.K_DOWN and isinstance(self.standing, Platform):
                self.drop_t = DROP_TIME
                self.standing = None
        elif self.state == "won":
            if enter and self.time - self.name_time >= NAME_KEY_DELAY:
                self.ask_name()
        elif self.state == "name":
            if self.time - self.name_time < NAME_KEY_DELAY:
                return                  # ignore whatever was still being pressed
            if enter:
                self.save_score()
            elif key == pygame.K_DOWN:
                self.name = random.choice([n for n in FUN_NAMES if n != self.name])
                self.name_fresh = True
            elif key == pygame.K_BACKSPACE:
                self.name = "" if self.name_fresh else self.name[:-1]
                self.name_fresh = False
            elif char and char.isprintable() and (char != " " or (self.name and not self.name_fresh)):
                if self.name_fresh:
                    self.name = ""
                    self.name_fresh = False
                self.name = (self.name + char)[:MAX_NAME_LEN]
        elif self.state == "dead":
            if key == pygame.K_UP:
                self.scroll_rankings(-1)
            elif key == pygame.K_DOWN:
                self.scroll_rankings(1)
            elif key == pygame.K_PAGEUP:
                self.scroll_rankings(-VISIBLE_RANKINGS)
            elif key == pygame.K_PAGEDOWN:
                self.scroll_rankings(VISIBLE_RANKINGS)
            elif confirm:
                self.new_game()
                self.state = "play"
            elif key in (pygame.K_ESCAPE, pygame.K_q):
                if WEB:                 # a browser tab can't be closed, so go back to the title
                    self.new_game()
                    self.state = "title"
                else:
                    pygame.event.post(pygame.event.Event(pygame.QUIT))

    def on_wheel(self, rows):
        self.scroll_rankings(rows)

    def scroll_rankings(self, rows):
        if self.state != "dead":
            return
        most = max(0, len(self.rankings()[:MAX_RANKINGS]) - VISIBLE_RANKINGS)
        self.scroll = clamp(self.scroll + rows, 0, most)
        self.scroll_follow = False

    def swing(self):
        if self.dying or self.clear_t or self.cool_t > 0:
            return
        self.swing_t = SWORD_TIME
        self.cool_t = SWORD_COOLDOWN

    # ---------------------------------------------------------------- update

    def player_rect(self):
        return pygame.Rect(round(self.px), round(self.py), PW, PH)

    def sword_rect(self):
        r = self.player_rect()
        x = r.right - 6 if self.facing > 0 else r.left + 6 - SWORD_REACH
        return pygame.Rect(x, r.top + 2, SWORD_REACH, 38)

    def home_rect(self):
        return pygame.Rect(HOME_X, GROUND_Y - HOME_H, HOME_W, HOME_H)

    def update(self, dt, keys):
        self.time += dt
        self.fade_effects(dt)
        if self.state != "play" or self.paused:
            return
        self.level_t += dt
        self.banner_t = max(0.0, self.banner_t - dt)
        for p in self.plats:
            p.move(self.level_t)
        self.move_guards(dt)
        if self.clear_t > 0:
            self.clear_t -= dt
            if self.clear_t <= 0:
                self.next_level()
            return
        if self.dying > 0:
            self.dying -= dt
            if self.dying <= 0:
                if self.lives > 0:
                    self.respawn()
                else:
                    self.ask_name()
            return
        self.move_player(dt, keys)
        self.fight()
        self.grab_and_deliver()
        target = self.py + PH / 2 - H * 0.55
        self.cy = lerp(self.cy, clamp(target, min(0, self.world_top - HUD_H), 0), dt * 8)

    def move_player(self, dt, keys):
        self.safe_t = max(0.0, self.safe_t - dt)
        self.swing_t = max(0.0, self.swing_t - dt)
        self.cool_t = max(0.0, self.cool_t - dt)
        self.drop_t = max(0.0, self.drop_t - dt)
        self.jump_buf = max(0.0, self.jump_buf - dt)
        # ride up and down on a flying platform
        if isinstance(self.standing, Platform):
            self.py = self.standing.rect.top - PH
        direction = (1 if keys[pygame.K_RIGHT] else 0) - (1 if keys[pygame.K_LEFT] else 0)
        self.vx = direction * SPEED
        if direction:
            self.facing = direction
            self.run_t += dt
        else:
            self.run_t = 0.0
        if (self.jump_buf > 0 or keys[pygame.K_UP]) and self.standing is not None:
            self.vy = -JUMP
            self.standing = None
            self.jump_buf = 0.0
        self.px = clamp(self.px + self.vx * dt, 0, self.world_w - PW)
        # are we still standing on something after moving sideways?
        if isinstance(self.standing, Platform):
            r = self.standing.rect
            if self.px + PW <= r.left + 2 or self.px >= r.right - 2:
                self.standing = None
        if self.standing is None:
            bottom = self.py + PH
            self.vy = min(self.vy + GRAVITY * dt, 1100)
            self.py += self.vy * dt
            if self.vy >= 0:
                if self.py + PH >= GROUND_Y:
                    self.land("ground", GROUND_Y)
                elif self.drop_t <= 0:
                    for p in self.plats:
                        r = p.rect
                        if (bottom <= round(p.prev_y) + 1 and self.py + PH >= r.top
                                and self.px + PW > r.left + 2 and self.px < r.right - 2):
                            self.land(p, r.top)
                            break
        # spikes
        if self.safe_t <= 0:
            body = self.player_rect().inflate(-8, -4)
            hit = any(body.colliderect(s.inflate(-6, -4).move(0, 2)) for s in self.spikes)
            if self.vy >= 0:            # jumping up through a platform from below is fine
                for p in self.plats:
                    s = p.spike_rect()
                    if s and body.colliderect(s.inflate(-6, -4).move(0, 2)):
                        hit = True
            if hit:
                self.get_caught("Ouch! Spikes!")

    def land(self, what, top):
        self.py = top - PH
        self.vy = 0.0
        self.standing = what

    def move_guards(self, dt):
        me = self.player_rect()
        can_see = self.state == "play" and not self.dying and not self.clear_t
        for g in self.guards:
            if not g.alive:
                continue
            can_see = can_see and not self.dying       # only one guard can get you at a time
            r = g.rect()
            close = (can_see and me.bottom > r.top + 4 and me.top < r.bottom - 4
                     and abs(me.centerx - r.centerx) < GUARD_SIGHT)
            if g.state == "walk":
                g.step += dt * g.speed / 12
                g.x += g.facing * g.speed * dt
                left, right = g.plat.x + 4, g.plat.x + g.plat.w - 4 - GUARD_W
                if g.x <= left:
                    g.x, g.facing = left, 1
                elif g.x >= right:
                    g.x, g.facing = right, -1
                if close:
                    g.facing = 1 if me.centerx > r.centerx else -1
                    g.state, g.t = "windup", g.windup
            elif g.state == "windup":
                if close:
                    g.facing = 1 if me.centerx > r.centerx else -1
                g.t -= dt
                if g.t <= 0:
                    g.state, g.t = "swing", GUARD_SWING
            elif g.state == "swing":
                if can_see and self.safe_t <= 0 and g.sword_rect().colliderect(me.inflate(-6, -2)):
                    self.get_caught("A guard got you!")
                g.t -= dt
                if g.t <= 0:
                    g.state, g.t = "rest", GUARD_REST
            else:
                g.t -= dt
                if g.t <= 0:
                    g.state = "walk"

    def fight(self):
        if self.swing_t <= 0 or self.dying:
            return
        blade = self.sword_rect()
        for g in self.guards:
            if g.alive and blade.colliderect(g.rect()):
                g.alive = False
                self.score += GUARD_POINTS
                r = g.rect()
                self.burst(r.centerx, r.centery, (200, 206, 220), 22)
                self.burst(r.centerx, r.centery, (220, 60, 70), 10)
                self.popup(r.centerx, r.top - 10, f"+{GUARD_POINTS}", WHITE)

    def grab_and_deliver(self):
        if self.dying:
            return
        me = self.player_rect()
        for cat in self.cats:
            if cat.state == "sitting" and me.colliderect(cat.rect()):
                cat.state = "carried"
                self.carrying.append(cat)
                r = cat.rect()
                self.burst(r.centerx, r.centery, (255, 170, 200), 14)
                self.popup(r.centerx, r.top - 14, "Got one!", GOLD)
        if self.carrying and me.colliderect(self.home_rect()):
            count = len(self.carrying)
            points = CAT_POINTS * count + STACK_BONUS * (count - 1)
            self.score += points
            for cat in self.carrying:
                cat.state = "home"
            self.carrying = []
            self.burst(me.centerx, me.top, GOLD, 26)
            self.popup(me.centerx, me.top - 30, f"+{points}", GOLD)
            if all(cat.state == "home" for cat in self.cats):
                self.score += LEVEL_POINTS * self.level
                self.clear_t = LEVEL_BREAK
                self.banner = "LAST LEVEL DONE!" if self.level == LAST_LEVEL else f"LEVEL {self.level} DONE!"
                self.sub_banner = f"+{LEVEL_POINTS * self.level} bonus"
                self.banner_t = LEVEL_BREAK

    def get_caught(self, why):
        self.lives -= 1
        self.dying = DYING_TIME
        self.swing_t = 0.0
        r = self.player_rect()
        self.burst(r.centerx, r.centery, (230, 70, 80), 30)
        for cat in self.carrying:
            cat.state = "sitting"          # it runs back home to its platform
        self.carrying = []
        self.banner = why
        self.sub_banner = ("Last life!" if self.lives == 1 else f"{self.lives} lives left") if self.lives else "Game over"
        self.banner_t = DYING_TIME

    def next_level(self):
        if self.level >= LAST_LEVEL:
            self.state = "won"
            self.name_time = self.time
            return
        self.build_level(self.level + 1)

    # ---------------------------------------------------------------- effects

    def burst(self, x, y, color, n):
        for _ in range(n):
            a = random.uniform(0, math.tau)
            s = random.uniform(60, 260)
            self.particles.append([x, y, math.cos(a) * s, math.sin(a) * s - 80,
                                   random.uniform(0.4, 0.9), color])

    def popup(self, x, y, msg, color):
        self.popups.append([x, y, msg, color, 1.0])

    def fade_effects(self, dt):
        for p in self.particles:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += 600 * dt
            p[4] -= dt
        self.particles = [p for p in self.particles if p[4] > 0]
        for p in self.popups:
            p[1] -= 40 * dt
            p[4] -= dt
        self.popups = [p for p in self.popups if p[4] > 0]

    # ------------------------------------------------------------------ draw

    def font(self, size):
        if size not in self.fonts:
            self.fonts[size] = pygame.font.Font(None, size)
        return self.fonts[size]

    def text(self, msg, size, color, pos, anchor="topleft", shadow=False):
        if shadow:
            surf = self.font(size).render(str(msg), True, INK)
            rect = surf.get_rect(**{anchor: pos})
            self.screen.blit(surf, rect.move(2, 3))
        surf = self.font(size).render(str(msg), True, color)
        self.screen.blit(surf, surf.get_rect(**{anchor: pos}))

    def draw(self):
        cam = round(self.cy)           # how far up the view has scrolled (it goes below 0 as you climb)
        self.screen.blit(self.sky, (0, 0))
        for hills, depth in ((self.far_hills, 0.15), (self.near_hills, 0.35)):
            y = -int(cam * depth)
            if y < H:
                self.screen.blit(hills, (0, y))
        self.draw_ground(cam)
        self.draw_home(cam)
        for p in self.plats:
            if -60 < p.y - cam < H + 40:
                self.draw_platform(p, cam)
        for cat in self.cats:
            if cat.state == "sitting":
                r = cat.rect()
                if -40 < r.y - cam < H + 40:
                    cat.facing = 1 if self.px > r.x else -1
                    self.draw_cat(r.x, r.y - cam, cat.color, cat.facing, cat.wiggle)
        for g in self.guards:
            if g.alive and -80 < g.plat.y - cam < H + 60:
                self.draw_guard(g, cam)
        if self.state in ("play", "won") and not (self.dying and int(self.dying * 10) % 2 == 0):
            if not (self.safe_t > 0 and int(self.safe_t * 12) % 2 == 1) or self.dying:
                self.draw_player(cam)
        for p in self.particles:
            pygame.draw.circle(self.screen, p[5], (int(p[0]), int(p[1] - cam)), 3 if p[4] > 0.3 else 2)
        for p in self.popups:
            self.text(p[2], 32, p[3], (p[0], round(p[1] - cam)), "center", shadow=True)
        if self.state == "play":
            self.draw_pointer(cam)
        if self.state != "title":
            self.draw_map(cam)
            self.draw_hud()
        if self.state == "play" and not self.paused and self.banner_t > 0:
            self.text(self.banner, 72, WHITE, (W // 2, HUD_H + 100), "center", shadow=True)
            self.text(self.sub_banner, 34, GOLD, (W // 2, HUD_H + 150), "center", shadow=True)
        if self.state == "title":
            self.draw_title()
        elif self.state == "won":
            self.draw_won()
        elif self.state == "name":
            self.draw_name()
        elif self.state == "dead":
            self.draw_over()
        elif self.paused:
            self.dim()
            self.text("PAUSED", 80, WHITE, (W // 2, H // 2 - 40), "center")
            self.text("P or Esc to carry on", 32, (210, 210, 220), (W // 2, H // 2 + 24), "center")
            self.text("Enter to end the game", 28, (170, 170, 190), (W // 2, H // 2 + 62), "center")

    def draw_ground(self, cam):
        g = GROUND_Y - cam
        if g >= H:
            return
        pygame.draw.rect(self.screen, (70, 46, 36), (0, g, W, H - g))
        pygame.draw.rect(self.screen, (64, 150, 72), (0, g, W, 10))
        pygame.draw.rect(self.screen, (100, 190, 96), (0, g, W, 4))
        for x in range(0, W, 40):
            pygame.draw.circle(self.screen, (90, 62, 46), (x + 12, g + 24), 4)
            pygame.draw.circle(self.screen, (56, 36, 30), (x + 30, g + 34), 3)
        for s in self.spikes:
            self.draw_spikes(s.x, s.bottom - cam, s.w, s.h)

    def draw_spikes(self, x, bottom, width, tall):
        count = max(1, width // 12)
        each = width / count
        for i in range(count):
            left = x + i * each
            tip = (left + each / 2, bottom - tall)
            pygame.draw.polygon(self.screen, (196, 200, 214), [(left, bottom), tip, (left + each, bottom)])
            pygame.draw.polygon(self.screen, (120, 124, 140), [(left + each / 2, bottom), tip, (left + each, bottom)])

    def draw_home(self, cam):
        x = HOME_X
        ground = GROUND_Y - cam
        if ground - HOME_H > H:
            return
        top = ground - HOME_H
        wall = pygame.Rect(x + 10, top + 56, HOME_W - 20, HOME_H - 56)
        pygame.draw.rect(self.screen, (236, 200, 140), wall)
        pygame.draw.rect(self.screen, (170, 120, 80), wall, 3)
        pygame.draw.polygon(self.screen, (200, 70, 70),
                            [(x - 6, top + 60), (x + HOME_W // 2, top), (x + HOME_W + 6, top + 60)])
        pygame.draw.polygon(self.screen, (150, 46, 56),
                            [(x - 6, top + 60), (x + HOME_W // 2, top), (x + HOME_W + 6, top + 60)], 3)
        # a cat-shaped window, glowing
        pygame.draw.circle(self.screen, (255, 230, 140), (x + HOME_W // 2, top + 38), 14)
        pygame.draw.polygon(self.screen, (255, 230, 140), [(x + HOME_W // 2 - 13, top + 32),
                            (x + HOME_W // 2 - 11, top + 18), (x + HOME_W // 2 - 4, top + 26)])
        pygame.draw.polygon(self.screen, (255, 230, 140), [(x + HOME_W // 2 + 13, top + 32),
                            (x + HOME_W // 2 + 11, top + 18), (x + HOME_W // 2 + 4, top + 26)])
        door = pygame.Rect(x + HOME_W - 62, ground - 58, 36, 58)
        pygame.draw.rect(self.screen, (120, 72, 40), door, border_top_left_radius=16, border_top_right_radius=16)
        pygame.draw.circle(self.screen, GOLD, (door.right - 8, door.centery + 4), 3)
        sign = pygame.Rect(x + 24, top + 72, 64, 26)
        pygame.draw.rect(self.screen, (96, 60, 36), sign, border_radius=4)
        self.text("HOME", 24, WHITE, sign.center, "center")
        # cats you have already brought home this level sit in front
        home = [c for c in self.cats if c.state == "home"]
        for i, cat in enumerate(home[:5]):
            self.draw_cat(x + 18 + i * 22, ground - CAT_H, cat.color, 1, cat.wiggle + i, small=True)
        if len(home) > 5:
            self.text(f"+{len(home) - 5}", 26, WHITE, (x + 30, top + 110), "center", shadow=True)

    def draw_platform(self, p, cam):
        r = p.rect.move(0, -cam)
        rock = (110, 86, 150) if p.amp else (98, 76, 62)
        dark = (70, 52, 104) if p.amp else (66, 50, 42)
        under = [(r.left, r.top + 8), (r.right, r.top + 8),
                 (r.right - r.w * 0.2, r.bottom + 14), (r.centerx, r.bottom + 26),
                 (r.left + r.w * 0.2, r.bottom + 14)]
        pygame.draw.polygon(self.screen, rock, under)
        pygame.draw.polygon(self.screen, dark, under, 3)
        top = pygame.Rect(r.left, r.top, r.w, 10)
        pygame.draw.rect(self.screen, (72, 170, 80) if p.kind == "step" else (90, 190, 110), top, border_radius=4)
        pygame.draw.rect(self.screen, (130, 220, 120), (r.left + 4, r.top + 1, r.w - 8, 3), border_radius=2)
        if p.amp:
            # flying platforms have glowing crystals keeping them up
            glow = 150 + int(80 * math.sin(self.time * 5 + p.phase))
            pygame.draw.circle(self.screen, (glow, 200, 255), (r.centerx, r.bottom + 12), 6)
            pygame.draw.circle(self.screen, (255, 255, 255), (r.centerx, r.bottom + 12), 2)
        if p.kind == "cat":
            # a little pennant so you can tell where the cats are kept
            pole = r.left + 14
            pygame.draw.line(self.screen, (200, 200, 210), (pole, r.top), (pole, r.top - 50), 3)
            wave = int(4 * math.sin(self.time * 4))
            pygame.draw.polygon(self.screen, (220, 60, 70),
                                [(pole, r.top - 50), (pole + 30, r.top - 43 + wave), (pole, r.top - 36)])
        s = p.spike_rect()
        if s:
            self.draw_spikes(s.x, s.bottom - cam, s.w, s.h)

    def draw_cat(self, x, y, color, facing, wiggle, small=False):
        """A sitting cat whose box starts at (x, y) and is CAT_W x CAT_H big."""
        dark = mix(color, (0, 0, 0), 0.35)
        s = 0.8 if small else 1.0
        bx, by = x + 15, y + CAT_H
        tail = math.sin(self.time * 3 + wiggle) * 5
        tx = bx - facing * 13 * s
        pygame.draw.lines(self.screen, dark, False,
                          [(tx, by - 4), (tx - facing * 7 * s, by - 10), (tx - facing * (6 * s) + tail, by - 20 * s)], 4)
        body = pygame.Rect(0, 0, 24 * s, 16 * s)
        body.midbottom = (bx, by)
        pygame.draw.ellipse(self.screen, color, body)
        hx, hy = bx + facing * 8 * s, by - 16 * s
        pygame.draw.polygon(self.screen, color, [(hx - 7 * s, hy - 3 * s), (hx - 6 * s, hy - 13 * s), (hx - 1, hy - 6 * s)])
        pygame.draw.polygon(self.screen, color, [(hx + 7 * s, hy - 3 * s), (hx + 6 * s, hy - 13 * s), (hx + 1, hy - 6 * s)])
        pygame.draw.circle(self.screen, color, (hx, hy), 8 * s)
        pygame.draw.polygon(self.screen, (255, 160, 180), [(hx - 5 * s, hy - 5 * s), (hx - 5 * s, hy - 10 * s), (hx - 2 * s, hy - 6 * s)])
        pygame.draw.polygon(self.screen, (255, 160, 180), [(hx + 5 * s, hy - 5 * s), (hx + 5 * s, hy - 10 * s), (hx + 2 * s, hy - 6 * s)])
        blink = int(self.time * 0.7 + wiggle) % 5 == 0 and (self.time * 0.7 + wiggle) % 1 < 0.12
        for ex in (-3, 3):
            ex = hx + ex * s + facing
            if blink:
                pygame.draw.line(self.screen, INK, (ex - 1, hy - 1), (ex + 1, hy - 1), 1)
            else:
                pygame.draw.circle(self.screen, (120, 220, 120), (ex, hy - 1), 2)
                pygame.draw.circle(self.screen, INK, (ex, hy - 1), 1)
        pygame.draw.circle(self.screen, (255, 140, 160), (hx + facing, hy + 3 * s), 1)

    def draw_player(self, cam):
        x, y = round(self.px), round(self.py) - cam
        f = self.facing
        cx = x + PW // 2
        # legs
        step = math.sin(self.run_t * 16) * 6 if self.standing is not None else 4
        for k in (-1, 1):
            pygame.draw.line(self.screen, INK, (cx + k * 5, y + 32), (cx + k * 5 + k * step, y + PH), 5)
        # striped shirt
        body = pygame.Rect(x + 4, y + 14, PW - 8, 20)
        pygame.draw.rect(self.screen, (34, 30, 44), body, border_radius=5)
        for sy in (y + 19, y + 26):
            pygame.draw.line(self.screen, (230, 230, 236), (body.left + 1, sy), (body.right - 2, sy), 3)
        # head with a robber's mask and a beanie
        pygame.draw.circle(self.screen, SKIN, (cx, y + 9), 9)
        pygame.draw.rect(self.screen, INK, (cx - 9, y + 5, 18, 6), border_radius=3)
        pygame.draw.circle(self.screen, WHITE, (cx + f * 3, y + 8), 2)
        pygame.draw.circle(self.screen, WHITE, (cx + f * 7, y + 8), 2)
        pygame.draw.ellipse(self.screen, (200, 50, 60), (cx - 10, y - 3, 20, 9))
        pygame.draw.circle(self.screen, WHITE, (cx - f * 6, y - 4), 3)
        # sword
        hand = (cx + f * 9, y + 26)
        if self.swing_t > 0:
            done = 1 - self.swing_t / SWORD_TIME
            angle = math.radians(-60 + 130 * done)
            tip = (hand[0] + f * math.cos(angle) * 42, hand[1] + math.sin(angle) * 42)
            arc = pygame.Rect(0, 0, 96, 84)
            arc.center = hand
            start, end = (-math.pi / 2.4, math.pi / 3.5) if f > 0 else (math.pi - math.pi / 3.5, math.pi + math.pi / 2.4)
            pygame.draw.arc(self.screen, (220, 240, 255), arc, start if f > 0 else start, end, 4)
        else:
            tip = (hand[0] + f * 22, hand[1] - 18)
        pygame.draw.line(self.screen, (220, 226, 240), hand, tip, 4)
        pygame.draw.line(self.screen, GOLD, (hand[0] - 4, hand[1] + 3), (hand[0] + 4, hand[1] - 3), 4)
        # the stack of cats on your head
        for i, cat in enumerate(self.carrying):
            sway = math.sin(self.time * 4 + i) * min(i, 6)
            self.draw_cat(cx - CAT_W // 2 + sway, y - 6 - CAT_H - i * 18, cat.color, f, cat.wiggle)

    def draw_guard(self, g, cam):
        r = g.rect().move(0, -cam)
        f = g.facing
        cx = r.centerx
        step = math.sin(g.step) * 5 if g.state == "walk" else 0
        for k in (-1, 1):
            pygame.draw.line(self.screen, (90, 94, 110), (cx + k * 6, r.top + 32), (cx + k * 6 + k * step, r.bottom), 6)
        body = pygame.Rect(r.left + 3, r.top + 16, r.w - 6, 20)
        pygame.draw.rect(self.screen, (176, 182, 198), body, border_radius=4)
        pygame.draw.rect(self.screen, (200, 46, 60), (cx - 6, body.top + 2, 12, 18))
        # helmet with a plume
        helm = pygame.Rect(cx - 10, r.top, 20, 18)
        pygame.draw.rect(self.screen, (150, 156, 172), helm, border_radius=6)
        pygame.draw.line(self.screen, INK, (cx + f * 1, r.top + 8), (cx + f * 9, r.top + 8), 3)
        pygame.draw.ellipse(self.screen, (220, 50, 70), (cx - f * 2 - 6, r.top - 8, 12, 12))
        hand = (cx + f * 12, r.top + 26)
        if g.state == "windup":
            tip = (hand[0] - f * 14, hand[1] - 40)
            if int(self.time * 12) % 2 == 0:
                self.text("!", 40, (255, 90, 80), (cx, r.top - 22), "center", shadow=True)
        elif g.state == "swing":
            tip = (hand[0] + f * 44, hand[1] - 2)
            arc = pygame.Rect(0, 0, 100, 70)
            arc.center = hand
            if f > 0:
                pygame.draw.arc(self.screen, (255, 200, 200), arc, -0.3, 1.3, 4)
            else:
                pygame.draw.arc(self.screen, (255, 200, 200), arc, math.pi - 1.3, math.pi + 0.3, 4)
        else:
            tip = (hand[0] + f * 6, hand[1] - 34)
        pygame.draw.line(self.screen, (230, 232, 240), hand, tip, 4)
        pygame.draw.line(self.screen, (90, 60, 40), (hand[0] - 5, hand[1]), (hand[0] + 5, hand[1]), 4)

    def draw_pointer(self, cam):
        """An arrow at the top or bottom of the screen pointing to the nearest cat (or home)."""
        waiting = [c for c in self.cats if c.state == "sitting"]
        if waiting:
            cat = min(waiting, key=lambda c: abs(c.rect().centery - self.py))
            gx, gy, label = cat.rect().centerx, cat.rect().centery, "cat"
        else:
            gx, gy, label = HOME_X + HOME_W // 2, GROUND_Y - HOME_H // 2, "home"
        sy = gy - cam
        if HUD_H <= sy <= H:
            return
        bob = math.sin(self.time * 6) * 4
        x = clamp(gx, 40, PLAY_RIGHT - 20)
        if sy < HUD_H:
            y = HUD_H + 26 - bob
            pts = [(x, y - 16), (x - 14, y + 6), (x + 14, y + 6)]
            label_y = y + 22
        else:
            y = H - 40 + bob
            pts = [(x, y + 16), (x - 14, y - 6), (x + 14, y - 6)]
            label_y = y - 22
        pygame.draw.polygon(self.screen, GOLD, pts)
        pygame.draw.polygon(self.screen, INK, pts, 2)
        self.text(label, 24, GOLD, (x, label_y), "center", shadow=True)

    def draw_map(self, cam):
        """A thin map of the whole climb down the right edge of the screen."""
        left, top, bottom = W - MAP_W - 8, HUD_H + 10, H - 10
        span = bottom - top
        shade = pygame.Surface((MAP_W + 8, span + 8), pygame.SRCALPHA)
        shade.fill((20, 16, 50, 170))
        self.screen.blit(shade, (left - 4, top - 4))

        def mx(wx):
            return left + int(clamp(wx / W, 0, 1) * MAP_W)

        def my(wy):
            return top + int(clamp((wy - self.world_top) / (GROUND_Y - self.world_top), 0, 1) * span)

        view = pygame.Rect(left - 3, my(cam + HUD_H), MAP_W + 6, max(4, my(cam + H) - my(cam + HUD_H)))
        pygame.draw.rect(self.screen, (110, 100, 170), view, 1, border_radius=3)
        pygame.draw.line(self.screen, (90, 160, 90), (left, bottom), (left + MAP_W, bottom), 2)
        pygame.draw.rect(self.screen, (220, 90, 90), (mx(HOME_X), bottom - 6, 7, 6))
        for p in self.plats:
            y = my(p.y)
            pygame.draw.line(self.screen, (150, 130, 190), (mx(p.x), y), (mx(p.x + p.w), y), 1)
        for c in self.cats:
            if c.state == "sitting":
                r = c.rect()
                pygame.draw.circle(self.screen, (255, 160, 60), (mx(r.centerx), my(r.bottom) - 2), 3)
        pygame.draw.circle(self.screen, WHITE, (mx(self.px + PW / 2), my(self.py + PH) - 2), 3)

    def draw_heart(self, x, y, color):
        pygame.draw.circle(self.screen, color, (x - 5, y), 6)
        pygame.draw.circle(self.screen, color, (x + 5, y), 6)
        pygame.draw.polygon(self.screen, color, [(x - 11, y + 2), (x + 11, y + 2), (x, y + 14)])

    def draw_hud(self):
        pygame.draw.rect(self.screen, (20, 16, 40), (0, 0, W, HUD_H))
        pygame.draw.line(self.screen, (80, 70, 140), (0, HUD_H - 1), (W, HUD_H - 1), 2)
        self.text(f"Level {self.level}", 34, WHITE, (14, 8))
        self.text(f"Score {self.score}", 26, GOLD, (14, 34))
        for i in range(LIVES):
            self.draw_heart(170 + i * 30, 18, (240, 70, 90) if i < self.lives else (70, 60, 90))
        home = sum(c.state == "home" for c in self.cats)
        self.text(f"Cats home {home}/{len(self.cats)}", 26, WHITE, (146, 34))
        if self.carrying:
            self.text(f"Carrying {len(self.carrying)}", 26, (255, 170, 200), (300, 10))

    def dim(self, alpha=200):
        shade = pygame.Surface((W, H))
        shade.fill((14, 10, 36))
        shade.set_alpha(alpha)
        self.screen.blit(shade, (0, 0))

    def glowing(self, msg, size, y):
        glow = 150 + int(80 * (0.5 + 0.5 * math.sin(self.time * 3)))
        self.text(msg, size, (glow, 255, glow // 2), (W // 2, y), "center")

    def draw_title(self):
        self.dim(160)
        self.text("STEAL A", 100, WHITE, (W // 2 - 60, 90), "center", shadow=True)
        self.text("CAT", 120, (255, 170, 80), (W // 2 + 190, 86), "center", shadow=True)
        for i, color in enumerate(CAT_COLORS[:6]):
            self.draw_cat(W // 2 - 105 + i * 36, 128, color, 1 if i % 2 else -1, i)
        lines = [
            ("Left / Right", "run"),
            ("Up", "jump - over spikes and up the platforms to the sky"),
            ("Down", "drop down through a platform"),
            ("Space", "swing your sword - one hit takes out a guard"),
            ("Watch out", "one hit from a guard's sword gets you too"),
            ("Run into a cat", "pick it up, then carry it to your house"),
            ("P / Esc", "pause"),
        ]
        for i, (key, what) in enumerate(lines):
            y = 178 + i * 32
            self.text(key, 30, GOLD, (W // 2 - 110, y), "topright")
            self.text(what, 28, (226, 222, 240), (W // 2 - 90, y + 2))
        self.text(f"{LIVES} lives for 100 levels - every level is a taller climb with more cats",
                  28, (255, 170, 200), (W // 2, 418), "center")
        if self.rankings():
            score, level, name = self.rankings()[0]
            self.text(f"Best so far: {score} by {name or '?'} (level {level})",
                      26, GOLD, (W // 2, 452), "center")
        self.glowing("Press SPACE to start stealing", 44, 500)

    def draw_won(self):
        self.dim(200)
        self.text("YOU STOLE EVERY CAT!", 72, GOLD, (W // 2, 160), "center", shadow=True)
        self.text("All 100 levels done. The cats love their new home.", 32, WHITE, (W // 2, 220), "center")
        for i, color in enumerate(CAT_COLORS):
            self.draw_cat(W // 2 - 150 + i * 38, 270, color, 1 if i % 2 else -1, i)
        self.text(f"Score  {self.score}", 56, WHITE, (W // 2, 360), "center")
        self.glowing("Press Enter", 40, 450)

    def draw_name(self):
        self.dim(225)
        won = self.level >= LAST_LEVEL and all(c.state == "home" for c in self.cats)
        self.text("ALL CATS STOLEN!" if won else "CAUGHT!", 64, (255, 150, 120), (W // 2, 110), "center")
        self.text(f"Score  {self.score}", 56, WHITE, (W // 2, 180), "center")
        self.text(f"You reached level {self.level}", 30, (210, 206, 236), (W // 2, 222), "center")
        self.text("Pick a nickname (not your real name):", 30, (190, 184, 230), (W // 2, 290), "center")
        box = pygame.Rect(W // 2 - 200, 314, 400, 58)
        pygame.draw.rect(self.screen, (26, 20, 60), box, border_radius=8)
        pygame.draw.rect(self.screen, GOLD, box, 2, border_radius=8)
        cursor = "|" if int(self.time * 2) % 2 == 0 else ""
        self.text(self.name + cursor, 42, GOLD if self.name_fresh else WHITE,
                  (box.x + 16, box.centery), "midleft")
        self.text("Type to change it", 26, (200, 196, 226), (W // 2, 404), "center")
        self.text("Down arrow: another silly name", 26, (200, 196, 226), (W // 2, 432), "center")
        self.text("Enter: save my score", 38, WHITE, (W // 2, 490), "center")

    def draw_over(self):
        self.dim(225)
        self.text("GAME OVER", 64, (255, 150, 120), (W // 2, 70), "center")
        self.text(f"Level {self.level}   -   {self.score} points", 34, (226, 222, 240), (W // 2, 120), "center")
        if self.new_best:
            self.text("A NEW BEST!", 34, GREEN, (W // 2, 156), "center")
        shared = self.online is not None
        self.text("Leaderboard shared with every player" if shared
                  else "Scores saved on this device", 24, (190, 184, 230), (W // 2, 190), "center")
        rows = self.rankings()[:MAX_RANKINGS]
        top = 226
        if not rows:
            self.text("No scores yet. You are the first!", 28, GOLD, (W // 2, top + 20), "center")
        most = max(0, len(rows) - VISIBLE_RANKINGS)
        if self.scroll_follow and self.mine in rows:
            # the shared ranking can arrive late, so keep re-centring on your row
            self.scroll = rows.index(self.mine) - VISIBLE_RANKINGS // 2
        self.scroll = clamp(self.scroll, 0, most)
        mine_at = rows.index(self.mine) if self.mine in rows else -1
        for i in range(self.scroll, min(len(rows), self.scroll + VISIBLE_RANKINGS)):
            score, level, name = rows[i]
            self.text(f"{i + 1}.   {name or '?'}   {score} points   (level {level})", 28,
                      GOLD if i == mine_at else (220, 216, 236),
                      (W // 2, top + (i - self.scroll) * 32), "center")
        if most:
            # a scroll bar beside the list, and a hint for how to move it
            track = pygame.Rect(W // 2 + 260, top - 12, 6, VISIBLE_RANKINGS * 32 - 4)
            pygame.draw.rect(self.screen, (50, 44, 100), track, border_radius=3)
            thumb_h = max(14, track.h * VISIBLE_RANKINGS // len(rows))
            thumb_y = track.y + (track.h - thumb_h) * self.scroll // most
            pygame.draw.rect(self.screen, GOLD, (track.x, thumb_y, track.w, thumb_h), border_radius=3)
            self.text("Up / Down or mouse wheel to scroll", 22, (170, 160, 220),
                      (W // 2, top + VISIBLE_RANKINGS * 32 - 4), "center")
        self.glowing("Press SPACE to play again", 40, 460)
        self.text("Esc to leave" if not WEB else "Esc for the title",
                  26, (190, 184, 230), (W // 2, 510), "center")


async def main():
    pygame.init()
    pygame.display.set_caption("Steal a Cat")
    screen = pygame.display.set_mode((W, H), 0 if WEB else pygame.SCALED)
    clock = pygame.time.Clock()
    game = Game(screen)
    while True:
        dt = min(clock.tick(FPS) / 1000, 1 / 30)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
            if event.type == pygame.KEYDOWN:
                game.on_key(event.key, event.unicode)
            if event.type == pygame.MOUSEWHEEL:
                game.on_wheel(-event.y)
        game.update(dt, pygame.key.get_pressed())
        game.draw()
        pygame.display.flip()
        await asyncio.sleep(0)      # hands control back to the browser each frame


if __name__ == "__main__":
    asyncio.run(main())
