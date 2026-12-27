"""Quest to Save the Galaxy - fly Nova's comet ship from planet to planet and beat the raiders with your crystal sword.

In space:
    Arrow keys            fly
    Space                 fire your lasers (hold it down to keep firing)
On a planet:
    Left / Right arrows   run
    Up arrow              jump
    Down arrow            drop down through a ledge
    Space                 swing your crystal sword
    P / Esc               pause

Every level starts with a flight through space to the next planet: dodge the
asteroids and shoot down the enemy fighters. Then you land, and every raider on
the planet has to be beaten before you can fly on. Swing your crystal sword at the
right moment and it knocks thrown swords and lightning straight back at
whoever sent them.

There are 50 levels. Level 50 is the Raider Fortress, where the Raider King waits.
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
GROUND_Y = 540         # top of the ground on a planet
LAST_LEVEL = 50        # the Raider Fortress
LIVES = 3
MAX_LIVES = 5
MAX_HEALTH = 5
EXTRA_LIFE_EVERY = 10  # planets

# Nova on foot
PW, PH = 26, 58
SPEED = 280
JUMP = 700             # about 140 pixels high
GRAVITY = 1750
DROP_TIME = 0.25
SAFE_TIME = 1.2        # nothing can hurt you this long after getting hit
DYING_TIME = 1.6
SWORD_TIME = 0.18      # how long a swing can hit
SWORD_COOLDOWN = 0.30
SWORD_REACH = 66

# Nova's comet ship
SHIP_SPEED = 340
SHOT_SPEED = 860
SHOT_COOLDOWN = 0.17
SHIP_R = 18            # how close something has to get to hit the ship

RAIDERS = {
    #             size     hp  speed  reach windup  swing rest  points
    "acolyte":  dict(w=26, h=58, hp=1, speed=95, reach=52, windup=0.45, swing=0.2, rest=0.8, points=50),
    "thrower":  dict(w=26, h=58, hp=1, speed=80, reach=0, windup=0.5, swing=0.0, rest=0.4, points=75),
    "lightning": dict(w=26, h=60, hp=2, speed=60, reach=0, windup=0.55, swing=0.0, rest=0.4, points=100),
    "brute":    dict(w=34, h=70, hp=3, speed=62, reach=72, windup=0.6, swing=0.24, rest=0.9, points=150),
    "assassin": dict(w=24, h=56, hp=2, speed=165, reach=50, windup=0.32, swing=0.18, rest=0.6, points=125),
}
KING_HP = 40

ASTEROID_POINTS = 10
FIGHTER_POINTS = 25
DEFLECT_POINTS = 10
LEVEL_POINTS = 100     # times the planet just freed
KING_POINTS = 5000
LEVEL_BREAK = 2.4

SCORE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "save_the_galaxy_scores.json")
SCORE_KEY = "quest-to-save-the-galaxy-scores"   # browser localStorage key used instead of the file
MAX_RANKINGS = 20
VISIBLE_RANKINGS = 5
RANKING_POOL = 100
MAX_NAME_LEN = 16
NAME_KEY_DELAY = 0.8

LEADERBOARD_URL = "https://alien-boom-boom-default-rtdb.firebaseio.com"
LEADERBOARD_PATH = "/quest-to-save-the-galaxy-scores.json"
LEADERBOARD_TIMEOUT_S = 5
FUN_NAMES = [
    "Space Wizard", "Laser Hero", "Robot Pal", "Moon Pilot", "Star Kid",
    "Sword Boss", "Comet Rider", "Comet Jr", "Alien Buddy", "Galaxy Ace",
]

INK = (14, 12, 30)
WHITE = (250, 248, 240)
GOLD = (255, 214, 90)
GREEN = (130, 236, 120)
RED = (240, 80, 80)
SKIN = (250, 214, 180)
HERO_BLADE = (120, 235, 225)
RAIDER_BLADE = (255, 140, 50)

PLANETS = [
    dict(name="Dustora", kind="desert", top=(242, 150, 80), bottom=(255, 222, 160),
         far=(214, 146, 82), ground=(224, 184, 116), edge=(246, 214, 150), orb=(226, 176, 100)),
    dict(name="Frostara", kind="ice", top=(150, 190, 230), bottom=(230, 242, 252),
         far=(170, 196, 226), ground=(236, 244, 252), edge=(255, 255, 255), orb=(220, 236, 250)),
    dict(name="Fernwild", kind="forest", top=(40, 80, 70), bottom=(120, 170, 120),
         far=(44, 76, 52), ground=(84, 62, 40), edge=(80, 150, 70), orb=(70, 140, 80)),
    dict(name="Murkmire", kind="swamp", top=(36, 54, 46), bottom=(96, 124, 98),
         far=(50, 66, 54), ground=(70, 76, 50), edge=(100, 120, 60), orb=(90, 120, 80)),
    dict(name="Cloudreach", kind="clouds", top=(236, 130, 110), bottom=(255, 210, 160),
         far=(255, 236, 220), ground=(180, 180, 196), edge=(230, 230, 240), orb=(250, 190, 140)),
    dict(name="Stormdeep", kind="ocean", top=(50, 66, 90), bottom=(120, 140, 160),
         far=(70, 90, 112), ground=(200, 206, 214), edge=(240, 244, 248), orb=(80, 120, 170)),
    dict(name="Emberfall", kind="lava", top=(40, 10, 16), bottom=(140, 40, 20),
         far=(30, 16, 18), ground=(46, 38, 40), edge=(90, 70, 66), orb=(200, 70, 30)),
]
FORTRESS = dict(name="the Raider Fortress", kind="station", top=(26, 28, 36), bottom=(60, 64, 76),
                  far=(80, 84, 96), ground=(110, 114, 126), edge=(170, 176, 190), orb=(150, 154, 164))


def planet_for(level):
    return FORTRESS if level >= LAST_LEVEL else PLANETS[(level - 1) % len(PLANETS)]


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
    """One row per player, their best. Rows are (score, level, name)."""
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
        return []
    if not isinstance(rows, dict):
        return None
    rankings = []
    for row in rows.values():
        if isinstance(row, dict) and isinstance(row.get("score"), int) and isinstance(row.get("level"), int):
            rankings.append((row["score"], row["level"], str(row.get("name", "?"))[:MAX_NAME_LEN]))
    return best_per_name(rankings)[:MAX_RANKINGS]


# ------------------------------------------------------------ backdrops

def make_gradient(top, bottom):
    surf = pygame.Surface((W, H))
    for y in range(H):
        pygame.draw.line(surf, mix(top, bottom, y / (H - 1)), (0, y), (W, y))
    return surf


FAR_W = W * 2


def make_backdrop(planet):
    """The sky (fixed) and a far layer that scrolls slowly behind the ground."""
    sky = make_gradient(planet["top"], planet["bottom"])
    far = pygame.Surface((FAR_W, H), pygame.SRCALPHA)
    rng = random.Random(planet["name"])
    kind = planet["kind"]
    c = planet["far"]
    if kind == "desert":
        pygame.draw.circle(sky, (255, 240, 200), (740, 150), 46)
        pygame.draw.ellipse(sky, (255, 190, 120), (660, 136, 160, 28), 5)      # a planet with a ring
        for i in range(8):
            x = i * FAR_W // 8
            pygame.draw.ellipse(far, c, (x - 80, GROUND_Y - 90 - rng.randint(0, 60), 420, 260))
    elif kind == "ice":
        for i in range(10):
            x = i * FAR_W // 10 + rng.randint(-30, 30)
            top = GROUND_Y - 220 - rng.randint(0, 120)
            pygame.draw.polygon(far, c, [(x - 140, GROUND_Y), (x, top), (x + 140, GROUND_Y)])
            pygame.draw.polygon(far, (250, 252, 255), [(x - 40, top + 58), (x, top), (x + 40, top + 58)])
    elif kind == "forest":
        for i in range(16):
            x = i * FAR_W // 16 + rng.randint(-20, 20)
            w = rng.randint(30, 56)
            pygame.draw.rect(far, (60, 44, 34), (x, 0, w, GROUND_Y))
            pygame.draw.rect(far, (78, 58, 42), (x + 6, 0, 8, GROUND_Y))
        for i in range(30):
            pygame.draw.circle(far, (34, 70, 44), (rng.randint(0, FAR_W), rng.randint(0, 130)), rng.randint(50, 90))
    elif kind == "swamp":
        for i in range(9):
            x = i * FAR_W // 9 + rng.randint(-30, 30)
            pygame.draw.line(far, c, (x, GROUND_Y), (x + rng.randint(-40, 40), GROUND_Y - 240), 16)
            for _ in range(4):
                ax = x + rng.randint(-30, 30)
                ay = GROUND_Y - rng.randint(120, 240)
                pygame.draw.line(far, c, (ax, ay), (ax + rng.randint(-70, 70), ay - rng.randint(20, 60)), 6)
            pygame.draw.circle(far, (60, 84, 60), (x, GROUND_Y - 260), 70)
        fog = pygame.Surface((FAR_W, 120), pygame.SRCALPHA)
        fog.fill((200, 220, 200, 50))
        far.blit(fog, (0, GROUND_Y - 120))
    elif kind == "clouds":
        for i in range(24):
            x, y = rng.randint(0, FAR_W), rng.randint(140, GROUND_Y)
            for j in range(4):
                pygame.draw.circle(far, c, (x + j * 34, y - (j % 2) * 16), rng.randint(30, 46))
        for i in range(3):
            x = 300 + i * 640
            # floating islands with trees on
            pygame.draw.polygon(far, (170, 120, 110), [(x - 120, 250), (x + 120, 250), (x + 50, 320), (x - 30, 340)])
            pygame.draw.rect(far, (130, 180, 110), (x - 124, 240, 248, 16), border_radius=8)
            for k in (-70, 0, 60):
                pygame.draw.polygon(far, (100, 160, 100), [(x + k - 20, 242), (x + k, 180), (x + k + 20, 242)])
    elif kind == "ocean":
        pygame.draw.rect(far, (40, 60, 84), (0, GROUND_Y - 60, FAR_W, 200))
        for i in range(5):
            x = 160 + i * 380
            # tall sea rocks
            pygame.draw.polygon(far, c, [(x - 60, GROUND_Y - 56), (x - 30, GROUND_Y - 190), (x + 10, GROUND_Y - 220),
                                         (x + 60, GROUND_Y - 56)])
        for i in range(140):
            x, y = rng.randint(0, FAR_W), rng.randint(0, H)
            pygame.draw.line(far, (170, 190, 220, 90), (x, y), (x - 6, y + 18), 1)
    elif kind == "lava":
        for i in range(6):
            x = i * FAR_W // 6 + rng.randint(-40, 40)
            top = GROUND_Y - 230 - rng.randint(0, 90)
            pygame.draw.polygon(far, c, [(x - 180, GROUND_Y), (x - 26, top), (x + 26, top), (x + 180, GROUND_Y)])
            pygame.draw.polygon(far, (255, 110, 30), [(x - 22, top), (x + 22, top), (x + 6, top + 120), (x - 10, top + 90)])
    elif kind == "station":
        far.fill((*c, 255))
        for x in range(0, FAR_W, 120):
            pygame.draw.line(far, (60, 64, 74), (x, 0), (x, H), 3)
        for y in range(HUD_H + 30, GROUND_Y, 90):
            pygame.draw.line(far, (60, 64, 74), (0, y), (FAR_W, y), 3)
        for x in range(60, FAR_W, 240):
            for y in range(130, GROUND_Y - 60, 180):
                pygame.draw.rect(far, (40, 44, 52), (x - 36, y - 20, 72, 40), border_radius=6)
                for k in range(3):
                    pygame.draw.circle(far, (255, 80, 70) if (x // 240 + k) % 3 else (90, 200, 255),
                                       (x - 20 + k * 20, y), 5)
        pygame.draw.rect(far, (26, 28, 34), (0, GROUND_Y - 140, FAR_W, 16))
    # haze: far-away things fade into the sky near the ground
    haze = pygame.Surface((FAR_W, 200), pygame.SRCALPHA)
    for y in range(200):
        pygame.draw.line(haze, (*planet["bottom"], int(y * 0.55)), (0, y), (FAR_W, y))
    if kind != "station":
        far.blit(haze, (0, GROUND_Y - 200))
    return sky, far, make_near(planet)


NEAR_H = 260


def make_near(planet):
    """Scenery between the far hills and the ground. It scrolls faster than the hills."""
    p = Pen(FAR_W, NEAR_H, 2, FAR_W / 2, NEAR_H / 2)
    rng = random.Random(planet["name"] + "near")
    kind = planet["kind"]
    base = mix(planet["far"], INK, 0.3)
    lit, dark = mix(base, planet["bottom"], 0.35), mix(base, INK, 0.35)
    floor = NEAR_H
    for i in range(12):
        x = 80 + i * (FAR_W - 160) / 11 + rng.uniform(-40, 40)
        s = rng.uniform(0.7, 1.25)
        if kind == "desert" and i % 2:
            green, pale = (98, 128, 74), (136, 164, 92)
            p.line(green, (x, floor), (x, floor - 110 * s), 18 * s)
            for d, y in ((-1, 50), (1, 68)):
                p.line(green, (x, floor - y * s), (x + 30 * d * s, floor - y * s), 12 * s)
                p.line(green, (x + 30 * d * s, floor - y * s), (x + 30 * d * s, floor - (y + 30) * s), 12 * s)
            p.line(pale, (x - 4 * s, floor), (x - 4 * s, floor - 108 * s), 3)
        elif kind in ("desert", "ocean"):
            p.polygon(base, [(x - 70 * s, floor), (x - 46 * s, floor - 60 * s), (x, floor - 84 * s), (x + 50 * s, floor - 48 * s), (x + 76 * s, floor)])
            p.polygon(lit, [(x - 46 * s, floor - 60 * s), (x, floor - 84 * s), (x + 8 * s, floor - 60 * s), (x - 24 * s, floor - 30 * s)])
            p.polygon(dark, [(x + 50 * s, floor - 48 * s), (x + 76 * s, floor), (x + 20 * s, floor)])
        elif kind == "ice":
            for dx, h, w in ((-34, 90, 20), (0, 160, 28), (34, 70, 18)):
                cx, top = x + dx * s, floor - h * s
                p.polygon((150, 196, 232), [(cx - w * s, floor), (cx - w * 0.6 * s, top + 26 * s), (cx, top), (cx + w * 0.6 * s, top + 26 * s), (cx + w * s, floor)])
                p.polygon((214, 238, 255), [(cx - w * s, floor), (cx - w * 0.6 * s, top + 26 * s), (cx, top), (cx - 2, floor)])
        elif kind == "forest":
            for k in range(7):
                a = -math.pi * (0.14 + k * 0.12)
                tip = (x + math.cos(a) * 88 * s, floor + math.sin(a) * 96 * s)
                side = (x + math.cos(a + 0.16) * 50 * s, floor + math.sin(a + 0.16) * 62 * s)
                p.polygon((44, 104, 58) if k % 2 else (66, 138, 72), [(x - 5, floor), tip, side, (x + 5, floor)])
        elif kind == "swamp":
            h = 100 * s
            p.polygon((150, 150, 120), [(x - 9 * s, floor), (x - 6 * s, floor - h), (x + 6 * s, floor - h), (x + 9 * s, floor)])
            p.polygon((128, 78, 122), [(x + math.cos(math.pi + k * math.pi / 10) * 48 * s, floor - h + math.sin(math.pi + k * math.pi / 10) * 40 * s) for k in range(11)])
            for dx, dy, r in ((-22, 12, 6), (4, 26, 8), (26, 10, 5)):
                p.circle((208, 214, 150), (x + dx * s, floor - h - dy * s), r * s)
        elif kind == "clouds":
            for k in range(5):
                p.circle(mix((255, 236, 222), (236, 170, 150), k % 2 * 0.4), (x + (k - 2) * 34 * s, floor - 6 - (k % 2) * 18 * s), 34 * s)
        elif kind == "lava":
            h = rng.uniform(80, 170) * s
            p.polygon((44, 26, 32), [(x - 44 * s, floor), (x - 12 * s, floor - h), (x + 8 * s, floor - h * 0.9), (x + 46 * s, floor)])
            p.polygon((78, 40, 40), [(x - 44 * s, floor), (x - 12 * s, floor - h), (x - 6 * s, floor)])
            p.line((255, 120, 40), (x + 2 * s, floor - h * 0.7), (x + 10 * s, floor - h * 0.35), 3)
            p.line((255, 120, 40), (x + 10 * s, floor - h * 0.35), (x + 2 * s, floor), 3)
        elif kind == "station" and i % 2:
            p.rect((58, 50, 84), (x - 26, 0, 52, NEAR_H))
            p.rect((92, 80, 128), (x - 26, 0, 8, NEAR_H))
            for y in range(24, NEAR_H, 54):
                p.rect((38, 32, 58), (x - 32, y, 64, 12), 3)
                p.rect((120, 255, 190) if (y // 54 + i) % 3 else (255, 170, 70), (x - 6, y + 20, 12, 20), 4)
    return p.done(False)


# ------------------------------------------------------------ smooth art
#
# Ships, planets and people are drawn big and then shrunk, which rounds off the jagged edges.

class Pen:
    """Draws on a canvas `zoom` times too big. (ox, oy) is the spot that lands in its middle."""

    def __init__(self, w, h, zoom, ox=0, oy=0):
        self.size, self.zoom = (w, h), zoom
        self.surf = pygame.Surface((w * zoom, h * zoom), pygame.SRCALPHA)
        self.stack = []
        self.shades = {}
        self.aim(ox, oy)

    def aim(self, ox, oy):
        self.dx, self.dy = self.size[0] / 2 - ox, self.size[1] / 2 - oy

    def at(self, p):
        return ((p[0] + self.dx) * self.zoom, (p[1] + self.dy) * self.zoom)

    def box(self, r):
        x, y = self.at(r[:2])
        return pygame.Rect(round(x), round(y), round(r[2] * self.zoom), round(r[3] * self.zoom))

    def polygon(self, color, pts, width=0):
        pygame.draw.polygon(self.surf, color, [self.at(p) for p in pts], round(width * self.zoom))

    def mirror(self, color, pts):
        """The same shape above and below the middle line."""
        self.polygon(color, pts)
        self.polygon(color, [(x, -y) for x, y in pts])

    def circle(self, color, p, r, width=0):
        pygame.draw.circle(self.surf, color, self.at(p), r * self.zoom, round(width * self.zoom))

    def line(self, color, a, b, width=1):
        a, b = self.at(a), self.at(b)
        w = width * self.zoom
        pygame.draw.line(self.surf, color, a, b, max(1, round(w)))
        if width >= 3:
            pygame.draw.circle(self.surf, color, a, w / 2)
            pygame.draw.circle(self.surf, color, b, w / 2)

    def rect(self, color, r, radius=0):
        pygame.draw.rect(self.surf, color, self.box(r), border_radius=round(radius * self.zoom))

    def ellipse(self, color, r, width=0):
        pygame.draw.ellipse(self.surf, color, self.box(r), round(width * self.zoom))

    def arc(self, color, r, a1, a2, width=1):
        pygame.draw.arc(self.surf, color, self.box(r), a1, a2, round(width * self.zoom))

    # ---- shaded parts: a shadow underneath and a shine on top, so things look round

    def part(self, color, r, radius=0):
        """A rounded block."""
        x, y, w, h = r
        self.rect(mix(color, INK, 0.38), r, radius)
        self.rect(color, (x, y, w, h - min(3, h * 0.22)), radius)
        self.rect(mix(color, WHITE, 0.45), (x + w * 0.18, y + 1.1, w * 0.42, min(2.4, h * 0.18)), 1)

    def ball(self, color, c, r):
        """A ball, lit from the top left."""
        self.circle(mix(color, INK, 0.38), c, r)
        self.circle(color, (c[0] - r * 0.08, c[1] - r * 0.12), r * 0.86)
        self.circle(mix(color, WHITE, 0.5), (c[0] - r * 0.34, c[1] - r * 0.4), r * 0.27)

    def limb(self, color, a, b, width):
        """An arm or a leg: a dark edge with a lighter middle."""
        self.line(mix(color, INK, 0.32), a, b, width)
        lift = width * 0.16
        self.line(color, (a[0], a[1] - lift), (b[0], b[1] - lift), width * 0.6)

    def star(self, color, c, r, inner=0.42, turn=-math.pi / 2):
        self.polygon(color, [(c[0] + math.cos(turn + k * math.pi / 5) * r * (1 if k % 2 == 0 else inner),
                              c[1] + math.sin(turn + k * math.pi / 5) * r * (1 if k % 2 == 0 else inner)) for k in range(10)])

    # ---- layers: draw a piece on its own, then shade it like metal or glass

    def begin(self):
        self.stack.append(self.surf)
        self.surf = pygame.Surface(self.surf.get_size(), pygame.SRCALPHA)

    def end(self, y0, y1, stops):
        """Shade the piece from y0 (first stop) to y1 (last stop) and put it on the canvas."""
        layer, self.surf = self.surf, self.stack.pop()
        w, h = layer.get_size()
        top, bottom = round(self.at((0, y0))[1]), round(self.at((0, y1))[1])
        strip = pygame.Surface((1, len(stops)))
        for i, v in enumerate(stops):
            strip.set_at((0, i), (v, v, v))
        grad = pygame.Surface((w, h))
        grad.fill((stops[0],) * 3)
        grad.fill((stops[-1],) * 3, (0, bottom, w, h))
        grad.blit(pygame.transform.smoothscale(strip, (w, max(2, bottom - top))), (0, top))
        layer.blit(grad, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        self.surf.blit(layer, (0, 0))

    def shade(self, top=255, bottom=150):
        """Light from above: everything gets darker towards the bottom."""
        if (top, bottom) not in self.shades:
            strip = pygame.Surface((1, 2))
            strip.set_at((0, 0), (top,) * 3)
            strip.set_at((0, 1), (bottom,) * 3)
            self.shades[top, bottom] = pygame.transform.smoothscale(strip, self.surf.get_size())
        self.surf.blit(self.shades[top, bottom], (0, 0), special_flags=pygame.BLEND_RGB_MULT)

    def done(self, outline=True):
        art = pygame.transform.smoothscale(self.surf, self.size)
        if not outline:
            return art
        edge = art.copy()
        edge.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MULT)
        edge.fill((*INK, 0), special_flags=pygame.BLEND_RGBA_ADD)
        out = pygame.Surface(self.size, pygame.SRCALPHA)
        for d in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            out.blit(edge, d)
        out.blit(art, (0, 0))
        return out


def make_glow(r, color):
    """A soft round light, to be added on top of the picture."""
    surf = pygame.Surface((r * 2, r * 2))
    for k in range(r, 0, -1):
        pygame.draw.circle(surf, mix((0, 0, 0), color, (1 - k / r) ** 2), (r, r), k)
    return surf


def make_ship():
    """Nova's comet ship, seen from above and pointing right."""
    p = Pen(116, 84, 5)
    pearl, steel, gun = (236, 240, 248), (150, 162, 186), (66, 72, 98)
    teal, deep = (40, 186, 176), (16, 100, 114)
    orange, flame = (255, 124, 48), (255, 196, 96)
    round_lit = [120, 200, 255, 236, 190, 120]          # metal that is round across
    # engines with their nozzles, under everything else
    for d in (-1, 1):
        p.part(gun, (-46, 9 * d - 6, 28, 12), 5)
        p.rect((36, 40, 60), (-49, 9 * d - 5, 6, 10), 2)
        p.ellipse(flame, (-49.5, 9 * d - 3.4, 3, 6.8))
        p.line(steel, (-41, 9 * d - 5), (-41, 9 * d + 5), 0.7)
    # swept wings: teal panels, orange tips, panel lines
    p.begin()
    p.mirror(deep, [(18, 6), (0, 21), (-22, 38), (-42, 42), (-31, 24), (-31, 6)])
    p.mirror(teal, [(16, 6), (-1, 19.5), (-22, 35.5), (-30, 36.6), (-23, 21), (-23, 6)])
    p.mirror(orange, [(-14, 29), (-22, 38), (-44, 42.4), (-34, 30.4)])
    p.mirror(flame, [(-14, 29), (-22, 38), (-28, 38.6), (-19.5, 29.4)])
    for d in (-1, 1):
        p.line((150, 240, 228), (15, 6.5 * d), (-12, 28.5 * d), 1)
        p.line(deep, (4, 12 * d), (-22, 13 * d), 0.7)
        p.line(deep, (-6, 20 * d), (-20, 20.5 * d), 0.7)
        p.line(deep, (-18, 7 * d), (-18, 28 * d), 0.6)
    p.end(-42, 42, [255, 230, 175])
    for d in (-1, 1):
        # missiles hanging under the wings
        p.part(pearl, (-16, 25 * d - 2.2, 15, 4.4), 2)
        p.polygon(orange, [(-1, 25 * d - 2.2), (4, 25 * d), (-1, 25 * d + 2.2)])
        p.polygon(steel, [(-13, 25 * d + 2), (-18, 25 * d + 4.6), (-16, 25 * d + 2)])
        # laser guns on the wing roots
        p.part(gun, (-12, 13 * d - 2.6, 24, 5.2), 2)
        p.rect((196, 208, 224), (8, 13 * d - 1.4, 14, 2.8), 1)
        p.circle((150, 255, 170), (22.5, 13 * d), 1.7)
        # little tail fins
        p.polygon(steel, [(-24, 3 * d), (-38, 15 * d), (-43, 15.5 * d), (-35, 3 * d)])
        p.line(pearl, (-26, 3.6 * d), (-38, 14 * d), 0.8)
    # canards by the nose
    p.mirror((216, 170, 60), [(33, 4), (21, 15.5), (13, 16.5), (18, 4)])
    p.mirror(GOLD, [(33, 4), (21, 14), (17, 14.5), (21, 4)])
    # the body: pearl-white metal, rounded, with a teal racing stripe on each side
    p.begin()
    p.mirror(pearl, [(57, 0), (45, 4.6), (24, 9.8), (-12, 11.2), (-37, 8.6), (-43, 0)])
    p.mirror(teal, [(32, 6.6), (-12, 9.4), (-36, 7.2), (-37, 5.2), (-12, 7.2), (32, 4.9)])
    p.mirror(teal, [(57, 0), (47, 3.8), (41, 4.8), (43, 0)])
    p.end(-11.2, 11.2, round_lit)
    p.mirror((248, 240, 210), [(57, 0), (49, 2.2), (46, 1.2)])
    for x in (36, 0, -24):
        p.line(steel, (x, -8), (x, 8), 0.5)
    # air intakes beside the cockpit
    p.mirror((30, 34, 56), [(15, 9.2), (3, 10.6), (2, 8.2), (13, 7.6)])
    # glass cockpit with Nova's helmet inside
    p.ellipse((30, 40, 66), (2, -7, 31, 14))
    p.begin()
    p.ellipse((84, 170, 240), (4, -5.6, 27, 11.2))
    p.end(-5.6, 5.6, [255, 200, 120, 90])
    p.circle((236, 240, 248), (12, 0.4), 3.6)
    p.ellipse((40, 170, 160), (13.6, -1.8, 3, 4.2))
    p.polygon((200, 240, 255), [(9, -4.4), (22, -4.6), (28, -2.6), (16, -2.6)])
    p.circle(WHITE, (25, -3.4), 1)
    p.line(steel, (19, -5.4), (19, 5.4), 0.8)
    # Nova's gold star on the back
    p.star((176, 130, 40), (-17, 0.4), 6)
    p.star(GOLD, (-17, 0), 5.6)
    p.shade(255, 200)
    return p.done()


