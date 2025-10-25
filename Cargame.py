import os
import sys
import math
import random
import time
import json
import pygame
from pygame import gfxdraw
# ----------------------------- Configuration -----------------------------
ASSETS_DIR = os.path.join(os.path.dirname(__file__), 'assets')
HIGHSCORE_FILE = os.path.join(ASSETS_DIR, 'highscores.json')

SCREEN_WIDTH = 900
SCREEN_HEIGHT = 600
FPS = 60
LANE_COUNT = 4  # number of lanes on the highway
LANE_MARGIN = 80
ROAD_WIDTH = SCREEN_WIDTH - LANE_MARGIN * 2
LANE_WIDTH = ROAD_WIDTH // LANE_COUNT

# colors
COLOR_BG = (18, 18, 26)
COLOR_ROAD = (40, 40, 48)
COLOR_LANE = (200, 200, 200)
COLOR_TEXT = (240, 240, 240)

# Player / physics tuning
PLAYER_START_X = SCREEN_WIDTH // 2
PLAYER_START_Y = SCREEN_HEIGHT - 140
PLAYER_MAX_SPEED = 30.0   # tuned for visually satisfying range
PLAYER_MIN_SPEED = 6.0
PLAYER_ACCEL = 18.0       # world units per second^2 (applied using dt)
PLAYER_BRAKE = 36.0       # stronger braking
PLAYER_DRAG = 6.0         # natural drag force
PLAYER_LATERAL_ACCEL = 2200.0  # lateral control acceleration (px/s^2)
PLAYER_LATERAL_FRICTION = 8.0   # lateral friction (reduces skid)
PLAYER_HANDLING = 6.0     # legacy parameter (kept for nominal values)
LANE_CHANGE_DURATION = 0.20  # baseline lane snap time (seconds)

# Enemy spawn
ENEMY_SPAWN_INTERVAL = 900  # in ms, base; decreases with difficulty
ENEMY_SPEED_BASE = 6.0

# Powerups
POWERUP_TYPES = ['nitro', 'shield']

# Near-miss bonus (combo-based)
NEAR_MISS_DISTANCE = 180  # vertical proximity in pixels to count as a near pass
NEAR_MISS_BONUS = 250
NEAR_MISS_COMBO_WINDOW = 1500  # ms window to chain combos
NEAR_MISS_MAX_COMBO = 6
NEAR_MISS_COMBO_MULT = 0.25  # each combo step adds 25% bonus

# -------------------------------------------------------------------------

pygame.mixer.pre_init(44100, -16, 2, 512)
pygame.init()
pygame.font.init()

# Screen and clock
screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
pygame.display.set_caption('Speed Rush: Extreme Highway')
clock = pygame.time.Clock()

# Load assets helper

def load_image(name, scale=None, colorkey=None):
    path = os.path.join(ASSETS_DIR, name)
    if not os.path.exists(path):
        return None
    img = pygame.image.load(path)
    # convert surfaces once for faster blitting
    try:
        img = img.convert_alpha()
    except Exception:
        img = img.convert()
    if scale:
        img = pygame.transform.smoothscale(img, scale)
    if colorkey is not None:
        img.set_colorkey(colorkey)
    return img


def load_sound(name):
    path = os.path.join(ASSETS_DIR, name)
    if not os.path.exists(path):
        return None
    return pygame.mixer.Sound(path)


# Assets placeholders (names for user to fill)
ASSET_LIST = {
    'player': 'car_player.png',
    'enemy_car': 'car_enemy.png',
    'enemy_truck': 'truck_enemy.png',
    'enemy_bus': 'bus_enemy.png',
    'road': 'road.png',
    'bg_music': 'music_loop.ogg',
    'engine': 'engine_loop.ogg',
    'crash': 'crash.wav',
    'nitro': 'nitro.wav',
    'shield': 'shield.wav',
    'nearmiss': 'nearmiss.wav',
    'font': 'arcade.ttf'
}

# Try to load assets; if missing, we'll fallback to simple shapes/silent sounds
images = {}
sounds = {}
for k, v in ASSET_LIST.items():
    if v.endswith('.png') or v.endswith('.jpg') or v.endswith('.jpeg'):
        images[k] = load_image(v)
    elif v.endswith('.ogg') or v.endswith('.wav') or v.endswith('.mp3'):
        sounds[k] = load_sound(v)
    else:
        # font or others
        pass

