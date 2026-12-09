"""Junta todas as apostilas Word de uma pasta de concurso em um único arquivo.

Primeira página: título e sumário numerado (1, 2, 3...), com link e número de página de cada apostila.
Cada apostila entra inteira (capa, sumário próprio, capítulos), em seção própria, com seu cabeçalho.
Não altera as apostilas originais. Só lê os .docx e grava um .docx novo (e um PDF, se o LibreOffice existir).

Uso: python -I -X utf8 scripts/produzir_unificar.py "<pasta do concurso>" [--sem-pdf]
Ordem das apostilas: pelo número do perfil em impressoes.json.
"""
import copy, json, re, subprocess, sys, tempfile
from pathlib import Path
import docx
from docx.oxml.ns import qn
from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
SOFFICE = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")
COR, CINZA = "1f2328", "5b6470"


def el(tag, **attrs):
    e = etree.SubElement(etree.Element("dummy"), qn(tag))
    for k, v in attrs.items():
        e.set(qn("w:" + k), str(v))
    return e


def run(texto, tam, negrito=False, cor=COR):
    r = el("w:r"); rpr = etree.SubElement(r, qn("w:rPr"))
    f = etree.SubElement(rpr, qn("w:rFonts"))
    for a in ("ascii", "hAnsi", "cs", "eastAsia"):
        f.set(qn("w:" + a), "Calibri")
    if negrito:
        etree.SubElement(rpr, qn("w:b"))
    etree.SubElement(rpr, qn("w:color")).set(qn("w:val"), cor)
    etree.SubElement(rpr, qn("w:sz")).set(qn("w:val"), str(tam))
    t = etree.SubElement(r, qn("w:t")); t.text = texto
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return r


def campo_pagina(ancora, tam):
    """PAGEREF com valor em cache '?' (o Word atualiza ao abrir; o LibreOffice recalcula no PDF)."""
    out = []
    for tipo in ("begin", None, "separate", "txt", "end"):
        r = el("w:r"); rpr = etree.SubElement(r, qn("w:rPr"))
        etree.SubElement(rpr, qn("w:b")); etree.SubElement(rpr, qn("w:sz")).set(qn("w:val"), str(tam))
        if tipo is None:
            it = etree.SubElement(r, qn("w:instrText")); it.text = f" PAGEREF {ancora} \\h "
            it.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        elif tipo == "txt":
            etree.SubElement(r, qn("w:t")).text = "?"
        else:
            etree.SubElement(r, qn("w:fldChar")).set(qn("w:fldCharType"), tipo)
        out.append(r)
    return out


def paragrafo(runs, depois=60, antes=0, borda_topo=False, tab=False, ind_esq=0, ind_pend=0, quebra_antes=False):
    p = el("w:p"); ppr = etree.SubElement(p, qn("w:pPr"))
    if borda_topo:
        b = etree.SubElement(ppr, qn("w:pBdr")); t = etree.SubElement(b, qn("w:top"))
        for k, v in (("val", "single"), ("sz", "8"), ("space", "6"), ("color", COR)):
            t.set(qn("w:" + k), v)
    if tab:
        tb = etree.SubElement(etree.SubElement(ppr, qn("w:tabs")), qn("w:tab"))
        tb.set(qn("w:val"), "right"); tb.set(qn("w:leader"), "dot"); tb.set(qn("w:pos"), "9638")
    sp = etree.SubElement(ppr, qn("w:spacing"))
    sp.set(qn("w:before"), str(antes)); sp.set(qn("w:after"), str(depois)); sp.set(qn("w:line"), "276"); sp.set(qn("w:lineRule"), "auto")
    if ind_esq:
        i = etree.SubElement(ppr, qn("w:ind")); i.set(qn("w:left"), str(ind_esq)); i.set(qn("w:hanging"), str(ind_pend))
    for r in runs:
        p.append(r)
    return p


