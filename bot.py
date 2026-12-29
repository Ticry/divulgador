"""Divulgador de promoções: busca ofertas na Shopee, lê a lista do Mercado Livre
e publica no Telegram. Também atualiza as ofertas do site (docs/ofertas.json).

Uso:
  python bot.py            publica de verdade
  python bot.py --teste    só mostra o que publicaria
"""
import csv
import hashlib
import html
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PASTA = Path(__file__).resolve().parent
ENVIADOS = PASTA / "enviados.json"
SITE = PASTA / "docs" / "ofertas.json"
LISTA_ML = PASTA / "mercado_livre.csv"
FILA = PASTA / "fila.json"  # produtos dos vídeos, à espera de sair no canal
FUSO = ZoneInfo("America/Sao_Paulo")
SHOPEE_URL = os.environ.get("SHOPEE_URL", "https://open-api.affiliate.shopee.com.br/graphql")
TELEGRAM_URL = os.environ.get("TELEGRAM_URL", "https://api.telegram.org")
TENTATIVAS = 6
PAUSA = float(os.environ.get("PAUSA", "3"))

CONSULTA = """query($keyword: String, $sortType: Int, $page: Int, $limit: Int) {
  productOfferV2(keyword: $keyword, sortType: $sortType, page: $page, limit: $limit) {
    nodes { itemId productName offerLink imageUrl priceMin priceDiscountRate
            sales ratingStar commissionRate shopName }
  }
}"""


def ler_json(caminho, padrao):
    if not caminho.exists():
        return padrao
    return json.loads(caminho.read_text(encoding="utf-8"))


