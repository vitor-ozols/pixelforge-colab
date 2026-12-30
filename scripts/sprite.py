#!/usr/bin/env python3
"""Transforma as saidas dos modelos em sprites: remove o magenta, reduz, trava a paleta e exporta. So CPU."""
import argparse, json
from pathlib import Path
import numpy as np
from PIL import Image

PREVIEW_BG = "#3a4a3f"


def key(rgb):
    """RGB com fundo liso -> RGBA com alfa 0/255. Em fundo magenta remove tambem a sombra."""
    a = np.asarray(rgb).astype(int)
    border = np.concatenate([a[:8].reshape(-1, 3), a[:, :8].reshape(-1, 3), a[:, -8:].reshape(-1, 3)])
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    bg = np.median(border, 0); back = np.abs(a-bg).max(2) < 60
    if min(bg[0], bg[2])-bg[1] > 60: back |= (r-g > 45) & (b-g > 38) & (np.abs(r-b) < 160)
    return np.dstack([a, ~back*255]).astype(np.uint8)


def drop_specks(m):
    """Mantem so os componentes conexos com pelo menos 1% do maior."""
    label = np.zeros(m.shape, int); sizes = [0]; h, w = m.shape
    for start in zip(*np.nonzero(m)):
        if label[start]: continue
        n = len(sizes); label[start] = n; stack = [start]; count = 0
        while stack:
            y, x = stack.pop(); count += 1
            for u in range(max(y-1, 0), min(y+2, h)):
                for v in range(max(x-1, 0), min(x+2, w)):
                    if m[u, v] and not label[u, v]: label[u, v] = n; stack.append((u, v))
        sizes.append(count)
    keep = np.array(sizes) >= max(4, max(sizes)*.01); keep[0] = False
    return keep[label]


def shrink(a, k):
    """Reduz k vezes, com media so dos pixels opacos: a borda nao pega cor do fundo."""
    h, w = int(a.shape[0]/k), int(a.shape[1]/k); op = (a[..., 3] > 0).astype(float)
    y, x = np.linspace(0, a.shape[0], h+1).astype(int), np.linspace(0, a.shape[1], w+1).astype(int)

    def total(z):
        s = np.pad(z.cumsum(0).cumsum(1), ((1, 0), (1, 0)))[y][:, x]
        return s[1:, 1:]-s[:-1, 1:]-s[1:, :-1]+s[:-1, :-1]
    n = total(op); out = np.zeros((h, w, 4), np.uint8)
    for c in range(3): out[..., c] = (total(a[..., c]*op)/np.maximum(n, 1)).clip(0, 255)
    m = drop_specks(n/total(np.ones_like(op)) > .5); out[..., 3] = m*255; out[~m] = 0
    return out


def luma_chroma(c):
    c = c.astype(float); y = c@[.299, .587, .114]
    return np.stack([y, (c[:, 0]-y)*1.2, (c[:, 2]-y)*1.2], 1)


