#!/usr/bin/env python3
"""Controla a VM do Colab: cria, enfileira imagens e videos, baixa resultados, encerra."""
import argparse, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SESSION = os.environ.get("PF_SESSION", "pixelforge")
STYLE = ("crisp retro 16-bit pixel art game sprite, limited coherent color palette, hard square pixels, bold dark outline, "
         "no antialiasing. Full body, centered, wide empty margin on every side. Plain solid magenta background, no shadow, no text.")
MOTION = ("The camera is completely static, no zoom. Flat solid magenta background. 2D retro pixel art game sprite animation, "
          "crisp pixels, bold dark outline, the character keeps the same size, face and costume.")


def colab(*args, timeout=60, check=True, env=None):
    try:
        r = subprocess.run(["colab", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, **(env or {})})
    except FileNotFoundError:
        sys.exit("Falta o Colab CLI: uv tool install google-colab-cli && colab sessions")
    except subprocess.TimeoutExpired:
        r = subprocess.CompletedProcess(args, 124, "", "tempo esgotado")
    if check and r.returncode: sys.exit(f"colab {args[0]} falhou: {(r.stdout+r.stderr)[-600:]}")
    return r


def remote(code, timeout=60, tries=3):
    """Executa Python na VM. A conexao as vezes cai no meio; por isso repete (use codigo idempotente)."""
    with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
        f.write(code); f.flush()
        for _ in range(tries):
            r = colab("exec", "-s", SESSION, "--timeout", str(timeout), "-f", f.name, timeout=timeout+15, check=False)
            if r.returncode == 0: return r.stdout
            time.sleep(3)
    sys.exit(f"Sem resposta da VM: {(r.stdout+r.stderr)[-400:]}")


def upload(local, dest):
    for _ in range(3):
        if colab("upload", "-s", SESSION, str(local), dest, check=False).returncode == 0: return
    sys.exit(f"Nao consegui enviar {local}")


def up(a):
    if SESSION in colab("sessions").stdout:
        print("VM ja ativa")
    else:
        # L4 costuma faltar (503); T4 precisa de RAM alta para o modelo de video.
        options = {"auto": (["L4"], ["T4", "--high-mem"]), "L4": (["L4"],), "T4": (["T4", "--high-mem"],)}[a.gpu]
        for gpu in options:
            r = colab("new", "-s", SESSION, "--gpu", *gpu, timeout=120, check=False, env={"COLAB_CLI_ASSIGN_RETRIES": "1"})
            if SESSION in colab("sessions").stdout: print("VM criada:", *gpu); break
            print("Indisponivel:", *gpu)
        else: sys.exit("Nenhuma GPU disponivel agora. "+(r.stdout+r.stderr)[-300:])
    remote("import os; os.makedirs('/content/pf', exist_ok=True)")
    upload(HERE/"worker.py", "/content/pf/worker.py")
    print(remote("""
import subprocess, sys
w = "/content/pf/worker.py"
if subprocess.run(["pgrep", "-f", w], capture_output=True).returncode == 0: print("worker ja rodando")
else:
    r = subprocess.run([sys.executable, w, "--install"], capture_output=True, text=True); print(r.stdout)
    if r.returncode == 0:
        subprocess.Popen([sys.executable, w], stdout=open("/content/pf/worker.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
        print("worker iniciado")
""", timeout=180).strip())


def submit(jobs, files=()):
    for f in files: upload(f, f"/content/pf/out/{Path(f).name}")
    for i, j in enumerate(jobs):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            json.dump(j, f); f.flush()
            upload(f.name, f"/content/pf/jobs/{int(time.time()*1000)}_{i:02d}.json")
        print("na fila:", j["name"])


def image(a):
    w, h = map(int, a.size.split("x")); seeds = [int(s) for s in a.seeds.split(",")]
    submit([dict(kind="image", name=f"{a.name}_{s}" if len(seeds) > 1 else a.name, prompt=a.prompt if a.raw else f"{a.prompt.rstrip('. ')}. {STYLE}",
                 refs=[Path(r).name for r in a.ref], width=w, height=h, seed=s) for s in seeds], a.ref)


