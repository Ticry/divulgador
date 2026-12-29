"""Cria vídeos verticais (1080x1920) de achadinhos para casa, prontos para postar.

Busca os produtos na Shopee, monta os vídeos em videos/, escreve as legendas e
põe os produtos no site e na fila do canal, para o link existir quando o vídeo sair.
"""
import io
import math
import os
import random
import re
import subprocess
import sys
import time
import unicodedata
import urllib.request
import wave
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import bot

L, A, FPS = 1080, 1920, 30
SAIDA = bot.PASTA / "videos"
FONTE = os.environ.get("FONTE", str(bot.PASTA / "Poppins-ExtraBold.ttf"))
CANAL = "@PROMONAMIRA1"
QUANTOS = int(os.environ.get("QUANTOS", "10"))
ROXO, LARANJA, BRANCO, CREME = (42, 17, 64), (255, 90, 54), (255, 255, 255), (255, 236, 226)
T1, T2, T3, FIM = 2.4, 5.4, 8.2, 11.0

# busca na Shopee: (nome no vídeo, tag). O título do anúncio precisa ter todas as palavras da busca.
PRODUTOS = {
    "organizador geladeira": ("Organizador de geladeira", "organizacao"),
    "fita led": ("Fita de LED", "fitaled"),
    "mini processador": ("Mini processador de alimentos", "cozinha"),
    "umidificador": ("Umidificador de ar", "umidificador"),
    "dispenser detergente": ("Dispenser de detergente", "cozinhaorganizada"),
    "porta tempero": ("Porta-temperos", "temperos"),
    "luminaria mesa": ("Luminária de mesa", "luminaria"),
    "escorredor louca": ("Escorredor de louça", "cozinha"),
    "mop": ("Mop de limpeza", "limpeza"),
    "organizador gaveta": ("Organizador de gaveta", "organizacao"),
    "potes hermeticos": ("Potes herméticos", "potes"),
    "sensor presenca luz": ("Luz com sensor de presença", "iluminacao"),
    "tapete banheiro": ("Tapete de banheiro", "banheiro"),
    "sapateira": ("Sapateira", "organizacao"),
    "garrafa termica": ("Garrafa térmica", "garrafatermica"),
    "varal": ("Varal", "lavanderia"),
}


