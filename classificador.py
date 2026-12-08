#!/usr/bin/env python3
"""Classifica produtos de uma loja de oculos entre modelo e acessorio.

Nao e usado pelo pic_extraction.py. Detalhes no README.
"""

import csv
import html
import os
import re

ACESSORIO_FORTE = [
    "case", "hard case", "soft case", "pouch", "bag",
    "cleaning", "cleaning cloth", "microfiber", "cloth",
    "strap", "cord", "chain", "lanyard", "retainer",
    "gift card", "voucher",
    "nose pad", "screw", "screwdriver", "tool", "hinge",
    "replacement lens", "lenses only", "lens kit",
    "prescription", "rx lens",
    "sticker", "keychain", "cap", "hat", "shirt", "hoodie",
    # Conferido no catalogo: "blinders" la sao protecoes laterais, nao
    # um modelo. Revalide antes de rodar em outra loja.
    "blinder", "blinders", "side shield",
]

# "shield" fica aqui porque tanto nomeia um estilo de armacao quanto
# aparece em "side shield" (acessorio). Sem contexto nao da para decidir.
AMBIGUO = ["shield", "visor", "goggle", "kit", "bundle", "set"]

OCULOS_FORTE = ["sunglass", "eyewear", "glasses", "shades", "optical"]

# "AERIS - Black Lenses, Chrome Frame": esse padrao so aparece em oculos.
PADRAO_VARIANTE = re.compile(r"\blenses?\b.*\bframe\b", re.I)

# Naquele catalogo todo modelo tinha nome de uma palavra so (ECLIPSE,
# AERIS, DASH) e tudo com duas ou mais era acessorio. Vale mais que
# adivinhar vocabulario, mas e especifico da loja: desligue com
# usar_regra_palavra=False se os nomes forem compostos.
SEPARADOR_VARIANTE = re.compile(r"\s*[-\u2013\u2014|:]\s+")


def nome_base(titulo):
    """'AERIS - Black Lenses, Chrome Frame' -> 'AERIS'"""
    base = SEPARADOR_VARIANTE.split(titulo.strip())[0]
    return base.split(",")[0].strip()


def contar_palavras(titulo):
    """Palavras do nome-base, ignorando pontuacao solta."""
    base = nome_base(titulo)
    return len([p for p in re.split(r"[\s/]+", base) if re.search(r"[A-Za-z0-9]", p)])


def classificar_produto(produto, usar_regra_palavra=True):
    """Retorna (categoria, motivo, confianca).

    categoria: OCULOS | ACESSORIO | DUVIDA.
    Os testes vem do sinal mais confiavel ao mais fraco: o que o lojista
    declarou (product_type, tags) antes do que se deduz do titulo.
    """
    titulo = (produto.get("title") or "").strip()
    tipo = (produto.get("product_type") or "").strip()
    tags = produto.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]
    tags_txt = " ".join(tags)

    t_low = titulo.lower()
    tipo_low = tipo.lower()
    tags_low = tags_txt.lower()

    if tipo_low:
        if any(k in tipo_low for k in OCULOS_FORTE):
            return "OCULOS", f"product_type='{tipo}'", "alta"
        if any(k in tipo_low for k in ACESSORIO_FORTE):
            return "ACESSORIO", f"product_type='{tipo}'", "alta"

    if any(k in tags_low for k in ACESSORIO_FORTE):
        achado = next(k for k in ACESSORIO_FORTE if k in tags_low)
        return "ACESSORIO", f"tag contem '{achado}'", "media"
    if any(k in tags_low for k in OCULOS_FORTE):
        achado = next(k for k in OCULOS_FORTE if k in tags_low)
        return "OCULOS", f"tag contem '{achado}'", "media"

    if PADRAO_VARIANTE.search(titulo):
        return "OCULOS", "titulo no padrao 'Lenses ... Frame'", "alta"

    # Tem de vir antes do teste de ambiguidade: "SIDE SHIELD BLINDERS"
    # casa com 'shield' (ambiguo) e com 'blinders' (acessorio), e o
    # match mais longo e o mais especifico.
    achados_acessorio = [k for k in ACESSORIO_FORTE
                         if re.search(rf"\b{re.escape(k)}\b", t_low)]
    if achados_acessorio:
        achado = max(achados_acessorio, key=len)
        return "ACESSORIO", f"titulo contem '{achado}'", "media"

    for k in OCULOS_FORTE:
        if k in t_low:
            return "OCULOS", f"titulo contem '{k}'", "media"

    if usar_regra_palavra:
        n = contar_palavras(titulo)
        base = nome_base(titulo)
        if n == 1:
            return "OCULOS", f"nome-base '{base}' tem 1 palavra", "media"
        if n > 1:
            return "ACESSORIO", f"nome-base '{base}' tem {n} palavras", "media"

    for k in AMBIGUO:
        if re.search(rf"\b{k}\b", t_low):
            return "DUVIDA", f"titulo contem '{k}' (pode ser modelo OU acessorio)", "baixa"

    try:
        precos = [float(v.get("price", 0)) for v in produto.get("variants", [])]
        if precos and max(precos) > 0:
            return "DUVIDA", f"sem sinal claro (preco max {max(precos):.2f})", "baixa"
    except (ValueError, TypeError):
        pass

    return "DUVIDA", "nenhum sinal identificado", "baixa"


