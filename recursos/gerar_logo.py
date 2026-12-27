"""Gera o logo do app (diamante dourado lapidado): recursos/diamante.ico, .png e frontend/public/diamante.svg."""

from pathlib import Path

from PIL import Image, ImageDraw

PASTA = Path(__file__).resolve().parent
# pontos em 0..1: mesa (topo), cintura e ponta
T0, T1, T2 = (0.28, 0.16), (0.50, 0.16), (0.72, 0.16)
G0, G1, G2, G3 = (0.04, 0.38), (0.36, 0.38), (0.64, 0.38), (0.96, 0.38)
B = (0.50, 0.94)
FACETAS = [  # (pontos, cor) — luz vindo de cima à esquerda
    ((G0, T0, G1), "#F2CC5E"),
    ((T0, T1, G1), "#FFE9A3"),
    ((T1, G2, G1), "#FFF6D6"),
    ((T1, T2, G2), "#F7D877"),
    ((T2, G3, G2), "#D9A633"),
    ((G0, G1, B), "#C9962A"),
    ((G1, G2, B), "#E8BC4A"),
    ((G2, G3, B), "#9C6E0C"),
]
CONTORNO = "#5E4108"


def desenhar(lado: int) -> Image.Image:
    escala = 4  # desenha grande e reduz: bordas suaves
    t = lado * escala
    img = Image.new("RGBA", (t, t), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    p = lambda pt: (pt[0] * t, pt[1] * t)
    largura = max(1, round(t * (0.016 if lado >= 128 else 0.022 if lado >= 48 else 0.04)))
    for pontos, cor in FACETAS:
        d.polygon([p(x) for x in pontos], fill=cor)
    for pontos, _ in FACETAS:
        d.line([p(x) for x in pontos] + [p(pontos[0])], fill=CONTORNO, width=largura, joint="curve")
    if lado >= 48:  # brilho
        cx, cy, r = 0.80 * t, 0.10 * t, 0.07 * t
        d.polygon([(cx, cy - r), (cx + r * 0.22, cy - r * 0.22), (cx + r, cy), (cx + r * 0.22, cy + r * 0.22),
                   (cx, cy + r), (cx - r * 0.22, cy + r * 0.22), (cx - r, cy), (cx - r * 0.22, cy - r * 0.22)],
                  fill="#FFFBEA")
    return img.resize((lado, lado), Image.LANCZOS)


def svg() -> str:
    f = lambda pts: " ".join(f"{x * 64:.1f},{y * 64:.1f}" for x, y in pts)
    faces = "\n".join(f'  <polygon points="{f(pts)}" fill="{cor}"/>' for pts, cor in FACETAS)
    linhas = "\n".join(f'  <polygon points="{f(pts)}" fill="none" stroke="{CONTORNO}" stroke-width="1.3" '
                       f'stroke-linejoin="round"/>' for pts, _ in FACETAS)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">\n{faces}\n{linhas}\n</svg>\n'


if __name__ == "__main__":
    tamanhos = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    imagens = [desenhar(s) for s in tamanhos]
    imagens[-1].save(PASTA / "diamante.ico", sizes=[(s, s) for s in tamanhos], append_images=imagens[:-1])
    desenhar(512).save(PASTA / "diamante.png")
    publico = PASTA.parent / "frontend" / "public"
    publico.mkdir(exist_ok=True)
    (publico / "diamante.svg").write_text(svg(), encoding="utf-8")
    print("ok")
