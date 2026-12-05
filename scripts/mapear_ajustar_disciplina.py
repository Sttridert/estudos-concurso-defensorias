#!/usr/bin/env python3
"""Grupo C (Mapear): ajusta SÓ A DISCIPLINA de questões que ainda estão em "Outras / não classificada" (decisão do usuário em 02/12/2026).

Para quê: as provas da Cebraspe não trazem cabeçalho de disciplina, e várias matérias que elas cobram (Consumidor, Difusos, Tributário,
Empresarial, Agrário, Ambiental, Previdenciário, Trabalho, Filosofia e Sociologia Jurídica) ainda não têm catálogo. Essas questões não podem
receber tópico, mas precisam ter a disciplina certa para entrar na contagem e no catálogo futuro. (Questão com tópico é ajustada por
`mapear_aplicar_classificacao.py --ajustar-disciplina`.)

Uso:
  python -I scripts/mapear_ajustar_disciplina.py <arquivo.csv>              # simulação (padrão): mostra o que mudaria
  python -I scripts/mapear_ajustar_disciplina.py <arquivo.csv> --aplicar    # grava (cópia do banco antes)
  opção: --banco ARQ (outro banco, para teste)

CSV com ';' e as colunas: prova;numero;disciplina   (disciplina = nome exato da tabela `disciplinas`)

O que confere (ERRO impede de gravar tudo):
  questão não existe (prova + número); disciplina não existe; linha repetida; questão que já tem classificação de tópico
  (esta ferramenta não mexe nelas); questão que NÃO está em "Outras / não classificada" (não sobrescreve decisão anterior).
A mudança é registrada em `log_alteracoes` (com o nome do arquivo) e a cópia do banco fica em `banco/backup/`. Não escreve em `historico_edicoes`
(o "desfazer" do editor de questões não conhece o campo disciplina).
"""
import csv
import datetime
import shutil
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "banco" / "estudos.db"
NAO_CLASSIFICADA = "Outras / não classificada"


def ler(arquivo):
    with open(arquivo, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def planejar(con, linhas):
    """Devolve (plano, erros). plano = [(questao_id, prova, numero, disciplina_id, disciplina_nome, disciplina_atual)]."""
    disc = {n: i for i, n in con.execute("select id,nome from disciplinas")}
    plano, erros, vistos = [], [], set()
    for k, l in enumerate(linhas, 2):
        ref = f"linha {k} ({l['prova']} nº {l['numero']})"
        chave = (l["prova"], l["numero"])
        if chave in vistos:
            erros.append(f"{ref}: repetida")
            continue
        vistos.add(chave)
        if l["disciplina"] not in disc:
            erros.append(f"{ref}: disciplina inexistente ({l['disciplina']})")
            continue
        q = con.execute("""select q.id,d.nome from questoes q join provas p on p.id=q.prova_id join disciplinas d on d.id=q.disciplina_id
                           where p.nome=? and q.numero=?""", (l["prova"], int(l["numero"]))).fetchone()
        if not q:
            erros.append(f"{ref}: questão não existe")
            continue
        if con.execute("select 1 from classificacao where questao_id=?", (q[0],)).fetchone():
            erros.append(f"{ref}: já tem classificação de tópico (use mapear_aplicar_classificacao.py)")
            continue
        if q[1] == l["disciplina"]:
            continue                    # já está na disciplina pedida (ex.: veio do cabeçalho da prova): nada a fazer
        if q[1] != NAO_CLASSIFICADA:
            erros.append(f"{ref}: a disciplina atual é '{q[1]}', não '{NAO_CLASSIFICADA}' (não sobrescrevo decisão anterior)")
            continue
        plano.append((q[0], l["prova"], int(l["numero"]), disc[l["disciplina"]], l["disciplina"], q[1]))
    return plano, erros


def aplicar(con, plano, motivo):
    for qid, prova, numero, did, nome, atual in plano:
        con.execute("update questoes set disciplina_id=? where id=?", (did, qid))
    con.execute("insert into log_alteracoes(quem,o_que) values('mapear_ajustar_disciplina', ?)", (f"{len(plano)} questões: disciplina ajustada ({motivo})",))
    con.commit()


def main():
    args = sys.argv[1:]
    if not args or args[0].startswith("-"):
        sys.exit(__doc__)
    banco = Path(args[args.index("--banco") + 1]) if "--banco" in args else BANCO
    con = sqlite3.connect(banco)
    plano, erros = planejar(con, ler(args[0]))
    for e in erros:
        print("ERRO:", e)
    por = {}
    for p in plano:
        por[p[4]] = por.get(p[4], 0) + 1
    print(f"{len(plano)} questões mudariam de disciplina:", por)
    if erros:
        sys.exit("NADA GRAVADO: corrija os erros acima.")
    if "--aplicar" not in args:
        print("(simulação: nada foi gravado)")
        return
    if banco == BANCO:
        dst = RAIZ / "banco" / "backup" / f"estudos_antes_ajustar_disciplina_{datetime.date.today().isoformat()}_{datetime.datetime.now().strftime('%H%M')}.db"
        shutil.copy(banco, dst)
        print("cópia de segurança:", dst.name)
    aplicar(con, plano, f"arquivo {Path(args[0]).name}")
    print("GRAVADO. Agora rodar: python -I scripts/71_catalogo_e_classificacao.py exportar")


if __name__ == "__main__":
    main()
