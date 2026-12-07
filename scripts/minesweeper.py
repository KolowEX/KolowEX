#!/usr/bin/env python3
"""
Campo minado que joga sozinho no calendario de commits do GitHub.

Um bot resolve o tabuleiro (53 colunas x 7 linhas, igual ao grafico de contribuicoes)
e o resultado vira um SVG animado em CSS que fica em loop, no estilo da cobrinha do snk:
cursor se movendo, aberturas em cascata, bandeiras, contador de minas, cronometro,
vitoria e reinicio. A partida e calculada aqui e gravada no SVG (SVG nao roda codigo).

Regras do tabuleiro:
  * dia COM commit -> sempre seguro; ao abrir mostra o numero de minas vizinhas
                      e a cor segue a intensidade de commits
  * dia SEM commit -> terreno minado: ~18% do tabuleiro vira mina, sorteada entre
                      esses dias (semente = usuario + data, uma partida nova por dia)

Uso:
  GITHUB_TOKEN=... python scripts/minesweeper.py --user KolowEX --out assets/minesweeper.svg
  python scripts/minesweeper.py --mock --out assets/minesweeper.svg   # dados de exemplo
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
import random
import urllib.request
from collections import deque

PITCH = 16
CELL = 14
LEFT = 38
TOP = 112
RIGHT_PAD = 16
WEEKS = 53
MINE_DENSITY = 0.18

# tempos da animacao (segundos)
START = 1.4        # entrada (veu some)
MOVE = 0.24        # cursor desliza ate a proxima jogada
HOLD = 0.05        # pausa no clique
CASCADE_DT = 0.045 # atraso entre ondas da abertura em cascata
FLAG_DT = 0.05     # atraso entre bandeiras
WIN_HOLD = 4.0     # tempo mostrando a vitoria
FADE = 0.9         # veu de reinicio

# paleta roxa
BG1, BG2 = "#120a2b", "#0d0a1a"
PANEL = "#120d26"
HIDDEN = "#2d2257"
HIDDEN_HI = "#5b46a8"
HIDDEN_LO = "#150f2b"
REVEALED = ["#1b1433", "#2b1d57", "#3d2784", "#5330b4", "#6d42e6"]
TEXT = "#c4b5fd"
TEXT_DIM = "#8b7bc4"
PINK = "#f472b6"
NUM_COLORS = {
    1: "#e9d5ff", 2: "#a7f3d0", 3: "#fda4af", 4: "#93c5fd",
    5: "#fde68a", 6: "#67e8f9", 7: "#f5d0fe", 8: "#ffffff",
}
MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


# ----------------------------------------------------------------- dados ----
def grid_start(today):
    sunday_idx = (today.weekday() + 1) % 7
    return today - dt.timedelta(days=sunday_idx) - dt.timedelta(weeks=WEEKS - 1)


def fetch_calendar(user, token):
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }"""
    body = json.dumps({"query": query, "variables": {"login": user}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    weeks = payload["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    out = {}
    for w in weeks:
        for d in w["contributionDays"]:
            out[dt.date.fromisoformat(d["date"])] = d["contributionCount"]
    return out


def mock_calendar(today):
    rnd = random.Random(42)
    out = {}
    d = grid_start(today)
    while d <= today:
        wd = d.weekday()
        p = 0.82 if wd < 5 else (0.55 if wd == 5 else 0.42)
        if (d.month == 12 and d.day >= 18) or (d.month == 1 and d.day <= 25) or d.month == 7:
            p *= 0.35
        if d == today:
            out[d] = 0
        elif rnd.random() < p:
            out[d] = 1 + int(rnd.expovariate(0.45))
        else:
            out[d] = 0
        d += dt.timedelta(days=1)
    return out


def board_cells(calendar, today):
    start = grid_start(today)
    cells = {}
    for c in range(WEEKS):
        for r in range(7):
            day = start + dt.timedelta(days=c * 7 + r)
            if day <= today:
                cells[(c, r)] = (day, calendar.get(day, 0))
    return cells


def place_mines(cells, user, today):
    zeros = sorted(k for k, (_, n) in cells.items() if n == 0)
    target = min(len(zeros), round(len(cells) * MINE_DENSITY))
    seed = int(hashlib.sha256(f"{user}:{today.isoformat()}".encode()).hexdigest()[:8], 16)
    return set(random.Random(seed).sample(zeros, target))


def level_for(count, max_count):
    if count <= 0:
        return 0
    ratio = count / max(max_count, 4)
    return 1 if ratio <= 0.25 else 2 if ratio <= 0.5 else 3 if ratio <= 0.75 else 4


def streak_now(cells, today):
    days = sorted((d, n) for (d, n) in cells.values())
    cur = 0
    for d, n in reversed(days):
        if n > 0:
            cur += 1
        elif d == today:
            continue
        else:
            break
    return cur


# ------------------------------------------------------------------- bot ----
class Game:
    def __init__(self, cells, mines):
        self.cells = set(cells)
        self.mines = set(mines)
        self.adj = {c: sum(1 for n in self.nbrs(c) if n in self.mines) for c in self.cells}
        self.revealed = {}   # celula -> tempo
        self.flagged = {}    # celula -> tempo
        self.cursor = []     # (tempo, celula)
        self.guesses = []
        self.clicks = 0
        self.t_win = 0.0

    def nbrs(self, cell):
        c, r = cell
        for dc in (-1, 0, 1):
            for dr in (-1, 0, 1):
                if (dc or dr) and (c + dc, r + dr) in self.cells:
                    yield (c + dc, r + dr)

    def unknown_nbrs(self, cell):
        return [n for n in self.nbrs(cell) if n not in self.revealed and n not in self.flagged]

    def cascade(self, cell, t):
        q = deque([(cell, 0)])
        seen = {cell}
        last = t
        while q:
            cur, d = q.popleft()
            if cur in self.revealed:
                continue
            self.revealed[cur] = t + d * CASCADE_DT
            last = max(last, self.revealed[cur])
            if self.adj[cur] == 0:
                for nb in self.nbrs(cur):
                    if nb not in seen and nb not in self.revealed and nb not in self.flagged:
                        seen.add(nb)
                        q.append((nb, d + 1))
        return last

    def click(self, cell, t):
        arrive = t + MOVE
        self.cursor.append((arrive, cell))
        self.cursor.append((arrive + HOLD, cell))
        self.cascade(cell, arrive)
        self.clicks += 1
        return arrive + HOLD

    def best_start(self):
        best, best_size = None, -1
        safe = [c for c in sorted(self.cells) if c not in self.mines]
        zeros = [c for c in safe if self.adj[c] == 0]
        if not zeros:
            return min(safe, key=lambda c: (self.adj[c], c))
        for z in zeros:
            seen, q = {z}, deque([z])
            while q:
                cur = q.popleft()
                if self.adj[cur] == 0:
                    for nb in self.nbrs(cur):
                        if nb not in seen:
                            seen.add(nb)
                            q.append(nb)
            if len(seen) > best_size:
                best, best_size = z, len(seen)
        return best

    def constraints(self):
        out = []
        for cell in self.revealed:
            if self.adj[cell] == 0:
                continue
            u = frozenset(self.unknown_nbrs(cell))
            if not u:
                continue
            f = sum(1 for n in self.nbrs(cell) if n in self.flagged)
            out.append((u, self.adj[cell] - f))
        return out

    def deduce(self):
        safe, mines = set(), set()
        cons = self.constraints()
        for u, rem in cons:
            if rem == 0:
                safe |= u
            elif rem == len(u):
                mines |= u
        if safe or mines:
            return safe, mines
        for ua, ra in cons:
            for ub, rb in cons:
                if ua is not ub and ua < ub:
                    diff, dr = ub - ua, rb - ra
                    if dr == 0:
                        safe |= diff
                    elif dr == len(diff):
                        mines |= diff
        return safe, mines

    def guess(self, pos):
        unknown = [c for c in self.cells if c not in self.revealed and c not in self.flagged]
        base = (len(self.mines) - len(self.flagged)) / max(1, len(unknown))
        prob = {}
        for u, rem in self.constraints():
            for x in u:
                prob[x] = max(prob.get(x, 0.0), rem / len(u))
        cands = [c for c in unknown if c not in self.mines]
        return min(cands, key=lambda c: (round(prob.get(c, base), 3),
                                         abs(c[0] - pos[0]) + abs(c[1] - pos[1]), c))

    def play(self):
        t = START
        pos = (WEEKS // 2, 3)
        self.cursor.append((0.0, pos))
        first = self.best_start()
        t = self.click(first, t)
        pos = first
        safe_total = len(self.cells) - len(self.mines)
        while len(self.revealed) < safe_total:
            safe, mines = self.deduce()
            for i, m in enumerate(sorted(mines)):
                self.flagged[m] = t + i * FLAG_DT
            if safe:
                todo = set(safe)
                while todo:
                    nxt = min(todo, key=lambda c: (abs(c[0] - pos[0]) + abs(c[1] - pos[1]), c))
                    todo.discard(nxt)
                    if nxt in self.revealed:
                        continue
                    t = self.click(nxt, t)
                    pos = nxt
            elif not mines:
                g = self.guess(pos)
                self.guesses.append(t + MOVE)
                t = self.click(g, t)
                pos = g
        self.t_win = max(t, max(self.revealed.values())) + 0.3
        rest = sorted(m for m in self.mines if m not in self.flagged)
        for i, m in enumerate(rest):
            self.flagged[m] = self.t_win + i * 0.03
        self.t_end = self.t_win + len(rest) * 0.03
        self.last_pos = pos
        self.first_pos = (WEEKS // 2, 3)


# ------------------------------------------------------------ keyframes ----
class Keyframes:
    def __init__(self, total):
        self.T = total
        self.rules = []
        self.names = {}

    def pct(self, t):
        return max(0.0, min(100.0, t / self.T * 100))

    def windows(self, wins):
        wins = [(a, b) for a, b in wins if b > a]
        key = tuple((round(self.pct(a), 3), round(self.pct(b), 3)) for a, b in wins)
        if key in self.names:
            return self.names[key]
        name = f"k{len(self.names)}"
        self.names[key] = name
        steps = []
        for a, b in key:
            steps.append((a, 1))
            if b < 100:
                steps.append((b, 0))
        steps.sort()
        start_on = bool(steps and steps[0][0] == 0 and steps[0][1] == 1)
        body = f"0%{{opacity:{1 if start_on else 0}}}"
        for p, v in steps:
            if p == 0:
                continue
            body += f"{p:g}%{{opacity:{v}}}"
        last = steps[-1][1] if steps else 0
        body += f"100%{{opacity:{last}}}"
        self.rules.append(f"@keyframes {name}{{{body}}}")
        return name


# ------------------------------------------------------------------- SVG ----
def face(cx, cy, kind):
    parts = [
        f'<rect x="{cx - 20}" y="{cy - 20}" width="40" height="40" rx="6" fill="{HIDDEN}" stroke="{HIDDEN_HI}"/>',
        f'<circle cx="{cx}" cy="{cy}" r="14" fill="#d8b4fe" stroke="#a855f7" stroke-width="1.5"/>',
    ]
    if kind == "cool":
        parts.append(f'<rect x="{cx - 10}" y="{cy - 6}" width="8" height="5" rx="1.5" fill="#2a0f4d"/>')
        parts.append(f'<rect x="{cx + 2}" y="{cy - 6}" width="8" height="5" rx="1.5" fill="#2a0f4d"/>')
        parts.append(f'<rect x="{cx - 3}" y="{cy - 5}" width="6" height="1.5" fill="#2a0f4d"/>')
    else:
        parts.append(f'<circle cx="{cx - 5}" cy="{cy - 3}" r="2" fill="#2a0f4d"/>')
        parts.append(f'<circle cx="{cx + 5}" cy="{cy - 3}" r="2" fill="#2a0f4d"/>')
    if kind == "oh":
        parts.append(f'<ellipse cx="{cx}" cy="{cy + 7}" rx="3" ry="3.6" fill="#2a0f4d"/>')
    else:
        parts.append(f'<path d="M{cx - 7} {cy + 4} Q{cx} {cy + 12} {cx + 7} {cy + 4}" stroke="#2a0f4d" '
                     f'stroke-width="2" fill="none" stroke-linecap="round"/>')
    return "".join(parts)


def flag_glyph(x, y):
    cx = x + CELL / 2
    return (
        f'<rect x="{cx - 4}" y="{y + 10}" width="8" height="2" fill="#0b0716"/>'
        f'<rect x="{cx - 0.5}" y="{y + 3}" width="1.5" height="8" fill="#0b0716"/>'
        f'<polygon points="{cx + 1},{y + 3} {cx + 1},{y + 8} {cx - 5},{y + 5.5}" fill="{PINK}"/>'
    )


def render(cells, game, today, user):
    width = LEFT + WEEKS * PITCH + RIGHT_PAD
    height = TOP + 7 * PITCH + 46
    t_reset = game.t_end + WIN_HOLD
    T = round(t_reset + 0.3, 2)
    t_reset = T - 0.3
    kf = Keyframes(T)
    max_count = max((n for _, n in cells.values()), default=1)
    mines_total = len(game.mines)
    safe_total = len(cells) - mines_total
    cur_streak = streak_now(cells, today)

    body = []
    add = body.append

    def anim(wins):
        return f'class="a" style="animation-name:{kf.windows(wins)}" opacity="0"'

    # cabecalho
    add(f'<text x="{LEFT}" y="15" font-size="10" fill="{TEXT_DIM}" letter-spacing="2">'
        f'{user.upper()} // CAMPO MINADO DE COMMITS</text>')
    status_x = width - RIGHT_PAD
    add(f'<text x="{status_x}" y="15" font-size="10" text-anchor="end" fill="{TEXT_DIM}" letter-spacing="1.5" '
        f'{anim([(0, game.t_win)])}>PARTIDA {today.strftime("%d/%m/%Y")} · BOT JOGANDO</text>')
    add(f'<text x="{status_x}" y="15" font-size="10" text-anchor="end" fill="{PINK}" letter-spacing="1.5" '
        f'{anim([(game.t_win, t_reset)])}>PARTIDA {today.strftime("%d/%m/%Y")} · CAMPO LIMPO!</text>')

    def led_base(x, label):
        add(f'<text x="{x}" y="34" font-size="9" fill="{TEXT_DIM}" letter-spacing="1.5">{label}</text>')
        add(f'<rect x="{x}" y="40" width="74" height="36" rx="4" fill="{PANEL}" stroke="#2d2257"/>')

    def led_value(x, value, wins):
        add(f'<text x="{x + 37}" y="67" font-size="26" font-weight="700" text-anchor="middle" fill="#a78bfa" '
            f'letter-spacing="3" {anim(wins)}>{max(0, min(value, 999)):03d}</text>')

    lx, rx = LEFT, width - RIGHT_PAD - 78
    led_base(lx, "MINAS")
    led_base(rx, "TEMPO")

    # contador de minas: cai a cada bandeira
    ftimes = sorted(game.flagged.values())
    for i in range(mines_total + 1):
        a = 0.0 if i == 0 else ftimes[i - 1]
        b = ftimes[i] if i < mines_total else T
        led_value(lx, mines_total - i, [(a, b)])
    # cronometro
    secs = int(game.t_win - START)
    for s in range(secs + 1):
        a = 0.0 if s == 0 else START + s
        b = START + s + 1 if s < secs else T
        led_value(rx, s, [(a, b)])

    # carinha
    fx, fy = width / 2, 58
    add(face(fx, fy, "smile"))
    add(f'<g {anim([(g, g + 0.7) for g in game.guesses])}>{face(fx, fy, "oh")}</g>')
    add(f'<g {anim([(game.t_win, T)])}>{face(fx, fy, "cool")}</g>')

    # rotulos
    last_month = None
    for c in range(WEEKS):
        first = next(((cells[(c, r)][0]) for r in range(7) if (c, r) in cells), None)
        if first and first.month != last_month and first.day <= 8:
            if last_month is not None or c == 0:
                add(f'<text x="{LEFT + c * PITCH}" y="{TOP - 8}" font-size="9" fill="{TEXT_DIM}">'
                    f'{MONTHS[first.month - 1]}</text>')
            last_month = first.month
    for r, label in ((1, "seg"), (3, "qua"), (5, "sex")):
        add(f'<text x="{LEFT - 8}" y="{TOP + r * PITCH + 11}" font-size="9" fill="{TEXT_DIM}" '
            f'text-anchor="end">{label}</text>')

    # tabuleiro
    for (c, r), (day, n) in sorted(cells.items()):
        x, y = LEFT + c * PITCH, TOP + r * PITCH
        add(f'<use xlink:href="#t" x="{x}" y="{y}"/>')
        if (c, r) in game.mines:
            add(f'<g {anim([(game.flagged[(c, r)], t_reset)])}>{flag_glyph(x, y)}</g>')
        else:
            lvl = level_for(n, max_count)
            k = game.adj[(c, r)]
            num = (f'<text x="{x + CELL / 2}" y="{y + 11}" font-size="10" font-weight="700" '
                   f'text-anchor="middle" fill="{NUM_COLORS[k]}">{k}</text>') if k else ""
            add(f'<g {anim([(game.revealed[(c, r)], t_reset)])}>'
                f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2" fill="{REVEALED[lvl]}" '
                f'stroke="#0b0716" stroke-width="0.5"/>{num}</g>')

    # veu de reinicio (cobre o tabuleiro na virada do loop)
    add(f'<rect class="veil" x="{LEFT - 6}" y="{TOP - 6}" width="{WEEKS * PITCH + 10}" '
        f'height="{7 * PITCH + 8}" fill="url(#bg)"/>')

    # cursor
    pts = sorted(game.cursor)
    pts.append((t_reset - 0.6, game.last_pos))
    cur_css = ""
    for t, (c, r) in pts:
        cur_css += f"{kf.pct(t):.3f}%{{transform:translate({LEFT + c * PITCH}px,{TOP + r * PITCH}px)}}"
    fc, fr = game.first_pos
    cur_css += f"100%{{transform:translate({LEFT + fc * PITCH}px,{TOP + fr * PITCH}px)}}"
    cursor_vis = kf.windows([(0, game.t_win + 0.2)])
    add(f'<g class="cur" style="animation-name:cur,{cursor_vis}">'
        f'<rect x="-2" y="-2" width="{CELL + 4}" height="{CELL + 4}" rx="3" fill="{PINK}" fill-opacity="0.12" '
        f'stroke="{PINK}" stroke-width="2"/>'
        f'<polygon points="0,0 0,11 3,8.5 5.2,13 7,12.2 5,7.8 8.8,7.8" transform="translate(8,8)" fill="#ffffff" '
        f'stroke="#1e1b4b" stroke-width="0.8"/></g>')

    # legenda / rodape
    ly = TOP + 7 * PITCH + 20
    add(f'<rect x="{LEFT}" y="{ly - 10}" width="12" height="12" rx="2" fill="{HIDDEN}" stroke="{HIDDEN_HI}"/>')
    add(f'<text x="{LEFT + 18}" y="{ly}" font-size="10" fill="{TEXT_DIM}">terreno fechado</text>')
    lg = LEFT + 130
    add(f'<text x="{lg}" y="{ly}" font-size="10" fill="{TEXT_DIM}">menos</text>')
    for i, lvl in enumerate((1, 2, 3, 4)):
        add(f'<rect x="{lg + 40 + i * 16}" y="{ly - 10}" width="12" height="12" rx="2" fill="{REVEALED[lvl]}"/>')
    add(f'<text x="{lg + 112}" y="{ly}" font-size="10" fill="{TEXT_DIM}">mais commits</text>')
    add(f'<text x="{width - RIGHT_PAD}" y="{ly}" font-size="10" fill="{TEXT}" text-anchor="end">'
        f'{safe_total} dias seguros · {mines_total} minas · sequência atual {cur_streak}d</text>')

    # ---- montagem final ----
    veil_a = 0.1
    veil_b = START - 0.2
    veil_c = T - FADE
    veil_d = T - FADE + 0.5
    veil_css = (f"@keyframes veil{{0%{{opacity:1}}{kf.pct(veil_a):.3f}%{{opacity:1}}"
                f"{kf.pct(veil_b):.3f}%{{opacity:0}}{kf.pct(veil_c):.3f}%{{opacity:0}}"
                f"{kf.pct(veil_d):.3f}%{{opacity:1}}100%{{opacity:1}}}}")
    style = (
        f".a{{animation-duration:{T}s;animation-iteration-count:infinite;animation-timing-function:step-end}}"
        f".veil{{animation:veil {T}s linear infinite}}"
        f".cur{{animation-duration:{T}s,{T}s;animation-iteration-count:infinite,infinite;"
        f"animation-timing-function:ease-in-out,step-end}}"
        f"@keyframes cur{{{cur_css}}}{veil_css}" + "".join(kf.rules)
    )
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,monospace">'
        f'<title>Campo minado jogando sozinho no calendário de commits de {user}</title>'
        f'<style>{style}</style>'
        f'<defs><linearGradient id="bg" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{width}" y2="{height}">'
        f'<stop offset="0" stop-color="{BG1}"/><stop offset="1" stop-color="{BG2}"/></linearGradient>'
        f'<g id="t"><rect width="{CELL}" height="{CELL}" rx="2" fill="{HIDDEN}"/>'
        f'<path d="M0 {CELL} L0 0 L{CELL} 0" stroke="{HIDDEN_HI}" stroke-width="1.5" fill="none"/>'
        f'<path d="M{CELL} 0 L{CELL} {CELL} L0 {CELL}" stroke="{HIDDEN_LO}" stroke-width="1.5" fill="none"/></g>'
        f'</defs>'
        f'<rect width="{width}" height="{height}" rx="12" fill="url(#bg)" stroke="#2d2257"/>'
    )
    stats = dict(T=T, mines=mines_total, clicks=game.clicks, guesses=len(game.guesses),
                 t_win=round(game.t_win, 1), cells=len(cells))
    return head + "".join(body) + "</svg>", stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default=os.environ.get("GITHUB_USER", "KolowEX"))
    ap.add_argument("--out", default="assets/minesweeper.svg")
    ap.add_argument("--mock", action="store_true", help="usa dados de exemplo (sem token)")
    args = ap.parse_args()

    today = dt.date.today()
    if args.mock:
        calendar = mock_calendar(today)
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise SystemExit("Defina GITHUB_TOKEN ou use --mock")
        calendar = fetch_calendar(args.user, token)

    cells = board_cells(calendar, today)
    mines = place_mines(cells, args.user, today)
    game = Game(cells.keys(), mines)
    game.play()
    svg, stats = render(cells, game, today, args.user)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"ok: {args.out} {stats} ({len(svg) // 1024} KB)")


if __name__ == "__main__":
    main()
