"""Leitor de provas objetivas da Cebraspe (antigo Cespe) para o ingestor `coletar_ingerir_prova.py`.

Por que existe: a FCC põe o nome da disciplina no caderno e uma questão por bloco; a Cebraspe faz diferente:
  - o caderno é em DUAS colunas (o `pdftotext` sem `-layout` já devolve a ordem certa de leitura);
  - as questões vêm como "Questão N" (ou "QUESTÃO N"), com alternativas "A texto", às vezes várias na mesma linha;
  - algumas provas são de ITENS Certo/Errado ("julgue os itens"), numerados "1 texto", sem alternativas;
  - quase nunca há cabeçalho de disciplina (só "GRUPO", "BLOCO" ou o nome do Direito em algumas provas);
  - o gabarito é uma tabela horizontal (números numa linha, letras na outra, às vezes coladas); "X" = anulada.

Contrato: `ler_prova(raiz, p, texto_dir)` devolve (linhas_q, avisos, problemas, texto) com as linhas no formato que o ingestor já grava:
  (numero, disciplina, enunciado, [alt_a..alt_e], gabarito, situacao, motivo, texto_bruto)
Item Certo/Errado vira questão de duas alternativas: A = Certo e B = Errado (gabarito C -> A, E -> B), com o comando
("julgue os itens...") no começo do enunciado e o motivo registrado em `motivo_situacao`.
Nada aqui grava no banco.
"""
import html
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

_POPPLER = None


def pdftotext_exe():
    """O `pdftotext` do Poppler (aceita recorte por área: -x -y -W -H). No Git Bash o primeiro do PATH pode ser o Xpdf, que não aceita;
    por isso testa os candidatos e usa o primeiro que lista `-W`."""
    global _POPPLER
    if _POPPLER:
        return _POPPLER
    candidatos = [shutil.which("pdftotext")]
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs"
    candidatos += [str(x) for x in sorted(base.glob("poppler*/Library/bin/pdftotext.exe"))] if base.exists() else []
    candidatos += [str(x) for x in sorted(base.glob("poppler*/bin/pdftotext.exe"))] if base.exists() else []
    for c in candidatos:
        if not c:
            continue
        try:
            ajuda = subprocess.run([c, "-h"], capture_output=True).stderr.decode("utf-8", "replace") + subprocess.run([c, "-h"], capture_output=True).stdout.decode("utf-8", "replace")
        except OSError:
            continue
        if re.search(r"^\s*-W\s", ajuda, re.M):
            _POPPLER = c
            return c
    raise RuntimeError("pdftotext do Poppler (com -x -y -W -H) não encontrado: instale o Poppler e ponha no PATH (ver requirements.txt)")

DISCIPLINA_NAO_CLASSIFICADA = "Outras / não classificada"
VERSAO_LEITOR = 3          # sobe quando muda a EXTRAÇÃO do texto (recorte de colunas etc.): o texto em cache de versão antiga não é reaproveitado
TERMINAL = re.compile(r"[.?!:;»”\"')]\s*$")