# RELATORIO HTML PARA CONFERENCIA VISUAL
CSS = """
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:0;
     background:#f4f4f5;color:#18181b}
header{background:#18181b;color:#fff;padding:20px 28px;position:sticky;top:0;z-index:9}
header h1{margin:0 0 4px;font-size:19px}
header p{margin:0;font-size:13px;color:#a1a1aa}
.barra{display:flex;gap:10px;padding:14px 28px;background:#fff;
       border-bottom:1px solid #e4e4e7;position:sticky;top:74px;z-index:8;flex-wrap:wrap}
.barra button{border:1px solid #d4d4d8;background:#fff;padding:7px 14px;
       border-radius:7px;cursor:pointer;font-size:13px}
.barra button.on{background:#18181b;color:#fff;border-color:#18181b}
section{padding:22px 28px}
h2{font-size:15px;margin:26px 0 12px;display:flex;align-items:center;gap:9px}
.selo{font-size:11px;padding:3px 9px;border-radius:20px;font-weight:600}
.OCULOS{background:#dcfce7;color:#166534}
.ACESSORIO{background:#fee2e2;color:#991b1b}
.DUVIDA{background:#fef3c7;color:#92400e}
.MODELO{background:#dbeafe;color:#1e40af}
.PRODUTO{background:#f4f4f5;color:#3f3f46}
.grade{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:14px}
.card{background:#fff;border:1px solid #e4e4e7;border-radius:9px;overflow:hidden}
.card.oculto{display:none}
.card img{width:100%;aspect-ratio:1;object-fit:contain;background:#fafafa;display:block}
.info{padding:9px 11px}
.tit{font-size:12px;font-weight:600;line-height:1.35;margin-bottom:5px}
.meta{font-size:10.5px;color:#71717a;line-height:1.5}
.motivo{font-size:10.5px;color:#a1a1aa;font-style:italic;margin-top:4px}
.vazio{color:#71717a;font-size:13px;padding:16px 0}
"""

JS = """
function filtrar(cat,btn){
  document.querySelectorAll('.barra button').forEach(b=>b.classList.remove('on'));
  btn.classList.add('on');
  document.querySelectorAll('.card').forEach(c=>{
    c.classList.toggle('oculto', cat!=='TODOS' && c.dataset.cat!==cat);
  });
}
"""