def make_fighter(heavy):
    """A raider fighter, like a space hornet with see-through wings and claws, pointing left."""
    p = Pen(100, 88, 5)
    if heavy:
        shell, dark, lit, eye = (184, 46, 66), (86, 18, 44), (255, 136, 112), (255, 214, 70)
        band = (255, 186, 70)
    else:
        shell, dark, lit, eye = (128, 62, 184), (54, 24, 92), (212, 150, 255), (140, 255, 120)
        band = (90, 230, 150)
    round_lit = [110, 205, 255, 225, 120]
    # four see-through wings with veins
    for d in (-1, 1):
        fore = [(0, 6 * d), (12, 24 * d), (28, 38 * d), (39, 35 * d), (32, 20 * d), (14, 7 * d)]
        hind = [(10, 6 * d), (22, 17 * d), (38, 23 * d), (42, 18 * d), (26, 7 * d)]
        for wing in (hind, fore):
            p.polygon((*lit, 96), wing)
            p.polygon((*dark, 220), wing, 0.9)
        for a, b in (((2, 7 * d), (32, 35 * d)), ((8, 9 * d), (36, 27 * d)), ((14, 8 * d), (39, 19 * d)), ((20, 18 * d), (24, 28 * d))):
            p.line((*mix(lit, WHITE, 0.3), 170), a, b, 0.7)
    # the striped tail, with a stinger engine at its end
    p.polygon(dark, [(42, -4.5), (52, 0), (42, 4.5)])
    p.rect((46, 40, 66), (46, -3, 5, 6), 1)
    p.begin()
    p.ellipse(shell, (4, -11, 42, 22))
    for x in (16, 25, 34):
        p.arc(band, (x - 14, -11, 14, 22), -math.pi / 2, math.pi / 2, 2.4)
    p.end(-11, 11, round_lit)
    # claws curling forwards
    p.begin()
    p.mirror(dark, [(-12, 8), (-22, 20), (-38, 22), (-50, 13), (-40, 14), (-28, 15), (-18, 6)])
    p.mirror(shell, [(-14, 9), (-23, 18), (-37, 19.6), (-44, 15), (-36, 15.6), (-26, 14.2), (-18, 8)])
    p.end(-22, 22, [255, 220, 150, 220, 255])
    for d in (-1, 1):
        p.polygon((240, 232, 214), [(-44, 15 * d), (-51, 9.5 * d), (-42, 12.5 * d)])
        p.line(lit, (-16, 9.5 * d), (-36, 18.4 * d), 1)
        # laser guns
        p.part((60, 54, 84), (-34, 9 * d - 2, 14, 4), 2)
        p.circle(eye, (-34.5, 9 * d), 1.6)
    if heavy:
        # horns and extra armour
        p.mirror((236, 220, 196), [(-16, 10), (-30, 28), (-20, 14)])
        p.mirror((236, 220, 196), [(-4, 12), (-6, 30), (2, 13)])
    # the head and body, like a beetle's shell
    p.begin()
    p.ellipse(dark, (-30, -14.5, 40, 29))
    p.ellipse(shell, (-28.6, -13, 37, 26))
    p.line(dark, (-4, -13), (-4, 13), 1.2)
    p.polygon(mix(shell, WHITE, 0.35), [(-22, -10.4), (4, -11), (7, -8.6), (-16, -8.2)])
    p.end(-14.5, 14.5, round_lit)
    p.circle(band, (2, -6), 1.6)
    p.circle(band, (2, 6), 1.6)
    # one big glowing eye for a cockpit
    p.circle(dark, (-16, 0), 9.6)
    p.circle(mix(eye, INK, 0.4), (-16.5, 0), 8)
    p.circle(eye, (-17.4, -0.6), 6.2)
    p.circle(mix(eye, WHITE, 0.5), (-18.4, -1.6), 3.4)
    p.ellipse(INK, (-19.8, -5, 3.6, 9.6))
    p.circle(WHITE, (-14.6, -3.4), 1.6)
    p.shade(255, 190)
    return p.done()


