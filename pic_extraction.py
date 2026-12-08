"""Download and sort product photos from a Shopify store.

Usage, options and the folder rules are documented in the README.
"""

import argparse
import csv
import html
import json
import os
import re
import sys
import time
from collections import Counter
from urllib.parse import urlparse

import requests

COLECAO_PADRAO = "all"      # catalogo inteiro quando nada e informado

PAUSA_LISTAGEM = 1.0
PAUSA_DOWNLOAD = 0.3

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}

# Lojas costumam prefixar acessorios no titulo. E um sinal mais confiavel
# que tentar adivinhar por palavra-chave.
PREFIXO_ACESSORIO = re.compile(r"^\s*accessor(y|ies)\s*:", re.I)

PROIBIDO_WIN = r'[<>:"/\\|?*]'

session = requests.Session()
session.headers.update(HEADERS)


def normalizar_loja(txt):
    """Aceita 'loja.com', 'https://loja.com' ou a URL de uma colecao.

    Devolve (base_url, nome_curto), onde o nome curto vira a pasta principal.
    """
    txt = (txt or "").strip().rstrip("/")
    if not txt:
        raise RuntimeError(
            "No store given.\n"
            "      Pass --store mystore.com\n"
            "      or set the SHOPIFY_STORE environment variable."
        )

    if not re.match(r"^https?://", txt, re.I):
        txt = "https://" + txt

    p = urlparse(txt)
    host = (p.netloc or "").lower()
    if not host or "." not in host:
        raise RuntimeError(f"Invalid domain: '{txt}'")

    base_url = f"{p.scheme}://{host}"

    nome = host.replace("www.", "")
    nome = re.sub(r"\.(com|shop|store|net|br|co|io)(\.[a-z]{2})?$", "", nome)
    nome = re.sub(r"[^A-Za-z0-9]+", " ", nome).strip().upper()

    return base_url, (nome or "SHOPIFY")


def extrair_colecao(txt):
    """Aceita o handle solto ou a URL completa da colecao."""
    txt = (txt or "").strip().rstrip("/")
    m = re.search(r"/collections/([^/?#]+)", txt, re.I)
    return m.group(1) if m else txt


def buscar_produtos(base_url, colecao):
    endpoint = f"{base_url}/collections/{colecao}/products.json"
    produtos, pagina = [], 1

    while True:
        url = f"{endpoint}?limit=250&page={pagina}"
        print(f"  -> page {pagina}...", flush=True)
        resp = session.get(url, timeout=30)

        if resp.status_code == 404:
            raise RuntimeError(
                f"404 at {url}\n"
                f"      Check the store domain and the collection handle.\n"
                f"      The handle is the part of the site URL that comes "
                f"after /collections/.\n"
                f"      If the store isn't Shopify, this script won't help."
            )
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} at {url}")

        lote = resp.json().get("products", [])
        if not lote:
            break
        produtos.extend(lote)
        pagina += 1
        time.sleep(PAUSA_LISTAGEM)
        if pagina > 20:   # trava: 5000 produtos ja passa de qualquer catalogo util
            break

    return produtos


def limpar_pasta(txt, maxlen=90):
    """Nome de pasta valido no Windows: a barra em 'Preto / Prata' viraria
    subpasta, entao vira hifen."""
    txt = txt.replace("/", " - ").replace("\\", " - ")
    txt = re.sub(PROIBIDO_WIN, "", txt)
    txt = re.sub(r"\s+", " ", txt).strip().rstrip(". ")
    return txt[:maxlen].strip() or "SEM_NOME"


def nome_modelo(titulo):
    """Usa o titulo completo de proposito: cortar no hifen juntaria
    'ARCHIVE - 01' e 'ARCHIVE - 02' na mesma pasta."""
    return limpar_pasta(titulo.strip().upper())


def slug(txt, maxlen=48):
    """'Black Lenses / Silver Frame' -> 'BLACK-LENSES-SILVER-FRAME'."""
    txt = re.sub(r"[^A-Za-z0-9]+", "-", txt.upper()).strip("-")
    return txt[:maxlen].strip("-") or "X"


def eh_acessorio(produto):
    titulo = produto.get("title", "")
    tipo = produto.get("product_type") or ""
    return bool(PREFIXO_ACESSORIO.search(titulo) or PREFIXO_ACESSORIO.search(tipo))


def url_original(src, largura=None):
    """Sem os parametros de tamanho o CDN entrega o master, nao o thumbnail
    que o navegador carrega."""
    if not src:
        return ""
    if src.startswith("//"):
        src = "https:" + src
    base = src.split("&")[0]
    base = re.sub(r"_(\d+)x(\d+)?(_crop_\w+)?(?=\.\w{3,4})", "", base)
    if largura:
        sep = "&" if "?" in base else "?"
        base = f"{base}{sep}width={largura}"
    return base


