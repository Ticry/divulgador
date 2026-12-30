"""Modelos novos de vídeo: top 3, qual você escolheria e carrinho.

  python modelos.py            cria os vídeos em videos/
  python modelos.py --avisar   publica e fixa no canal a lista dos produtos
"""
import html
import os
import random
import re
import subprocess
import sys
import wave
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

import numpy as np
from PIL import Image

import bot
from videos import (A, BRANCO, CANAL, CREME, FPS, L, LARANJA, ROXO, SAIDA, baixar, bloco, colar, logo,
                    mascara, pulo, quadrada, recorte, selo, simples, suave)

LISTA = SAIDA / "produtos.json"
COZINHA = {
    "cortador legumes": "Cortador de legumes", "ralador": "Ralador", "forma silicone": "Forma de silicone",
    "balanca cozinha": "Balança de cozinha", "porta tempero": "Porta-temperos", "escorredor louca": "Escorredor de louça",
    "dispenser detergente": "Dispenser de detergente", "mini processador": "Mini processador",
}
BANHEIRO = {
    "porta shampoo": "Porta-shampoo", "porta escova dente": "Porta-escova de dente", "tapete banheiro": "Tapete de banheiro",
    "saboneteira": "Saboneteira", "suporte secador": "Suporte de secador", "cesto roupa": "Cesto de roupa",
    "toalha banho": "Toalha de banho", "prateleira banheiro": "Prateleira de banheiro",
}
DUELO = {
    "luminaria mesa": "luminária", "garrafa termica": "garrafa térmica", "umidificador": "umidificador",
    "organizador maquiagem": "organizador de maquiagem", "relogio parede": "relógio de parede",
}
BARATOS = {
    "organizador gaveta": "Organizador de gaveta", "luz led sensor": "Luz com sensor", "gancho adesivo": "Ganchos adesivos",
    "escova limpeza": "Escova de limpeza", "pano microfibra": "Panos de microfibra", "organizador cabos": "Organizador de cabos",
    "porta ovos": "Porta-ovos", "fita led": "Fita de LED", "descascador legumes": "Descascador de legumes", "tampa silicone": "Tampas de silicone",
    "escorredor talher": "Escorredor de talheres", "suporte celular": "Suporte de celular",
}
usados = set()


def buscar(busca, nome, cfg, quantos=1, teto=150):
    """Os mais vendidos cujo título já começa falando do produto."""
    palavras, saida = busca.split(), []
    bons = [p for p in bot.buscar_shopee(busca) or []
            if bot.passa_no_filtro(p, cfg) and bot.numero(p["priceMin"]) <= teto and p["itemId"] not in usados
            and all(re.search(rf"\b{w[:6]}", simples(p["productName"])[:55]) for w in palavras)
            # a palavra principal logo no começo, para não pegar "alicate ... descascador"
            and simples(p["productName"])[:32].find(palavras[0][:6]) in range(25)]
    for p in sorted(bons, key=lambda p: -bot.numero(p["sales"]))[:12]:
        if len(saida) == quantos:
            break
        if any(p["imageUrl"] == o["imagem"] for o in saida):
            continue
        try:
            foto = quadrada(baixar(p["imageUrl"]))
        except (OSError, ValueError):
            continue
        usados.add(p["itemId"])
        saida.append({
            "id": f"shopee:{p['itemId']}", "loja": "Shopee", "titulo": p["productName"], "preco": bot.numero(p["priceMin"]),
            "desconto": int(bot.numero(p["priceDiscountRate"])), "cupom": "", "link": p["offerLink"], "imagem": p["imageUrl"],
            "nome": nome, "foto": foto, "vendas": int(bot.numero(p["sales"]))})
        print(f"  {nome} | {bot.reais(saida[-1]['preco'])} | {p['productName'][:70]}")
    return saida


def varios(grupo, cfg, quantos, teto=150):
    saida = []
    for busca, nome in random.sample(list(grupo.items()), len(grupo)):
        if len(saida) == quantos:
            break
        saida += buscar(busca, nome, cfg, 1, teto)
    return saida


def encher(pool, limite, maximo):
    """Combinação de 3 a `maximo` produtos que chega mais perto do limite sem passar."""
    melhor = []
    for _ in range(3000):
        lista, soma = [], 0
        for p in random.sample(pool, len(pool)):
            if len(lista) < maximo and soma + p["preco"] <= limite:
                lista.append(p)
                soma += p["preco"]
        if len(lista) >= 3 and soma > sum(p["preco"] for p in melhor):
            melhor = lista
    return melhor