def gerar_html(linhas, caminho, titulo="Auditoria Gleamley"):
    """
    linhas = lista de dicts com:
      thumb, modelo, produto, categoria, motivo, confianca,
      cat_imagem, motivo_imagem, dimensao
    """
    from collections import Counter
    cont = Counter(l["categoria"] for l in linhas)
    cont_img = Counter(l["cat_imagem"] for l in linhas)

    partes = [
        "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='utf-8'>",
        f"<title>{html.escape(titulo)}</title><style>{CSS}</style></head><body>",
        f"<header><h1>{html.escape(titulo)}</h1>",
        "<p>Confira antes de baixar. Verde = oculos, vermelho = acessorio, "
        "amarelo = precisa do seu olho.</p></header>",
        "<div class='barra'>",
        "<button class='on' onclick=\"filtrar('TODOS',this)\">"
        f"Todos ({len(linhas)})</button>",
    ]
    for cat in ("OCULOS", "DUVIDA", "ACESSORIO"):
        partes.append(
            f"<button onclick=\"filtrar('{cat}',this)\">{cat} ({cont.get(cat,0)})</button>"
        )
    partes.append("</div><section>")

    resumo = " | ".join(f"{k}: {v}" for k, v in cont_img.most_common())
    partes.append(f"<p class='meta'>Fotos por tipo &rarr; {html.escape(resumo)}</p>")

    por_modelo = {}
    for l in linhas:
        por_modelo.setdefault(l["modelo"], []).append(l)

    for modelo in sorted(por_modelo):
        itens = por_modelo[modelo]
        cats = {i["categoria"] for i in itens}
        selos = "".join(f"<span class='selo {c}'>{c}</span>" for c in sorted(cats))
        partes.append(
            f"<h2>{html.escape(modelo)} {selos}"
            f"<span class='meta'>{len(itens)} foto(s)</span></h2><div class='grade'>"
        )
        for i in itens:
            partes.append(
                f"<div class='card' data-cat='{i['categoria']}'>"
                f"<img loading='lazy' src='{html.escape(i['thumb'])}' alt=''>"
                f"<div class='info'>"
                f"<div class='tit'>{html.escape(i['produto'][:70])}</div>"
                f"<div class='meta'>"
                f"<span class='selo {i['categoria']}'>{i['categoria']}</span> "
                f"<span class='selo {i['cat_imagem']}'>{i['cat_imagem']}</span></div>"
                f"<div class='meta'>{html.escape(i['dimensao'])}</div>"
                f"<div class='motivo'>{html.escape(i['motivo'])}</div>"
                f"<div class='motivo'>{html.escape(i['motivo_imagem'])}</div>"
                f"</div></div>"
            )
        partes.append("</div>")

    partes.append(f"</section><script>{JS}</script></body></html>")

    with open(caminho, "w", encoding="utf-8") as f:
        f.write("\n".join(partes))
    return caminho


def gerar_decisoes_csv(produtos_info, caminho):
    """
    Planilha editavel: voce marca INCLUIR ou EXCLUIR na coluna
    'decisao' e o scraper obedece na hora de baixar.
    """
    campos = ["decisao", "categoria_sugerida", "confianca", "motivo",
              "modelo", "produto", "handle", "qtd_fotos", "preco", "url_produto"]
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        w.writeheader()
        for p in produtos_info:
            w.writerow(p)
    return caminho


def ler_decisoes(caminho):
    """Le o CSV revisado e devolve {handle: 'INCLUIR'|'EXCLUIR'}."""
    if not os.path.exists(caminho):
        return {}
    decisoes = {}
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        for linha in csv.DictReader(f, delimiter=";"):
            h = (linha.get("handle") or "").strip()
            d = (linha.get("decisao") or "").strip().upper()
            if h and d in ("INCLUIR", "EXCLUIR"):
                decisoes[h] = d
    return decisoes


# Este arquivo e um MODULO - nao roda sozinho.
if __name__ == "__main__":
    print("=" * 62)
    print(" ATENCAO: classificador.py e um modulo, nao um script.")
    print("=" * 62)
    print(" Rodar este arquivo direto nao faz nada.")
    print("")
    print(" O comando certo e:")
    print("     python gleamley_scraper.py --auditoria")
    print("")
    print(" Basta manter os dois arquivos na MESMA pasta:")
    print("     gleamley_scraper.py   <- este voce executa")
    print("     classificador.py      <- este e importado sozinho")
    print("=" * 62)