def simples(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


def baixar(url):
    pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(pedido, timeout=30) as r:
        return Image.open(io.BytesIO(r.read())).convert("RGB")


def escolher(cfg):
    escolhidos = []
    for busca, (nome, tag) in random.sample(list(PRODUTOS.items()), len(PRODUTOS)):
        if len(escolhidos) >= QUANTOS:
            break
        palavras = busca.split()
        bons = [p for p in bot.buscar_shopee(busca) or []
                if bot.passa_no_filtro(p, cfg)
                and all(re.search(rf"\b{w[:6]}", simples(p["productName"])) for w in palavras)
                and bot.numero(p["priceMin"]) <= 120]
        # os mais vendidos primeiro; o primeiro cuja foto abrir entra
        for p in sorted(bons, key=lambda p: -bot.numero(p["sales"]))[:5]:
            try:
                foto = baixar(p["imageUrl"])
            except (OSError, ValueError) as erro:
                print(f"Foto não abriu ({nome}): {erro}")
                continue
            escolhidos.append({
                "id": f"shopee:{p['itemId']}", "loja": "Shopee", "titulo": p["productName"],
                "preco": bot.numero(p["priceMin"]), "desconto": int(bot.numero(p["priceDiscountRate"])),
                "cupom": "", "link": p["offerLink"], "imagem": p["imageUrl"],
                "nome": nome, "tag": tag, "foto": foto,
                "nota": bot.numero(p["ratingStar"]), "vendas": int(bot.numero(p["sales"])),
            })
            print(f"Escolhido: {nome} | {bot.reais(bot.numero(p['priceMin']))} | {p['productName'][:70]}")
            break
    return escolhidos


# ---------- desenho ----------

def suave(x):
    return 1 - (1 - min(max(x, 0), 1)) ** 3


def pulo(x):
    x = min(max(x, 0), 1)
    return 1 + 2.7 * (x - 1) ** 3 + 1.7 * (x - 1) ** 2


def bloco(texto, larg, alt, cor, maximo=130):
    """Texto centralizado, no maior tamanho que couber na caixa."""
    for tam in range(maximo, 30, -4):
        f = ImageFont.truetype(FONTE, tam)
        linhas, atual = [], ""
        for p in texto.split(" "):
            teste = f"{atual} {p}".strip()
            if f.getlength(teste) <= larg or not atual:
                atual = teste
            else:
                linhas.append(atual)
                atual = p
        linhas.append(atual)
        passo = int(tam * 1.14)
        if passo * len(linhas) <= alt and max(f.getlength(x) for x in linhas) <= larg:
            break
    img = Image.new("RGBA", (larg, passo * len(linhas) + int(tam * .25)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, linha in enumerate(linhas):
        d.text((larg / 2, i * passo + passo / 2), linha.replace("\u00a0", " "), font=f, fill=cor, anchor="mm")
    return img


def colar(q, img, cx, cy, escala=1.0):
    if escala <= .02:
        return
    if abs(escala - 1) > .004:
        img = img.resize((max(1, int(img.width * escala)), max(1, int(img.height * escala))), Image.BILINEAR)
    q.paste(img, (int(cx - img.width / 2), int(cy - img.height / 2)), img)


def selo(texto, fundo, cor, tam=54):
    f = ImageFont.truetype(FONTE, tam)
    w = int(f.getlength(texto) + tam * 1.3)
    img = Image.new("RGBA", (w, int(tam * 1.75)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, img.height - 1), tam // 2, fill=fundo)
    d.text((w / 2, img.height / 2), texto, font=f, fill=cor, anchor="mm")
    return img


def logo(tam):
    e = tam * 2 / 1024
    img = Image.new("RGBA", (tam * 2, tam * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, tam * 2 - 1, tam * 2 - 1), fill=LARANJA)
    d.rounded_rectangle([274 * e, 430 * e, 386 * e, 856 * e], 56 * e, fill=BRANCO)
    d.ellipse([c * e for c in (274, 168, 814, 708)], fill=BRANCO)
    d.ellipse([c * e for c in (386, 280, 702, 596)], fill=LARANJA)
    d.ellipse([c * e for c in (478, 372, 610, 504)], fill=ROXO)
    return img.resize((tam, tam), Image.LANCZOS)


def quadrada(foto):
    lado = max(foto.size)
    q = Image.new("RGB", (lado, lado), BRANCO)
    q.paste(foto, ((lado - foto.width) // 2, (lado - foto.height) // 2))
    return q.resize((1400, 1400), Image.LANCZOS)


def recorte(foto, zoom, fx, fy, tam, mascara):
    lado = 1400 / zoom
    x, y = (1400 - lado) * fx, (1400 - lado) * fy
    img = foto.resize((tam, tam), Image.BILINEAR, box=(x, y, x + lado, y + lado)).convert("RGBA")
    img.putalpha(mascara)
    return img


def mascara(tam, raio=56):
    m = Image.new("L", (tam * 2, tam * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, tam * 2 - 1, tam * 2 - 1), raio * 2, fill=255)
    return m.resize((tam, tam), Image.LANCZOS)


def gancho(p, formato):
    if formato == "teto":
        return f"Achadinho pra casa por menos de R$\u00a0{int(math.floor(p['preco'] / 10) * 10 + 10)}"
    return "Quanto você acha que custa?" if formato == "quiz" else "Eu não sabia que precisava disso"


# ---------- som ----------

def som(caminho, semente):
    r, n = 44100, int(44100 * FIM)
    t = np.arange(n) / r
    s = np.zeros(n)
    rng = np.random.default_rng(semente)
    batida = .5

    def por(inicio, onda, vol):
        i = int(inicio * r)
        fim = min(n, i + len(onda))
        if fim > i:
            s[i:fim] += vol * onda[:fim - i]

    x = np.arange(int(.28 * r)) / r
    bumbo = np.sin(2 * np.pi * (48 * x + 22 * (1 - np.exp(-x * 28)))) * np.exp(-x * 13)
    h = np.arange(int(.05 * r)) / r
    chimbal = rng.normal(size=len(h)) * np.exp(-h * 90)
    base = 220 * 2 ** (rng.integers(0, 5) / 12)
    notas = [0, 7, 12, 7, 3, 10, 15, 10]
    for k in range(int(FIM / batida)):
        b = k * batida
        suspense = T1 <= b < T2
        if not suspense:
            por(b, bumbo, .8)
            por(b + batida / 2, chimbal, .16)
        for j in range(2):
            y = np.arange(int(.3 * r)) / r
            f = base * 2 ** (notas[(2 * k + j) % 8] / 12)
            tom = (np.sin(2 * np.pi * f * y) + .35 * np.sin(4 * np.pi * f * y)) * np.exp(-y * 11) * np.minimum(1, y * 300)
            por(b + j * batida / 2, tom, .1 if suspense else .2)
    c = np.arange(int(.09 * r)) / r
    for k in range(3):  # contagem
        por(T1 + k, np.sin(2 * np.pi * 880 * c) * np.exp(-c * 40), .45)
    g = np.arange(int(1.3 * r)) / r
    for semitom in (12, 16, 19, 24):  # acorde da revelação
        por(T2, np.sin(2 * np.pi * base * 2 ** (semitom / 12) * g) * np.exp(-g * 3), .2)
    s *= np.clip((FIM - t) / .5, 0, 1)
    s = np.tanh(s * 1.2)
    with wave.open(str(caminho), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(r)
        w.writeframes((s / np.abs(s).max() * 30000).astype("<i2").tobytes())


# ---------- vídeo ----------

def quadros(p, formato):
    foto = quadrada(p["foto"])
    m900, m560 = mascara(900), mascara(560)
    topo = bloco(gancho(p, formato), 940, 290, BRANCO, 124)
    nome = bloco(p["nome"], 900, 170, BRANCO, 88)
    nums = [bloco(x, 220, 230, BRANCO, 170) for x in "321"]
    bola = Image.new("RGBA", (460, 460), (0, 0, 0, 0))
    ImageDraw.Draw(bola).ellipse((0, 0, 459, 459), fill=LARANJA)
    bola = bola.resize((230, 230), Image.LANCZOS)
    vendas = p["vendas"]
    prova = (f"Mais de {vendas // 1000} mil vendidos" if vendas >= 1000 else f"{vendas} vendidos")
    prova1 = selo(prova, LARANJA, BRANCO)
    prova2 = selo(f"Nota {p['nota']:.1f} de 5".replace(".", ","), BRANCO, ROXO)
    nome2 = bloco(p["nome"], 900, 96, ROXO, 84)
    por = bloco("A partir de", 700, 90, ROXO, 64)
    preco = bloco(bot.reais(p["preco"]).replace(" ", "\u00a0"), 980, 270, BRANCO, 220)
    off = selo(f"{p['desconto']}% de desconto", ROXO, BRANCO, 62)
    marca = logo(400)
    cta = bloco("O link está no nosso Telegram", 900, 270, BRANCO, 104)
    canal = selo(CANAL, LARANJA, BRANCO, 72)
    data = datetime.now(bot.FUSO).strftime("%d/%m")
    aviso = bloco(f"Publicidade. Link de afiliado. Preço visto em {data}, pode mudar.", 860, 150, CREME, 42)
    cortes = [(1.0, .5, .5), (1.55, .25, .3), (1.55, .75, .7)]
    for i in range(int(FIM * FPS)):
        t = i / FPS
        if t < T2:
            q = Image.new("RGB", (L, A), ROXO)
            if t < T1:
                colar(q, recorte(foto, 1 + .1 * t / T1, .5, .5, 900, m900), L / 2, 960, .55 + .45 * pulo(t / .45) if t < .45 else 1)
                colar(q, topo, L / 2, 330, pulo((t + .12) / .4))
            else:
                k = min(int(t - T1), 2)
                u = t - T1 - k
                z, fx, fy = cortes[k]
                colar(q, recorte(foto, z + .1 * u, fx, fy, 900, m900), L / 2, 960)
                if formato == "quiz":
                    colar(q, topo, L / 2, 330)
                    colar(q, bola, 860, 560, pulo(u / .25))
                    colar(q, nums[k], 860, 584, pulo(u / .25))
                else:
                    colar(q, nome, L / 2, 330, pulo((t - T1) / .35))
                    if k >= 1:
                        colar(q, prova1, L / 2, 1330, pulo((t - T1 - 1) / .3))
                    if k >= 2 and p["nota"]:
                        colar(q, prova2, L / 2, 1450, pulo((t - T1 - 2) / .3))
                if formato == "quiz":
                    colar(q, nome, L / 2, 1535, pulo((t - T1) / .35))
        elif t < T3:
            u = t - T2
            q = Image.new("RGB", (L, A), LARANJA)
            colar(q, recorte(foto, 1.0, .5, .5, 560, m560), L / 2, 500)
            colar(q, nome2, L / 2, 880)
            colar(q, por, L / 2, 1010, suave(u / .2))
            colar(q, preco, L / 2, 1165, pulo(u / .35))
            if u > .5:
                colar(q, off, L / 2, 1370, pulo((u - .5) / .3))
            if u < .12:
                q = Image.blend(q, Image.new("RGB", (L, A), BRANCO), 1 - u / .12)
        else:
            u = t - T3
            q = Image.new("RGB", (L, A), ROXO)
            colar(q, marca, L / 2, 560, pulo(u / .4))
            colar(q, cta, L / 2, 930, suave((u - .15) / .3))
            colar(q, canal, L / 2, 1170, pulo((u - .35) / .35))
            colar(q, aviso, L / 2, 1380)
        yield q


def montar(args):
    i, p, formato = args
    arq = SAIDA / f"{i:02d}-{re.sub('[^a-z0-9]+', '-', simples(p['nome'])).strip('-')}.mp4"
    audio, tmp = arq.with_suffix(".wav"), arq.with_name(f"tmp-{arq.name}")
    som(audio, i)
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}", "-r", str(FPS),
         "-i", "-", "-i", str(audio), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "44100", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(tmp)],
        stdin=subprocess.PIPE)
    provas = []
    for n, q in enumerate(quadros(p, formato)):
        ff.stdin.write(q.tobytes())
        if n in (int(1.5 * FPS), int((T2 - .3) * FPS), int((T2 + 1.5) * FPS), int((T3 + 1.5) * FPS)):
            provas.append(q.resize((270, 480), Image.LANCZOS))
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError(f"ffmpeg falhou em {arq.name}")
    tmp.rename(arq)
    audio.unlink()
    return arq.name, provas


def legenda(i, arq, p, formato):
    frase = {"quiz": "Você acertou o preço? Conta aqui nos comentários!",
             "teto": f"{p['nome']} a partir de {bot.reais(p['preco'])}.",
             "precisa": "Manda pra quem ia querer um desses em casa."}[formato]
    return (f"{i}. {arq}\n\n{gancho(p, formato)}\n{frase}\nO link está no Telegram: {CANAL}\n"
            f"#achadinhos #achadinhosshopee #casa #{p['tag']} #publi\n\nLink do produto: {p['link']}\n")


def main():
    cfg = bot.ler_json(bot.PASTA / "config.json", {})
    produtos = escolher(cfg)
    if not produtos:
        sys.exit("A Shopee não respondeu ou nenhum produto passou nos filtros. Tente de novo.")
    SAIDA.mkdir(exist_ok=True)
    formatos = [("quiz", "precisa", "teto")[i % 3] for i in range(len(produtos))]
    with ProcessPoolExecutor() as ex:
        feitos = list(ex.map(montar, [(i + 1, p, f) for i, (p, f) in enumerate(zip(produtos, formatos))]))
    folha = Image.new("RGB", (4 * 280 + 10, len(feitos) * 490 + 10), (230, 230, 230))
    for y, (_, provas) in enumerate(feitos):
        for x, img in enumerate(provas):
            folha.paste(img, (10 + x * 280, 10 + y * 490))
    folha.save(SAIDA / "previa.jpg", quality=85)
    (SAIDA / "legendas.txt").write_text(
        ("\n" + "-" * 40 + "\n\n").join(legenda(i + 1, a, p, f) for i, ((a, _), p, f) in enumerate(zip(feitos, produtos, formatos))),
        encoding="utf-8")

    # os produtos entram no site já e no canal aos poucos, pela fila do bot.py
    agora = datetime.now(bot.FUSO).isoformat(timespec="minutes")
    ofertas = [{k: p[k] for k in ("id", "loja", "titulo", "preco", "desconto", "cupom", "link", "imagem")} | {"quando": agora}
               for p in produtos]
    ids = {o["id"] for o in ofertas}
    site = ofertas + [o for o in bot.ler_json(bot.SITE, []) if o["id"] not in ids]
    bot.gravar_json(bot.SITE, site[:cfg["ofertas_no_site"]])
    bot.gravar_json(bot.FILA, [o for o in bot.ler_json(bot.FILA, []) if o["id"] not in ids] + ofertas)
    print(f"{len(feitos)} vídeos prontos.")


if __name__ == "__main__":
    main()