# ---------- cenas ----------

def fundo(cor):
    return Image.new("RGB", (L, A), cor)


def vendidos(p):
    v = p["vendas"]
    return f"Mais de {v // 1000} mil vendidos" if v >= 1000 else f"{v} vendidos"


def preco(p):
    return bot.reais(p["preco"])


def cartao(p, tam, m):
    return recorte(p["foto"], 1.0, .5, .5, tam, m)


class Final:
    dura = 2.8

    def __init__(self):
        self.marca, self.canal = logo(400), selo(CANAL, LARANJA, BRANCO, 72)
        self.cta = bloco("Os links estão fixados no nosso Telegram", 900, 330, BRANCO, 100)
        data = datetime.now(bot.FUSO).strftime("%d/%m")
        self.aviso = bloco(f"Publicidade. Links de afiliado. Preços vistos em {data}, sem frete. Podem mudar.", 860, 170, CREME, 42)

    def quadro(self, u):
        q = fundo(ROXO)
        colar(q, self.marca, L / 2, 500, pulo(u / .4))
        colar(q, self.cta, L / 2, 900, suave((u - .15) / .3))
        colar(q, self.canal, L / 2, 1170, pulo((u - .35) / .35))
        colar(q, self.aviso, L / 2, 1390)
        return q


def top3(v):
    ps, final = v["produtos"], Final()
    m330, m860 = mascara(330, 36), mascara(860)
    titulo, sub = bloco(v["titulo"], 940, 380, BRANCO, 140), selo("O mais vendido fica por último", LARANJA, BRANCO, 48)
    minis = [cartao(p, 330, m330) for p in ps]
    arte = [(bloco(str(3 - i), 240, 240, BRANCO, 190), bloco(p["nome"], 940, 110, BRANCO, 92), selo(preco(p), BRANCO, ROXO, 96),
             selo(vendidos(p), ROXO if i % 2 else LARANJA, BRANCO, 50)) for i, p in enumerate(ps)]
    bolas = [selo_bola(LARANJA), selo_bola(ROXO), selo_bola(LARANJA)]

    def quadro(t):
        if t < 2.4:
            q = fundo(ROXO)
            colar(q, titulo, L / 2, 520, pulo((t + .12) / .4))
            for i, mini in enumerate(minis):
                colar(q, mini, 195 + i * 345, 960, pulo((t - .3 - i * .25) / .35))
            colar(q, sub, L / 2, 1270, pulo((t - 1.1) / .3))
            return q
        i = min(int((t - 2.4) / 3), 2)
        u = t - 2.4 - i * 3
        if t >= 11.4:
            return final.quadro(t - 11.4)
        num, nome, pr, vend = arte[i]
        q = fundo(LARANJA if i % 2 else ROXO)
        colar(q, nome, L / 2, 250, pulo((u + .1) / .35))
        colar(q, recorte(ps[i]["foto"], 1 + .05 * u, .5, .5, 860, m860), L / 2, 790, .6 + .4 * pulo(u / .35) if u < .35 else 1)
        colar(q, bolas[i], 200, 420, pulo((u - .1) / .3))
        colar(q, num, 200, 446, pulo((u - .1) / .3))
        colar(q, pr, L / 2, 1250, pulo((u - .7) / .35))
        colar(q, vend, L / 2, 1420, pulo((u - 1.2) / .3))
        return q
    return quadro, 11.4 + final.dura, [2.4, 5.4, 8.4, 11.4], [1.8, 4.6, 10.4, 13]


def selo_bola(cor):
    from PIL import ImageDraw
    b = Image.new("RGBA", (460, 460), (0, 0, 0, 0))
    ImageDraw.Draw(b).ellipse((0, 0, 459, 459), fill=cor)
    return b.resize((230, 230), Image.LANCZOS)


