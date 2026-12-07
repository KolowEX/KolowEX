#!/usr/bin/env python3
"""
Campo minado com o calendario de commits do GitHub.

Regras do tabuleiro (53 colunas x 7 linhas, igual ao grafico de contribuicoes):
  * dia SEM commit  -> mina (tile escondido)
  * dia COM commit  -> tile aberto; o numero e a quantidade de minas vizinhas
                       (8 direcoes); a cor de fundo segue a intensidade de commits
  * hoje sem commit -> bandeira pulsando (faca um commit para desarmar)

Uso:
  GITHUB_TOKEN=... python scripts/minesweeper.py --user KolowEX --out assets/minesweeper.svg
  python scripts/minesweeper.py --mock --out assets/minesweeper.svg   # dados de exemplo
"""
import argparse
import datetime as dt
import json
import os
import random
import urllib.request

PITCH = 16          # tamanho da celula + espaco
CELL = 14
LEFT = 38
TOP = 104
RIGHT_PAD = 16
HEADER_H = 74
WEEKS = 53

# Paleta roxa
BG = "#0d0a1a"
PANEL = "#120d26"
HIDDEN = "#2d2257"
HIDDEN_HI = "#5b46a8"
HIDDEN_LO = "#150f2b"
REVEALED = ["#1b1433", "#2b1d57", "#3d2784", "#5330b4", "#6d42e6"]  # nivel 0..4
TEXT = "#c4b5fd"
TEXT_DIM = "#8b7bc4"
NUM_COLORS = {
    1: "#e9d5ff", 2: "#a7f3d0", 3: "#fda4af", 4: "#93c5fd",
    5: "#fde68a", 6: "#67e8f9", 7: "#f5d0fe", 8: "#ffffff",
}
MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


# ----------------------------------------------------------------- dados ----
def grid_start(today: dt.date) -> dt.date:
    """Domingo da primeira coluna (o grafico do GitHub comeca no domingo)."""
    sunday_idx = (today.weekday() + 1) % 7
    return today - dt.timedelta(days=sunday_idx) - dt.timedelta(weeks=WEEKS - 1)


def fetch_calendar(user: str, token: str) -> dict:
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


def mock_calendar(today: dt.date) -> dict:
    """Dados de exemplo deterministicos, so para o preview."""
    rnd = random.Random(42)
    out = {}
    d = grid_start(today)
    while d <= today:
        wd = d.weekday()
        p = 0.82 if wd < 5 else (0.55 if wd == 5 else 0.42)
        # recessos (fim de ano e julho) com menos atividade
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


# ------------------------------------------------------------- tabuleiro ----
def build_board(calendar: dict, today: dt.date):
    start = grid_start(today)
    cols = []
    for c in range(WEEKS):
        col = []
        for r in range(7):
            day = start + dt.timedelta(days=c * 7 + r)
            col.append((day, calendar.get(day, 0)) if day <= today else None)
        cols.append(col)
    return cols


def neighbor_mines(cols, c, r) -> int:
    n = 0
    for dc in (-1, 0, 1):
        for dr in (-1, 0, 1):
            if dc == 0 and dr == 0:
                continue
            cc, rr = c + dc, r + dr
            if 0 <= cc < WEEKS and 0 <= rr < 7 and cols[cc][rr] is not None:
                if cols[cc][rr][1] == 0:
                    n += 1
    return n


def level_for(count: int, max_count: int) -> int:
    if count <= 0:
        return 0
    q = max(max_count, 4)
    ratio = count / q
    if ratio <= 0.25:
        return 1
    if ratio <= 0.5:
        return 2
    if ratio <= 0.75:
        return 3
    return 4


def streaks(cols, today):
    days = [cell for col in cols for cell in col if cell is not None]
    longest = run = 0
    for _, n in days:
        run = run + 1 if n > 0 else 0
        longest = max(longest, run)
    cur = 0
    for _, n in reversed(days):
        if n > 0:
            cur += 1
        elif _ == today:
            continue  # hoje ainda pode ser salvo
        else:
            break
    return cur, longest