def make_rock(pts, r):
    """One asteroid with lumps, craters and a lit side."""
    size = int(r * 2.4) + 4
    p = Pen(size, size, 3)
    p.polygon((74, 62, 66), pts)
    p.polygon((124, 106, 98), [(x * 0.9 - r * 0.06, y * 0.9 - r * 0.07) for x, y in pts])
    p.polygon((158, 138, 122), [(x * 0.62 - r * 0.16, y * 0.6 - r * 0.2) for x, y in pts])
    for _ in range(3 + r // 12):
        a, d, c = random.uniform(0, math.tau), random.uniform(0, 0.55) * r, random.uniform(0.1, 0.2) * r
        x, y = math.cos(a) * d, math.sin(a) * d
        p.circle((176, 156, 138), (x + c * 0.25, y + c * 0.3), c)
        p.circle((84, 70, 72), (x, y), c)
    return p.done()


ORB = 440


def make_orb(planet):
    """The planet you are flying to, as a round shaded ball with weather on it."""
    z, kind, base = ORB, planet["kind"], planet["orb"]
    rng = random.Random(planet["name"])
    if kind == "station":
        # the Raider Fortress: a spiky dark crystal with lit windows
        p = Pen(z, z, 2)
        for ring, size, color in ((8, 1.0, (70, 44, 108)), (8, 0.84, (108, 70, 156))):
            for k in range(ring):
                a = k * math.tau / ring + (0.39 if size < 1 else 0)
                tip, side = (math.cos(a) * 214 * size, math.sin(a) * 214 * size), 0.24
                left = (math.cos(a - side) * 120, math.sin(a - side) * 120)
                right = (math.cos(a + side) * 120, math.sin(a + side) * 120)
                p.polygon(mix(color, INK, 0.4), [left, tip, right])
                p.polygon(color, [left, tip, (math.cos(a) * 120, math.sin(a) * 120)])
        for r, color in ((146, (40, 26, 66)), (138, (72, 50, 108)), (104, (52, 34, 82)), (98, (88, 62, 130)), (50, (36, 22, 60))):
            p.polygon(color, [(math.cos(k * math.tau / 8 + 0.39) * r, math.sin(k * math.tau / 8 + 0.39) * r) for k in range(8)])
        for ring, r in ((16, 120), (10, 74)):
            for k in range(ring):
                a = k * math.tau / ring + 0.2
                if rng.random() < 0.8:
                    p.rect((255, 198, 96), (math.cos(a) * r - 4, math.sin(a) * r - 6, 8, 12), 2)
        p.circle((120, 255, 190), (0, 0), 34)
        p.circle((220, 255, 240), (-6, -8), 18)
        p.shade(255, 120)
        return p.done(False)
    p = Pen(z, z, 2)
    R = z / 2 - 14
    p.circle(base, (0, 0), R)
    light, dark = mix(base, WHITE, 0.4), mix(base, INK, 0.35)
    if kind in ("desert", "clouds", "ocean"):
        for k in range(11):                         # bands of cloud
            y, h = -R + k * R / 5 + rng.uniform(-8, 8), rng.uniform(8, 26)
            p.ellipse(rng.choice((light, dark, mix(base, light, 0.5))), (-R * 1.3, y, R * 2.6, h))
    if kind == "ocean":
        p.ellipse(WHITE, (30, -20, 90, 34))         # a big storm
        p.ellipse(base, (48, -12, 54, 18))
    if kind in ("forest", "swamp", "ice"):
        land = {"forest": (110, 180, 90), "swamp": (120, 130, 70), "ice": (250, 253, 255)}[kind]
        for _ in range(9):
            x, y = rng.uniform(-R, R), rng.uniform(-R, R)
            for _ in range(7):
                p.circle(land, (x + rng.uniform(-40, 40), y + rng.uniform(-24, 24)), rng.uniform(12, 30))
        for _ in range(10):
            p.ellipse(mix(base, WHITE, 0.6), (rng.uniform(-R, R * 0.6), rng.uniform(-R, R), rng.uniform(50, 130), 9))
    if kind == "lava":
        p.circle(mix(base, INK, 0.65), (0, 0), R)
        for _ in range(16):
            x, y = rng.uniform(-R, R), rng.uniform(-R, R)
            for _ in range(5):
                x2, y2 = x + rng.uniform(-50, 50), y + rng.uniform(-40, 40)
                p.line((255, 90, 30), (x, y), (x2, y2), 6)
                p.line((255, 200, 80), (x, y), (x2, y2), 2)
                x, y = x2, y2
    if kind in ("desert", "ice"):
        for _ in range(9):
            x, y, c = rng.uniform(-R, R) * 0.8, rng.uniform(-R, R) * 0.8, rng.uniform(8, 24)
            p.circle(light, (x + 2, y + 3), c)
            p.circle(mix(base, INK, 0.2), (x, y), c)
    # night side, then cut everything to a circle
    night = pygame.Surface((z, z))
    night.fill((46, 44, 82))
    for k in range(40):
        c = int(60 + 195 * (k / 39) ** 0.7)
        pygame.draw.circle(night, (c, c, min(255, c + 12)), (int(z * 0.5 - k * 2.1), int(z * 0.5 - k * 2.1)), int(R * 1.16 - k * 3.6))
    art = p.done(False)
    art.blit(night, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    cut = Pen(z, z, 2)
    for k in range(12):                             # thin air glowing around the edge
        cut.circle((255, 255, 255, 9 * (k + 1)), (0, 0), R + 12 - k)
    cut.circle((255, 255, 255, 255), (0, 0), R)
    cut = cut.done(False)
    out = pygame.Surface((z, z), pygame.SRCALPHA)
    out.fill((*mix(base, WHITE, 0.35), 255))
    out.blit(art, (0, 0))
    out.blit(cut, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return out


def make_nebula():
    """Faint coloured gas clouds behind the stars. Painted small and stretched, which blurs it."""
    rng = random.Random(11)
    w, h = W // 5, H // 5
    small = pygame.Surface((w * 3, h))
    small.fill((6, 6, 19))
    puffs = [make_glow(r, color) for r in (16, 26, 40)
             for color in ((24, 10, 44), (8, 22, 44), (34, 10, 32), (6, 26, 32))]
    for _ in range(34):
        puff = rng.choice(puffs)
        r = puff.get_width() // 2
        x = rng.uniform(0, w)
        y = h * 0.5 + math.sin(x / w * math.tau) * h * 0.22 + rng.gauss(0, 13)
        for k in range(-1, 4):                      # repeats, so it can scroll for ever
            small.blit(puff, (x + k * w - r, y - r), special_flags=pygame.BLEND_RGB_ADD)
    big = pygame.transform.smoothscale(small, (W * 3, H))
    return big.subsurface((W, 0, W, H)).copy()      # the middle copy: its two ends match


def make_space():
    """Stars in three layers, for the flights between planets."""
    rng = random.Random(7)
    layers = []
    for speed, count, size, color in ((24, 110, 1, (130, 130, 175)), (80, 55, 2, (190, 200, 240)),
                                      (260, 22, 3, (255, 255, 255))):
        layers.append((speed, size, color, [(rng.uniform(0, W), rng.uniform(HUD_H, H)) for _ in range(count)]))
    return layers


# ------------------------------------------------------------ level pieces

class Ledge:
    def __init__(self, x, y, w):
        self.x, self.y, self.w = x, y, w


class Raider:
    def __init__(self, kind, x, floor, x1, x2, level):
        st = RAIDERS[kind]
        self.kind = kind
        self.w, self.h = st["w"], st["h"]
        self.x = float(x)
        self.floor = floor
        self.y = float(floor - self.h)
        self.x1, self.x2 = x1, x2
        self.hp = self.max_hp = st["hp"] + level // 20
        hurry = 1 + min(level, 49) * 0.01
        self.speed = st["speed"] * hurry
        self.reach = st["reach"]
        self.windup = st["windup"] / (1 + min(level, 49) * 0.006)
        self.swing_len = st["swing"]
        self.rest = st["rest"]
        self.points = st["points"]
        self.state = "patrol"
        self.t = 0.0
        self.dir = random.choice((-1, 1))
        self.facing = self.dir
        self.cool = random.uniform(1.0, 2.0)
        self.flash = 0.0
        self.kx = 0.0
        self.vy = 0.0
        self.vx = 0.0
        self.hit_by = -1
        self.struck = False      # this swing already hit Nova
        self.alive = True
        self.walk_t = random.uniform(0, 5)

    def rect(self):
        return pygame.Rect(round(self.x), round(self.y), self.w, self.h)

    def sword_rect(self):
        r = self.rect()
        x = r.right - 4 if self.facing > 0 else r.left + 4 - self.reach
        return pygame.Rect(x, r.top - 6, self.reach, r.h - 4)


class King:
    def __init__(self, x):
        self.w, self.h = 40, 86
        self.x = float(x)
        self.y = float(GROUND_Y - self.h)
        self.hp = KING_HP
        self.state = "intro"
        self.t = 2.2
        self.facing = -1
        self.combo = 0
        self.special = 3.5
        self.has_sword = True
        self.vy = 0.0
        self.vx = 0.0
        self.angry = False
        self.flash = 0.0
        self.hit_by = -1
        self.struck = False
        self.walk_t = 0.0
        self.alive = True
        self.reach = 86

    def rect(self):
        return pygame.Rect(round(self.x), round(self.y), self.w, self.h)

    def sword_rect(self):
        r = self.rect()
        x = r.right - 4 if self.facing > 0 else r.left + 4 - self.reach
        return pygame.Rect(x, r.top - 10, self.reach, r.h)


class Bolt:
    """Anything flying around a planet: thrown swords, lightning, the Raider King's shock waves."""

    def __init__(self, kind, x, y, vx, vy, owner=None):
        self.kind = kind
        self.x, self.y = float(x), float(y)
        self.vx, self.vy = vx, vy
        self.owner = owner
        self.friendly = False
        self.t = 0.0
        self.alive = True
        self.back = False        # a thrown sword on its way home

    @property
    def deflectable(self):
        return self.kind in ("sword", "lightning", "king_sword")

    def rect(self):
        if self.kind == "push":
            return pygame.Rect(round(self.x) - 14, GROUND_Y - 64, 28, 64)
        if self.kind == "shock":
            return pygame.Rect(round(self.x) - 16, GROUND_Y - 22, 32, 22)
        if self.kind == "lightning":
            return pygame.Rect(round(self.x) - 22, round(self.y) - 8, 44, 16)
        r = 18 if self.kind == "king_sword" else 14
        return pygame.Rect(round(self.x) - r, round(self.y) - r, r * 2, r * 2)


# ------------------------------------------------------------------ game

class Game:
    def __init__(self, screen):
        self.screen = screen
        self.space = make_space()
        self.nebula = make_nebula().convert()
        self.ship_art = make_ship()
        self.ship_tilts = {}
        self.fighter_art = []
        for heavy in (False, True):
            art = make_fighter(heavy)
            hit = art.copy()
            hit.fill((150, 150, 150, 0), special_flags=pygame.BLEND_RGBA_ADD)
            self.fighter_art.append((art, hit))
        self.glows = {}
        self.orbs = {}
        self.pens = {}
        self.depths = {}
        self.tilt = 0.0                # how far the ship is leaning, -1 up to 1 down
        self.backdrops = {}
        self.fonts = {}
        self.time = 0.0
        self.state = "title"           # title, flight, planet, won, name, dead
        self.scroll = 0
        self.scroll_follow = True
        self.saved = False
        self.name = ""
        self.name_fresh = False
        self.name_time = 0.0
        self.mine = None
        self.online = None
        self.scores = self.load_scores()
        self.start_level = clamp(int(os.environ.get("GALAXY_START_LEVEL", "1") or 1), 1, LAST_LEVEL)
        self.new_game()
        self.refresh_online()

    def backdrop(self, planet):
        if planet["name"] not in self.backdrops:
            self.backdrops[planet["name"]] = make_backdrop(planet)
        return self.backdrops[planet["name"]]

    # ---------------------------------------------------------------- set up

    def new_game(self):
        self.score = 0
        self.lives = LIVES
        self.health = MAX_HEALTH
        self.paused = False
        self.new_best = False
        self.saved = False
        self.level = self.start_level
        self.particles = []
        self.blasts = []
        self.popups = []
        self.banner = ""
        self.banner2 = ""
        self.banner_t = 0.0
        self.clear_t = 0.0
        self.swing_id = 0
        self.start_flight()

    def say(self, line1, line2="", t=2.4):
        self.banner, self.banner2, self.banner_t = line1, line2, t

    def start_flight(self):
        self.phase = "flight"
        self.planet = planet_for(self.level)
        self.flight_t = 0.0
        self.flight_len = 18 + min(self.level, 40) * 0.25 if self.level < LAST_LEVEL else 30
        self.land_t = 0.0
        self.sx, self.sy = 140.0, (HUD_H + H) / 2
        self.rocks = []
        self.fighters = []
        self.shots = []
        self.enemy_shots = []
        self.rock_t = 1.0
        self.fighter_t = 3.0
        self.shot_cool = 0.0
        self.safe_t = SAFE_TIME
        self.dying = 0.0
        self.particles = []
        self.blasts = []
        self.popups = []
        self.king = None
        self.raiders = []
        self.bolts = []
        self.pickups = []
        self.cx = 0.0
        if self.level >= LAST_LEVEL:
            self.say("Fly to the Raider Fortress", "The Raider King is waiting")
        else:
            self.say(f"Level {self.level}: fly to {self.planet['name']}",
                     "Arrow keys to fly - Space to fire")

    def build_planet(self):
        """Lay out the planet: ground with gaps, ledges to jump on, and the raiders."""
        n = self.level
        self.phase = "planet"
        self.planet = planet_for(n)
        self.particles = []
        self.blasts = []
        self.popups = []
        self.bolts = []
        self.raiders = []
        self.king = None
        self.pickups = []
        self.ledges = []
        rng = random.Random(n * 7919)
        if n >= LAST_LEVEL:
            self.world_w = 1500
            self.grounds = [(0, self.world_w)]
            self.ledges = [Ledge(120, GROUND_Y - 120, 220), Ledge(self.world_w - 340, GROUND_Y - 120, 220),
                           Ledge(self.world_w // 2 - 110, GROUND_Y - 230, 220)]
            self.king = King(self.world_w - 300)
            self.say("The Raider King", "Beat him to save the galaxy!", 2.6)
        else:
            self.world_w = min(1800 + n * 70, 4800)
            self.grounds = []
            x = 0
            pits = n >= 4
            while x < self.world_w:
                length = rng.randint(420, 900) if x else 700
                end = min(x + length, self.world_w)
                if self.world_w - end < 300:
                    end = self.world_w
                self.grounds.append((x, end))
                gap = rng.randint(80, 110 + min(n, 40)) if pits else 0
                x = end + gap
            # ledges: a first row you can jump onto from the ground, and sometimes a second row above
            x = 500
            while x < self.world_w - 300:
                w = rng.randint(150, 260)
                y = GROUND_Y - rng.choice((105, 115, 125))
                self.ledges.append(Ledge(x, y, w))
                if rng.random() < 0.35:
                    self.ledges.append(Ledge(x + rng.randint(-40, 80), y - 110, rng.randint(140, 200)))
                x += w + rng.randint(260, 560)
            kinds = ["acolyte"]
            if n >= 3:
                kinds.append("thrower")
            if n >= 8:
                kinds.append("lightning")
            if n >= 14:
                kinds.append("brute")
            if n >= 20:
                kinds.append("assassin")
            count = min(2 + n // 2, 18)
            spots = []
            for x1, x2 in self.grounds:
                if x2 - x1 > 200:
                    spots.append((x1 + 60, x2 - 60, GROUND_Y))
            for ledge in self.ledges:
                spots.append((ledge.x + 10, ledge.x + ledge.w - 10, ledge.y))
            for i in range(count):
                kind = kinds[-1] if i == count - 1 and len(kinds) > 1 else rng.choice(kinds)
                for _ in range(30):
                    x1, x2, floor = rng.choice(spots)
                    w = RAIDERS[kind]["w"]
                    if floor < GROUND_Y and kind in ("brute", "assassin"):
                        continue
                    lo = max(x1, 520)
                    if x2 - w <= lo:
                        continue
                    crowd = sum(1 for s in self.raiders if s.x1 == x1 and s.x2 == x2)
                    if crowd >= (2 if floor < GROUND_Y else max(2, (x2 - lo) // 160)):
                        continue
                    x = rng.uniform(lo, x2 - w)
                    self.raiders.append(Raider(kind, x, floor, x1, x2, n))
                    break
            self.say(f"Level {n}: {self.planet['name']}", f"Beat all {len(self.raiders)} raiders!", 2.4)
        self.decor = [(rng.uniform(0, self.world_w), rng.random()) for _ in range(self.world_w // 60)]
        self.respawn()

    def respawn(self):
        self.px = 90.0
        self.py = float(GROUND_Y - PH)
        if self.king:
            self.px = 300.0
        self.vx = 0.0
        self.kx = 0.0
        self.vy = 0.0
        self.facing = 1
        self.standing = "ground"
        self.safe_x = self.px
        self.swing_t = 0.0
        self.cool_t = 0.0
        self.drop_t = 0.0
        self.jump_buf = 0.0
        self.coyote = 0.0
        self.dying = 0.0
        self.safe_t = SAFE_TIME
        self.run_t = 0.0
        self.cx = clamp(self.px - W * 0.4, 0, max(0, self.world_w - W))

    def next_level(self):
        if self.level >= LAST_LEVEL:
            self.state = "won"
            self.name_time = self.time
            return
        self.level += 1
        self.start_flight()

    # ------------------------------------------------------------- rankings

    @property
    def best(self):
        return max((row[0] for row in self.scores), default=0)

    def load_scores(self):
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
        self.name = self.name.strip() or random.choice(FUN_NAMES)
        level = clamp(self.level, 1, LAST_LEVEL)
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
            pass
        self.refresh_online({"name": self.name, "score": self.score, "level": level})
        self.saved = True
        self.scroll = 0
        self.scroll_follow = True
        self.state = "dead"

    def refresh_online(self, new_entry=None):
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
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def rankings(self):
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
            elif self.phase == "planet":
                if key == pygame.K_UP:
                    self.jump_buf = 0.12
                elif key == pygame.K_SPACE:
                    self.swing()
                elif key == pygame.K_DOWN and isinstance(self.standing, Ledge):
                    self.drop_t = DROP_TIME
                    self.standing = None
            elif self.phase == "flight" and key == pygame.K_SPACE:
                self.fire()
        elif self.state == "won":
            if enter and self.time - self.name_time >= NAME_KEY_DELAY:
                self.ask_name()
        elif self.state == "name":
            if self.time - self.name_time < NAME_KEY_DELAY:
                return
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
                if WEB:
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
        self.swing_id += 1

    def fire(self):
        if self.dying or self.shot_cool > 0 or self.land_t:
            return
        self.shot_cool = SHOT_COOLDOWN
        for dy in (-13, 13):
            self.shots.append([self.sx + 30, self.sy + dy])

    # ---------------------------------------------------------------- shared

    def burst(self, x, y, color, count=14, speed=220):
        for _ in range(count):
            a = random.uniform(0, math.tau)
            s = random.uniform(0.3, 1) * speed
            self.particles.append([x, y, math.cos(a) * s, math.sin(a) * s, random.uniform(0.4, 0.8), color])

    def blast(self, x, y, color, size=60):
        """A flash and a ring that grows, for things blowing up."""
        self.blasts.append([x, y, color, size, 0.0])

    def popup(self, x, y, msg, color=GOLD):
        self.popups.append([x, y, msg, color, 1.0])

    def fade_effects(self, dt):
        for p in self.particles:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[2] *= 0.96
            p[3] *= 0.96
            p[4] -= dt
        self.particles = [p for p in self.particles if p[4] > 0]
        for b in self.blasts:
            b[4] += dt * 2.4
        self.blasts = [b for b in self.blasts if b[4] < 1]
        for p in self.popups:
            p[1] -= 40 * dt
            p[4] -= dt
        self.popups = [p for p in self.popups if p[4] > 0]

    def hurt(self, from_x=None):
        """Nova (or his ship) takes one hit."""
        if self.safe_t > 0 or self.dying or self.clear_t:
            return
        self.health -= 1
        self.safe_t = SAFE_TIME
        if self.phase == "planet":
            self.burst(self.px + PW / 2, self.py + PH / 2, (255, 120, 120), 10)
            if from_x is not None:
                self.kx = 320 if self.px + PW / 2 > from_x else -320
                self.vy = min(self.vy, -260)
        else:
            self.burst(self.sx, self.sy, (255, 160, 90), 14)
        if self.health <= 0:
            self.lives -= 1
            self.dying = DYING_TIME
            if self.phase == "flight":
                self.burst(self.sx, self.sy, (255, 200, 90), 40, 320)
                self.blast(self.sx, self.sy, (255, 190, 110), 110)
            else:
                self.burst(self.px + PW / 2, self.py + PH / 2, HERO_BLADE, 30, 260)

    def after_dying(self):
        if self.lives <= 0:
            self.ask_name()
            return
        self.health = MAX_HEALTH
        if self.phase == "flight":
            self.dying = 0.0
            self.safe_t = SAFE_TIME * 2
            self.sx, self.sy = 140.0, (HUD_H + H) / 2
        else:
            self.respawn()

    def update(self, dt, keys):
        self.time += dt
        self.fade_effects(dt)
        if self.state != "play" or self.paused:
            return
        self.banner_t = max(0.0, self.banner_t - dt)
        self.safe_t = max(0.0, self.safe_t - dt)
        if self.clear_t > 0:
            self.clear_t -= dt
            if self.phase == "planet":
                self.update_bolts(dt)
            if self.clear_t <= 0:
                self.clear_t = 0.0
                self.next_level()
            return
        if self.phase == "flight":
            self.update_flight(dt, keys)
        else:
            self.update_planet(dt, keys)

    # ---------------------------------------------------------------- flight

    def update_flight(self, dt, keys):
        n = self.level
        self.shot_cool = max(0.0, self.shot_cool - dt)
        if self.land_t:
            # flying down into the planet
            self.land_t += dt
            self.sx += 260 * dt
            for r in self.rocks:
                r["x"] += r["vx"] * dt
            for f in self.fighters:
                f["x"] += f["vx"] * dt
            if self.land_t > 1.4:
                self.land_t = 0.0
                self.build_planet()
            return
        self.flight_t += dt
        if self.dying > 0:
            self.dying -= dt
            if self.dying <= 0:
                self.after_dying()
        else:
            dx = keys[pygame.K_RIGHT] - keys[pygame.K_LEFT]
            dy = keys[pygame.K_DOWN] - keys[pygame.K_UP]
            self.sx = clamp(self.sx + dx * SHIP_SPEED * dt, 40, W - 160)
            self.sy = clamp(self.sy + dy * SHIP_SPEED * dt, HUD_H + 24, H - 24)
            self.tilt += (dy - self.tilt) * min(1, dt * 9)
            if keys[pygame.K_SPACE]:
                self.fire()
        ending = self.flight_t > self.flight_len - 3
        # asteroids
        self.rock_t -= dt
        if self.rock_t <= 0 and not ending:
            self.rock_t = max(0.32, 1.1 - n * 0.016) * random.uniform(0.6, 1.3)
            r = random.choice((16, 22, 30, 40))
            pts = [(math.cos(a) * r * random.uniform(0.75, 1.1), math.sin(a) * r * random.uniform(0.75, 1.1))
                   for a in [i * math.tau / 9 for i in range(9)]]
            self.rocks.append(dict(x=W + r, y=random.uniform(HUD_H + r, H - r), r=r,
                                   vx=-random.uniform(140, 220 + n * 3), vy=random.uniform(-40, 40),
                                   hp=1 + r // 20, a=0.0, spin=random.uniform(-2, 2), art=make_rock(pts, r)))
        # enemy fighters
        if n >= 2:
            self.fighter_t -= dt
            if self.fighter_t <= 0 and not ending:
                self.fighter_t = max(0.8, 3.6 - n * 0.06) * random.uniform(0.7, 1.3)
                if n >= LAST_LEVEL:
                    self.fighter_t *= 0.6
                y = random.uniform(HUD_H + 60, H - 60)
                self.fighters.append(dict(x=W + 50, y=y, base=y, ph=random.uniform(0, 6),
                                          vx=-random.uniform(150, 200 + n * 2), hp=1 + n // 20,
                                          heavy=n >= 20 and random.random() < 0.6,
                                          cool=random.uniform(0.6, 1.6), flash=0.0))
        for r in self.rocks:
            r["x"] += r["vx"] * dt
            r["y"] += r["vy"] * dt
            r["a"] += r["spin"] * dt
            if r["y"] < HUD_H + r["r"] or r["y"] > H - r["r"]:
                r["vy"] = -r["vy"]
        for f in self.fighters:
            f["x"] += f["vx"] * dt
            f["ph"] += dt * 2.4
            f["y"] = f["base"] + math.sin(f["ph"]) * 60
            f["flash"] = max(0.0, f["flash"] - dt)
            f["cool"] -= dt
            if f["cool"] <= 0 and f["x"] < W - 20 and f["x"] > self.sx + 60:
                f["cool"] = max(0.7, 2.2 - n * 0.025)
                aim = math.atan2(self.sy - f["y"], self.sx - f["x"])
                self.enemy_shots.append([f["x"] - 26, f["y"], math.cos(aim) * 380, math.sin(aim) * 380])
        for s in self.shots:
            s[0] += SHOT_SPEED * dt
        for s in self.enemy_shots:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
        # your lasers hit things
        for s in self.shots:
            for r in self.rocks:
                if r["hp"] > 0 and math.hypot(s[0] - r["x"], s[1] - r["y"]) < r["r"]:
                    s[0] = W + 100
                    r["hp"] -= 1
                    if r["hp"] <= 0:
                        self.score += ASTEROID_POINTS
                        self.burst(r["x"], r["y"], (170, 150, 130), 12)
                        self.blast(r["x"], r["y"], (150, 120, 90), r["r"] + 14)
                    else:
                        self.burst(s[0] - 100, s[1], (255, 220, 160), 4, 120)
                    break
            for f in self.fighters:
                if f["hp"] > 0 and abs(s[0] - f["x"]) < 28 and abs(s[1] - f["y"]) < 32:
                    s[0] = W + 100
                    f["hp"] -= 1
                    f["flash"] = 0.1
                    if f["hp"] <= 0:
                        self.score += FIGHTER_POINTS
                        self.burst(f["x"], f["y"], (255, 170, 80), 22, 260)
                        self.blast(f["x"], f["y"], (255, 150, 70), 70)
                        self.popup(f["x"], f["y"] - 20, f"+{FIGHTER_POINTS}")
                    break
        # things hit you
        if not self.dying:
            for r in self.rocks:
                if r["hp"] > 0 and math.hypot(self.sx - r["x"], self.sy - r["y"]) < r["r"] + SHIP_R - 4:
                    if self.safe_t <= 0:
                        r["hp"] = 0
                        self.burst(r["x"], r["y"], (170, 150, 130), 12)
                        self.blast(r["x"], r["y"], (150, 120, 90), r["r"] + 14)
                    self.hurt()
            for f in self.fighters:
                if f["hp"] > 0 and abs(self.sx - f["x"]) < 34 and abs(self.sy - f["y"]) < 28:
                    if self.safe_t <= 0:
                        f["hp"] = 0
                        self.burst(f["x"], f["y"], (255, 170, 80), 22, 260)
                        self.blast(f["x"], f["y"], (255, 150, 70), 70)
                    self.hurt()
            for s in self.enemy_shots:
                if abs(s[0] - self.sx) < SHIP_R + 6 and abs(s[1] - self.sy) < SHIP_R - 4:
                    s[0] = -100
                    self.hurt()
        self.rocks = [r for r in self.rocks if r["hp"] > 0 and r["x"] > -60]
        self.fighters = [f for f in self.fighters if f["hp"] > 0 and f["x"] > -60]
        self.shots = [s for s in self.shots if s[0] < W + 20]
        self.enemy_shots = [s for s in self.enemy_shots if -20 < s[0] < W + 20 and HUD_H < s[1] < H]
        if self.flight_t >= self.flight_len and not self.dying:
            self.land_t = 0.001
            self.enemy_shots = []

    # ---------------------------------------------------------------- planet

    def player_rect(self):
        return pygame.Rect(round(self.px), round(self.py), PW, PH)

    def sword_rect(self):
        r = self.player_rect()
        x = r.right - 6 if self.facing > 0 else r.left + 6 - SWORD_REACH
        return pygame.Rect(x, r.top - 14, SWORD_REACH, PH + 8)

    def on_ground_at(self, x):
        return any(x1 <= x <= x2 for x1, x2 in self.grounds)

    def update_planet(self, dt, keys):
        if self.dying > 0:
            self.dying -= dt
            self.update_bolts(dt)
            if self.dying <= 0:
                self.after_dying()
            return
        self.move_player(dt, keys)
        self.move_raiders(dt)
        if self.king:
            self.move_king(dt)
        self.update_bolts(dt)
        self.fight()
        for p in self.pickups:
            p[2] += dt
            if self.player_rect().collidepoint(p[0], p[1]) and self.health < MAX_HEALTH:
                p[2] = 99
                self.health += 1
                self.popup(p[0], p[1] - 20, "+1 health", GREEN)
        self.pickups = [p for p in self.pickups if p[2] < 12]
        target = self.px + PW / 2 - W * 0.42
        self.cx = lerp(self.cx, clamp(target, 0, max(0, self.world_w - W)), dt * 8)
        if not self.clear_t:
            if not self.raiders and (self.king is None or not self.king.alive):
                bonus = LEVEL_POINTS * self.level
                self.score += bonus
                if self.level >= LAST_LEVEL:
                    self.say("You beat the Raider King!", "The galaxy is free!", LEVEL_BREAK + 1)
                elif self.level % EXTRA_LIFE_EVERY == 0 and self.lives < MAX_LIVES:
                    self.lives += 1
                    self.say(f"{self.planet['name']} is free!", f"+{bonus} points and an extra life", LEVEL_BREAK)
                else:
                    self.say(f"{self.planet['name']} is free!", f"+{bonus} points", LEVEL_BREAK)
                self.clear_t = LEVEL_BREAK + (1 if self.level >= LAST_LEVEL else 0)

    def move_player(self, dt, keys):
        self.cool_t = max(0.0, self.cool_t - dt)
        self.swing_t = max(0.0, self.swing_t - dt)
        self.drop_t = max(0.0, self.drop_t - dt)
        self.jump_buf = max(0.0, self.jump_buf - dt)
        self.coyote = max(0.0, self.coyote - dt)
        move = keys[pygame.K_RIGHT] - keys[pygame.K_LEFT]
        if move:
            self.facing = move
            self.run_t += dt
        self.vx = move * SPEED + self.kx
        self.kx *= 0.86 if abs(self.kx) > 5 else 0
        if self.standing:
            self.coyote = 0.1
        if self.jump_buf and self.coyote:
            self.vy = -JUMP
            self.jump_buf = 0.0
            self.coyote = 0.0
            self.standing = None
        self.vy = min(self.vy + GRAVITY * dt, 1100)
        old_bottom = self.py + PH
        self.px = clamp(self.px + self.vx * dt, 0, self.world_w - PW)
        self.py += self.vy * dt
        # the sides of a pit
        if self.py + PH > GROUND_Y + 4:
            for x1, x2 in self.grounds:
                if self.px + PW > x1 and self.px < x2:
                    if self.px + PW / 2 < x1:
                        self.px = x1 - PW
                    elif self.px + PW / 2 > x2:
                        self.px = x2
        self.standing = None
        bottom = self.py + PH
        if self.vy >= 0:
            feet = [self.px + 4, self.px + PW - 4]
            if old_bottom <= GROUND_Y + 1 and bottom >= GROUND_Y and any(self.on_ground_at(f) for f in feet):
                self.py = GROUND_Y - PH
                self.vy = 0.0
                self.standing = "ground"
                if self.on_ground_at(self.px - 30) and self.on_ground_at(self.px + PW + 30):
                    self.safe_x = self.px
            elif not self.drop_t:
                for ledge in self.ledges:
                    if (old_bottom <= ledge.y + 1 and bottom >= ledge.y
                            and self.px + PW - 4 > ledge.x and self.px + 4 < ledge.x + ledge.w):
                        self.py = ledge.y - PH
                        self.vy = 0.0
                        self.standing = ledge
                        break
        if self.py > H + 60:
            # fell into a pit: lose some health and come back at the last safe spot
            self.hurt()
            if not self.dying:
                self.px, self.py, self.vy = self.safe_x, float(GROUND_Y - PH - 40), 0.0
                self.cx = clamp(self.px - W * 0.42, 0, max(0, self.world_w - W))
            else:
                self.py = H + 60

    def player_feet_y(self):
        return self.py + PH

    def move_raiders(self, dt):
        hero = self.player_rect()
        lx = hero.centerx
        for s in self.raiders:
            s.flash = max(0.0, s.flash - dt)
            s.cool -= dt
            s.t -= dt
            r = s.rect()
            dx = lx - r.centerx
            dy = hero.bottom - r.bottom
            near = abs(dx) < 340 and abs(dy) < 150 and not self.dying
            level_with = abs(dy) < 60
            step = 0.0
            if s.kx:
                step += s.kx * dt
                s.kx *= 0.85
                if abs(s.kx) < 10:
                    s.kx = 0.0
            if s.state == "stun":
                if s.t <= 0:
                    s.state = "chase"
            elif s.state == "patrol":
                step += s.dir * s.speed * 0.5 * dt
                s.facing = s.dir
                if near:
                    s.state = "chase"
            elif s.state == "chase":
                if not near:
                    s.state = "patrol"
                else:
                    s.facing = 1 if dx > 0 else -1
                    if s.kind in ("thrower", "lightning"):
                        if abs(dx) < 170:
                            step -= s.facing * s.speed * dt
                        elif abs(dx) > 300:
                            step += s.facing * s.speed * dt
                        if s.cool <= 0 and abs(dy) < 100:
                            s.state, s.t = "windup", s.windup
                    else:
                        if abs(dx) > s.reach * 0.6 + r.w / 2:
                            step += s.facing * s.speed * dt
                        if abs(dx) < s.reach + r.w / 2 + 6 and level_with and s.cool <= 0:
                            s.state, s.t = "windup", s.windup
                        elif (s.kind == "assassin" and s.vy == 0 and s.cool <= 0
                              and 110 < abs(dx) < 260 and level_with and s.floor == GROUND_Y):
                            s.vy = -560
                            s.vx = s.facing * 330
                            s.cool = 1.4
            elif s.state == "windup":
                if s.t <= 0:
                    if s.kind == "thrower":
                        self.bolts.append(Bolt("sword", r.centerx + s.facing * 20, r.top + 24,
                                               s.facing * 380, 0, s))
                        s.state, s.t, s.cool = "throwing", 4.0, 99
                    elif s.kind == "lightning":
                        self.bolts.append(Bolt("lightning", r.centerx + s.facing * 26, r.top + 28,
                                               s.facing * 430, 0, s))
                        s.state, s.t = "rest", s.rest
                        s.cool = max(1.3, 2.6 - self.level * 0.025)
                    else:
                        s.state, s.t = "swing", s.swing_len
                        s.struck = False
            elif s.state == "swing":
                if not s.struck and s.sword_rect().colliderect(hero):
                    s.struck = True
                    self.hurt(r.centerx)
                if s.t <= 0:
                    s.state, s.t = "rest", s.rest
                    s.cool = s.rest
            elif s.state == "throwing":
                if s.t <= 0:                 # the sword never came back
                    s.state, s.cool = "chase", 1.0
            elif s.state == "rest":
                if s.t <= 0:
                    s.state = "chase"
            # assassins leap
            if s.vy or s.vx:
                s.vy += GRAVITY * dt
                step += s.vx * dt
                s.y += s.vy * dt
                if s.y >= s.floor - s.h:
                    s.y = float(s.floor - s.h)
                    s.vy = 0.0
                    s.vx = 0.0
            s.walk_t += abs(step) / 40
            s.x += step
            if s.x < s.x1:
                s.x, s.dir = float(s.x1), 1
            elif s.x + s.w > s.x2:
                s.x, s.dir = float(s.x2 - s.w), -1

    def move_king(self, dt):
        v = self.king
        if not v.alive:
            return
        v.flash = max(0.0, v.flash - dt)
        v.t -= dt
        hero = self.player_rect()
        r = v.rect()
        dx = hero.centerx - r.centerx
        fast = 1.25 if v.angry else 1.0
        if v.state == "dead":
            if random.random() < 0.4:
                self.burst(r.x + random.uniform(0, r.w), r.y + random.uniform(0, r.h),
                           random.choice([(255, 200, 90), RAIDER_BLADE, WHITE]), 4, 200)
            if v.t <= 0:
                v.alive = False
            return
        if v.state == "intro":
            if v.t <= 0:
                v.state = "walk"
            return
        if v.state not in ("leap", "stun", "waiting"):
            v.facing = 1 if dx > 0 else -1
        v.special -= dt
        if v.state == "walk":
            if abs(dx) > 70:
                v.x += v.facing * 105 * fast * dt
                v.walk_t += 105 * fast * dt / 40
            if abs(dx) < v.reach + 10 and abs(hero.bottom - r.bottom) < 70:
                v.state, v.t, v.combo = "windup", 0.42 / fast, 0
            elif v.special <= 0:
                above = hero.bottom < GROUND_Y - 40
                choices = ["throw", "push"] + (["leap", "leap"] if v.angry else [])
                if above:
                    choices = ["throw", "throw"] + (["leap"] if v.angry else [])
                pick = random.choice(choices)
                v.special = random.uniform(3.0, 4.5) / fast
                if pick == "leap":
                    v.state, v.t = "crouch", 0.4
                else:
                    v.state, v.t = pick + "_windup", 0.6 / fast
        elif v.state == "windup":
            if v.t <= 0:
                v.state, v.t, v.struck = "slash", 0.22, False
        elif v.state == "slash":
            if not v.struck and v.has_sword and v.sword_rect().colliderect(hero):
                v.struck = True
                self.hurt(r.centerx)
            if v.t <= 0:
                v.combo += 1
                if v.combo < (3 if v.angry else 2):
                    v.state, v.t = "windup", 0.26 / fast
                else:
                    v.state, v.t = "rest", 0.95
        elif v.state == "rest":
            if v.t <= 0:
                v.state = "walk"
        elif v.state == "throw_windup":
            if v.t <= 0:
                aim = math.atan2(hero.centery - (r.top + 30), dx or 1)
                b = Bolt("king_sword", r.centerx + v.facing * 24, r.top + 30,
                         math.cos(aim) * 460, math.sin(aim) * 460, v)
                self.bolts.append(b)
                v.has_sword = False
                v.state, v.t = "waiting", 4.0
        elif v.state == "waiting":
            if v.has_sword or v.t <= 0:
                v.has_sword = True
                v.state, v.t = "rest", 0.5
        elif v.state == "push_windup":
            if v.t <= 0:
                self.bolts.append(Bolt("push", r.centerx + v.facing * 40, 0, v.facing * 400, 0, v))
                v.state, v.t = "rest", 0.8
        elif v.state == "crouch":
            if v.t <= 0:
                v.vy = -760
                v.vx = clamp(dx, -560, 560) / 0.87   # lands about where Nova is standing
                v.state = "leap"
        elif v.state == "leap":
            v.vy += GRAVITY * dt
            v.x += v.vx * dt
            v.y += v.vy * dt
            if v.y >= GROUND_Y - v.h:
                v.y = float(GROUND_Y - v.h)
                v.vy = v.vx = 0.0
                r = v.rect()
                for d in (-1, 1):
                    self.bolts.append(Bolt("shock", r.centerx + d * 30, 0, d * 430, 0, v))
                self.burst(r.centerx, GROUND_Y, (200, 200, 210), 24, 260)
                v.state, v.t = "rest", 1.0
        elif v.state == "stun":
            if v.t <= 0:
                v.state = "walk"
        v.x = clamp(v.x, 0, self.world_w - v.w)

    def update_bolts(self, dt):
        for b in self.bolts:
            b.t += dt
            if b.kind in ("sword", "king_sword") and not b.friendly:
                out = 0.85 if b.kind == "sword" else 1.0
                if b.t > out and b.owner is not None:
                    # fly home to whoever threw it
                    o = b.owner.rect()
                    aim = math.atan2(o.top + 26 - b.y, o.centerx - b.x)
                    speed = 420 if b.kind == "sword" else 520
                    b.vx = lerp(b.vx, math.cos(aim) * speed, dt * 6)
                    b.vy = lerp(b.vy, math.sin(aim) * speed, dt * 6)
                    if o.inflate(10, 10).collidepoint(b.x, b.y) or b.t > 4:
                        b.alive = False
                        if isinstance(b.owner, King):
                            b.owner.has_sword = True
                        elif b.owner.state == "throwing":
                            b.owner.state, b.owner.t = "rest", b.owner.rest
                            b.owner.cool = max(1.4, 2.8 - self.level * 0.03)
            if b.kind == "king_sword" and b.friendly and b.owner is not None:
                o = b.owner.rect()
                aim = math.atan2(o.centery - b.y, o.centerx - b.x)
                b.vx, b.vy = math.cos(aim) * 620, math.sin(aim) * 620
            b.x += b.vx * dt
            b.y += b.vy * dt
            if b.kind in ("push", "shock") and b.t > 2.6:
                b.alive = False
            if b.kind == "lightning" and b.t > 2.2:
                b.alive = False
            if b.friendly and b.t > 3:
                b.alive = False
                if isinstance(b.owner, King):
                    b.owner.has_sword = True
            if not -100 < b.x < self.world_w + 100:
                b.alive = False
        self.bolts = [b for b in self.bolts if b.alive]

    def damage_raider(self, s, amount, from_x):
        s.hp -= amount
        s.flash = 0.15
        s.kx = 260 if s.rect().centerx > from_x else -260
        r = s.rect()
        self.burst(r.centerx, r.centery, RAIDER_BLADE, 8, 180)
        if s.hp <= 0:
            s.alive = False
            self.score += s.points
            self.popup(r.centerx, r.top - 10, f"+{s.points}")
            self.burst(r.centerx, r.centery, (60, 50, 70), 20, 220)
            if random.random() < 0.22:
                self.pickups.append([r.centerx, s.floor - 16, 0.0])
        else:
            s.state, s.t = "stun", 0.3

    def damage_king(self, amount, from_x, blockable=True):
        v = self.king
        r = v.rect()
        if blockable and v.state in ("walk", "rest") and v.has_sword and random.random() < 0.3:
            # he caught your blade on his
            self.burst(r.centerx + v.facing * 20, r.top + 30, (255, 240, 200), 10, 200)
            self.popup(r.centerx, r.top - 10, "Blocked!", (255, 200, 200))
            self.kx = -320 if from_x < r.centerx else 320
            return
        v.hp -= amount
        v.flash = 0.15
        self.burst(r.centerx, r.centery, (255, 220, 120), 10, 200)
        if not v.angry and v.hp <= KING_HP // 2:
            v.angry = True
            self.say("The Raider King is angry!", "Watch out - he can leap at you now", 2.2)
            for x in (40, self.world_w - 80):
                self.raiders.append(Raider("acolyte", x, GROUND_Y, 0, self.world_w, self.level))
        if v.hp <= 0:
            v.hp = 0
            v.state, v.t = "dead", 2.2
            v.has_sword = True
            self.score += KING_POINTS
            self.popup(r.centerx, r.top - 20, f"+{KING_POINTS}")
            self.bolts = []

    def fight(self):
        hero = self.player_rect()
        sword = self.sword_rect() if self.swing_t > 0 else None
        if sword:
            for s in self.raiders:
                if s.alive and s.hit_by != self.swing_id and sword.colliderect(s.rect()):
                    s.hit_by = self.swing_id
                    self.damage_raider(s, 1, hero.centerx)
            v = self.king
            if v and v.alive and v.state not in ("intro", "dead") and v.hit_by != self.swing_id \
                    and sword.colliderect(v.rect()):
                v.hit_by = self.swing_id
                self.damage_king(1, hero.centerx)
        for b in self.bolts:
            br = b.rect()
            if not b.friendly:
                if sword and b.deflectable and sword.colliderect(br):
                    # knocked straight back at whoever sent it
                    b.friendly = True
                    b.t = 0.0
                    if b.kind != "king_sword":
                        b.vx = (1 if b.vx < 0 else -1) * max(abs(b.vx), 420) * 1.2
                        b.vy = 0
                    self.score += DEFLECT_POINTS
                    self.popup(br.centerx, br.top - 10, "Deflected!", (170, 220, 255))
                    self.burst(br.centerx, br.centery, (200, 230, 255), 10, 200)
                elif br.colliderect(hero):
                    if b.kind in ("lightning",):
                        b.alive = False
                    self.hurt(br.centerx)
            else:
                for s in self.raiders:
                    if s.alive and br.colliderect(s.rect()):
                        b.alive = False
                        self.damage_raider(s, 2, br.centerx)
                        break
                v = self.king
                if b.alive and v and v.alive and v.state != "dead" and br.colliderect(v.rect()):
                    b.alive = False
                    v.has_sword = True
                    self.damage_king(3 if b.kind == "king_sword" else 1, br.centerx, blockable=False)
                    if v.state != "dead":
                        v.state, v.t = "stun", 1.4
                        self.popup(v.rect().centerx, v.rect().top - 30, "Stunned!", (170, 220, 255))
        self.bolts = [b for b in self.bolts if b.alive]
        self.raiders = [s for s in self.raiders if s.alive]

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
        if self.state == "title":
            self.draw_space()
            self.draw_ship(260 + math.sin(self.time) * 30, 470 + math.sin(self.time * 1.7) * 12)
            self.draw_title()
        elif self.state in ("play", "won", "name", "dead"):
            if self.phase == "flight":
                self.draw_flight()
            else:
                self.draw_planet()
            self.draw_blasts()
            for p in self.particles:
                x = p[0] - (self.cx if self.phase == "planet" else 0)
                pygame.draw.circle(self.screen, p[5], (int(x), int(p[1])), 3 if p[4] > 0.3 else 2)
            for p in self.popups:
                x = p[0] - (self.cx if self.phase == "planet" else 0)
                self.text(p[2], 30, p[3], (round(x), round(p[1])), "center", shadow=True)
            self.draw_hud()
            if self.state == "play":
                if self.banner_t > 0:
                    self.draw_banner()
                if self.paused:
                    self.dim(170)
                    self.text("PAUSED", 80, WHITE, (W // 2, 230), "center", shadow=True)
                    self.text("P or Esc to keep playing", 32, (210, 210, 240), (W // 2, 300), "center")
                    self.text("Enter to give up and save your score", 28, (190, 190, 230), (W // 2, 340), "center")
            elif self.state == "won":
                self.draw_won()
            elif self.state == "name":
                self.draw_name()
            elif self.state == "dead":
                self.draw_over()

    def draw_banner(self):
        a = clamp(self.banner_t / 0.4, 0, 1)
        box = pygame.Surface((W, 110), pygame.SRCALPHA)
        box.fill((10, 8, 24, int(150 * a)))
        self.screen.blit(box, (0, 150))
        self.text(self.banner, 56, mix((10, 8, 24), GOLD, a), (W // 2, 190), "center", shadow=True)
        if self.banner2:
            self.text(self.banner2, 30, mix((10, 8, 24), WHITE, a), (W // 2, 236), "center")

    # ---- space

    def glow(self, x, y, r, color):
        """Add a soft light. The pictures are kept, so use only a few sizes and colours."""
        r = max(2, int(r))
        if (r, color) not in self.glows:
            self.glows[r, color] = make_glow(r, color)
        self.screen.blit(self.glows[r, color], (round(x) - r, round(y) - r), special_flags=pygame.BLEND_RGB_ADD)

    def draw_space(self):
        off = int(self.time * 9) % W
        self.screen.blit(self.nebula, (-off, 0))
        self.screen.blit(self.nebula, (W - off, 0))
        for speed, size, color, stars in self.space:
            off = self.time * speed
            for i, (x, y) in enumerate(stars):
                sx = int((x - off) % W)
                if size == 1:
                    self.screen.set_at((sx, int(y)), color)
                elif size == 2:
                    shine = 0.65 + 0.35 * math.sin(self.time * 3 + i)
                    pygame.draw.circle(self.screen, mix(INK, color, shine), (sx, int(y)), 1 + i % 2)
                else:                              # the nearest ones streak past
                    pygame.draw.line(self.screen, (84, 92, 140), (sx, int(y)), (sx + 16, int(y)), 1)
                    pygame.draw.line(self.screen, color, (sx, int(y)), (sx + 4, int(y)), 2)

    def draw_orb(self, x, y, r, planet):
        if planet["name"] not in self.orbs:
            self.orbs[planet["name"]] = make_orb(planet)
        art = self.orbs[planet["name"]]
        size = max(4, int(r * 2 * ORB / (ORB - 28)))
        left, top = x - size // 2, y - size // 2
        if size <= ORB:
            self.screen.blit(pygame.transform.smoothscale(art, (size, size)), (left, top))
            return
        # very close: only stretch the part that is on the screen
        k = size / ORB
        seen = pygame.Rect(left, top, size, size).clip((0, 0, W, H))
        part = pygame.Rect((seen.x - left) / k, (seen.y - top) / k, seen.w / k, seen.h / k).clip(art.get_rect())
        if part.w > 0 and part.h > 0:
            self.screen.blit(pygame.transform.smoothscale(art.subsurface(part), seen.size), seen)

    def draw_blasts(self):
        cam = self.cx if self.phase == "planet" else 0
        for x, y, color, size, t in self.blasts:
            x -= cam
            fade = round((1 - t) * 8) / 8
            self.glow(x, y, size, mix((0, 0, 0), color, fade))
            if t < 0.35:
                pygame.draw.circle(self.screen, mix(color, WHITE, 0.8), (int(x), int(y)), int(size * 0.35 * (1 - t / 0.35)))
            ring = int(size * (0.3 + t * 0.9))
            pygame.draw.circle(self.screen, mix(color, WHITE, 0.4 * fade), (int(x), int(y)), ring, max(1, int(5 * (1 - t))))

    def draw_flight(self):
        self.draw_space()
        # the planet ahead gets bigger as you get closer
        t = clamp(self.flight_t / self.flight_len, 0, 1)
        r = int(lerp(14, 220, t ** 2) + self.land_t * 300)
        px = int(lerp(W + 10, W - 120, t) - self.land_t * 120)
        self.draw_orb(px, (HUD_H + H) // 2, r, self.planet)
        for rk in self.rocks:
            art = pygame.transform.rotate(rk["art"], -math.degrees(rk["a"]))
            self.screen.blit(art, art.get_rect(center=(round(rk["x"]), round(rk["y"]))))
        for f in self.fighters:
            self.draw_fighter(f["x"], f["y"], f["flash"] > 0, f["heavy"])
        for s in self.shots:
            self.glow(s[0] - 8, s[1], 16, (30, 130, 70))
            pygame.draw.line(self.screen, (110, 255, 160), (s[0] - 22, s[1]), (s[0], s[1]), 4)
            pygame.draw.line(self.screen, (235, 255, 240), (s[0] - 14, s[1]), (s[0], s[1]), 2)
        for s in self.enemy_shots:
            d = math.hypot(s[2], s[3]) or 1
            tail = (s[0] - s[2] / d * 16, s[1] - s[3] / d * 16)
            self.glow(s[0], s[1], 20, (170, 40, 90))
            pygame.draw.line(self.screen, (255, 90, 150), tail, (s[0], s[1]), 4)
            pygame.draw.circle(self.screen, (255, 160, 200), (int(s[0]), int(s[1])), 5)
            pygame.draw.circle(self.screen, WHITE, (int(s[0]), int(s[1])), 3)
        if self.state == "play" and not self.dying and self.land_t < 1.2:
            if not (self.safe_t > 0 and int(self.safe_t * 12) % 2 == 1):
                scale = 1 - self.land_t * 0.6
                self.draw_ship(self.sx, self.sy, scale)
        # how far there is still to go
        bar = pygame.Rect(W // 2 - 150, H - 22, 300, 8)
        pygame.draw.rect(self.screen, (40, 40, 70), bar, border_radius=4)
        pygame.draw.rect(self.screen, self.planet["orb"], (bar.x, bar.y, int(bar.w * t), bar.h), border_radius=4)
        self.text(self.planet["name"], 22, (200, 200, 230), (bar.right + 10, bar.centery), "midleft")

    def draw_ship(self, x, y, scale=1.0):
        """Nova's comet ship with its engines burning. It leans when it climbs or dives."""
        lean = round(self.tilt * 4)
        flicker = math.sin(self.time * 40) * 0.5 + math.sin(self.time * 23) * 0.5
        # a comet tail: lights getting smaller and bluer
        for k in range(7, -1, -1):
            color = mix((120, 230, 255), (40, 40, 160), k / 7)
            wob = math.sin(self.time * 18 - k * 0.9) * k * 0.5 - self.tilt * k * 2.2
            self.glow(x - (44 + k * 9) * scale, y + wob * scale, (17 - k * 1.5) * scale, mix((0, 0, 0), color, 0.75 - k * 0.08))
        for d in (-1, 1):
            ey = y + (8 * d * (1 - abs(lean) * 0.05) - lean * 2) * scale
            length = (22 + flicker * 6) * scale
            ex = x - 41 * scale
            pygame.draw.polygon(self.screen, (90, 200, 255), [(ex, ey - 4 * scale), (ex - length, ey), (ex, ey + 4 * scale)])
            pygame.draw.polygon(self.screen, WHITE, [(ex, ey - 2 * scale), (ex - length * 0.55, ey), (ex, ey + 2 * scale)])
        if lean not in self.ship_tilts:
            w, h = self.ship_art.get_size()
            art = pygame.transform.smoothscale(self.ship_art, (w, int(h * (1 - abs(lean) * 0.05))))
            self.ship_tilts[lean] = pygame.transform.rotozoom(art, -lean * 2.6, 1)
        art = self.ship_tilts[lean]
        if scale != 1.0:
            art = pygame.transform.smoothscale(art, (max(1, int(art.get_width() * scale)), max(1, int(art.get_height() * scale))))
        self.screen.blit(art, art.get_rect(center=(round(x), round(y))))

    def draw_fighter(self, x, y, flash, heavy=False):
        x, y = round(x), round(y)
        burn = 12 + int(self.time * 20) % 3 * 2
        self.glow(x + 49, y, burn + 3, (190, 50, 130))
        art = self.fighter_art[1 if heavy else 0][1 if flash else 0]
        self.screen.blit(art, art.get_rect(center=(x, y)))
        pulse = int(5 + 3 * math.sin(self.time * 6 + y * 0.02))
        self.glow(x - 14, y, 10 + pulse, (110, 80, 10) if heavy else (30, 110, 30))

    # ---- planet

    def draw_planet(self):
        cam = round(self.cx)
        sky, far, near = self.backdrop(self.planet)
        self.screen.blit(sky, (0, 0))
        x = -int(cam * 0.3) % FAR_W
        self.screen.blit(far, (x - FAR_W, 0))
        self.screen.blit(far, (x, 0))
        x = -int(cam * 0.6) % FAR_W
        self.screen.blit(near, (x - FAR_W, GROUND_Y - NEAR_H))
        self.screen.blit(near, (x, GROUND_Y - NEAR_H))
        self.draw_ground(cam)
        for ledge in self.ledges:
            if -ledge.w < ledge.x - cam < W:
                self.draw_ledge(ledge, cam)
        for p in self.pickups:
            bob = math.sin(self.time * 4 + p[0]) * 4
            if p[2] < 9 or int(self.time * 8) % 2:
                pygame.draw.circle(self.screen, (120, 255, 160), (round(p[0] - cam), round(p[1] + bob)), 10)
                pygame.draw.circle(self.screen, (220, 255, 230), (round(p[0] - cam - 3), round(p[1] + bob - 3)), 4)
        for s in self.raiders:
            if -80 < s.x - cam < W + 80:
                self.draw_raider(s, cam)
        if self.king and (self.king.alive):
            self.draw_king(self.king, cam)
        for b in self.bolts:
            self.draw_bolt(b, cam)
        if self.state in ("play", "won", "name", "dead") and not self.dying:
            if not (self.safe_t > 0 and int(self.safe_t * 12) % 2 == 1):
                self.draw_hero(cam)
        if self.state == "play" and not self.clear_t:
            self.draw_pointer(cam)

    def draw_ground(self, cam):
        pl = self.planet
        kind = pl["kind"]
        # what is at the bottom of the gaps
        pit = {"lava": (255, 110, 30), "ocean": (40, 70, 110), "swamp": (50, 80, 60), "clouds": None,
               "ice": (120, 160, 200), "desert": (150, 100, 60), "forest": (30, 40, 30),
               "station": (20, 20, 26)}[kind]
        if pit:
            glow = pit
            if kind == "lava":
                glow = mix((255, 80, 20), (255, 190, 60), 0.5 + 0.5 * math.sin(self.time * 3))
            pygame.draw.rect(self.screen, glow, (0, H - 26, W, 26))
        for x1, x2 in self.grounds:
            a, b = x1 - cam, x2 - cam
            if b < 0 or a > W:
                continue
            pygame.draw.rect(self.screen, pl["ground"], (a, GROUND_Y, b - a, H - GROUND_Y))
            left, right = max(0, a), min(W, b)
            if right > left:
                self.screen.blit(self.depth(), (left, GROUND_Y), (0, 0, right - left, H - GROUND_Y))
            pygame.draw.rect(self.screen, pl["edge"], (a, GROUND_Y, b - a, 8))
            pygame.draw.line(self.screen, mix(pl["ground"], INK, 0.3), (a, GROUND_Y), (a, H), 3)
            pygame.draw.line(self.screen, mix(pl["ground"], INK, 0.3), (b - 1, GROUND_Y), (b - 1, H), 3)
            if kind == "station":
                for x in range(int(x1 // 80 * 80), int(x2), 80):
                    if x1 <= x:
                        pygame.draw.line(self.screen, (80, 84, 96), (x - cam, GROUND_Y + 8), (x - cam, H), 2)
        for x, r in self.decor:
            sx = x - cam
            if not -20 < sx < W + 20 or not self.on_ground_at(x - 10) or not self.on_ground_at(x + 10):
                continue
            if kind == "desert":
                pygame.draw.ellipse(self.screen, (190, 150, 96), (sx, GROUND_Y + 14 + r * 20, 22, 8))
            elif kind == "ice":
                pygame.draw.circle(self.screen, (200, 220, 240), (int(sx), int(GROUND_Y + 20 + r * 20)), 4)
            elif kind in ("forest", "swamp"):
                for k in range(3):
                    pygame.draw.line(self.screen, pl["edge"], (sx + k * 4, GROUND_Y + 2), (sx + k * 4 - 3, GROUND_Y - 8 - r * 6), 2)
            elif kind == "lava":
                if r < 0.4:
                    pygame.draw.line(self.screen, (255, 120, 40), (sx, GROUND_Y + 20), (sx + 18, GROUND_Y + 34), 2)
            elif kind in ("clouds", "ocean"):
                pygame.draw.circle(self.screen, (150, 150, 166), (int(sx), GROUND_Y + 22), 3)

    def depth(self):
        """Shading that makes the ground darker the deeper it goes."""
        name = self.planet["name"]
        if name not in self.depths:
            surf = pygame.Surface((W, H - GROUND_Y), pygame.SRCALPHA)
            for y in range(H - GROUND_Y):
                pygame.draw.line(surf, (*INK, 10 + y * 2), (0, y), (W, y))
            self.depths[name] = surf
        return self.depths[name]

    def draw_ledge(self, ledge, cam):
        pl = self.planet
        r = pygame.Rect(ledge.x - cam, ledge.y, ledge.w, 16)
        pygame.draw.rect(self.screen, mix(pl["ground"], INK, 0.15), r, border_radius=5)
        pygame.draw.rect(self.screen, pl["edge"], (r.x, r.y, r.w, 5), border_radius=3)
        if pl["kind"] in ("station", "clouds", "ocean"):
            for k in (r.x + 20, r.right - 20):
                pygame.draw.circle(self.screen, (120, 220, 255), (k, r.bottom + 4), 4)

    def canvas(self, w, h, ox, oy):
        """A clean smooth canvas whose middle is at (ox, oy) on the screen."""
        if (w, h) not in self.pens:
            self.pens[w, h] = Pen(w, h, 2)
        pen = self.pens[w, h]
        pen.surf.fill((0, 0, 0, 0))
        pen.aim(ox, oy)
        return pen

    def stamp(self, pen, ox, oy):
        self.screen.blit(pen.done(), (ox - pen.size[0] // 2, oy - pen.size[1] // 2))

    def shadow(self, x, y, w):
        pygame.draw.ellipse(self.screen, mix(self.planet["ground"], INK, 0.45), (x - w // 2, y - 3, w, 7))

    def draw_blade(self, pen, hand, angle, facing, color, length=46, width=6):
        """A pointed crystal sword with a gold crossguard and a gem."""
        a = math.radians(angle)
        ux, uy = math.cos(a) * facing, math.sin(a)
        nx, ny = -uy, ux

        def p(along, side):
            return (hand[0] + ux * along + nx * side, hand[1] + uy * along + ny * side)
        edge = [p(4, -width * 0.6), p(length * 0.72, -width), p(length, 0), p(length * 0.72, width), p(4, width * 0.6)]
        pen.polygon(color, edge)
        pen.polygon(mix(color, WHITE, 0.62), [p(4, 0), p(length * 0.72, -width), p(length, 0)])
        pen.line(mix(color, WHITE, 0.85), p(8, -0.4), p(length * 0.8, -0.4), 0.8)
        pen.polygon(mix(color, INK, 0.55), edge, 1)
        pen.line((96, 60, 36), p(-9, 0), p(3, 0), 4)
        pen.line((150, 100, 56), p(-8, -0.6), p(2, -0.6), 1.4)
        pen.circle(GOLD, p(-10.5, 0), 2.6)
        pen.line((196, 150, 50), p(3, -10), p(3, 10), 4.4)
        pen.line(GOLD, p(3.4, -9.4), p(3.4, 9.4), 2.6)
        pen.circle(mix(color, WHITE, 0.2), p(3.4, 0), 2.2)

    def swing_angle(self, progress):
        """Blade angle (degrees, 0 = straight ahead, -90 = up) through a swing."""
        return lerp(-120, 40, progress)

    def draw_hero(self, cam):
        x, y = round(self.px) - cam, round(self.py)
        f = self.facing
        cx = x + PW // 2
        moving = self.standing and abs(self.vx) > 10
        step = math.sin(self.run_t * 14) if moving else 0
        top = y - abs(step) * 1.5 if moving else y + math.sin(self.time * 3) * 0.6
        if self.standing:
            self.shadow(cx, y + PH, 30)
        pen = self.canvas(150, 150, cx, y + 28)
        suit, suit_dk = (40, 172, 162), (24, 112, 120)
        armor, gold, cape = (236, 240, 248), GOLD, (230, 70, 64)
        # a red cape flying out behind
        wave = math.sin(self.time * 9 + self.run_t * 4) * 3
        flow = 4 + min(10, abs(self.vx) * 0.035) + (6 if not self.standing else 0)
        cloth = [(cx + 3 * f, top + 18), (cx - 5 * f, top + 18), (cx - (13 + flow) * f, top + 40 + wave),
                 (cx - (16 + flow) * f, top + 50 + wave * 0.5), (cx - (8 + flow * 0.6) * f, top + 46),
                 (cx - (3 + flow * 0.3) * f, top + 49 - wave * 0.4), (cx + 1 * f, top + 38)]
        pen.polygon(mix(cape, INK, 0.3), cloth)
        pen.polygon(cape, cloth[:3] + [(cx - (9 + flow) * f, top + 41 + wave), (cx - 2 * f, top + 30)])
        pen.line(mix(cape, INK, 0.45), (cx - 5 * f, top + 26), (cx - (11 + flow * 0.8) * f, top + 46 + wave * 0.6), 1)
        # jetpack on the back, with a flame when Nova is in the air
        pack = cx - 17 if f > 0 else cx + 9
        pen.part((150, 162, 186), (pack, top + 19, 8, 17), 3)
        pen.rect(suit, (pack + 1.5, top + 22, 5, 2.4), 1)
        if not self.standing:
            fl = 7 + math.sin(self.time * 40) * 2
            pen.polygon((255, 170, 60), [(pack + 1, top + 36), (pack + 4, top + 36 + fl), (pack + 7, top + 36)])
            pen.polygon((255, 240, 170), [(pack + 2.5, top + 36), (pack + 4, top + 36 + fl * 0.6), (pack + 5.5, top + 36)])
        # the arm behind
        pen.limb(suit_dk, (cx - 3 * f, top + 23), (cx - 6 * f, top + 34), 5)
        pen.ball(armor, (cx - 6 * f, top + 34.5), 2.8)
        # legs and boots
        for d in (-1, 1):
            if self.standing:
                fx, fy = cx + d * 4 + step * 6 * d, y + 53
            else:
                fx, fy = cx + d * 3 + 3 * f, y + 50
            pen.limb(suit if d == f else suit_dk, (cx + d * 4, top + 40), (fx, fy), 6.5)
            pen.part(armor, (fx - 5 + 1.5 * f, fy - 1, 10, 7), 3)
            pen.rect(gold, (fx - 4.5 + 1.5 * f, fy - 1, 9, 1.6), 1)
        # space suit with a white chest plate, a gold star and a belt
        pen.part(suit, (x + 3, top + 18, PW - 6, 25), 7)
        pen.part(armor, (cx - 7 + f, top + 20.5, 14, 12), 4)
        pen.star(gold, (cx + f, top + 26.5), 4.2)
        pen.rect((36, 44, 70), (x + 3, top + 35.5, PW - 6, 4), 1)
        pen.rect(gold, (cx - 2.5 + 2 * f, top + 35, 5, 5), 1)
        # round helmet with a glass front: Nova's face shows through
        pen.line((150, 162, 186), (cx - 4 * f, top - 1), (cx - 8 * f, top - 9), 1.4)
        pen.star(gold, (cx - 8 * f, top - 10), 3.6)
        pen.ball(armor, (cx, top + 8.5), 12.5)
        pen.arc(suit, (cx - 12, top - 3.5, 24, 24), 1.2, 2.2, 2.2)
        pen.circle((28, 40, 66), (cx + 3 * f, top + 9.5), 8.8)
        pen.circle(SKIN, (cx + 3 * f, top + 10), 7.4)
        pen.polygon((120, 70, 40), [(cx + 3 * f - 7, top + 7), (cx + 3 * f - 4, top + 3), (cx + 3 * f + 5, top + 3),
                                    (cx + 3 * f + 7.4, top + 7), (cx + 5 * f, top + 5.4)])
        pen.ellipse(INK, (cx + 6 * f - 1.4, top + 7.6, 2.8, 3.8))
        pen.circle(WHITE, (cx + 6 * f - 0.4, top + 8.2), 0.8)
        pen.circle((255, 160, 150), (cx + 3 * f, top + 13), 1.6)
        pen.arc(INK, (cx + 5 * f - 3, top + 10, 6, 5), math.pi * 1.1, math.pi * 1.9, 0.9)
        pen.arc((220, 245, 255), (cx + 3 * f - 7.4, top + 2.6, 14.8, 14.8), 1.7, 2.9, 1.2)
        pen.ball(suit, (cx - 7 * f, top + 10), 3.4)
        # the sword arm
        shoulder = (cx + 1 * f, top + 22)
        hand = (cx + 8 * f, top + 28)
        if self.swing_t > 0:
            prog = 1 - self.swing_t / SWORD_TIME
            for k in range(1, 4):
                ang = self.swing_angle(max(0.0, prog - k * 0.12))
                a = math.radians(ang)
                tip = (hand[0] + math.cos(a) * 46 * f, hand[1] + math.sin(a) * 46)
                pen.line(mix(HERO_BLADE, (255, 255, 255), 0.3), hand, tip, max(1, 6 - k * 2))
            angle = self.swing_angle(prog)
        elif self.cool_t > 0:
            angle = 40
        else:
            angle = -70 + math.sin(self.time * 3) * 4
        elbow = (lerp(shoulder[0], hand[0], 0.5) - 1 * f, lerp(shoulder[1], hand[1], 0.5) + 3)
        pen.limb(suit, shoulder, elbow, 5.4)
        pen.limb(suit, elbow, hand, 5)
        pen.ball(armor, (cx + 1 * f, top + 21), 5)
        self.draw_blade(pen, hand, angle, f, HERO_BLADE)
        pen.ball(armor, hand, 3.2)
        self.stamp(pen, cx, y + 28)

    def draw_raider(self, s, cam):
        r = s.rect().move(-cam, 0)
        f = s.facing
        cx = r.centerx
        kind = s.kind
        skin = {"acolyte": (136, 86, 188), "thrower": (214, 104, 64), "lightning": (76, 120, 214),
                "brute": (78, 146, 96), "assassin": (180, 64, 128)}[kind]
        gear = {"acolyte": (70, 64, 100), "thrower": (110, 70, 44), "lightning": (36, 48, 116),
                "brute": (96, 86, 76), "assassin": (46, 32, 56)}[kind]
        if s.flash > 0:
            skin = gear = (240, 240, 240)
        dark = mix(skin, INK, 0.45)
        step = math.sin(s.walk_t * 3)
        top, bot = r.top, r.bottom
        mid = top + 28
        self.shadow(cx, bot, r.w + 8)
        pen = self.canvas(160, 150, cx, mid)
        ey = top + 15
        # things behind the body: hoods, hair, headband tails, antennae, the far arm
        if kind == "lightning":
            pen.polygon(mix(gear, INK, 0.2), [(r.left - 4, top + 16), (cx - 7 * f, top - 20), (r.right + 4, top + 16)])
            pen.polygon(gear, [(r.left - 1, top + 14), (cx - 7 * f, top - 18), (cx + 2 * f, top + 10)])
            pen.ball((190, 220, 255), (cx - 7 * f, top - 20), 3)
        elif kind == "assassin":
            sway = math.sin(self.time * 7) * 2
            pen.polygon(gear, [(cx - 6 * f, top + 2), (cx - 22 * f, top + 9 + sway), (cx - 19 * f, top + 15 + sway), (cx - 7 * f, top + 10)])
            for d in (-1, 1):
                pen.polygon(skin, [(cx + d * 9, top + 8), (cx + d * 17, top - 4), (cx + d * 13, top + 12)])
        elif kind == "thrower":
            sway = math.sin(self.time * 8) * 2
            pen.polygon((222, 60, 52), [(cx - 9 * f, top + 6), (cx - 22 * f, top + 3 + sway), (cx - 20 * f, top + 9 + sway), (cx - 9 * f, top + 10)])
        if kind in ("acolyte", "thrower"):
            for d in (-1, 1):
                tip = (cx + d * 10, top - 6)
                pen.line(dark, (cx + d * 5, top + 6), tip, 2.6)
                pen.ball(GOLD, tip, 3.2)
        pen.limb(dark, (cx - 4 * f, top + 28), (cx - 8 * f, top + 39), 5)
        pen.ball(gear, (cx - 8 * f, top + 39.5), 3)
        # legs and boots
        for d in (-1, 1):
            fx = cx + d * 5 + step * 6 * d
            pen.limb(dark, (cx + d * 5, bot - 18), (fx, bot - 4), 6.5)
            pen.part(gear, (fx - 5 + 1.5 * f, bot - 6, 10, 6.5), 3)
        if kind == "lightning":   # a long robe with a gold hem
            robe = [(r.left + 1, top + 28), (r.right - 1, top + 28), (r.right + 4, bot - 7), (r.left - 4, bot - 7)]
            pen.polygon(gear, robe)
            pen.line(GOLD, (r.left - 4, bot - 8), (r.right + 4, bot - 8), 1.6)
            pen.line(mix(gear, WHITE, 0.25), (cx, top + 32), (cx, bot - 9), 1.2)
        # the round one-eyed body
        pen.part(skin, (r.left, top + 2, r.w, r.h - 14), 12)
        pen.ellipse(mix(skin, WHITE, 0.22), (cx - 6 + 3 * f, top + 30, 12, 12))
        if kind == "brute":
            pen.part(gear, (r.left - 1, top + 34, r.w + 2, 8), 3)
            pen.part(GOLD, (cx - 5, top + 34, 10, 8), 2)
            pen.circle(INK, (cx - 1.6, top + 37.4), 1.1)
            pen.circle(INK, (cx + 1.6, top + 37.4), 1.1)
            pen.line(mix(skin, INK, 0.3), (cx - 4 * f, top + 22), (cx - 9 * f, top + 30), 1)
        elif kind == "thrower":   # a belt of throwing blades across the chest
            pen.line(gear, (r.left + 2, top + 20), (r.right - 2, top + 40), 4)
            for k in (0.25, 0.5, 0.75):
                bx, by = lerp(r.left + 2, r.right - 2, k), lerp(top + 20, top + 40, k)
                pen.polygon((220, 226, 236), [(bx - 2, by - 1), (bx, by - 6), (bx + 2, by - 1)])
            pen.part(gear, (r.left, top + 38, r.w, 5), 2)
        elif kind == "lightning":
            pen.part(gear, (r.left, top + 27, r.w, 6), 3)
            pen.ball((150, 220, 255), (cx, top + 30), 2.6)
        elif kind == "assassin":
            pen.line(gear, (r.left + 2, top + 40), (r.right - 2, top + 22), 3.4)
            pen.part(gear, (r.left, top + 37, r.w, 5), 2)
        else:   # acolyte: a chest plate and a belt
            pen.part(gear, (r.left + 2, top + 29, r.w - 4, 9), 4)
            pen.part(gear, (r.left, top + 38, r.w, 5), 2)
            pen.rect(GOLD, (cx - 3, top + 38, 6, 5), 1)
        # mouth: teeth, tusks or a mask
        mx = cx + 3 * f
        if kind == "assassin":
            pen.part(gear, (r.left, top + 21, r.w, 8), 4)
        else:
            pen.rect(INK, (mx - 6, top + 24, 12, 4.4), 2)
            for k in (-4, 0, 4):
                pen.polygon(WHITE, [(mx + k - 1.6, top + 24), (mx + k + 1.6, top + 24), (mx + k, top + 27)])
            if kind == "brute":
                for d in (-1, 1):
                    pen.polygon((240, 232, 210), [(mx + d * 5 - 1.6, top + 28.4), (mx + d * 6.4, top + 20), (mx + d * 5 + 1.8, top + 28.4)])
        # the big eye, under an angry brow
        pen.circle(mix(skin, INK, 0.3), (mx, ey), 9.2)
        pen.circle(WHITE, (mx, ey), 8)
        iris = {"lightning": (120, 220, 255), "assassin": (255, 220, 80)}.get(kind, RAIDER_BLADE)
        pen.circle(iris, (mx + 2 * f, ey + 0.5), 5)
        pen.circle(INK, (mx + 3 * f, ey + 0.5), 2.8)
        pen.circle(WHITE, (mx + 1 * f, ey - 2.4), 1.5)
        pen.polygon(dark, [(mx - 9 * f, ey - 9), (mx + 10 * f, ey - 3), (mx + 10 * f, ey - 7.4), (mx - 8 * f, ey - 12.6)])
        # hats, helmets and horns
        if kind == "acolyte":
            pen.part(gear, (r.left + 2, top - 1, r.w - 4, 6), 3)
            pen.polygon(mix(gear, WHITE, 0.25), [(cx - 6 * f, top - 1), (cx - 1 * f, top - 7), (cx + 4 * f, top - 1)])
        elif kind == "thrower":
            pen.part((222, 60, 52), (r.left, top + 4, r.w, 5), 2)
        elif kind == "lightning":
            pen.part(gear, (r.left - 3, top + 3, r.w + 6, 5), 2)
            pen.star(GOLD, (cx, top + 5.5), 2.6)
        elif kind == "brute":
            for d in (-1, 1):
                horn = [(cx + d * 6, top + 6), (cx + d * 12, top - 5), (cx + d * 22, top - 10), (cx + d * 16, top - 2), (cx + d * 14, top + 6)]
                pen.polygon((236, 226, 200), horn)
                pen.polygon((190, 176, 150), horn[2:], 0)
        # shoulder armour
        pen.ball(gear, (cx + f * (r.w / 2 - 2), top + 28), 6)
        hand = (cx + 9 * f, top + 30)
        arm_from = (cx + 3 * f, top + 27)
        if kind == "lightning":
            pen.limb(dark, arm_from, hand, 4.6)
            if s.state == "windup":
                for _ in range(3):
                    a = random.uniform(0, math.tau)
                    pen.line((200, 180, 255), hand, (hand[0] + math.cos(a) * 14, hand[1] + math.sin(a) * 14), 2)
            pen.circle((120, 180, 255), hand, 5.4)
            pen.circle((220, 240, 255), hand, 3)
        elif kind == "thrower" and s.state == "throwing":
            pen.limb(dark, arm_from, hand, 4.6)
            pen.ball(gear, hand, 3)
        else:
            if s.state == "windup":
                angle = -120 + math.sin(self.time * 30) * 3
            elif s.state == "swing":
                angle = self.swing_angle(1 - s.t / max(s.swing_len, 0.01))
            else:
                angle = -60
            length = 54 if kind == "brute" else 44
            pen.limb(dark, arm_from, hand, 4.6)
            self.draw_blade(pen, hand, angle, f, RAIDER_BLADE, length, 10 if kind == "brute" else 6)
            pen.ball(gear, hand, 3.1)
        self.stamp(pen, cx, mid)
        if s.state == "windup" and kind not in ("lightning",):
            self.text("!", 38, (255, 90, 80), (cx, top - 26), "center", shadow=True)
        if s.max_hp > 1:
            for i in range(s.hp):
                pygame.draw.rect(self.screen, (255, 90, 90), (cx - s.max_hp * 4 + i * 8, top - 12 - (12 if kind == "lightning" else 0), 6, 4))

    def draw_king(self, v, cam):
        r = v.rect().move(-cam, 0)
        f = v.facing
        cx = r.centerx
        hit = v.flash > 0
        armor = (240, 240, 240) if hit else (92, 62, 146)
        dark = (46, 30, 80)
        face = WHITE if hit else (206, 186, 236)
        step = math.sin(v.walk_t * 2.4)
        if v.state == "crouch":
            r = r.move(0, 10)
        top, bot = r.top, r.bottom
        mid = top + 30
        self.shadow(cx, GROUND_Y, 54)
        pen = self.canvas(200, 190, cx, mid)
        # a royal cape: crimson outside, dark inside, gold along the hem
        sway = math.sin(self.time * 2) * 4
        left, right = cx - 30 - f * 12 + sway, cx + 30 - f * 12 + sway
        hem = [(lerp(right, left, k / 6), bot - (2 if k % 2 == 0 else 12)) for k in range(7)]
        pen.polygon((60, 14, 40), [(cx - 20, top + 22), (cx + 20, top + 22)] + hem)
        pen.polygon((168, 30, 64), [(cx - 18 * f, top + 22), (cx - 4 * f, top + 22)] + [p for p in hem if (p[0] - cx) * f < -2])
        for a, b in zip(hem, hem[1:]):
            pen.line(GOLD, a, b, 1.6)
        # the far arm
        pen.limb(dark, (cx - 6 * f, top + 30), (cx - 12 * f, top + 48), 7)
        pen.ball((200, 160, 60), (cx - 12 * f, top + 49), 4.4)
        # legs and armoured boots
        for d in (-1, 1):
            fx = cx + d * 7 + step * 7 * d
            pen.limb(dark, (cx + d * 7, bot - 28), (fx, bot - 5), 9)
            pen.part((64, 46, 96), (fx - 7 + 2 * f, bot - 8, 14, 8), 3)
            pen.rect(GOLD, (fx - 6.5 + 2 * f, bot - 8, 13, 1.8), 1)
        # armour: plate skirt, chest plate with a glowing gem, gold trim
        pen.part(armor, (cx - 18, top + 52, 36, 12), 4)
        for k in (-9, 0, 9):
            pen.line(mix(armor, INK, 0.4), (cx + k, top + 54), (cx + k, top + 63), 1)
        pen.part(armor, (cx - 16, top + 23, 32, 32), 9)
        pen.polygon(mix(armor, WHITE, 0.25), [(cx - 11, top + 27), (cx, top + 46), (cx + 11, top + 27)])
        pen.polygon(armor, [(cx - 7, top + 28), (cx, top + 40), (cx + 7, top + 28)])
        pen.part(GOLD, (cx - 16, top + 50, 32, 5), 2)
        pen.polygon((40, 140, 100), [(cx, top + 30), (cx + 6.4, top + 38), (cx, top + 46), (cx - 6.4, top + 38)])
        pen.polygon((130, 255, 196), [(cx, top + 31.4), (cx + 4.4, top + 38), (cx, top + 40), (cx - 4.4, top + 38)])
        pen.part(dark, (cx - 10, top + 20, 20, 5), 2)
        # big spiked shoulder plates
        for d in (-1, 1):
            sx = cx + d * 17
            pen.polygon(GOLD, [(sx - 3, top + 22), (sx + d * 10, top + 8), (sx + d * 4, top + 24)])
            pen.ball(armor, (sx, top + 27), 9)
            pen.arc(GOLD, (sx - 9, top + 18, 18, 18), 0.3, math.pi - 0.3, 1.6)
        # a pale alien face: glowing eyes, angry brows, a grin and a pointy beard
        pen.polygon((70, 44, 100), [(cx + 3 * f - 5, top + 21), (cx + 3 * f + 5, top + 21), (cx + 3 * f + 1, top + 33)])
        pen.ball(face, (cx, top + 13), 14)
        for d in (-1, 1):
            ex = cx + 3 * f + d * 5
            pen.circle((20, 90, 60), (ex, top + 12), 3.6)
            pen.circle((130, 255, 190), (ex, top + 12), 2.6)
            pen.circle(WHITE, (ex - 0.8, top + 11), 0.9)
            pen.polygon((70, 44, 100), [(ex - 4.4, top + 6.4 - d * 1.4), (ex + 4.4, top + 6.4 + d * 1.4), (ex + 4.4, top + 8.4 + d * 1.4), (ex - 4.4, top + 8.4 - d * 1.4)])
        pen.ellipse(INK, (cx + 3 * f - 7, top + 17, 14, 6))
        pen.rect(WHITE, (cx + 3 * f - 5.6, top + 17, 11.2, 2.4), 1)
        # a tall gold crown with three gems
        crown = [(cx - 14, top + 4), (cx - 16, top - 14), (cx - 7, top - 5), (cx, top - 19),
                 (cx + 7, top - 5), (cx + 16, top - 14), (cx + 14, top + 4)]
        pen.polygon((196, 146, 40), crown)
        pen.polygon(GOLD, [(cx - 13, top + 1), (cx - 14.6, top - 11), (cx - 7, top - 3), (cx, top - 16),
                           (cx + 7, top - 3), (cx + 14.6, top - 11), (cx + 13, top + 1)])
        pen.rect((196, 146, 40), (cx - 14, top + 1, 28, 3.4), 1)
        for k, c in ((-10, RAIDER_BLADE), (0, (120, 255, 190)), (10, RAIDER_BLADE)):
            pen.ball(c, (cx + k, top - 2), 2.4)
        for tip in ((cx - 16, top - 14), (cx, top - 19), (cx + 16, top - 14)):
            pen.ball(GOLD, tip, 1.8)
        # the sword arm
        hand = (cx + 14 * f, top + 40)
        pen.limb(dark, (cx + 4 * f, top + 30), hand, 8)
        if v.has_sword and v.state != "dead":
            if v.state == "windup":
                angle = -125
            elif v.state == "slash":
                angle = self.swing_angle(1 - v.t / 0.22)
            elif v.state in ("push_windup", "throw_windup"):
                angle = -170
            else:
                angle = -55
            self.draw_blade(pen, hand, angle, f, RAIDER_BLADE, 58, 7)
        pen.ball((200, 160, 60), hand, 4.6)
        if v.state == "push_windup":
            pen.circle((180, 200, 255), (hand[0] + 10 * f, hand[1] - 6), 10 + int(math.sin(self.time * 30) * 4), 2)
        self.stamp(pen, cx, mid)
        if v.state in ("windup", "push_windup", "throw_windup", "crouch"):
            self.text("!", 44, (255, 90, 80), (cx, top - 30), "center", shadow=True)
        if v.state == "stun":
            for k in range(3):
                a = self.time * 5 + k * 2.1
                pygame.draw.circle(self.screen, GOLD, (cx + int(math.cos(a) * 18), top - 8 + int(math.sin(a) * 5)), 4)

    def draw_bolt(self, b, cam):
        x, y = round(b.x - cam), round(b.y)
        if b.kind in ("sword", "king_sword"):
            spin = self.time * 18
            n = 30 if b.kind == "sword" else 38
            color = HERO_BLADE if b.friendly else RAIDER_BLADE
            hand = (x - math.cos(spin) * n / 2, y - math.sin(spin) * n / 2)
            pen = self.canvas(90, 90, x, y)
            self.draw_blade(pen, hand, math.degrees(spin), 1, color, n)
            self.stamp(pen, x, y)
        elif b.kind == "lightning":
            color = (170, 220, 255) if b.friendly else (200, 170, 255)
            pts = []
            for k in range(7):
                pts.append((x - 24 + k * 8, y + random.randint(-7, 7)))
            pygame.draw.lines(self.screen, color, False, pts, 4)
            pygame.draw.lines(self.screen, WHITE, False, pts, 1)
        elif b.kind == "push":
            rr = b.rect().move(-cam, 0)
            for k in range(3):
                pygame.draw.arc(self.screen, (190, 210, 255), rr.inflate(k * 12, 0).move(-k * 6 * (1 if b.vx > 0 else -1), 0),
                                -1.2 if b.vx > 0 else 1.9, 1.2 if b.vx > 0 else 4.4, 3)
        elif b.kind == "shock":
            rr = b.rect().move(-cam, 0)
            pygame.draw.polygon(self.screen, (220, 220, 230), [(rr.left, rr.bottom), (rr.centerx, rr.top), (rr.right, rr.bottom)])
            pygame.draw.polygon(self.screen, (150, 150, 170), [(rr.left, rr.bottom), (rr.centerx, rr.top), (rr.right, rr.bottom)], 2)

    def draw_pointer(self, cam):
        """An arrow at the edge of the screen pointing to the nearest raiders you can't see."""
        targets = [s.rect().centerx for s in self.raiders]
        if not targets:
            return
        lx = self.px + PW / 2
        tx = min(targets, key=lambda t: abs(t - lx))
        if cam - 10 < tx < cam + W + 10:
            return
        right = tx > lx
        x = W - 24 if right else 24
        y = H // 2
        bob = math.sin(self.time * 6) * 5
        d = 1 if right else -1
        pygame.draw.polygon(self.screen, (255, 90, 80), [(x + d * (14 + bob), y), (x - d * (6 - bob), y - 16),
                                                          (x - d * (6 - bob), y + 16)])

    # ---- HUD and screens

    def draw_hud(self):
        pygame.draw.rect(self.screen, (12, 10, 26), (0, 0, W, HUD_H))
        pygame.draw.line(self.screen, (90, 80, 150), (0, HUD_H - 1), (W, HUD_H - 1), 2)
        self.text(f"Level {self.level}/{LAST_LEVEL}", 32, WHITE, (14, 8))
        self.text(f"Score {self.score}", 26, GOLD, (14, 34))
        # health
        for i in range(MAX_HEALTH):
            color = (90, 220, 255) if i < self.health else (50, 50, 80)
            pygame.draw.rect(self.screen, color, (196 + i * 26, 12, 20, 12), border_radius=3)
        self.text(f"Lives {self.lives}", 26, (255, 170, 200), (196, 34))
        if self.phase == "flight":
            self.text(f"Flying to {self.planet['name']}", 28, (200, 210, 255), (W - 14, 18), "topright")
        elif self.king and self.king.alive:
            v = self.king
            self.text("The Raider King", 26, (255, 150, 150), (W - 324, 8))
            bar = pygame.Rect(W - 324, 30, 310, 14)
            pygame.draw.rect(self.screen, (60, 20, 26), bar, border_radius=5)
            pygame.draw.rect(self.screen, RAIDER_BLADE, (bar.x, bar.y, int(bar.w * v.hp / KING_HP), bar.h), border_radius=5)
            pygame.draw.rect(self.screen, WHITE, bar, 1, border_radius=5)
        else:
            self.text(self.planet["name"], 28, (200, 210, 255), (W - 14, 8), "topright")
            self.text(f"Raiders left {len(self.raiders)}", 26, (255, 150, 150), (W - 14, 34), "topright")

    def dim(self, alpha=200):
        shade = pygame.Surface((W, H))
        shade.fill((8, 6, 22))
        shade.set_alpha(alpha)
        self.screen.blit(shade, (0, 0))

    def glowing(self, msg, size, y):
        glow = 150 + int(80 * (0.5 + 0.5 * math.sin(self.time * 3)))
        self.text(msg, size, (glow, glow, 255), (W // 2, y), "center")

    def draw_title(self):
        self.text("QUEST TO SAVE THE GALAXY", 84, GOLD, (W // 2, 74), "center", shadow=True)
        self.text("Nova against the Raiders", 36, (200, 210, 255), (W // 2, 128), "center")
        lines = [
            ("In space", "arrow keys fly - Space fires your lasers"),
            ("Left / Right", "run on a planet"),
            ("Up", "jump - Down drops through a ledge"),
            ("Space", "swing your crystal sword"),
            ("Good timing", "swing at thrown swords and lightning to send them back"),
            ("P / Esc", "pause"),
        ]
        for i, (key, what) in enumerate(lines):
            y = 168 + i * 32
            self.text(key, 30, GOLD, (W // 2 - 140, y), "topright")
            self.text(what, 28, (226, 222, 240), (W // 2 - 120, y + 2))
        self.text(f"Beat every raider on {LAST_LEVEL - 1} planets, then face the Raider King in the Raider Fortress",
                  27, (255, 170, 200), (W // 2, 372), "center")
        if self.rankings():
            score, level, name = self.rankings()[0]
            self.text(f"Best so far: {score} by {name or '?'} (level {level})",
                      26, GOLD, (W // 2, 404), "center")
        self.glowing("Press SPACE to fly", 46, 552)

    def draw_won(self):
        self.dim(200)
        self.text("THE GALAXY IS FREE!", 76, GOLD, (W // 2, 150), "center", shadow=True)
        self.text("You beat the Raider King in the Raider Fortress.", 34, WHITE, (W // 2, 214), "center")
        self.text("Nova flies home, faster than a comet.", 30, (200, 210, 255), (W // 2, 254), "center")
        self.draw_ship(W // 2 + math.sin(self.time) * 60, 320)
        self.text(f"Score  {self.score}", 56, WHITE, (W // 2, 390), "center")
        self.glowing("Press Enter", 40, 470)

    def draw_name(self):
        self.dim(225)
        won = self.king is not None and not self.king.alive
        self.text("YOU WON!" if won else "THE RAIDERS GOT YOU!", 64, (255, 150, 120), (W // 2, 110), "center")
        self.text(f"Score  {self.score}", 56, WHITE, (W // 2, 180), "center")
        self.text(f"You reached level {self.level}", 30, (210, 206, 236), (W // 2, 222), "center")
        self.text("Pick a nickname (not your real name):", 30, (190, 184, 230), (W // 2, 290), "center")
        box = pygame.Rect(W // 2 - 200, 314, 400, 58)
        pygame.draw.rect(self.screen, (20, 18, 50), box, border_radius=8)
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
            self.scroll = rows.index(self.mine) - VISIBLE_RANKINGS // 2
        self.scroll = clamp(self.scroll, 0, most)
        mine_at = rows.index(self.mine) if self.mine in rows else -1
        for i in range(self.scroll, min(len(rows), self.scroll + VISIBLE_RANKINGS)):
            score, level, name = rows[i]
            self.text(f"{i + 1}.   {name or '?'}   {score} points   (level {level})", 28,
                      GOLD if i == mine_at else (220, 216, 236),
                      (W // 2, top + (i - self.scroll) * 32), "center")
        if most:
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
    pygame.display.set_caption("Quest to Save the Galaxy")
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