def duelo(v):
    a, b = v["produtos"]
    final, m = Final(), mascara(570)
    titulo = bloco(v["titulo"], 960, 250, BRANCO, 116)
    comenta = selo("Comenta: A ou B?", BRANCO, ROXO, 96)
    lados = []
    for p, letra, xf, xt, y, cor in ((a, "A", 345, 835, 710, LARANJA), (b, "B", 735, 245, 1300, ROXO)):
        lados.append((cartao(p, 570, m), selo_bola(cor), bloco(letra, 230, 230, BRANCO, 170), selo(preco(p), BRANCO, ROXO, 66),
                      bloco(vendidos(p), 370, 130, BRANCO, 46), xf, xt, y))
    base = fundo(ROXO)
    base.paste(LARANJA, (0, 1005, L, A))

    def quadro(t):
        if t >= 8.6:
            return final.quadro(t - 8.6)
        q = base.copy()
        if t < 5.6:
            colar(q, titulo, L / 2, 255, pulo((t + .12) / .4))
        for i, (foto, bola, letra, pr, vend, xf, xt, y) in enumerate(lados):
            colar(q, foto, xf, y, pulo((t - .2 - i * .5) / .4))
            colar(q, bola, xt, y - 150, pulo((t - .5 - i * .5) / .3))
            colar(q, letra, xt, y - 128, pulo((t - .5 - i * .5) / .3))
            colar(q, pr, xt, y + 55, pulo((t - 3 - i * .6) / .35))
            colar(q, vend, xt, y + 185, suave((t - 3.4 - i * .6) / .3))
        if t > 5.6:
            colar(q, comenta, L / 2, 260, pulo((t - 5.6) / .35) * (1 + .03 * np.sin(t * 7)))
        return q
    return quadro, 8.6 + final.dura, [.2, .7, 3, 3.6, 5.6, 8.6], [1.8, 4.6, 7.5, 10.2]


def carrinho(v):
    ps, final, passo = v["produtos"], Final(), 2.0
    n, m, mini = len(ps), mascara(780), mascara(180, 28)
    ini, fim = 2.4, 2.4 + passo * len(ps)
    titulo = bloco(v["titulo"], 940, 520, BRANCO, 140)
    minis = [cartao(p, 180, mini) for p in ps]
    grandes = [cartao(p, 300, mascara(300, 36)) for p in ps]
    nomes = [bloco(p["nome"], 940, 110, BRANCO, 92) for p in ps]
    precos = [selo("+ " + preco(p), LARANJA, BRANCO, 80) for p in ps]
    somas = np.cumsum([p["preco"] for p in ps])
    totais = [selo("Total " + bot.reais(s), BRANCO, ROXO, 74) for s in somas]
    res1 = bloco(f"{n} achados por", 900, 130, ROXO, 100)
    res2 = bloco(bot.reais(somas[-1]).replace(" ", "\u00a0"), 980, 260, BRANCO, 210)
    res3 = selo("Preço dos produtos, sem frete", ROXO, BRANCO, 46)
    xs = [L / 2 + (i - (n - 1) / 2) * 200 for i in range(n)]
    linhas = [ps[:3], ps[3:]] if n > 3 else [ps]

    def quadro(t):
        if t < ini:
            q = fundo(ROXO)
            colar(q, titulo, L / 2, 640, pulo((t + .12) / .4))
            for i, g in enumerate(minis):
                colar(q, g, xs[i], 1130, pulo((t - .5 - i * .15) / .3))
            return q
        if t < fim:
            i = min(int((t - ini) / passo), n - 1)
            u = t - ini - i * passo
            q = fundo(ROXO)
            colar(q, nomes[i], L / 2, 230, pulo((u + .1) / .3))
            colar(q, recorte(ps[i]["foto"], 1 + .05 * u, .5, .5, 780, m), L / 2, 720, .6 + .4 * pulo(u / .3) if u < .3 else 1)
            colar(q, precos[i], L / 2, 1115, pulo((u - .35) / .3))
            for j in range(i + 1):
                colar(q, minis[j], xs[j], 1310, 1 if j < i else pulo((u - .7) / .3))
            if i or u > .8:
                colar(q, totais[i if u > .8 else i - 1], L / 2, 1490, 1 + .12 * max(0, 1 - abs(u - .9) / .15))
            return q
        if t < fim + 2.6:
            u = t - fim
            q = fundo(LARANJA)
            y0 = 420 if len(linhas) > 1 else 560
            k = 0
            for r, linha in enumerate(linhas):
                for c in range(len(linha)):
                    colar(q, grandes[k], L / 2 + (c - (len(linha) - 1) / 2) * 325, y0 + r * 325, pulo((u - k * .06) / .3))
                    k += 1
            colar(q, res1, L / 2, 1000, suave(u / .2))
            colar(q, res2, L / 2, 1180, pulo((u - .15) / .35))
            colar(q, res3, L / 2, 1390, pulo((u - .7) / .3))
            return q
        return final.quadro(t - fim - 2.6)
    batidas = [ini + i * passo for i in range(n)] + [fim, fim + 2.6]
    return quadro, fim + 2.6 + final.dura, batidas, [1.8, fim - .4, fim + 1.6, fim + 4.4]