def extensao(src):
    ext = os.path.splitext(urlparse(src).path)[1].lower()
    return ext if ext in (".jpg", ".jpeg", ".png", ".webp", ".gif") else ".jpg"


def nome_opcao_cor(produto):
    """Descobre qual option guarda a cor (position 1, 2 ou 3)."""
    for op in produto.get("options", []):
        nome = (op.get("name") or "").strip().lower()
        if nome in ("color", "colour", "cor", "colors", "cores"):
            return op.get("position", 1)
    # fallback: a primeira option costuma ser a cor
    ops = produto.get("options", [])
    return ops[0].get("position", 1) if ops else None


def mapear_cores(produto):
    """Devolve {image_id: nome_da_cor}.

    Agrupa pela option de cor e nao pelo titulo da variante: opcoes como
    Standard/Polarised nao mudam a foto e duplicariam as pastas.

    Conforme o tema, o Shopify preenche images[].variant_ids ou
    variants[].featured_image - dai os dois caminhos abaixo.
    """
    pos = nome_opcao_cor(produto)
    if not pos:
        return {}

    campo = f"option{pos}"
    cor_da_variante = {}
    for v in produto.get("variants", []):
        cor = (v.get(campo) or "").strip()
        if cor:
            cor_da_variante[v.get("id")] = cor

    mapa = {}

    for img in produto.get("images", []):
        for vid in img.get("variant_ids") or []:
            if vid in cor_da_variante:
                mapa[img.get("id")] = cor_da_variante[vid]
                break

    # completa o que o primeiro caminho nao cobriu
    for v in produto.get("variants", []):
        fi = v.get("featured_image")
        if isinstance(fi, dict) and fi.get("id") and fi["id"] not in mapa:
            cor = cor_da_variante.get(v.get("id"))
            if cor:
                mapa[fi["id"]] = cor

    return mapa


def baixar(src, destino, tentativas=3):
    if os.path.exists(destino) and os.path.getsize(destino) > 0:
        return "ja_existe"
    for t in range(1, tentativas + 1):
        try:
            r = session.get(src, timeout=90, stream=True)
            if r.status_code == 200:
                # grava em .part e so entao renomeia: um Ctrl+C no meio
                # nao deixa um JPEG truncado parecendo download concluido
                tmp = destino + ".part"
                with open(tmp, "wb") as f:
                    for bloco in r.iter_content(16384):
                        f.write(bloco)
                os.replace(tmp, destino)
                return "ok"
            if r.status_code == 429:
                time.sleep(5 * t)
                continue
            return f"http_{r.status_code}"
        except requests.RequestException as e:
            if t == tentativas:
                return f"erro: {e}"
            time.sleep(2 * t)
    return "falhou"


def relatorio_resolucao(produtos):
    cont, sem_info, mb = Counter(), 0, 0
    for p in produtos:
        for img in p.get("images", []):
            w, h = img.get("width"), img.get("height")
            if w and h:
                cont[(w, h)] += 1
                mb += (w * h) / 1_000_000
            else:
                sem_info += 1

    print("\n  RESOLUTIONS (master file on the CDN)")
    print("  " + "-" * 48)
    if not cont:
        print("  (no dimensions in the JSON)")
        return
    total = sum(cont.values())
    for (w, h), n in cont.most_common(10):
        print(f"    {w:>5} x {h:<5} {(w*h)/1e6:>5.1f} MP  "
              f"{n:>4} photos ({100*n/total:4.1f}%)")
    print("  " + "-" * 48)
    print(f"    images       : {total}"
          + (f" (+{sem_info} unknown)" if sem_info else ""))
    # estimativa grosseira: JPEG de qualidade alta ~0.35 MB por MP
    print(f"    estimated    : ~{mb*0.35/1024:.1f} GB at full size")
    print("    (--width 2000 brings that down a lot)")


CSS = """
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:0;
background:#f4f4f5;color:#18181b}
header{background:#18181b;color:#fff;padding:18px 26px}
header h1{margin:0 0 4px;font-size:18px}
header p{margin:0;font-size:13px;color:#a1a1aa}
section{padding:20px 26px}
h2{font-size:15px;margin:24px 0 4px}
.sub{font-size:12px;color:#71717a;margin:0 0 10px}
.grade{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px}
.card{background:#fff;border:1px solid #e4e4e7;border-radius:8px;overflow:hidden}
.card img{width:100%;aspect-ratio:1;object-fit:contain;background:#fafafa;display:block}
.info{padding:7px 9px;font-size:10.5px;line-height:1.45}
.cor{font-weight:600;color:#18181b}
.geral{color:#a1a1aa;font-style:italic}
.dim{color:#71717a}
"""