# ------------------------------------------------------------------- SVG ----
def led(x, y, w, label, value):
    v = f"{max(0, min(value, 999)):03d}"
    return (
        f'<text x="{x}" y="{y - 6}" font-size="9" fill="{TEXT_DIM}" letter-spacing="1.5">{label}</text>'
        f'<rect x="{x}" y="{y}" width="{w}" height="36" rx="4" fill="{PANEL}" stroke="#2d2257"/>'
        f'<text x="{x + w / 2}" y="{y + 27}" font-size="26" font-weight="700" text-anchor="middle" '
        f'fill="#a78bfa" letter-spacing="3">{v}</text>'
    )


def smiley(cx, cy, worried):
    mouth = (
        f'<ellipse cx="{cx}" cy="{cy + 7}" rx="3" ry="3.6" fill="#2a0f4d"/>'
        if worried
        else f'<path d="M{cx - 7} {cy + 4} Q{cx} {cy + 12} {cx + 7} {cy + 4}" stroke="#2a0f4d" '
             f'stroke-width="2" fill="none" stroke-linecap="round"/>'
    )
    return (
        f'<rect x="{cx - 20}" y="{cy - 20}" width="40" height="40" rx="6" fill="{HIDDEN}" stroke="{HIDDEN_HI}"/>'
        f'<circle cx="{cx}" cy="{cy}" r="14" fill="#d8b4fe" stroke="#a855f7" stroke-width="1.5"/>'
        f'<circle cx="{cx - 5}" cy="{cy - 3}" r="2" fill="#2a0f4d"/>'
        f'<circle cx="{cx + 5}" cy="{cy - 3}" r="2" fill="#2a0f4d"/>' + mouth
    )


def flag(x, y):
    cx = x + CELL / 2
    return (
        f'<rect x="{cx - 4}" y="{y + 10}" width="8" height="2" fill="#0b0716"/>'
        f'<rect x="{cx - 0.5}" y="{y + 3}" width="1.5" height="8" fill="#0b0716"/>'
        f'<polygon points="{cx + 1},{y + 3} {cx + 1},{y + 8} {cx - 5},{y + 5.5}" fill="#f472b6"/>'
    )