# ---------- som e montagem ----------

def som(caminho, semente, fim, batidas):
    r, n = 44100, int(44100 * fim)
    t, s, rng = np.arange(n) / r, np.zeros(n), np.random.default_rng(semente)

    def por(inicio, onda, vol):
        i = int(inicio * r)
        f = min(n, i + len(onda))
        if f > i:
            s[i:f] += vol * onda[:f - i]
    x, h, y, g = (np.arange(int(d * r)) / r for d in (.28, .05, .3, .9))
    bumbo = np.sin(2 * np.pi * (48 * x + 22 * (1 - np.exp(-x * 28)))) * np.exp(-x * 13)
    base = 196 * 2 ** (rng.integers(0, 6) / 12)
    notas = [[0, 7, 12, 7, 3, 10, 15, 10], [0, 4, 7, 12, 9, 7, 4, 7], [0, 12, 7, 12, 5, 12, 7, 3]][semente % 3]
    for k in range(int(fim / .5)):
        por(k * .5, bumbo, .8)
        por(k * .5 + .25, rng.normal(size=len(h)) * np.exp(-h * 90), .16)
        for j in range(2):
            f = base * 2 ** (notas[(2 * k + j) % 8] / 12)
            por(k * .5 + j * .25, (np.sin(2 * np.pi * f * y) + .35 * np.sin(4 * np.pi * f * y)) * np.exp(-y * 11) * np.minimum(1, y * 300), .2)
    for b in batidas:
        for st in (12, 19, 24):
            por(b, np.sin(2 * np.pi * base * 2 ** (st / 12) * g) * np.exp(-g * 5), .15)
    s = np.tanh(s * np.clip((fim - t) / .5, 0, 1) * 1.2)
    with wave.open(str(caminho), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(r)
        w.writeframes((s / np.abs(s).max() * 30000).astype("<i2").tobytes())


def montar(args):
    i, v = args
    quadro, dura, batidas, momentos = {"top3": top3, "duelo": duelo, "carrinho": carrinho}[v["modelo"]](v)
    arq = SAIDA / v["arquivo"]
    audio, tmp = arq.with_suffix(".wav"), arq.with_name(f"tmp-{arq.name}")
    som(audio, i, dura, batidas)
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}", "-r", str(FPS), "-i", "-",
         "-i", str(audio), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "44100", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(tmp)], stdin=subprocess.PIPE)
    marcas, provas = {int(m * FPS) for m in momentos}, []
    for n in range(int(dura * FPS)):
        q = quadro(n / FPS)
        ff.stdin.write(q.tobytes())
        if n in marcas:
            provas.append(q.resize((270, 480), Image.LANCZOS))
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError(f"ffmpeg falhou em {arq.name}")
    tmp.rename(arq)
    audio.unlink()
    return provas


def planejar(cfg):
    planos = []
    so_carrinho = os.environ.get("MODELO") == "carrinho"
    for chave, grupo, titulo in (("cozinha", COZINHA, "3 achadinhos pra cozinha"), ("banheiro", BANHEIRO, "3 achadinhos pro banheiro")):
        if so_carrinho:
            break
        print(titulo)
        ps = sorted(varios(grupo, cfg, 3), key=lambda p: p["vendas"])
        if len(ps) == 3:
            planos.append({"modelo": "top3", "arquivo": f"top3-{chave}.mp4", "titulo": titulo, "produtos": ps, "tag": chave,
                           "frase": f"{titulo} 👀 Qual deles você levaria?"})
    feitos = 2 if so_carrinho else 0
    for busca, nome in random.sample(list(DUELO.items()), len(DUELO)):
        if feitos == 2:
            break
        print(f"Duelo: {nome}")
        ps = buscar(busca, nome.capitalize(), cfg, 2)
        if len(ps) == 2:
            feitos += 1
            slug = re.sub("[^a-z]+", "-", simples(nome))
            planos.append({"modelo": "duelo", "arquivo": f"duelo-{slug}.mp4", "titulo": f"Qual {nome} você escolheria?", "produtos": ps,
                           "tag": slug.replace("-", ""), "frase": f"Qual {nome} você escolheria? Comenta A ou B! 👇"})
    print("Carrinhos")
    pool = varios(BARATOS, cfg, len(BARATOS), 45)
    for limite, maximo in ((50, 4), (100, 5)):
        ps = encher(pool, limite, maximo)
        if ps:
            pool = [p for p in pool if p not in ps]
            planos.append({"modelo": "carrinho", "arquivo": f"carrinho-{limite}-reais.mp4", "titulo": f"O que dá pra comprar com R$\u00a0{limite}?",
                           "produtos": sorted(ps, key=lambda p: p["preco"]), "tag": "shopee",
                           "frase": f"O que dá pra comprar com R$ {limite}? 🛒 Você colocaria o que no carrinho?"})
    return planos