def gerar_html(dados, caminho, titulo="Audit sheet"):
    partes = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        f"<title>{html.escape(titulo)}</title><style>{CSS}</style></head><body>",
        f"<header><h1>{html.escape(titulo)}</h1>",
        "<p>Each card shows the colour this photo will be filed under. "
        "'unassigned' means it stays at the product root.</p></header><section>",
    ]
    for modelo in sorted(dados):
        itens = dados[modelo]
        cores = sorted({i["cor"] for i in itens if i["cor"]})
        partes.append(f"<h2>{html.escape(modelo)}</h2>")
        partes.append(
            f"<p class='sub'>{len(itens)} photos &middot; "
            f"{len(cores)} colour(s) &middot; "
            f"{sum(1 for i in itens if not i['cor'])} unassigned</p><div class='grade'>"
        )
        for i in itens:
            rot = (f"<span class='cor'>{html.escape(i['cor'])}</span>"
                   if i["cor"] else "<span class='geral'>unassigned</span>")
            partes.append(
                f"<div class='card'><img loading='lazy' "
                f"src='{html.escape(i['thumb'])}' alt=''>"
                f"<div class='info'>{rot}<br>"
                f"<span class='dim'>{html.escape(i['dim'])}</span></div></div>"
            )
        partes.append("</div>")
    partes.append("</section></body></html>")
    with open(caminho, "w", encoding="utf-8") as f:
        f.write("\n".join(partes))
    return caminho