def render(cols, today: dt.date, user: str) -> str:
    width = LEFT + WEEKS * PITCH + RIGHT_PAD
    height = TOP + 7 * PITCH + 46
    counts = [cell[1] for col in cols for cell in col if cell is not None]
    max_count = max(counts) if counts else 1
    mines = sum(1 for n in counts if n == 0)
    safe = len(counts) - mines
    cur, longest = streaks(cols, today)
    today_zero = counts and counts[-1] == 0

    p = []
    p.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,monospace">'
    )
    p.append(f'<title>Campo minado de commits de {user}</title>')
    p.append(
        f'<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="#120a2b"/><stop offset="1" stop-color="{BG}"/></linearGradient></defs>'
    )
    p.append(f'<rect width="{width}" height="{height}" rx="12" fill="url(#bg)" stroke="#2d2257"/>')

    # cabecalho
    p.append(
        f'<text x="{LEFT}" y="15" font-size="10" fill="{TEXT_DIM}" letter-spacing="2">'
        f'{user.upper()} // CAMPO MINADO DE COMMITS</text>'
    )
    p.append(led(LEFT, 38, 74, "MINAS", mines))
    p.append(smiley(width / 2, 54, bool(today_zero)))
    p.append(led(width - RIGHT_PAD - 74 - 4, 38, 74, "SEQUÊNCIA", cur))

    # rotulos de mes
    last_month = None
    for c in range(WEEKS):
        first = next((cell for cell in cols[c] if cell is not None), None)
        if first and first[0].month != last_month and first[0].day <= 7 + 1:
            if last_month is not None or c == 0:
                p.append(
                    f'<text x="{LEFT + c * PITCH}" y="{TOP - 8}" font-size="9" fill="{TEXT_DIM}">'
                    f'{MONTHS[first[0].month - 1]}</text>'
                )
            last_month = first[0].month
    for r, label in ((1, "seg"), (3, "qua"), (5, "sex")):
        p.append(
            f'<text x="{LEFT - 8}" y="{TOP + r * PITCH + 11}" font-size="9" fill="{TEXT_DIM}" '
            f'text-anchor="end">{label}</text>'
        )

    # tabuleiro
    for c, col in enumerate(cols):
        for r, cell in enumerate(col):
            if cell is None:
                continue
            day, n = cell
            x = LEFT + c * PITCH
            y = TOP + r * PITCH
            tip = f"{day.isoformat()}: {n} commit(s)" if n else f"{day.isoformat()}: mina (sem commit)"
            if n == 0:
                # tile escondido com bisel
                p.append(f'<g><title>{tip}</title>')
                p.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2" fill="{HIDDEN}"/>')
                p.append(f'<path d="M{x} {y + CELL} L{x} {y} L{x + CELL} {y}" stroke="{HIDDEN_HI}" '
                         f'stroke-width="1.5" fill="none"/>')
                p.append(f'<path d="M{x + CELL} {y} L{x + CELL} {y + CELL} L{x} {y + CELL}" '
                         f'stroke="{HIDDEN_LO}" stroke-width="1.5" fill="none"/>')
                if day == today:
                    p.append(flag(x, y))
                    p.append(
                        f'<rect x="{x - 1}" y="{y - 1}" width="{CELL + 2}" height="{CELL + 2}" rx="3" '
                        f'fill="none" stroke="#f472b6" stroke-width="1.5">'
                        f'<animate attributeName="opacity" values="1;0.15;1" dur="1.6s" repeatCount="indefinite"/>'
                        f'</rect>'
                    )
                p.append('</g>')
            else:
                lvl = level_for(n, max_count)
                p.append(f'<g><title>{tip}</title>')
                p.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2" '
                         f'fill="{REVEALED[lvl]}" stroke="#0b0716" stroke-width="0.5"/>')
                k = neighbor_mines(cols, c, r)
                if k:
                    p.append(
                        f'<text x="{x + CELL / 2}" y="{y + 11}" font-size="10" font-weight="700" '
                        f'text-anchor="middle" fill="{NUM_COLORS[k]}">{k}</text>'
                    )
                p.append('</g>')

    # legenda / rodape
    ly = TOP + 7 * PITCH + 20
    p.append(f'<rect x="{LEFT}" y="{ly - 10}" width="12" height="12" rx="2" fill="{HIDDEN}" stroke="{HIDDEN_HI}"/>')
    p.append(f'<text x="{LEFT + 18}" y="{ly}" font-size="10" fill="{TEXT_DIM}">dia sem commit = mina</text>')
    lx = LEFT + 170
    p.append(f'<text x="{lx}" y="{ly}" font-size="10" fill="{TEXT_DIM}">menos</text>')
    for i, lvl in enumerate((1, 2, 3, 4)):
        p.append(f'<rect x="{lx + 40 + i * 16}" y="{ly - 10}" width="12" height="12" rx="2" fill="{REVEALED[lvl]}"/>')
    p.append(f'<text x="{lx + 112}" y="{ly}" font-size="10" fill="{TEXT_DIM}">mais commits</text>')
    p.append(
        f'<text x="{width - RIGHT_PAD}" y="{ly}" font-size="10" fill="{TEXT}" text-anchor="end">'
        f'{safe} dias limpos · {mines} minas · maior sequência {longest}d</text>'
    )
    p.append('</svg>')
    return "\n".join(p)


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

    cols = build_board(calendar, today)
    svg = render(cols, today, args.user)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"ok: {args.out}")


if __name__ == "__main__":
    main()