def sem_acento(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


# ---------- texto ----------
def texto_do_pdf(pdf, layout=False):
    """Texto na ordem de leitura (sem -layout): as duas colunas saem uma depois da outra. O gabarito é tabela: lê com -layout."""
    cmd = [pdftotext_exe(), "-enc", "UTF-8"] + (["-layout"] if layout else []) + [str(pdf), "-"]
    r = subprocess.run(cmd, capture_output=True)
    return r.stdout.decode("utf-8", "replace")


def detector_justificativa(pdf):
    """Para cadernos com 'JUSTIFICATIVA' (DF 2019): devolve uma função linha -> bool que diz se a linha está em fonte de justificativa.
    A justificativa vem na mesma coluna do texto de apoio do bloco seguinte, mas em outra fonte; o pdftotext não diz a fonte, o
    `pdftohtml -xml` diz. Sem justificativa no caderno devolve None."""
    exe = Path(pdftotext_exe()).with_name("pdftohtml.exe" if os.name == "nt" else "pdftohtml")
    if not exe.exists():
        return None
    xml = subprocess.run([str(exe), "-xml", "-i", "-stdout", str(pdf)], capture_output=True).stdout.decode("utf-8", "replace")
    fontes = {m.group(1): (m.group(2), m.group(3), m.group(4)) for m in
              re.finditer(r'<fontspec id="(\d+)" size="(\d+)" family="([^"]*)" color="([^"]*)"', xml)}
    paginas = []
    for pg in re.split(r"<page ", xml)[1:]:
        larg = int(re.search(r'width="(\d+)"', pg).group(1))
        els = [(int(m.group(1)), int(m.group(2)), m.group(3), html.unescape(re.sub(r"<.*?>", "", m.group(4)))) for m in
               re.finditer(r'<text top="(\d+)" left="(\d+)"[^>]*font="(\d+)">(.*?)</text>', pg)]
        linhas_pg = {}
        for top, left, f, tx in sorted(els, key=lambda e: (e[0], e[1])):
            linhas_pg.setdefault((top, 0 if left < larg / 2 else 1), []).append((f, tx))
        paginas.append([({f for f, _ in v}, "".join(tx for _, tx in v)) for v in linhas_pg.values()])    # (fontes da linha visual, texto dela)
    # a fonte da justificativa vale para o caderno todo (a justificativa continua na página seguinte sem repetir a palavra)
    da_just = {fontes[f] for els in paginas for fs, tx in els if tx.strip().startswith("JUSTIFICATIVA") for f in fs if f in fontes}
    pedacos = [re.sub(r"\s+", "", tx) for els in paginas for fs, tx in els if any(f in fontes and fontes[f] in da_just for f in fs)]
    if not pedacos:
        return None
    grande = "|".join(pedacos)

    def eh_just(linha):
        n = re.sub(r"\s+", "", linha)
        return len(n) >= 8 and n in grande
    return eh_just


def _palavras(pdf, pg):
    """Palavras da página com a caixa: [(x0, y0, x1, y1, texto)] (pdftotext -bbox)."""
    cmd = [pdftotext_exe(), "-bbox", "-f", str(pg), "-l", str(pg), str(pdf), "-"]
    html = subprocess.run(cmd, capture_output=True).stdout.decode("utf-8", "replace")
    return [(float(a), float(b), float(c), float(d), w) for a, b, c, d, w in
            re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>', html)]


def _divisao_da_pagina(palavras, larg):
    """x da calha entre as duas colunas: a posição, perto do meio, que menos palavras atravessam. Devolve None se a página é de coluna
    única (muitas palavras atravessam qualquer posição do meio)."""
    melhor, melhor_custo = int(larg / 2), None
    for x in range(int(larg * 0.38), int(larg * 0.62)):
        cruzam = sum(1 for a, _, b, _, _ in palavras if a < x - 1 and b > x + 1)
        custo = (cruzam, abs(x - larg / 2))
        if melhor_custo is None or custo < melhor_custo:
            melhor, melhor_custo = x, custo
    if palavras and melhor_custo[0] / len(palavras) > 0.03:
        return None
    return melhor


def _abaixo_do_banner(palavras):
    """Na página 1: y logo abaixo da linha '-- PROVA ... OBJETIVA --' (acima dela ficam as instruções, em largura inteira)."""
    ys = [y1 for _, y0, _, y1, w in palavras if w.strip("-") in ("OBJETIVA", "ESCRITA", "ESCRIT", "OBJETIV") and y0 < 330]
    return int(max(ys)) + 1 if ys else 0


def texto_por_colunas(pdf):
    """Cada página é recortada na calha das colunas: coluna esquerda inteira, depois a direita (modo -layout dentro de cada coluna,
    para a letra da alternativa ficar na mesma linha do texto). Evita que o `pdftotext` misture as colunas nas quebras entre questões.
    Na página 1 só vale a área abaixo do banner da prova (as instruções de cima atravessam as duas colunas)."""
    info = subprocess.run([pdftotext_exe().replace("pdftotext", "pdfinfo"), str(pdf)], capture_output=True).stdout.decode("utf-8", "replace")
    m_pag, m_tam = re.search(r"Pages:\s+(\d+)", info), re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", info)
    paginas = int(m_pag.group(1)) if m_pag else 1
    larg, alt = (float(m_tam.group(1)), float(m_tam.group(2))) if m_tam else (595.0, 842.0)
    partes = []
    for pg in range(1, paginas + 1):
        palavras = _palavras(pdf, pg)
        y0 = _abaixo_do_banner(palavras) if pg == 1 else 0
        meio = _divisao_da_pagina([w for w in palavras if w[1] >= y0], larg)
        for x, w in (((0, meio), (meio, int(larg) - meio)) if meio else ((0, int(larg)),)):
            cmd = [pdftotext_exe(), "-enc", "UTF-8", "-layout", "-f", str(pg), "-l", str(pg), "-x", str(x), "-y", str(y0), "-W", str(w), "-H", str(int(alt) - y0), str(pdf), "-"]
            partes.append(subprocess.run(cmd, capture_output=True).stdout.decode("utf-8", "replace"))
    return "\n".join(partes)


RUIDO = [
    re.compile(r"^\s*(CESPE\s*\|\s*)?(CEBRASPE|CESPE)\s*[|–\-]"),           # "CEBRASPE – DPE/AC – Edital: 2024"
    re.compile(r"^\s*\|\|.*\|\|\s*$"),                                       # código de barras do caderno
    re.compile(r"^\s*Espaço livre\s*$", re.I),
    re.compile(r"^\s*--\s*PROVA.*--\s*$", re.I),
    re.compile(r"^\s*\f?\s*$"),
]


def limpar_linhas(texto):
    saida = []
    linhas = texto.replace("\f", "\n").splitlines()
    for k, l in enumerate(linhas[:80]):          # as instruções do começo do caderno ficam antes do banner "-- PROVA ... --"
        if re.match(r"^\s*--\s*PROVA", l):
            linhas = linhas[k + 1:]
            break
    for l in linhas:
        if any(r.search(l) for r in RUIDO[:4]):
            continue
        saida.append(l.strip())
    return saida


# ---------- disciplina ----------
ALIASES = {
    "direito constitucional": "Direito Constitucional", "direito administrativo": "Direito Administrativo",
    "direito tributario": "Direito Tributário", "direito penal": "Direito Penal", "direito processual penal": "Direito Processual Penal",
    "execucao penal": "Execução Penal", "direito de execucao penal": "Execução Penal", "criminologia": "Criminologia",
    "direito civil": "Direito Civil", "direito empresarial": "Direito Empresarial", "direito do consumidor": "Direito do Consumidor",
    "direito processual civil": "Direito Processual Civil", "direitos difusos e coletivos": "Direitos Difusos e Coletivos",
    "direito da crianca e do adolescente": "Direito da Criança e do Adolescente", "direitos humanos": "Direitos Humanos",
    "direito previdenciario": "Direito Previdenciário e Seguridade Social", "direito ambiental e urbanistico": "Direito Ambiental e Urbanístico",
    "direito ambiental": "Direito Ambiental e Urbanístico", "direito agrario": "Direito Agrário", "direito do trabalho": "Direito do Trabalho",
    "direito do idoso": "Direito do Idoso e da Pessoa com Deficiência", "lingua portuguesa": "Língua Portuguesa",
    "principios institucionais": "Princípios e Atribuições Institucionais da Defensoria",
    "direito institucional": "Princípios e Atribuições Institucionais da Defensoria",
}
CABECALHO_DISC = re.compile(r"^(DIREITOS?|EXECU[ÇC][ÃA]O|CRIMINOLOGIA|L[ÍI]NGUA|PRINC[ÍI]PIOS|FILOSOFIA)\b[A-ZÀ-Ú ,\-–]*$")
CABECALHO_GRUPO = re.compile(r"^(GRUPO|BLOCO)\s+[IVX]+\s*$")


def disciplina_do_cabecalho(h):
    n = sem_acento(h).strip()
    for chave, nome in ALIASES.items():
        if n == chave or n.startswith(chave + " "):
            return nome
    return None


# ---------- gabarito ----------
ROTULOS = re.compile(r"\b(Gabarito|Quest[ãa]o|Item)\b")


def ler_gabarito(pdf_texto, certo_errado=False):
    """Tabela horizontal: uma linha com os números e, na seguinte, as letras (às vezes coladas, às vezes com o rótulo trocado).
    Devolve (gabarito {n: letra}, anuladas {n}); anulada = 'X' (gabarito '*'). Em provas Certo/Errado, C -> A e E -> B."""
    linhas = [ROTULOS.sub(" ", l) for l in pdf_texto.splitlines()]
    gab, anuladas, numeros = {}, set(), None
    letras_ok = "CEX" if certo_errado else "ABCDEX"
    for l in linhas:
        s = l.strip()
        if not s:
            continue
        nums = re.findall(r"\d+", s)
        if len(nums) >= 8 and not re.search(r"[A-Za-z]{2,}", s):
            numeros = [int(x) for x in nums]
            letras = ""
            continue
        if numeros is not None and re.fullmatch(r"[A-EX\s]+", s):
            letras = re.sub(r"\s+", "", s)
            if len(letras) == len(numeros):
                for n, g in zip(numeros, letras):
                    if g not in letras_ok:
                        continue
                    if g == "X":
                        gab[n] = "*"
                        anuladas.add(n)
                    elif certo_errado:
                        gab[n] = "A" if g == "C" else "B"
                    else:
                        gab[n] = g
                numeros = None
    return gab, anuladas


# ---------- questões de múltipla escolha ----------
def _candidatos(texto, letra):
    """Posições (início, fim) possíveis de uma alternativa: começo de linha; para B a E, também depois de '.' ou ';' na mesma linha."""
    inicio_linha = re.compile(r"(?m)^" + letra + r"[ \t]+(?=\S)")
    if letra == "A":
        return [(m.start(), m.end()) for m in inicio_linha.finditer(texto)]
    inline = re.compile(r"(?<=[.;?!])[ \t]+" + letra + r"[ \t]+(?=\S)")
    achados = [(m.start(), m.end()) for m in inicio_linha.finditer(texto)] + [(m.start(), m.end()) for m in inline.finditer(texto)]
    return sorted(achados)


def partir_alternativas(texto):
    """Devolve (enunciado, [a..e], ok). Escolhe a ÚLTIMA sequência completa A<B<C<D<E (uma 'A ...' no começo do enunciado,
    como 'A respeito de...', não conta)."""
    cand = {l: _candidatos(texto, l) for l in "ABCDE"}
    for a in reversed(cand["A"]):
        pos, ini, ok = [a], a[1], True
        for letra in "BCDE":
            prox = next((c for c in cand[letra] if c[0] >= ini), None)
            if not prox:
                ok = False
                break
            pos.append(prox)
            ini = prox[1]
        if ok:
            enun = texto[:pos[0][0]]
            alts = []
            for i in range(5):
                fim = pos[i + 1][0] if i < 4 else len(texto)
                alts.append(re.sub(r"\s+", " ", texto[pos[i][1]:fim]).strip())
            return re.sub(r"\s+", " ", enun).strip(), alts, True
    return re.sub(r"\s+", " ", texto).strip(), ["", "", "", "", ""], False


MARCADOR = re.compile(r"^(?P<pre>.*?)[\s\-]*(?:Quest[ãa]o|QUEST[ÃA]O)\s+(?P<n>\d{1,3})\s*$")


def separar_multipla(linhas):
    """Blocos {numero, disciplina_original, linhas} a partir dos marcadores 'Questão N'. Cabeçalhos de disciplina/grupo ficam fora do texto."""
    blocos, atual, cab = [], None, None
    for l in linhas:
        s = l.strip()
        m = MARCADOR.match(s)
        if m:
            pre = (m.group("pre") or "").strip()
            if pre and not re.search(r"OBJETIVA|PROVA|ESCRITA|CRITA", pre):     # sobra do banner "PROVA ESCRITA OBJETIVA" cortado ao meio
                cab = pre
            atual = {"numero": int(m.group("n")), "cabecalho": cab, "linhas": []}
            blocos.append(atual)
            continue
        if CABECALHO_GRUPO.match(s) or (CABECALHO_DISC.match(s) and len(s) < 70):
            cab = s
            continue
        if atual is not None:
            atual["linhas"].append(l)
    return blocos


# ---------- itens Certo/Errado ----------
CONCLUSAO = re.compile(r"(?:^|[.!?]\s+)(Nesse caso|Nessa situação|Nessa hipótese|Nesse sentido|Nesse contexto),")
COMANDO = re.compile(r"julg|assinale|próximos? ite|seguintes? ite|itens? a seguir", re.I)


def _resto_do_item(entre):
    """Quantas linhas, no começo do trecho entre dois itens, ainda são do item anterior. Acontece quando a 1.ª frase de um item
    "situação + conclusão" fecha no pé da coluna: o resto vem sem linha em branco antes, não tem comando e traz a conclusão
    ("Nesse caso, ...", "Nessa situação, ..."). Fora disso devolve 0 (é comando ou texto de apoio do bloco seguinte)."""
    n = next((k for k, x in enumerate(entre) if not x.strip()), len(entre))
    trecho = " ".join(x.strip() for x in entre[:n])
    return n if n and CONCLUSAO.search(trecho) and not COMANDO.search(trecho) else 0


def separar_certo_errado(linhas, n_esperado, eh_just=None):
    """Itens numerados ('1 texto'). Linhas entre itens que NÃO continuam o item anterior são comando ('julgue...') ou texto de apoio.
    Devolve lista de {numero, item, comando, apoio, justificativa, cabecalho}."""
    itens, vistos = [], set()
    entre, comando, cab = [], "", None
    atual = None

    def fecha_entre():
        nonlocal comando, entre
        if not entre:
            return None
        txt = [x for x in entre if x.strip()]
        apoio, idx = list(txt), None
        for k in range(len(txt) - 1, -1, -1):
            if re.search(r"\bjulgue|assinale|julgando", txt[k], re.I):
                idx = k
                break
        if idx is not None:
            ini = idx
            while ini > 0 and not TERMINAL.search(txt[ini - 1]):
                ini -= 1
            comando = re.sub(r"\s+", " ", " ".join(txt[ini:])).strip()     # o comando pode continuar depois da linha do 'julgue'
            apoio = txt[:ini]
        entre = []
        return "\n".join(apoio)

    pendente_apoio = ""
    for l in linhas:
        s = l.strip()
        if CABECALHO_GRUPO.match(s):
            cab = s
            continue
        m = re.match(r"^(\d{1,3})\s+([A-ZÀ-Ú“\"].*)$", s)
        if m and int(m.group(1)) not in vistos and 1 <= int(m.group(1)) <= n_esperado:
            esperado = int(m.group(1))
            if atual is not None and eh_just is None:
                k = _resto_do_item(entre)
                if k:
                    atual["item"] += entre[:k]
                    entre = entre[k:]
                    if not any(x.strip() for x in entre):
                        entre, pendente_apoio = [], ""
            if entre:
                pendente_apoio = fecha_entre() or ""
            atual = {"numero": esperado, "item": [m.group(2)], "comando": comando, "apoio": pendente_apoio, "justificativa": [], "cabecalho": cab, "estado": "item"}
            itens.append(atual)
            vistos.add(esperado)
            continue
        if atual is None:
            entre.append(s)
            continue
        if re.match(r"^JUSTIFICATIVA\b", s):
            atual["estado"] = "just"
            atual["justificativa"].append(s)
            continue
        if atual["estado"] == "just" and eh_just is not None:
            if not s or len(re.sub(r"\s+", "", s)) < 8 or eh_just(s) or s[0].islower():
                if s:
                    atual["justificativa"].append(s)
                continue
            atual["estado"] = "entre"          # saiu da fonte da justificativa: é texto de apoio ou comando do próximo bloco
            entre.append(s)
            continue
        if atual["estado"] == "just":
            if re.search(r"\bjulgue|assinale", s, re.I) and not s.startswith("JUSTIFICATIVA"):
                # começa um novo comando: volta ao começo do parágrafo dele
                atual["estado"] = "entre"
                entre.append(s)
            else:
                atual["justificativa"].append(s)
            continue
        if atual["estado"] == "item" and eh_just is not None:
            # só depois de a frase do item terminar: a última linha curta do item ("jurídico.") pode existir igual dentro de uma justificativa
            if s and eh_just(s) and TERMINAL.search(" ".join(atual["item"])):    # a justificativa começou sem o rótulo (rótulo no pé da coluna anterior)
                atual["estado"] = "just"
                atual["justificativa"].append(s)
                continue
            if s:                              # caderno com justificativa: o item vai até o "JUSTIFICATIVA" (frases com ponto no meio, como "Situação hipotética: ... Assertiva: ...")
                atual["item"].append(s)
            continue
        if atual["estado"] == "item" and s and s[0].islower() and eh_just is None:
            atual["item"].append(s)             # frase que continua depois de aspas ou ponto no meio do item (quebra de coluna)
            continue
        if atual["estado"] == "item" and not s and not TERMINAL.search(" ".join(atual["item"])):
            continue                           # linha em branco no meio do item (quebra de coluna ou de página): o item continua
        if atual["estado"] == "item" and s and not TERMINAL.search(" ".join(atual["item"])):
            atual["item"].append(s)          # continuação do item (frase ainda sem ponto final)
        else:
            atual["estado"] = "entre"
            entre.append(s)
    saida = []
    for it in sorted(itens, key=lambda x: x["numero"]):
        saida.append({"numero": it["numero"], "item": re.sub(r"\s+", " ", " ".join(it["item"])).strip(), "comando": it["comando"],
                      "apoio": it["apoio"], "justificativa": re.sub(r"\s+", " ", " ".join(it["justificativa"])).strip(), "cabecalho": it["cabecalho"]})
    return saida


# ---------- prova inteira ----------
def formatar_apoio(linhas):
    """Linhas do texto de apoio -> (texto com parágrafos separados por linha em branco, autoria ou None).
    Parágrafo novo quando a linha termina em ponto final e é bem mais curta que as outras; as linhas de crédito
    (que terminam em '(com adaptações)') viram autoria."""
    ls = [re.sub(r"\s+", " ", x).strip() for x in linhas if x.strip()]
    if not ls:
        return "", None
    autoria = None
    ad = max((k for k, x in enumerate(ls) if re.search(r"\(com adapta", x, re.I)), default=None)
    if ad is not None:            # crédito: começa num 'Nome Sobrenome. Título' logo depois de uma linha que fecha o texto
        for k in range(max(1, ad - 4), ad + 1):
            if TERMINAL.search(ls[k - 1]) and re.match(r"^[A-ZÀ-Ú][A-Za-zÀ-ú.' ]+\. [A-ZÀ-Ú]", ls[k]):
                autoria = " ".join(ls[k:ad + 1])
                ls = ls[:k]
                break
    tam = sorted(len(x) for x in ls)[len(ls) // 2]
    paras, atual = [], []
    for x in ls:
        atual.append(x)
        if re.search(r"[.?!:”\"]\s*$", x) and len(x) < 0.8 * tam:
            paras.append(" ".join(atual))
            atual = []
    if atual:
        paras.append(" ".join(atual))
    return "\n\n".join(paras), autoria



def ler_prova(raiz, p, texto_dir=None):
    """Compatível com o ingestor: devolve só as 4 primeiras coisas de `ler_prova_completa`."""
    return ler_prova_completa(raiz, p, texto_dir)[:4]


def ler_prova_completa(raiz, p, texto_dir=None):
    """Lê caderno + gabarito de uma entrada do manifesto (`leitor: cebraspe`; `tipo_item`: 'multipla' | 'certo_errado').
    Devolve (linhas_q, avisos, problemas, por_ocr, apoios); `apoios` = textos de apoio dos blocos Certo/Errado
    [{q_ini, q_fim, texto, autoria}] (vazio nas provas de múltipla escolha), para ligar em `textos_base`."""
    raiz = Path(raiz)
    certo_errado = p.get("tipo_item") == "certo_errado"
    texto = None
    cache = Path(texto_dir) / f"{p['nome']} - 2. caderno de prova (cebraspe v{VERSAO_LEITOR}).txt" if texto_dir else None
    if cache and cache.exists() and cache.stat().st_size > 500:
        texto = cache.read_text(encoding="utf-8")
    if texto is None:
        texto = texto_por_colunas(raiz / p["caderno"]).replace("\r\n", "\n").replace("\r", "\n")
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(texto, encoding="utf-8")
    linhas = limpar_linhas(texto)
    gab_txt = texto_do_pdf(raiz / p["gabarito"], layout=True)
    gab, anuladas = ler_gabarito(gab_txt, certo_errado)
    if p.get("gabarito_manual"):      # transcrição conferida à mão (gabarito em imagem); C/E vira A/B nas provas Certo/Errado
        gab, anuladas = {}, set()
        for i, g in enumerate(p["gabarito_manual"], 1):
            if g == "X":
                gab[i] = "*"
                anuladas.add(i)
            else:
                gab[i] = ("A" if g == "C" else "B") if certo_errado else g
    avisos, problemas, saida, apoios = [], [], [], []
    if not gab:
        avisos.append("gabarito: nenhuma resposta lida")
    if certo_errado:
        eh_just = detector_justificativa(raiz / p["caderno"])
        tem_just = eh_just is not None
        itens = separar_certo_errado(linhas, p["n_questoes"], eh_just)
        blocos_apoio = []
        REF = r"(?i)hipot|texto|situa[çc]|apresentad|precedente|anterior"
        # blocos = itens seguidos com o mesmo comando; o apoio do bloco é o do item que começa um texto novo (longo, começa em maiúscula);
        # o que os outros itens do bloco trazem de "apoio" é resto de quebra de coluna e é descartado
        atual_b = None
        for it in itens:
            ap = it["apoio"] if (re.search(REF, it["comando"] or "") or (not tem_just and len(it["apoio"]) >= 100 and re.match(r"[A-ZÀ-Ú“\"0-9]", it["apoio"]))) else ""
            novo = (atual_b is None or it["comando"] != atual_b["comando"] or it["numero"] != atual_b["fim"] + 1
                    or (ap and ap != atual_b["apoio"] and len(ap) >= 150 and re.match(r"[A-ZÀ-Ú“\"0-9]", ap)))
            if novo:
                atual_b = {"comando": it["comando"], "apoio": ap if (not atual_b or ap != atual_b["apoio"] or True) else ap, "fim": it["numero"]}
            else:
                atual_b["fim"] = it["numero"]
                if len(ap) > len(atual_b["apoio"]) and not atual_b["apoio"]:
                    atual_b["apoio"] = ap
            it["_bloco"] = atual_b
        for it in itens:
            it["apoio"] = it["_bloco"]["apoio"]
        for it in itens:
            n = it["numero"]
            enun = (it["comando"] + " " if it["comando"] else "") + it["item"]
            sit, motivo = "valida", "item Certo/Errado: alternativa A = Certo, B = Errado"
            if n in anuladas:
                sit, motivo = "anulada", "gabarito da fonte marca anulada; item Certo/Errado (A = Certo, B = Errado)"
            if it["apoio"]:
                motivo += "; texto de apoio ligado em textos_base"
                if blocos_apoio and blocos_apoio[-1]["_apoio"] == it["apoio"] and blocos_apoio[-1]["q_fim"] == n - 1:
                    blocos_apoio[-1]["q_fim"] = n
                else:
                    blocos_apoio.append({"q_ini": n, "q_fim": n, "_apoio": it["apoio"]})
            if it["comando"] and not re.match(r"^[A-ZÀ-Ú“\"]", it["comando"]):
                sit = "revisar_texto" if sit == "valida" else sit
                motivo += "; comando do bloco possivelmente incompleto (quebra de coluna ou de página): ver texto_bruto"
            if n not in gab:
                problemas.append(n)
            bruto = "\n".join(x for x in (it["apoio"], it["comando"], str(n) + " " + it["item"], it["justificativa"]) if x)
            saida.append((n, it["cabecalho"] and disciplina_do_cabecalho(it["cabecalho"]) or DISCIPLINA_NAO_CLASSIFICADA, enun, ["Certo", "Errado", "", "", ""], gab.get(n), sit, motivo, bruto))
        for b in blocos_apoio:
            b["texto"], b["autoria"] = formatar_apoio(b.pop("_apoio").split("\n"))
            apoios.append(b)
        total = len(itens)
    else:
        blocos = separar_multipla(linhas)
        for b in blocos:
            texto_q = "\n".join(b["linhas"])
            enun, alts, ok = partir_alternativas(texto_q)
            n = b["numero"]
            disc = (b["cabecalho"] and disciplina_do_cabecalho(b["cabecalho"])) or DISCIPLINA_NAO_CLASSIFICADA
            sit, motivo = "valida", None
            if n in anuladas:
                sit, motivo = "anulada", "gabarito da fonte marca anulada"
            elif not ok or not all(alts):
                sit, motivo = "revisar_texto", "alternativas incompletas na extracao"
                problemas.append(n)
            if disc == DISCIPLINA_NAO_CLASSIFICADA:
                nota = "disciplina não identificada no caderno (Cebraspe não traz cabeçalho); classificar no grupo C"
                motivo = f"{motivo}; {nota}" if motivo else nota
            if n not in gab:
                problemas.append(n)
            saida.append((n, disc, enun, alts, gab.get(n), sit, motivo, texto_q))
        total = len(blocos)
    if total != p["n_questoes"]:
        avisos.append(f"achei {total} questoes, esperado {p['n_questoes']}")
    faltam = sorted(set(range(1, p["n_questoes"] + 1)) - set(gab))
    if faltam:
        avisos.append(f"gabarito sem resposta para as questoes {faltam[:15]}{'...' if len(faltam) > 15 else ''}")
    return saida, avisos, sorted(set(problemas)), False, apoios