def main():
    ap = argparse.ArgumentParser(
        description="Download and sort product photos from a Shopify store.")
    ap.add_argument("--store", default=os.environ.get("SHOPIFY_STORE", ""),
                    metavar="DOMAIN",
                    help="store domain, e.g. mystore.com. "
                         "Also read from SHOPIFY_STORE.")
    ap.add_argument("--collection",
                    default=os.environ.get("SHOPIFY_COLLECTION", COLECAO_PADRAO),
                    metavar="HANDLE",
                    help=f"collection handle (default: {COLECAO_PADRAO}). "
                         "Also read from SHOPIFY_COLLECTION.")
    ap.add_argument("--folder", default=None, metavar="NAME",
                    help="main folder name (default: PHOTOS <STORE>)")
    ap.add_argument("--out", default=".", metavar="PATH",
                    help="destination directory")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would be downloaded, download nothing")
    ap.add_argument("--audit", action="store_true",
                    help="write _audit.html with thumbnails for checking")
    ap.add_argument("--width", type=int, default=None,
                    help="ask the CDN for this width instead of the master")
    ap.add_argument("--short-names", action="store_true",
                    help="leave the colour out of the file name")
    ap.add_argument("--colors-only", action="store_true",
                    help="skip photos not tied to a colour")
    ap.add_argument("--all", action="store_true",
                    help="keep items prefixed 'Accessory:'")
    args = ap.parse_args()

    base_url, nome_loja = normalizar_loja(args.store)
    colecao = extrair_colecao(args.collection) or COLECAO_PADRAO
    pasta_principal = args.folder or f"PHOTOS {nome_loja}"
    raiz = os.path.join(os.path.abspath(args.out), limpar_pasta(pasta_principal))

    print("=" * 64)
    print(" SHOPIFY PRODUCT PHOTO EXTRACTOR")
    print("=" * 64)
    print(f" Store      : {base_url}")
    print(f" Collection : {colecao}")
    print(f" Output     : {raiz}")
    print(f" Width      : {args.width or 'original (master)'}")
    print("-" * 64)

    print("\n[1/3] Fetching catalogue...")
    produtos = buscar_produtos(base_url, colecao)
    print(f"      {len(produtos)} products found.")

    if not args.all:
        acess = [p for p in produtos if eh_acessorio(p)]
        if acess:
            print(f"      skipping {len(acess)} item(s) prefixed 'Accessory:':")
            for p in acess:
                print(f"         - {p.get('title','')}")
            produtos = [p for p in produtos if not eh_acessorio(p)]

    print("\n[2/3] Building folder plan...")
    plano = {}   # modelo -> lista de fotos
    for p in produtos:
        modelo = nome_modelo(p.get("title", ""))
        mapa = mapear_cores(p)
        imgs = sorted(p.get("images", []), key=lambda i: i.get("position", 0))

        fotos = []
        for img in imgs:
            fotos.append({
                "cor": mapa.get(img.get("id"), ""),
                "src": url_original(img.get("src", ""), args.width),
                "thumb": url_original(img.get("src", ""), 260),
                "w": img.get("width", ""), "h": img.get("height", ""),
                "dim": f"{img.get('width','?')}x{img.get('height','?')}",
                "handle": p.get("handle", ""),
                "titulo": p.get("title", ""),
                "pos": img.get("position", 0),
            })
        plano[modelo] = fotos

    total_fotos = sum(len(v) for v in plano.values())
    total_cor = sum(1 for v in plano.values() for f in v if f["cor"])

    for modelo in sorted(plano):
        fotos = plano[modelo]
        cores = sorted({f["cor"] for f in fotos if f["cor"]})
        geral = sum(1 for f in fotos if not f["cor"])
        print(f"    {modelo[:34]:<36} {len(fotos):>3} photos "
              f"{len(cores):>2} colours {geral:>3} unassigned")

    print(f"\n      {len(plano)} products | {total_fotos} photos "
          f"({total_cor} with a colour, {total_fotos-total_cor} unassigned)")

    if total_cor == 0 and total_fotos:
        print("\n      WARNING: no photo came back tied to a colour.")
        print("      The store may not fill variant_ids/featured_image.")
        print("      Run --audit to check before downloading.")

    relatorio_resolucao(produtos)

    if args.audit or args.dry_run:
        os.makedirs(raiz, exist_ok=True)
        if args.audit:
            cam = gerar_html(plano, os.path.join(raiz, "_audit.html"),
                             f"{nome_loja} / {colecao}")
            print(f"\n  Audit sheet: {cam}")
        print("\n(nothing downloaded)")
        return

    print("\n[3/3] Downloading...")
    os.makedirs(raiz, exist_ok=True)
    manifesto = []
    ok = pulado = erro = 0

    for modelo in sorted(plano):
        pasta_modelo = os.path.join(raiz, modelo)
        os.makedirs(pasta_modelo, exist_ok=True)
        print(f"\n  [{modelo}]")

        # agrupa: "" = gerais (raiz), demais = subpasta de cor
        grupos = {}
        for f in plano[modelo]:
            grupos.setdefault(f["cor"], []).append(f)

        for cor in sorted(grupos, key=lambda c: (c == "", c)):
            fotos = grupos[cor]

            if cor:
                destino_pasta = os.path.join(pasta_modelo, limpar_pasta(cor))
                os.makedirs(destino_pasta, exist_ok=True)
                prefixo = (slug(modelo) if args.short_names
                           else f"{slug(modelo)}_{slug(cor)}")
                print(f"    -> {limpar_pasta(cor)}/")
            else:
                if args.colors_only:
                    continue
                destino_pasta = pasta_modelo
                prefixo = slug(modelo)

            vistos, n = set(), 0
            for f in fotos:
                if not f["src"] or f["src"] in vistos:
                    continue
                vistos.add(f["src"])
                n += 1
                arquivo = f"{prefixo}_{n:02d}{extensao(f['src'])}"
                caminho = os.path.join(destino_pasta, arquivo)

                st = baixar(f["src"], caminho)
                if st == "ok":
                    ok += 1
                    marca = "ok    "
                elif st == "ja_existe":
                    pulado += 1
                    marca = "existe"
                else:
                    erro += 1
                    marca = "ERRO  "
                print(f"       {marca} {arquivo}")

                manifesto.append({
                    "product": modelo, "title": f["titulo"],
                    "color": cor or "(unassigned)", "file": arquivo,
                    "path": caminho, "width": f["w"], "height": f["h"],
                    "position": f["pos"], "image_url": f["src"],
                    "product_url": f"{base_url}/products/{f['handle']}",
                    "status": st,
                })
                time.sleep(PAUSA_DOWNLOAD)

    campos = ["product", "title", "color", "file", "path", "width",
              "height", "position", "image_url", "product_url", "status"]
    csv_path = os.path.join(raiz, "_manifest.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=campos, delimiter=";")
        w.writeheader()
        w.writerows(manifesto)
    with open(os.path.join(raiz, "_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifesto, fh, ensure_ascii=False, indent=2)

    print("\n" + "=" * 64)
    print(" DONE")
    print(f"   products   : {len(plano)}")
    print(f"   downloaded : {ok}")
    print(f"   skipped    : {pulado}")
    print(f"   failed     : {erro}")
    print(f"   manifest   : {csv_path}")
    print("=" * 64)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(1)
    except RuntimeError as e:
        print(f"\nERROR: {e}")
        print("\nExample:")
        print("    python pic_extraction.py --store mystore.com "
              "--collection some-collection --dry-run")
        sys.exit(1)