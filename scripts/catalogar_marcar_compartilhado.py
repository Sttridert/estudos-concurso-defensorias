#!/usr/bin/env python3
"""Grupo B (Catalogar): acrescenta a marca "[Tema compartilhado com X]" na DESCRIÇÃO de tópicos de catálogos JÁ PUBLICADOS (decisão 55 do `02`).

Para quê: quando uma disciplina nova repete um tema de uma disciplina publicada, a marca precisa ficar nos DOIS lados. O `71 aplicar` está desativado e
rascunho antigo (já publicado) não pode ser republicado; esta ferramenta mexe SÓ no texto da descrição, nada mais (nome, código, classificação e
itens de edital não mudam; a descrição não entra na impressão digital das apostilas).

Uso:
  python -I scripts/catalogar_marcar_compartilhado.py <arquivo.csv>             # simulação (padrão)
  python -I scripts/catalogar_marcar_compartilhado.py <arquivo.csv> --aplicar   # grava (cópia do banco antes)
  opção: --banco ARQ (outro banco, para teste)

CSV com ';' e as colunas: codigo;marca      (ex.: CV17.05;Direito do Consumidor). Várias linhas para o mesmo código somam as marcas.
Se o tópico já tem "[Tema compartilhado com A]", a nova disciplina entra na mesma marca ("... com A, B]"); se já cita a disciplina, nada muda.
Grava em `pontos.descricao` do banco e na descrição do ponto no rascunho v2 antigo da disciplina (`dados/catalogo/_rascunho_*_v2.json`, que o
`catalogar_entre_disciplinas.py` lê). Depois rodar `71 exportar` para regenerar `dados/catalogo/<disciplina>.json`.
"""
import csv
import datetime
import json
import re
import shutil
import sqlite3
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib_rascunho as R  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "banco" / "estudos.db"
MARCA = re.compile(r"\[Tema compartilhado com ([^\]]*)\]")


def norm(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def nova_descricao(atual, marcas):
    """Devolve a descrição com as marcas acrescentadas (sem repetir disciplina já citada)."""
    atual = atual or ""
    for marca in marcas:
        m = MARCA.search(atual)
        if m:
            if norm(marca) in norm(m.group(1)):
                continue
            atual = atual[:m.start()] + f"[Tema compartilhado com {m.group(1).strip()}, {marca}]" + atual[m.end():]
        else:
            atual = (atual.rstrip() + " " if atual.strip() else "") + f"[Tema compartilhado com {marca}]"
    return atual


def ler(arquivo):
    por = {}
    with open(arquivo, encoding="utf-8", newline="") as f:
        for l in csv.DictReader(f, delimiter=";"):
            por.setdefault(l["codigo"].strip(), []).append(l["marca"].strip())
    return por


def planejar(con, por_codigo, pasta_catalogo=None):
    """Devolve (plano, erros). plano = [(codigo, id, descricao_antiga, descricao_nova, arquivo_rascunho)]."""
    pasta = Path(pasta_catalogo) if pasta_catalogo else RAIZ / "dados" / "catalogo"
    por_prefixo = {}
    for p in sorted(pasta.glob("_rascunho_*_v2.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        por_prefixo[d["prefixo"]] = p
    nomes = {n for (n,) in con.execute("select nome from disciplinas")}
    plano, erros = [], []
    for cod, marcas in por_codigo.items():
        r = con.execute("select id,descricao from pontos where codigo=? and ativo=1", (cod,)).fetchone()
        if not r:
            erros.append(f"{cod}: tópico inexistente ou inativo no banco")
            continue
        invalidas = [m for m in marcas if m not in nomes and m != "ECA"]
        for m in invalidas:
            erros.append(f"{cod}: marca '{m}' não é o nome exato de uma disciplina")
        if invalidas:
            continue
        pref = re.match(r"[A-Z]+", cod).group(0)
        arq = por_prefixo.get(pref)
        novo = nova_descricao(r[1], marcas)
        if novo != (r[1] or ""):
            plano.append((cod, r[0], r[1], novo, arq))
    return plano, erros


def aplicar(con, plano):
    feitos_arquivo = set()
    for cod, pid, antiga, nova, arq in plano:
        con.execute("update pontos set descricao=? where id=?", (nova, pid))
        if arq is not None:
            d = json.loads(arq.read_text(encoding="utf-8"))
            uid = next((u for u, c in R.codigos(d).items() if c == cod), None)
            if uid:
                R.achar_ponto(d, uid)[2]["descricao"] = nova
                arq.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
                feitos_arquivo.add(arq.name)
    con.execute("insert into log_alteracoes(quem,o_que) values('catalogar_marcar_compartilhado', ?)", (f"{len(plano)} tópicos: marca de tema compartilhado acrescentada à descrição",))
    con.commit()
    return feitos_arquivo


def main():
    args = sys.argv[1:]
    if not args or args[0].startswith("-"):
        sys.exit(__doc__)
    banco = Path(args[args.index("--banco") + 1]) if "--banco" in args else BANCO
    con = sqlite3.connect(banco)
    plano, erros = planejar(con, ler(args[0]))
    for e in erros:
        print("ERRO:", e)
    for cod, _, antiga, nova, arq in plano:
        print(f"  {cod}: {(antiga or '(sem descrição)')[:70]!r} -> ...{nova[-70:]!r}" + ("" if arq else "  [sem rascunho antigo]"))
    print(f"{len(plano)} tópicos teriam a descrição alterada.")
    if erros:
        sys.exit("NADA GRAVADO: corrija os erros acima.")
    if "--aplicar" not in args:
        print("(simulação: nada foi gravado)")
        return
    if banco == BANCO:
        dst = RAIZ / "banco" / "backup" / f"estudos_antes_marcas_compartilhadas_{datetime.date.today().isoformat()}_{datetime.datetime.now().strftime('%H%M')}.db"
        shutil.copy(banco, dst)
        print("cópia de segurança:", dst.name)
    arqs = aplicar(con, plano)
    print("GRAVADO. Rascunhos antigos atualizados:", ", ".join(sorted(arqs)) or "nenhum")
    print("Agora rodar: python -I scripts/71_catalogo_e_classificacao.py exportar")


if __name__ == "__main__":
    main()
