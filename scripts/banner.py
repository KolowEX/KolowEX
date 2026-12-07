#!/usr/bin/env python3
"""
Gera dois SVGs animados para o topo do README (roda uma vez; nao precisa de workflow):
  assets/banner.svg  - banner roxo com ondas em movimento e o nome que aparece
  assets/typing.svg  - frases que sao digitadas e apagadas em loop

Uso: python scripts/banner.py [--name "Igor Nascimento"] [--out-dir assets]
"""
import argparse
import math
import os
import random

NAME = "Igor Nascimento"
SUBTITLE = "Desenvolvedor Backend  |  Estudante de Ciência da Computação"
PHRASES = [
    "C++ · Algoritmos · Alta Performance",
    "Estruturas de Dados e Análise de Complexidade",
    "Programação Paralela: OpenMP e MPI",
    "Professor particular de programação",
    "Ciência da Computação @ PUC Goiás",
]


# ---------------------------------------------------------------- banner ----
def wave_path(y0, amp, period, width, phase=0.0):
    """Forma fechada acima da onda; periodo multiplo de 10 para o loop ser perfeito."""
    pts = []
    x = 0
    while x <= width:
        y = y0 + amp * math.sin(2 * math.pi * x / period + phase)
        pts.append(f"{x},{y:.1f}")
        x += 10
    return f"M0,-10 L{width},-10 L" + " L".join(reversed(pts)) + " Z"