# Fonts
try:
    GAME_FONT = pygame.font.Font(os.path.join(ASSETS_DIR, ASSET_LIST['font']), 20)
except Exception:
    GAME_FONT = pygame.font.SysFont('Arial', 20)

# Music
if sounds.get('bg_music'):
    try:
        pygame.mixer.music.load(os.path.join(ASSETS_DIR, ASSET_LIST['bg_music']))
        pygame.mixer.music.set_volume(0.4)
    except Exception:
        pass

# Engine sound looping channel
engine_sound = sounds.get('engine')
if engine_sound:
    engine_chan = pygame.mixer.Channel(2)
    engine_chan.play(engine_sound, loops=-1)
    engine_chan.set_volume(0.5)
else:
    engine_chan = None

# Crash sound
crash_sound = sounds.get('crash')
nitro_sound = sounds.get('nitro')
shield_sound = sounds.get('shield')
nearmiss_sound = sounds.get('nearmiss')

# Utility: save/load highscores

def load_highscores():
    if not os.path.exists(HIGHSCORE_FILE):
        return []
    try:
        with open(HIGHSCORE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return []


def save_highscores(scores):
    os.makedirs(ASSETS_DIR, exist_ok=True)
    try:
        with open(HIGHSCORE_FILE, 'w', encoding='utf-8') as f:
            json.dump(scores, f, indent=2)
    except Exception as e:
        print('Failed to save highscores:', e)


# Game entities
class Particle:
    """Simple particle for nitro trails, sparks, and smoke.
    Lightweight particle with position, velocity, life and color.
    """
    def __init__(self, x, y, vx, vy, life, color, size):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.life = life
        self.max_life = life
        self.color = color
        self.size = size

    def update(self, dt):
        self.life -= dt
        self.x += self.vx * dt
        self.y += self.vy * dt

    def draw(self, surf):
        if self.life <= 0:
            return
        a = max(0, min(255, int(255 * (self.life / max(1e-6, self.max_life)))))
        col = (*self.color[:3], a) if len(self.color) == 4 else (*self.color, a)
        s = max(1, int(self.size * (self.life / max(1e-6, self.max_life))))
        surf_p = pygame.Surface((s*2, s*2), pygame.SRCALPHA)
        pygame.draw.circle(surf_p, col, (s, s), s)
        surf.blit(surf_p, (int(self.x - s), int(self.y - s)))


class ParticleSystem:
    def __init__(self):
        self.particles = []

    def emit(self, p: Particle):
        self.particles.append(p)

    def update(self, dt):
        for p in self.particles[:]:
            p.update(dt)
            if p.life <= 0:
                self.particles.remove(p)

    def draw(self, surf):
        for p in self.particles:
            p.draw(surf)


class Player:
    def __init__(self):
        self.image = images.get('player')
        self.width = 60
        self.height = 120
        self.x = PLAYER_START_X
        self.y = PLAYER_START_Y
        # longitudinal (forward) speed in arbitrary world units
        self.speed = 12.0
        # lateral velocity for drifting / smooth lane changes
        self.vx = 0.0
        self.lane = LANE_COUNT // 2
        # lane-change interpolation state
        self.start_x = self.x
        self.target_x = self.x
        self.lane_progress = 1.0  # 1.0 means not moving; 0..1 moving
        self.rect = pygame.Rect(0, 0, self.width, self.height)
        self.nitro = 0.0
        self.shield = 0
        self.last_lane_change_time = 0
        # particle system for nitro trails and collision sparks
        self.particles = ParticleSystem()
        # smooth HUD-interpolated displayed speed for needle animation
        self.display_speed = self.speed
        # cache scaled image to avoid per-frame scaling
        if self.image:
            try:
                self.scaled_image = pygame.transform.smoothscale(self.image, (self.width, self.height)).convert_alpha()
            except Exception:
                self.scaled_image = self.image
        else:
            self.scaled_image = None

    def update(self, dt, keys):
        # --- Longitudinal physics ---
        # Apply acceleration/brake as forces (units: px/s^2 scaled by dt)
        accel = 0.0
        if keys[pygame.K_UP] or keys[pygame.K_w]:
            accel += PLAYER_ACCEL
        if keys[pygame.K_DOWN] or keys[pygame.K_s]:
            accel -= PLAYER_BRAKE

        # Nitro adds a temporary speed multiplier
        nitro_boost = 0.0
        if self.nitro > 0:
            nitro_boost = 10.0  # boost in speed units
            self.nitro -= dt
            if self.nitro < 0:
                self.nitro = 0
            # emit nitro particles
            for i in range(2):
                jitter = random.uniform(-8, 8)
                p = Particle(self.x + jitter, self.y + self.height//2, random.uniform(-20,20), random.uniform(40,140), 0.4, (255,180,40), random.uniform(2,5))
                self.particles.emit(p)

        # drag proportional to speed
        drag = PLAYER_DRAG * (self.speed / max(1.0, PLAYER_MAX_SPEED))
        self.speed += (accel - drag) * dt
        self.speed = max(PLAYER_MIN_SPEED, min(PLAYER_MAX_SPEED + nitro_boost, self.speed))

        # --- Lateral physics (drifting and smooth lane changes) ---
        lateral_force = 0.0
        if keys[pygame.K_LEFT] or keys[pygame.K_a]:
            lateral_force -= PLAYER_LATERAL_ACCEL
        if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            lateral_force += PLAYER_LATERAL_ACCEL

        # update lateral velocity using forces
        self.vx += lateral_force * dt
        # friction
        self.vx -= self.vx * min(1.0, PLAYER_LATERAL_FRICTION * dt)

        # integrate position
        self.x += self.vx * dt

        # if not actively steering, softly snap to current lane center over time
        lane_center = LANE_MARGIN + self.lane * LANE_WIDTH + LANE_WIDTH // 2
        # compute difference and apply soft correction
        dx = lane_center - self.x
        # apply soft spring towards lane center (only when near center or not holding steering)
        if abs(dx) < LANE_WIDTH * 0.9:
            # spring force proportional to distance
            self.vx += (dx * 8.0) * dt

        # clamp within road boundaries
        min_x = LANE_MARGIN + 10
        max_x = LANE_MARGIN + ROAD_WIDTH - 10
        self.x = max(min_x, min(max_x, self.x))

        # lane_progress still used for keyboard lane change auto-snap (initiated elsewhere)
        if self.lane_progress < 1.0:
            self.lane_progress += dt / max(1e-6, LANE_CHANGE_DURATION)
            if self.lane_progress >= 1.0:
                self.lane_progress = 1.0
                self.x = self.target_x
            else:
                t = self.lane_progress
                # smoother easing (cubic)
                t = t * t * (3 - 2 * t)
                self.x = self.start_x + (self.target_x - self.start_x) * t
        # particle update (keep particles tied to player)
        self.particles.update(dt)

        # update rect
        self.rect.width = self.width
        self.rect.height = self.height
        self.rect.centerx = int(self.x)
        self.rect.centery = int(self.y)

        # smooth displayed speed for HUD needle animation
        self.display_speed += (self.speed - self.display_speed) * min(1.0, dt * 6.0)

    def draw(self, surf):
        # draw soft shadow under car
        shadow_surf = pygame.Surface((self.width, 18), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow_surf, (0, 0, 0, 100), shadow_surf.get_rect())
        surf.blit(shadow_surf, (int(self.x - self.width//2), int(self.y + self.height//2)+6))

        if self.scaled_image:
            # rotate slightly based on lateral velocity for leaning effect
            angle = max(-12, min(12, -self.vx * 0.6))
            try:
                img = pygame.transform.rotozoom(self.scaled_image, angle, 1.0)
            except Exception:
                img = pygame.transform.rotate(self.scaled_image, angle)
            rect = img.get_rect(center=(int(self.x), int(self.y)))
            surf.blit(img, rect)
        else:
            # draw a simple car shape
            pygame.draw.rect(surf, (50,200,50), self.rect, border_radius=8)

        # draw particles (nitro/sparks) behind car
        self.particles.draw(surf)


class Enemy:
    def __init__(self, kind='car'):
        self.kind = kind
        self.width = 60 if kind == 'car' else 90 if kind == 'truck' else 100
        self.height = 120 if kind == 'car' else 140
        self.lane = random.randint(0, LANE_COUNT-1)
        self.x = LANE_MARGIN + self.lane * LANE_WIDTH + LANE_WIDTH // 2
        self.y = -random.randint(100, 800)
        base = ENEMY_SPEED_BASE
        if kind == 'truck':
            base -= 1.2
        if kind == 'bus':
            base -= 0.8
        self.speed = base + random.random() * 2.0
        self.image = images.get('enemy_car') if kind == 'car' else images.get('enemy_truck') if kind == 'truck' else images.get('enemy_bus')
        self.rect = pygame.Rect(0,0,self.width,self.height)
        self.passed = False
        # cache scaled image for this enemy
        if self.image:
            try:
                self.scaled_image = pygame.transform.smoothscale(self.image, (self.width, self.height)).convert_alpha()
            except Exception:
                self.scaled_image = self.image
        else:
            self.scaled_image = None

    def update(self, dt, world_speed):
        # world_speed moves enemies down relative to player
        # speeds are treated as pixels per frame baseline; scale by dt*60 to maintain feel
        self.y += (self.speed + world_speed) * (dt * 60.0)
        self.rect.width = self.width
        self.rect.height = self.height
        self.rect.centerx = int(self.x)
        self.rect.centery = int(self.y)

    def draw(self, surf):
        if self.scaled_image:
            surf.blit(self.scaled_image, self.scaled_image.get_rect(center=(int(self.x), int(self.y))))
        else:
            color = (200,50,50) if self.kind == 'car' else (170,120,60)
            r = pygame.Rect(0,0,self.width,self.height)
            r.center = (int(self.x), int(self.y))
            pygame.draw.rect(surf, color, r, border_radius=8)
            pygame.draw.ellipse(surf, (0,0,0,100), (int(self.x - self.width//2), int(self.y + self.height//2)+4, self.width, 18))


class Powerup:
    def __init__(self, kind):
        self.kind = kind
        self.width = 48
        self.height = 48
        self.lane = random.randint(0, LANE_COUNT-1)
        self.x = LANE_MARGIN + self.lane * LANE_WIDTH + LANE_WIDTH // 2
        self.y = -random.randint(200, 1200)
        self.rect = pygame.Rect(0,0,self.width,self.height)
        self.image = images.get(kind)

    def update(self, dt, world_speed):
        # powerups drift down with world speed
        self.y += world_speed * (dt * 60.0)
        self.rect.centerx = int(self.x)
        self.rect.centery = int(self.y)

    def draw(self, surf):
        if self.image:
            img = pygame.transform.smoothscale(self.image, (self.width, self.height))
            surf.blit(img, img.get_rect(center=(int(self.x), int(self.y))))
        else:
            c = (50,200,250) if self.kind == 'nitro' else (250,200,50)
            r = pygame.Rect(0,0,self.width,self.height)
            r.center = (int(self.x), int(self.y))
            pygame.draw.ellipse(surf, c, r)


# Road background
class Road:
    def __init__(self):
        self.y = 0.0
        self.image = images.get('road')
        # create lane line pattern surface
        self.pattern = pygame.Surface((LANE_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        # precompute lane x positions for performance
        self.lane_x = [LANE_MARGIN + i * LANE_WIDTH for i in range(1, LANE_COUNT)]
        # pre-rendered background surface for faster draw
        self.surface = pygame.Surface((ROAD_WIDTH, SCREEN_HEIGHT))
        self._render_static()
        # adaptive detail flag
        self.low_detail = False

    def _render_static(self):
        # draw static parts once to self.surface
        s = self.surface
        s.fill(COLOR_ROAD)
        for x in self.lane_x:
            step = 40
            dash_h = 30
            y = -40
            while y < SCREEN_HEIGHT:
                pygame.draw.rect(s, COLOR_LANE, (x - LANE_MARGIN - 3, y, 6, dash_h))
                y += step
        # draw road edges
        pygame.draw.rect(s, (60,60,70), (0, 0, 10, SCREEN_HEIGHT))
        pygame.draw.rect(s, (60,60,70), (ROAD_WIDTH-10, 0, 10, SCREEN_HEIGHT))

    def update(self, dt, speed):
        self.y += speed * dt * 30  # parallax factor for illusion
        if self.y > SCREEN_HEIGHT:
            self.y -= SCREEN_HEIGHT

    def draw(self, surf):
        # blit pre-rendered road and then overlay moving dashes for illusion of motion
        surf.blit(self.surface, (LANE_MARGIN, 0))
        # moving dashes (only if high detail)
        if not self.low_detail:
            for x in self.lane_x:
                step = 40
                dash_h = 30
                start = -40 + int(self.y) % step
                y = start
                while y < SCREEN_HEIGHT:
                    pygame.draw.rect(surf, COLOR_LANE, (x-3, y, 6, dash_h))
                    y += step

# POV mode: 'third' or 'first' (driver view)
POV_MODE = 'third'  # default to third-person / original view


def perspective_for_enemy(e_y, player_y):
    """Return normalized depth [0..1], scale and screen y for enemy based on world y."""
    # Map enemy world y to a normalized depth. Enemies with lower y are farther.
    # Add offsets to tune the perspective feel.
    z = (e_y + 400.0) / (SCREEN_HEIGHT + 800.0)
    z = max(0.0, min(1.0, z))
    # scale range: far (0) -> small, near (1) -> larger
    scale = 0.45 + 1.1 * z
    # screen y ranges from near top (50) to near player_y-80
    screen_y = 60 + z * (player_y - 120 - 60)
    return z, scale, int(screen_y)


def draw_enemy_pov(surf, e, player, low_detail=False):
    # compute perspective
    z, scale, sy = perspective_for_enemy(e.y, player.y)
    # apply lane contraction to x
    center = SCREEN_WIDTH // 2
    contraction = 0.6 + 0.4 * z
    sx = center + int((e.x - center) * contraction)

    if e.scaled_image:
        w = max(8, int(e.width * scale))
        h = max(12, int(e.height * scale))
        try:
            img = pygame.transform.smoothscale(e.scaled_image, (w, h))
        except Exception:
            img = pygame.transform.scale(e.scaled_image, (w, h))
        rect = img.get_rect(center=(sx, sy))
        surf.blit(img, rect)
    else:
        w = max(8, int(e.width * scale))
        h = max(12, int(e.height * scale))
        r = pygame.Rect(0, 0, w, h)
        r.center = (sx, sy)
        color = (200, 50, 50) if e.kind == 'car' else (170,120,60)
        pygame.draw.rect(surf, color, r, border_radius=max(2, w//8))

    # update enemy rect for collision using scaled dims and screen coords
    e.rect.width = int(e.width * scale)
    e.rect.height = int(e.height * scale)
    e.rect.centerx = sx
    e.rect.centery = sy


def draw_player_pov(surf, player):
    # draw hood/dashboard at bottom center. If player image has a hood variant use it.
    hood_h = int(player.height * 0.6)
    hood_w = int(player.width * 1.6)
    cx = SCREEN_WIDTH // 2
    cy = SCREEN_HEIGHT - int(player.height * 0.25)
    if player.scaled_image:
        # scale player's image to a hood-like shape and blit at bottom
        try:
            hood = pygame.transform.smoothscale(player.scaled_image, (hood_w, hood_h))
        except Exception:
            hood = pygame.transform.scale(player.scaled_image, (hood_w, hood_h))
        surf.blit(hood, hood.get_rect(center=(cx, cy)))
    else:
        # draw simple dashboard/hood
        hood_rect = pygame.Rect(0,0,hood_w, hood_h)
        hood_rect.center = (cx, cy)
        pygame.draw.ellipse(surf, (40,120,200), hood_rect)
        pygame.draw.rect(surf, (20,20,20), (0, SCREEN_HEIGHT-60, SCREEN_WIDTH, 60))



# UI helpers

def draw_text(surf, text, size, x, y, color=COLOR_TEXT, center=False):
    # cache font objects by size for performance
    if not hasattr(draw_text, 'font_cache'):
        draw_text.font_cache = {}
    if size not in draw_text.font_cache:
        draw_text.font_cache[size] = pygame.font.Font(None, size)
    font = draw_text.font_cache[size]
    surf_text = font.render(str(text), True, color)
    rect = surf_text.get_rect()
    if center:
        rect.center = (x, y)
    else:
        rect.topleft = (x, y)
    surf.blit(surf_text, rect)


def format_sco
