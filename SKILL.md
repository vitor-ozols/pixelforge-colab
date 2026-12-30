---
name: pixelforge-colab
description: Gera personagens, sprites e animacoes em pixel art (andar, atacar, golpes, 8 direcoes) com modelos de imagem e video numa GPU do Google Colab, controlada pelo terminal. Use quando pedirem pixel art, sprite, spritesheet, personagem de jogo 2D ou GIF animado de personagem.
---

# PixelForge Colab

Imagem (FLUX.2 klein 4B) desenha o personagem; video (Wan 2.2 14B, 4 passos) anima; `sprite.py` converte em sprites
transparentes com paleta fixa. Os caminhos `scripts/` sao relativos a esta pasta; grave resultados no projeto do usuario.

## Fluxo

```bash
PF="python3 <pasta-da-skill>/scripts/pf.py"; SP="python3 <pasta-da-skill>/scripts/sprite.py"

$PF up                                   # L4 se houver, senao T4 com RAM alta
$PF image heroi "An original forest scout, green tunic, red scarf, brown boots. Side view facing screen right, neutral stance" --seeds 1,2,3
$PF fetch heroi_1 heroi_2 heroi_3        # baixa em work/ ; olhe e escolha
$SP start work/heroi_2.png work/inicio.png
$PF video soco "Side view of a pixel art scout. He throws one straight right punch to the right, then returns to the initial stance" --start work/inicio.png
$PF fetch soco                           # rode em segundo plano
$SP board work/soco.npz work/soco.png    # quadros numerados; olhe
$SP animate work/soco.npz sprites/soco --frames 0,2,4-14,18-26
$PF down                                 # sempre, ao terminar
```

`fetch` pode levar minutos: rode em segundo plano. `$PF status` mostra saldo, GPU e progresso.

## Regras que fazem diferenca

- **Olhe toda imagem** antes de entregar. Codigo sem erro nao significa sprite bom: confira direcao, membros, equipamento, tamanho e recorte.
- Prompts em ingles. Descreva o personagem sempre com o mesmo texto e use personagens originais.
- **Animacao vem do modelo de video.** Gerar quadro a quadro com o modelo de imagem da movimento ruim.
- O video comeca e termina no mesmo quadro (padrao), entao golpes diferentes que partem do mesmo `inicio.png` se emendam.
- **Um golpe por clipe.** Pedir jab, direto e gancho juntos rendeu so um soco.
- Diga no prompt a preparacao, o golpe, para que lado e a volta a pose inicial.
- **Caminhada:** o quadro inicial deve ser uma passada aberta, nao parado. Gere essa pose com `image --ref`, use `--frames 33` e `animate --cycle --trim`.
- Ataques: 33 ou 41 quadros. Deixe espaco no canvas para saltos e armas (`start --canvas`, `--height`, `--dx`).
- Efeitos com cores que o personagem nao tem (energia, fogo) precisam de `--extra-colors`.
- Corte quadros com lamina borrada ou membro sumido usando `--frames`; em geral melhora o ritmo.
- Sem `--trim` todos os golpes mantem o mesmo canvas e se alinham no jogo.

## Vistas e 8 direcoes

Use a vista aprovada como `--ref` e peca uma direcao por vez, com `--seeds 1,2`:
`"The same character from image 1, full back view, facing away from the viewer"`. Junte com
`$SP stills sprites/direcoes S.png SE.png ... --names S,SE,E,NE,N,NW,W,SW`.
Confira detalhes assimetricos (ombreira, espada, mochila): o modelo as vezes troca o lado, e diagonais podem sair como perfil puro.

## Arte para um jogo inteiro

- Aprove o personagem primeiro; objetos e cenarios seguem o traco dele. Repita a mesma frase de estilo em todos os prompts.
- Gere todas as imagens num lote e so depois os videos. Para muitos pedidos, monte a lista em Python e chame `pf.submit(jobs, arquivos)`.
- Cenario e textura: `image --raw --size 1152x640`, descrevendo estilo e "no characters, no road".
- Objetos rosa, roxos ou lilas: `--raw` com fundo verde ou azul liso; no magenta eles somem no recorte.
- Reduza cada objeto ao tamanho exato em que aparece na tela. Misturar tamanhos de pixel e o que mais estraga o visual.
- Reacoes de rosto (olhar para tras, raiva): se o video entortar as pernas, use o corpo da corrida e troque so a cabeca.
- Personagem visto de costas: escreva "We only see the back of the head, never the face".
- Teste dentro do jogo e grave uma partida: defeitos como objeto flutuando so aparecem ali.

## Custos e limites

- Exige Colab Pro para a RAM alta da T4. O saldo cai enquanto a VM existe, mesmo parada: rode `down`.
- `up` pode informar L4 indisponivel e cair para T4; e normal.
- Numa T4: imagem em segundos, clipe de 480x480 com 33 quadros em cerca de 3,5 min e de 640x480 com 41 em cerca de 5,5 min, mais o carregamento.
- Trocar entre imagem e video recarrega o modelo. Gere todas as imagens antes dos videos.
- Baixe tudo antes de `down`: a VM e apagada.