def criar():
    cfg = bot.ler_json(bot.PASTA / "config.json", {})
    planos = planejar(cfg)
    if not planos:
        sys.exit("A Shopee não respondeu ou nenhum produto passou nos filtros. Tente de novo.")
    SAIDA.mkdir(exist_ok=True)
    with ProcessPoolExecutor() as ex:
        provas = list(ex.map(montar, enumerate(planos)))
    folha = Image.new("RGB", (4 * 280 + 10, len(provas) * 490 + 10), (230, 230, 230))
    for y, linha in enumerate(provas):
        for x, img in enumerate(linha):
            folha.paste(img, (10 + x * 280, 10 + y * 490))
    folha.save(SAIDA / "previa.jpg", quality=85)
    textos = []
    for v in planos:
        tags = f"#achadinhos #achadinhosshopee #casa #{v['tag']} #publi"
        itens = "\n".join(f"- {p['nome']}: {preco(p)} {p['link']}" for p in v["produtos"])
        textos.append(f"{v['arquivo']}\n\nTikTok:\n{v['frase']}\nOs links estão no Telegram: {CANAL}\n{tags}\n\n"
                      f"Instagram:\n{v['frase']}\nOs links estão no Telegram, na bio.\n{tags}\n\nProdutos:\n{itens}\n")
    (SAIDA / "legendas.txt").write_text(("\n" + "-" * 40 + "\n\n").join(textos), encoding="utf-8")
    agora = datetime.now(bot.FUSO).isoformat(timespec="minutes")
    chaves = ("id", "loja", "titulo", "preco", "desconto", "cupom", "link", "imagem")
    ofertas = [{k: p[k] for k in chaves} | {"quando": agora} for v in planos for p in v["produtos"]]
    ids = {o["id"] for o in ofertas}
    bot.gravar_json(bot.SITE, (ofertas + [o for o in bot.ler_json(bot.SITE, []) if o["id"] not in ids])[:cfg["ofertas_no_site"]])
    lista = [{"titulo": v["titulo"], "produtos": [[p["nome"], p["preco"], p["link"]] for p in v["produtos"]]} for v in planos]
    # ao refazer parte dos vídeos, mantém na lista os que já estavam bons
    novos = {v["titulo"] for v in lista}
    bot.gravar_json(LISTA, [v for v in bot.ler_json(bot.PASTA / "anterior" / "produtos.json", []) if v["titulo"] not in novos] + lista)
    print(f"{len(planos)} vídeos prontos.")


def avisar():
    partes = ["📌 <b>Produtos dos nossos vídeos</b>"]
    for v in bot.ler_json(LISTA, []):
        letras = "AB" if len(v["produtos"]) == 2 else None
        linhas = [f"\n<b>{html.escape(v['titulo'])}</b>"]
        for i, (nome, valor, link) in enumerate(v["produtos"]):
            marca = f"{letras[i]}: " if letras else "• "
            linhas.append(f'{marca}<a href="{html.escape(link)}">{html.escape(nome)}</a>, a partir de {bot.reais(valor)}')
        partes.append("\n".join(linhas))
    partes.append("\n<i>Links de afiliado. Os preços podem mudar a qualquer momento.</i>")
    canal = bot.segredo("TELEGRAM_CANAL")
    dados = {"chat_id": canal, "parse_mode": "HTML", "text": "\n".join(partes), "link_preview_options": {"is_disabled": True}}
    editar = os.environ.get("EDITAR", "").strip()
    if editar:
        bot.telegram("editMessageText", {**dados, "message_id": int(editar)})
        print("Lista fixada corrigida.")
        return
    r = bot.telegram("sendMessage", dados)
    bot.telegram("pinChatMessage", {"chat_id": canal, "message_id": r["result"]["message_id"], "disable_notification": True})
    print("Lista publicada e fixada no canal.")


if __name__ == "__main__":
    avisar() if "--avisar" in sys.argv else criar()