def banner(name, subtitle):
    W, H = 900, 230
    rnd = random.Random(7)
    layers = []
    # (y, amplitude, periodo, duracao, direcao, cor, opacidade)
    spec = [
        (196, 12, 750, 22, 1, "#6d28d9", 0.60),
        (184, 14, 600, 17, -1, "#8b5cf6", 0.65),
    ]
    for y0, amp, period, dur, direction, color, op in spec:
        d = wave_path(y0, amp, period, W + period)
        frm, to = (0, -period) if direction > 0 else (-period, 0)
        layers.append(
            f'<path d="{d}" fill="{color}" fill-opacity="{op}">'
            f'<animateTransform attributeName="transform" type="translate" from="{frm} 0" to="{to} 0" '
            f'dur="{dur}s" repeatCount="indefinite"/></path>'
        )
    main = wave_path(170, 14, 450, W + 450)
    layers.append(
        f'<path d="{main}" fill="url(#bn-g)">'
        f'<animateTransform attributeName="transform" type="translate" from="0 0" to="-450 0" '
        f'dur="13s" repeatCount="indefinite"/></path>'
    )

    # azulejos de campo minado flutuando ao fundo
    tiles = []
    for i in range(14):
        while True:
            x = rnd.randint(20, W - 40)
            y = rnd.randint(14, 130)
            if not (150 < x < 750 and 30 < y < 150):  # nao passar atras do texto
                break
        s = rnd.choice([16, 18, 22])
        n = rnd.choice(["1", "2", "3", "", "", "4"])
        dur = rnd.choice([5, 6, 7, 8])
        label = (f'<text x="{x + s / 2}" y="{y + s * 0.72}" font-size="{s * 0.6:.0f}" font-weight="700" '
                 f'text-anchor="middle" fill="#ede9fe" fill-opacity="0.35">{n}</text>') if n else ""
        tiles.append(
            f'<g><rect x="{x}" y="{y}" width="{s}" height="{s}" rx="3" fill="#ffffff" fill-opacity="0.07" '
            f'stroke="#ffffff" stroke-opacity="0.12"/>{label}'
            f'<animateTransform attributeName="transform" type="translate" values="0 0;0 -10;0 0" '
            f'dur="{dur}s" repeatCount="indefinite"/></g>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" \
font-family="'Segoe UI',Ubuntu,Helvetica,Arial,sans-serif">
<title>{name} - banner</title>
<style>
@keyframes bn-rise{{from{{opacity:0;transform:translateY(22px)}}to{{opacity:1;transform:translateY(0)}}}}
.bn-name{{animation:bn-rise 1.2s cubic-bezier(.2,.8,.2,1) .2s both}}
.bn-sub{{animation:bn-rise 1.2s cubic-bezier(.2,.8,.2,1) .9s both}}
</style>
<defs>
<linearGradient id="bn-g" x1="0" y1="0" x2="1" y2="0">
<stop offset="0" stop-color="#2e1065"/><stop offset="0.5" stop-color="#5b21b6"/><stop offset="1" stop-color="#7c3aed"/>
</linearGradient>
<linearGradient id="bn-t" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#ddd6fe"/>
</linearGradient>
<filter id="bn-s" x="-10%" y="-30%" width="120%" height="160%">
<feDropShadow dx="0" dy="3" stdDeviation="5" flood-color="#1e0a4a" flood-opacity="0.55"/>
</filter>
</defs>
{''.join(layers)}
{''.join(tiles)}
<text class="bn-name" x="{W / 2}" y="104" font-size="58" font-weight="700" text-anchor="middle" fill="url(#bn-t)" \
filter="url(#bn-s)">{name}</text>
<text class="bn-sub" x="{W / 2}" y="140" font-size="19" text-anchor="middle" fill="#e9d5ff" fill-opacity="0.95">{subtitle}</text>
</svg>
"""


# ---------------------------------------------------------------- typing ----
def typing(phrases):
    FS = 22
    CW = FS * 0.6               # largura fixa por caractere (textLength garante isso)
    W, H = 900, 52
    T_TYPE, T_HOLD, T_ERASE, T_GAP = 0.075, 1.7, 0.035, 0.45

    # linha do tempo: (tempo, largura_em_px, x_do_inicio) por frase
    t = 0.3
    slots = []
    for ph in phrases:
        n = len(ph)
        x0 = (W - n * CW) / 2
        samples = [(t, 0.0)]
        for i in range(1, n + 1):
            samples.append((t + i * T_TYPE, i * CW))
        t_hold_end = t + n * T_TYPE + T_HOLD
        samples.append((t_hold_end, n * CW))
        for j in range(1, n + 1):
            samples.append((t_hold_end + j * T_ERASE, (n - j) * CW))
        t_end = t_hold_end + n * T_ERASE
        slots.append((ph, x0, samples, t, t_end))
        t = t_end + T_GAP
    total = round(t, 2)

    def kt(vals):
        return ";".join(f"{v:.4f}".rstrip("0").rstrip(".") or "0" for v in vals)

    defs, texts, cursor_t, cursor_x = [], [], [(0.0, slots[0][1])], []
    cursor_pts = [(0.0, slots[0][1])]
    for i, (ph, x0, samples, ts, te) in enumerate(slots):
        # largura da area visivel; discreta, um passo por caractere
        times = [0.0] + [s[0] / total for s in samples] + [1.0]
        widths = [0.0] + [s[1] for s in samples] + [0.0]
        # remove tempos repetidos
        clean_t, clean_w = [], []
        for tt, ww in zip(times, widths):
            if clean_t and tt <= clean_t[-1]:
                tt = clean_t[-1] + 1e-6
            clean_t.append(tt)
            clean_w.append(ww)
        clean_t[-1] = 1.0
        defs.append(
            f'<clipPath id="tp-c{i}"><rect x="{x0:.1f}" y="0" width="0" height="{H}">'
            f'<animate attributeName="width" calcMode="discrete" dur="{total}s" repeatCount="indefinite" '
            f'keyTimes="{";".join(f"{v:.5f}" for v in clean_t)}" values="{";".join(f"{v:.1f}" for v in clean_w)}"/>'
            f'</rect></clipPath>'
        )
        texts.append(
            f'<text x="{x0:.1f}" y="33" font-size="{FS}" textLength="{len(ph) * CW:.1f}" lengthAdjust="spacing" '
            f'clip-path="url(#tp-c{i})" fill="#c4b5fd" xml:space="preserve">{ph}</text>'
        )
        for tt, ww in samples:
            cursor_pts.append((tt, x0 + ww))
        cursor_pts.append((te + T_GAP, x0))
    cursor_pts.sort()
    ct, cx = [], []
    for tt, xx in cursor_pts:
        v = min(1.0, tt / total)
        if ct and v <= ct[-1]:
            v = ct[-1] + 1e-6
        ct.append(v)
        cx.append(xx)
    ct[0] = 0.0
    ct.append(1.0)
    cx.append(cx[0])
    cursor = (
        f'<rect y="10" width="2.5" height="28" rx="1" fill="#a78bfa">'
        f'<animate attributeName="x" calcMode="discrete" dur="{total}s" repeatCount="indefinite" '
        f'keyTimes="{";".join(f"{v:.5f}" for v in ct)}" values="{";".join(f"{v:.1f}" for v in cx)}"/>'
        f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;0.5;0.5;1" dur="1s" repeatCount="indefinite"/>'
        f'</rect>'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,monospace">'
        f'<title>{" | ".join(phrases)}</title><defs>{"".join(defs)}</defs>{"".join(texts)}{cursor}</svg>'
    ), total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default=NAME)
    ap.add_argument("--out-dir", default="assets")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "banner.svg"), "w", encoding="utf-8") as f:
        f.write(banner(args.name, SUBTITLE))
    svg, total = typing(PHRASES)
    with open(os.path.join(args.out_dir, "typing.svg"), "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"ok: banner.svg, typing.svg (ciclo de {total}s)")


if __name__ == "__main__":
    main()