def prefixar(corpo, pref, prox_id):
    """Dá nomes únicos aos marcadores e links da apostila (todas usam cap1, prefacio...) e renumera os ids."""
    mapa = {}
    for e in corpo.iter(qn("w:bookmarkStart")):
        mapa[e.get(qn("w:id"))] = str(prox_id); prox_id += 1
        e.set(qn("w:id"), mapa[e.get(qn("w:id"))]); e.set(qn("w:name"), pref + e.get(qn("w:name")))
    for e in corpo.iter(qn("w:bookmarkEnd")):
        e.set(qn("w:id"), mapa.get(e.get(qn("w:id")), e.get(qn("w:id"))))
    for e in corpo.iter(qn("w:hyperlink")):
        if e.get(qn("w:anchor")):
            e.set(qn("w:anchor"), pref + e.get(qn("w:anchor")))
    for e in corpo.iter(qn("w:instrText")):
        e.text = re.sub(r"\b(PAGEREF|REF)\s+(\S+)", lambda m: f"{m.group(1)} {pref}{m.group(2)}", e.text or "")
    return prox_id


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    pasta = Path(sys.argv[1])
    imp = json.loads((pasta / "impressoes.json").read_text(encoding="utf-8"))
    itens = sorted(imp.items(), key=lambda kv: int(kv[0]))
    docs = [(pasta / v["arquivo"]) for _, v in itens]
    faltam = [d.name for d in docs if not d.exists()]
    if faltam:
        sys.exit("Faltam arquivos listados em impressoes.json: " + "; ".join(faltam))

    base = docx.Document(str(docs[0]))
    corpo = base.element.body
    cab0 = base.paragraphs[:5]
    textos = [p.text for p in cab0]
    # "Execução Penal" / "para Defensor Público Substituto · Cebraspe" / "Defensoria Pública · DPE-RN 2026"
    cargo, orgao = textos[2], textos[3]
    nome_concurso = orgao.split("·")[-1].strip()
    for e in list(corpo):
        corpo.remove(e)

    # coleta o conteúdo de cada apostila antes de mexer no documento-base
    partes = []
    for i, arq in enumerate(docs, 1):
        d = docx.Document(str(arq))
        ps = d.paragraphs
        disc = ps[1].text.strip()
        universo = ps[4].text.strip()
        sect = d.sections[0]
        partes.append(dict(n=i, disc=disc, universo=universo, d=d, hdr=copy.deepcopy(list(sect.header._element)),
                           ftr=copy.deepcopy(list(sect.footer._element)), sectPr=copy.deepcopy(d.element.body.find(qn("w:sectPr")))))

    # 1ª página: título + sumário numerado
    titulo = f"{nome_concurso} · {cargo.replace('para ', '', 1)}"
    corpo.append(paragrafo([run("APOSTILAS POR DISCIPLINA · VOLUME ÚNICO", 20, True, CINZA)], depois=60))
    corpo.append(paragrafo([run(titulo, 44, True)], depois=60))
    corpo.append(paragrafo([run(f"{len(partes)} apostilas reunidas em um só arquivo, na ordem do sumário. Cada uma traz capa, sumário próprio, "
                                "edital verticalizado, capítulos e comentários das questões.", 21, False, CINZA)], depois=240))
    corpo.append(paragrafo([run("SUMÁRIO", 20, True, CINZA)], depois=40, borda_topo=True))
    for p in partes:
        runs = [run(f"{p['n']}.  ", 23, True, CINZA)]
        h = el("w:hyperlink", anchor=f"a{p['n']}_inicio"); h.append(run(p["disc"], 23, True)); runs.append(h)
        runs.append(el("w:r")); runs[-1].append(el("w:tab"))
        runs += campo_pagina(f"a{p['n']}_inicio", 21)
        corpo.append(paragrafo(runs, depois=10, antes=140, tab=True))
        corpo.append(paragrafo([run(p["universo"], 18, False, CINZA)], depois=30, ind_esq=0))
    corpo.append(paragrafo([run("Rascunho feito com IA a partir das provas anteriores: confira os comentários marcados \"confirmar\" "
                                "(listados na capa de cada apostila) antes de confiar neles.", 19, False, CINZA)], antes=300, borda_topo=True))
    # quebra de seção da primeira página (sem cabeçalho nem rodapé)
    sp0 = copy.deepcopy(partes[0]["sectPr"])
    for x in list(sp0):
        if x.tag in (qn("w:headerReference"), qn("w:footerReference"), qn("w:pgNumType"), qn("w:titlePg")):
            sp0.remove(x)
    pq = el("w:p"); etree.SubElement(pq, qn("w:pPr")).append(sp0); corpo.append(pq)

    # apostilas
    prox = 1000
    for p in partes:
        c = p["d"].element.body
        sp = c.find(qn("w:sectPr")); c.remove(sp)
        prox = prefixar(c, f"a{p['n']}_", prox)
        filhos = list(c)
        # marcador de início na primeira linha da apostila (alvo do sumário geral)
        bm = el("w:bookmarkStart", id=str(prox), name=f"a{p['n']}_inicio"); be = el("w:bookmarkEnd", id=str(prox)); prox += 1
        primeiro = filhos[0]
        ppr = primeiro.find(qn("w:pPr"))
        pos = 0 if ppr is None else 1
        primeiro.insert(pos, bm); primeiro.insert(pos + 1, be)
        for f in filhos:
            corpo.append(f)
        s = copy.deepcopy(p["sectPr"])
        for x in list(s):
            if x.tag in (qn("w:headerReference"), qn("w:footerReference"), qn("w:pgNumType")):
                s.remove(x)
        pq = el("w:p"); etree.SubElement(pq, qn("w:pPr")).append(s); corpo.append(pq)

    # a última seção vira a sectPr final do corpo
    ultimo = corpo[-1]
    corpo.remove(ultimo)
    corpo.append(ultimo.find(qn("w:pPr")).find(qn("w:sectPr")))

    # cabeçalho e rodapé próprios de cada apostila (seção 0 = página-resumo, sem nenhum)
    for sec, p in zip(base.sections[1:], partes):
        for nome, conteudo in (("header", p["hdr"]), ("footer", p["ftr"])):
            parte = getattr(sec, nome)
            parte.is_linked_to_previous = False
            raiz = parte._element
            for x in list(raiz):
                raiz.remove(x)
            for x in conteudo:
                raiz.append(copy.deepcopy(x))

    # Word: atualizar os números de página do sumário ao abrir
    st = base.settings.element
    if st.find(qn("w:updateFields")) is None:
        etree.SubElement(st, qn("w:updateFields")).set(qn("w:val"), "true")
    base.core_properties.title = titulo

    saida = pasta / f"Apostila unificada ({titulo}).docx"
    base.save(str(saida))
    print("Gravado:", saida)

    if "--sem-pdf" not in sys.argv and SOFFICE.exists():
        subprocess.run([str(SOFFICE), "--headless", "--convert-to", "pdf", "--outdir", str(pasta), str(saida)],
                       capture_output=True, timeout=900)
        pdf = saida.with_suffix(".pdf")
        print("PDF:", pdf if pdf.exists() else "não gerado")


if __name__ == "__main__":
    main()