def make_palette(px, n):
    """k-means sobre cores unicas com peso raiz quadrada: cores raras, como metal, sobrevivem."""
    u, w = np.unique(px//4*4+2, axis=0, return_counts=True)
    if (w >= 2).sum() > n: u, w = u[w >= 2], w[w >= 2]
    w = np.sqrt(w); f = luma_chroma(u); centers = [f[w.argmax()]]; d = ((f-centers[0])**2).sum(1)
    for _ in range(min(n, len(u))-1):
        centers.append(f[(d*w).argmax()]); d = np.minimum(d, ((f-centers[-1])**2).sum(1))
    centers = np.array(centers)
    for _ in range(25):
        near = ((f[:, None]-centers[None])**2).sum(2).argmin(1)
        for i in np.unique(near): centers[i] = np.average(f[near == i], axis=0, weights=w[near == i])
    return np.array([np.average(u[near == i], axis=0, weights=w[near == i]) for i in np.unique(near)]).round().astype(np.uint8)


def recolor(a, pal):
    a = a.copy(); m = a[..., 3] > 0; px = a[m][:, :3]
    if len(px): a[m, :3] = pal[((luma_chroma(px)[:, None]-luma_chroma(pal)[None])**2).sum(2).argmin(1)]
    return a


def box(a):
    y, x = np.nonzero(a[..., 3]); return y.min(), y.max()+1, x.min(), x.max()+1


def parse_colors(s):
    return [[int(c.strip("# ")[i:i+2], 16) for i in (0, 2, 4)] for c in s.split(",")] if s else []


def parse_frames(s, n):
    if not s: return list(range(n))
    out = []
    for part in s.split(","):
        a, _, b = part.partition("-"); out += range(int(a), int(b or a)+1)
    if max(out) >= n: raise SystemExit(f"O clipe tem {n} quadros (0 a {n-1}).")
    return out


def export(frames, out, ms, names=None, scale=3):
    """PNGs, spritesheet horizontal, info.json e GIF de previa."""
    out = Path(out)
    if out.exists() and any(out.iterdir()): raise SystemExit(f"{out} ja tem arquivos; use outra pasta.")
    out.mkdir(parents=True, exist_ok=True); h, w = frames[0].shape[:2]; names = names or [f"{i:02d}" for i in range(len(frames))]
    for f, n in zip(frames, names): Image.fromarray(f).save(out/f"{n}.png")
    Image.fromarray(np.concatenate(frames, 1)).save(out/"spritesheet.png")
    gif = []
    for f in frames:
        c = Image.new("RGBA", (w, h), PREVIEW_BG); c.alpha_composite(Image.fromarray(f)); gif.append(c.convert("RGB").resize((w*scale, h*scale), 0))
    gif[0].save(out/"preview.gif", save_all=True, append_images=gif[1:], duration=ms, loop=0)
    (out/"info.json").write_text(json.dumps({"frame_size": [w, h], "frames": names, "ms_per_frame": ms}, indent=1))
    print(f"{out}: {len(frames)} quadros de {w}x{h}")


def start(a):
    """Coloca o personagem num fundo magenta limpo, no tamanho do video."""
    w, h = map(int, a.canvas.split("x"))
    if w % 16 or h % 16: raise SystemExit("--canvas precisa ser multiplo de 16.")
    s = key(Image.open(a.image).convert("RGB")); y0, y1, x0, x1 = box(s); s = s[y0:y1, x0:x1]
    s = shrink(s, len(s)/a.height) if a.height < len(s) else np.asarray(Image.fromarray(s).resize((round(s.shape[1]*a.height/len(s)), a.height), 0))
    if s.shape[1] > w or s.shape[0]+a.floor > h: raise SystemExit("Personagem maior que o canvas.")
    c = Image.new("RGBA", (w, h), "#ff00ff"); c.alpha_composite(Image.fromarray(s), ((w-s.shape[1])//2+a.dx, h-a.floor-s.shape[0]))
    c.convert("RGB").save(a.out); print(a.out, c.size)


def board(a):
    """Todos os quadros numerados numa imagem, para revisar e escolher."""
    from PIL import ImageDraw
    v = np.load(a.clip)["a"]; w = 228; h = round(v.shape[1]*w/v.shape[2]); b = Image.new("RGB", (7*w, -(-len(v)//7)*h)); d = ImageDraw.Draw(b)
    for i, f in enumerate(v):
        p = (i%7*w, i//7*h); b.paste(Image.fromarray(f).resize((w, h)), p); d.text((p[0]+4, p[1]+3), str(i), fill="white")
    b.save(a.out); print(a.out, len(v), "quadros")


def find_cycle(small):
    """Par (i, j) mais parecido em relacao ao movimento entre eles."""
    g = np.array([np.where(s[..., 3] > 0, s[..., :3].mean(2), 90) for s in small]); n = len(g)
    d = np.abs(g[:, None]-g[None]).mean((2, 3)); best = []
    for i in range(n-8):
        for j in range(i+8, n):
            near = (d[i, j]+d[i+1, j+1])/2 if j+1 < n else d[i, j]
            best.append((near/max(d[i, i:j].max(), 1e-6), i, j))
    # entre os quase tao bons quanto o melhor, o ciclo mais curto
    top = min(best)[0]; return min((j-i, s, i, j) for s, i, j in best if s <= top+.06)[1:]


def animate(a):
    v = np.load(a.clip)["a"]; first = key(v[0]); y0, y1, _, _ = box(first); k = (y1-y0)/a.height
    if a.cycle:
        score, i, j = find_cycle([shrink(key(f), k) for f in v]); idx = list(range(i, j)); print(f"ciclo: quadros {i}-{j-1}, diferenca {score:.2f}")
        if score > .35: print("AVISO: o loop nao fecha bem; revise o GIF.")
    else: idx = parse_frames(a.frames, len(v))
    small = [shrink(key(v[i]), k) for i in idx]
    ref = shrink(first, k); pal = make_palette(ref[ref[..., 3] > 0][:, :3], a.colors); extra = parse_colors(a.extra_colors)
    if extra: pal = np.vstack([pal, np.array(extra, np.uint8)])
    frames = [recolor(s, pal) for s in small]
    if a.trim:      # mesmo recorte em todos: preserva saltos e deslocamento
        b = np.array([box(f) for f in frames]); m = 4; H, W = frames[0].shape[:2]
        t, l = max(b[:, 0].min()-m, 0), max(b[:, 2].min()-m, 0); frames = [f[t:min(b[:, 1].max()+m, H), l:min(b[:, 3].max()+m, W)] for f in frames]
    export(frames, a.out, a.ms)


def stills(a):
    """Varias imagens (ex.: 8 direcoes) com a mesma altura, pes alinhados e paleta comum."""
    cut = []
    for p in a.images:
        s = key(Image.open(p).convert("RGB")); y0, y1, x0, x1 = box(s); cut.append(shrink(s[y0:y1, x0:x1], (y1-y0)/a.height))
    pal = make_palette(np.concatenate([c[c[..., 3] > 0][:, :3] for c in cut]), a.colors); size = max(a.height+16, max(c.shape[1] for c in cut)+8); frames = []
    for c in cut:
        f = np.zeros((size, size, 4), np.uint8); x = (size-c.shape[1])//2; y = size-4-c.shape[0]; f[y:y+c.shape[0], x:x+c.shape[1]] = c; frames.append(recolor(f, pal))
    export(frames, a.out, 220, a.names.split(",") if a.names else [Path(p).stem for p in a.images])


def main():
    p = argparse.ArgumentParser(description=__doc__); s = p.add_subparsers(required=True)
    c = s.add_parser("start", help="prepara o quadro inicial do video"); c.add_argument("image"); c.add_argument("out"); c.add_argument("--canvas", default="640x480")
    c.add_argument("--height", type=int, default=264); c.add_argument("--dx", type=int, default=0); c.add_argument("--floor", type=int, default=36); c.set_defaults(f=start)
    c = s.add_parser("board", help="quadros numerados para revisao"); c.add_argument("clip"); c.add_argument("out"); c.set_defaults(f=board)
    c = s.add_parser("animate", help="clipe .npz -> sprites e GIF"); c.add_argument("clip"); c.add_argument("out"); c.add_argument("--frames", help="ex.: 0,2,4-12,20")
    c.add_argument("--cycle", action="store_true", help="acha sozinho um ciclo que fecha"); c.add_argument("--height", type=int, default=128); c.add_argument("--ms", type=int, default=55)
    c.add_argument("--colors", type=int, default=40); c.add_argument("--extra-colors", help="cores que nao existem no quadro inicial, ex.: ebfaff,5fb4fa,194baa")
    c.add_argument("--trim", action="store_true"); c.set_defaults(f=animate)
    c = s.add_parser("stills", help="imagens paradas com paleta comum"); c.add_argument("out"); c.add_argument("images", nargs="+"); c.add_argument("--names")
    c.add_argument("--height", type=int, default=112); c.add_argument("--colors", type=int, default=40); c.set_defaults(f=stills)
    a = p.parse_args(); a.f(a)


if __name__ == "__main__": main()