def gravar_json(caminho, dados):
    caminho.parent.mkdir(exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")


def segredo(nome):
    valor = os.environ.get(nome, "").strip()
    if not valor:
        sys.exit(f"Falta configurar o segredo {nome}. Veja o LEIA-ME.")
    return valor


def numero(valor):
    try:
        return float(valor or 0)
    except (TypeError, ValueError):
        return 0.0


def link_ok(link):
    return isinstance(link, str) and link.startswith("https://")


def postar_json(url, corpo, cabecalhos=None):
    pedido = urllib.request.Request(
        url, data=corpo, headers={"Content-Type": "application/json", **(cabecalhos or {})}
    )
    with urllib.request.urlopen(pedido, timeout=30) as resposta:
        return json.loads(resposta.read())


# ---------- Shopee ----------

def assinatura(app_id, senha, momento, corpo):
    return hashlib.sha256(f"{app_id}{momento}{corpo}{senha}".encode()).hexdigest()


def buscar_shopee(palavra, pagina=1):
    app_id, senha = segredo("SHOPEE_APP_ID"), segredo("SHOPEE_SECRET")
    corpo = json.dumps({
        "query": CONSULTA,
        # sortType 2 = mais vendidos
        "variables": {"keyword": palavra, "sortType": 2, "page": pagina, "limit": 50},
    })
    # A Shopee falha ao acaso com "[10000] System Error"; repetir costuma resolver.
    for tentativa in range(TENTATIVAS):
        if tentativa:
            time.sleep(PAUSA)
        momento = int(time.time())
        try:
            resposta = postar_json(SHOPEE_URL, corpo.encode(), {
                "Authorization": f"SHA256 Credential={app_id}, Timestamp={momento}, "
                                 f"Signature={assinatura(app_id, senha, momento, corpo)}"
            })
        except OSError as erro:
            motivo = f"sem resposta ({erro})"
            continue
        if not resposta.get("errors"):
            return resposta["data"]["productOfferV2"]["nodes"] or []
        motivo = str(resposta["errors"][0].get("message"))
        if "10000" not in motivo and "10030" not in motivo:
            raise RuntimeError(f"A Shopee recusou a busca: {motivo}")
    print(f"Busca '{palavra}' falhou {TENTATIVAS} vezes: {motivo}")
    return None


def passa_no_filtro(p, cfg):
    return (
        link_ok(p.get("offerLink"))
        and numero(p.get("priceMin")) > 0
        and numero(p.get("priceDiscountRate")) >= cfg["desconto_minimo"]
        and numero(p.get("ratingStar")) >= cfg["nota_minima"]
        and numero(p.get("sales")) >= cfg["vendas_minimas"]
        and numero(p.get("commissionRate")) * 100 >= cfg["comissao_minima"]
    )


def ofertas_shopee(cfg, enviados, quantidade):
    """Pega no máximo uma oferta por palavra, para a rodada sair variada."""
    escolhidas = {}
    respondeu, sem_resposta = False, 0
    palavras = random.sample(cfg["palavras"], len(cfg["palavras"]))
    for palavra in palavras[:10]:
        if len(escolhidas) >= quantidade:
            break
        produtos = buscar_shopee(palavra, random.randint(1, 3))
        if produtos is None:
            sem_resposta += 1
            continue
        respondeu = True
        boas = [p for p in produtos
                if passa_no_filtro(p, cfg)
                and f"shopee:{p.get('itemId')}" not in enviados
                and f"shopee:{p.get('itemId')}" not in escolhidas]
        if not boas:
            continue
        p = random.choice(boas)
        chave = f"shopee:{p['itemId']}"
        escolhidas[chave] = {
            "id": chave, "loja": "Shopee", "titulo": p["productName"],
            "preco": numero(p["priceMin"]),
            "desconto": int(numero(p["priceDiscountRate"])),
            "cupom": "", "link": p["offerLink"], "imagem": p.get("imageUrl") or "",
        }
    if sem_resposta and not respondeu:
        raise RuntimeError("a API da Shopee está fora do ar; a próxima rodada tenta de novo")
    return list(escolhidas.values())


# ---------- Mercado Livre (lista manual) ----------

def preco_br(texto):
    texto = (texto or "").replace("R$", "").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    return numero(texto)


def ofertas_ml(enviados, quantidade):
    if not LISTA_ML.exists():
        return []
    prontas = []
    with LISTA_ML.open(encoding="utf-8-sig", newline="") as arquivo:
        for linha in csv.DictReader(arquivo, delimiter=";"):
            link = (linha.get("link") or "").strip()
            titulo = (linha.get("titulo") or "").strip()
            chave = f"ml:{link}"
            if not link_ok(link) or not titulo or chave in enviados:
                continue
            prontas.append({
                "id": chave, "loja": "Mercado Livre", "titulo": titulo,
                "preco": preco_br(linha.get("preco")), "desconto": 0,
                "cupom": (linha.get("cupom") or "").strip(),
                "link": link, "imagem": (linha.get("imagem") or "").strip(),
            })
    return prontas[:quantidade]


# ---------- Telegram ----------

def reais(valor):
    return "R$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def mensagem(o):
    linhas = [f"<b>{html.escape(o['titulo'][:180])}</b>", ""]
    if o["preco"]:
        linhas.append(f"💰 A partir de <b>{reais(o['preco'])}</b>")
    if o["desconto"]:
        linhas.append(f"🔥 {o['desconto']}% de desconto")
    if o["cupom"]:
        linhas.append(f"🎟 Cupom: <code>{html.escape(o['cupom'])}</code>")
    linhas += [f"🛒 {o['loja']}", "", "<i>Link de afiliado. O preço pode mudar a qualquer momento.</i>"]
    return "\n".join(linhas)


def telegram(metodo, dados):
    url = f"{TELEGRAM_URL}/bot{segredo('TELEGRAM_TOKEN')}/{metodo}"
    try:
        return postar_json(url, json.dumps(dados).encode())
    except urllib.error.HTTPError as erro:
        try:
            motivo = json.loads(erro.read()).get("description")
        except ValueError:
            motivo = f"erro {erro.code}"
        raise RuntimeError(f"Telegram: {motivo}") from None


def publicar(o):
    base = {
        "chat_id": segredo("TELEGRAM_CANAL"), "parse_mode": "HTML",
        "reply_markup": {"inline_keyboard": [[{"text": "Ver oferta", "url": o["link"]}]]},
    }
    if link_ok(o["imagem"]):
        try:
            telegram("sendPhoto", {**base, "photo": o["imagem"], "caption": mensagem(o)})
            return
        except RuntimeError as erro:
            print(f"Foto não aceita, enviando só o texto ({erro})")
    telegram("sendMessage", {**base, "text": mensagem(o)})


# ---------- Rodada ----------

def main():
    teste = "--teste" in sys.argv
    cfg = ler_json(PASTA / "config.json", {})
    agora = time.time()
    validade = cfg["dias_para_repetir"] * 86400
    # Shopee pode repetir depois de alguns dias; links do Mercado Livre saem uma vez só.
    enviados = {k: v for k, v in ler_json(ENVIADOS, {}).items()
                if k.startswith("ml:") or agora - v < validade}

    # O GitHub pula horários; o agendamento chama a cada 10 min e aqui se mantém o ritmo.
    intervalo = float(os.environ.get("INTERVALO_MIN") or 0) * 60
    if enviados and agora - max(enviados.values()) < intervalo:
        print("Ainda não deu o intervalo desde o último envio.")
        return

    total = cfg["ofertas_por_rodada"]
    ofertas = ofertas_ml(enviados, min(total, cfg["mercado_livre_por_rodada"]))
    if len(ofertas) < total:
        ofertas += [o for o in ler_json(FILA, []) if o["id"] not in enviados][:1]
    falhas = 0
    if len(ofertas) < total:
        try:
            ofertas += ofertas_shopee(cfg, enviados, total - len(ofertas))
        except (RuntimeError, OSError, KeyError, TypeError) as erro:
            print(f"Falha na Shopee: {erro}")
            falhas += 1

    if not ofertas:
        print("Nenhuma oferta nova passou nos filtros nesta rodada.")

    site = ler_json(SITE, [])
    for i, o in enumerate(ofertas):
        if teste:
            print("-" * 40, mensagem(o), o["link"], sep="\n")
            continue
        try:
            if i:
                time.sleep(3)
            publicar(o)
        except (RuntimeError, OSError) as erro:
            print(f"Não publicou '{o['titulo'][:50]}': {erro}")
            falhas += 1
            continue
        print(f"Publicado: {o['titulo'][:60]}")
        enviados[o["id"]] = int(agora)
        o["quando"] = datetime.now(FUSO).isoformat(timespec="minutes")
        site = [o] + [s for s in site if s["id"] != o["id"]]
        gravar_json(ENVIADOS, enviados)
        gravar_json(SITE, site[:cfg["ofertas_no_site"]])

    if not teste and FILA.exists():
        gravar_json(FILA, [o for o in ler_json(FILA, []) if o["id"] not in enviados])

    if falhas:
        sys.exit(1)  # deixa a rodada vermelha no GitHub para você perceber


if __name__ == "__main__":
    main()
