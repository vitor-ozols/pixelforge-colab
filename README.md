# PixelForge Colab

Skill para o Claude Code que gera personagens e animações em pixel art usando uma GPU do Google Colab, tudo pelo terminal.

| Caminhada | Voadora | Hadouken |
|---|---|---|
| ![](examples/walk.gif) | ![](examples/flying-kick.gif) | ![](examples/energy-blast.gif) |

## Como funciona

1. **FLUX.2 klein 4B** desenha o personagem.
2. **Wan 2.2 I2V 14B** (GGUF Q4 + LoRA Lightning de 4 passos) anima a partir desse desenho e volta à pose inicial.
3. **`sprite.py`** remove o fundo, reduz, trava a paleta e exporta PNGs, spritesheet e GIF.

| Arquivo | Função |
|---|---|
| `SKILL.md` | instruções que o Claude segue |
| `scripts/pf.py` | cria a VM, envia pedidos, baixa resultados, encerra |
| `scripts/worker.py` | roda na VM e executa os modelos |
| `scripts/sprite.py` | converte as saídas em sprites, no seu computador |

## Instalação

Requer Python 3.10+, [uv](https://docs.astral.sh/uv/) e Colab Pro.

```bash
git clone https://github.com/vitor-ozols/pixelforge-colab ~/.claude/skills/pixelforge-colab
pip install numpy pillow
uv tool install google-colab-cli
colab sessions   # faz o login na primeira vez
```

Depois, peça ao Claude: *"gera um cavaleiro em pixel art andando e atacando"*. Para usar sem o Claude, siga os comandos do `SKILL.md`.

## Limites

- Golpes rápidos podem borrar armas em um ou outro quadro; revise e corte com `--frames`.
- A VM consome unidades do Colab enquanto existir. Encerre com `pf.py down`.
- Cada modelo tem a própria licença; confira antes de uso comercial.