def video(a):
    if (a.frames-1) % 4: sys.exit("--frames precisa ser 4n+1: 25, 33, 41...")
    end = a.end or a.start
    submit([dict(kind="video", name=a.name, prompt=f"{a.prompt.rstrip('. ')}. {MOTION}", start=Path(a.start).name,
                 end=Path(end).name, frames=a.frames, seed=a.seed)], {a.start, end})


def fetch(a):
    """Espera e baixa cada resultado. Sai com erro se algum job falhar."""
    out = Path(a.dir); out.mkdir(parents=True, exist_ok=True); left = set(a.names); bad = []; end = time.time()+a.minutes*60
    while left and time.time() < end:
        ls = remote("import os; print('FILES', *os.listdir('/content/pf/out'))").split()
        for n in sorted(left):
            for ext in (".png", ".npz", ".err"):
                if n+ext in ls and colab("download", "-s", SESSION, f"/content/pf/out/{n}{ext}", str(out/(n+ext)), timeout=120, check=False).returncode == 0:
                    left.discard(n); print("baixado:", out/(n+ext), flush=True)
                    if ext == ".err": bad.append(n); print((out/(n+ext)).read_text())
                    break
        if left: time.sleep(10)
    if left: print("ainda pendente:", *sorted(left))
    sys.exit(bool(left or bad))


def status(a):
    print(colab("usage").stdout.strip()); print(colab("sessions").stdout.strip())
    log = remote("""
import subprocess
print(subprocess.run("nvidia-smi --query-gpu=name,memory.used,utilization.gpu --format=csv,noheader; ls /content/pf/jobs | grep -c 'json$'; tail -c 6000 /content/pf/worker.log", shell=True, capture_output=True).stdout.decode(errors="replace"))
""")
    head, *rest = log.strip().splitlines(); print(head); print("jobs na fila:", rest[0] if rest else "?")
    print("\n".join([m for l in rest for m in re.findall(r"\d+s \| .*", l)][-10:]))


def down(a):
    print(colab("stop", "-s", SESSION, check=False).stdout.strip()); print(colab("sessions").stdout.strip())


def main():
    p = argparse.ArgumentParser(description=__doc__); s = p.add_subparsers(required=True)
    c = s.add_parser("up", help="cria a VM e inicia o worker"); c.add_argument("--gpu", choices=("auto", "L4", "T4"), default="auto"); c.set_defaults(f=up)
    c = s.add_parser("image", help="FLUX: personagem, pose ou vista"); c.add_argument("name"); c.add_argument("prompt")
    c.add_argument("--ref", action="append", default=[]); c.add_argument("--size", default="704x704"); c.add_argument("--seeds", default="1")
    c.add_argument("--raw", action="store_true", help="usa o prompt sem acrescentar estilo e fundo magenta (cenarios, objetos rosa ou roxos)"); c.set_defaults(f=image)
    c = s.add_parser("video", help="Wan: anima a partir de um quadro inicial"); c.add_argument("name"); c.add_argument("prompt"); c.add_argument("--start", required=True)
    c.add_argument("--end", help="padrao: igual ao inicio, o que fecha o loop"); c.add_argument("--frames", type=int, default=33); c.add_argument("--seed", type=int, default=1); c.set_defaults(f=video)
    c = s.add_parser("fetch", help="espera e baixa resultados"); c.add_argument("names", nargs="+"); c.add_argument("--dir", default="work"); c.add_argument("--minutes", type=float, default=30); c.set_defaults(f=fetch)
    s.add_parser("status", help="saldo, GPU e log").set_defaults(f=status); s.add_parser("down", help="encerra a VM").set_defaults(f=down)
    sys.stdout.reconfigure(line_buffering=True)
    a = p.parse_args(); a.f(a)


if __name__ == "__main__": main()
