"""Código identificador único de cada questão do banco (coluna `questoes.codigo`).

Formato: Q<id da prova, 2 dígitos>-<número da questão, 3 dígitos>. Exemplo: Q33-037 = prova 33 (DPE-DF 2019), questão 37.
Segue a chave da questão do projeto (prova + número), não muda se o banco for relido e é única (índice UNIQUE).
O que o script faz (só ACRESCENTA; o banco não é recriado):
  1. cria a coluna `codigo` em `questoes`, se ainda não existir;
  2. preenche o código de toda questão que ainda não tem;
  3. cria o índice único e um gatilho que dá o código a qualquer questão nova (os ingestores não precisam mudar).
Uso:  python -I scripts/mapear_codigo_questao.py            (simula: só conta, não grava)
      python -I scripts/mapear_codigo_questao.py --aplicar  (faz cópia em banco/backup/ e grava)
"""
import argparse, datetime, pathlib, sqlite3, sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
BANCO = RAIZ / "banco" / "estudos.db"
EXPR = "'Q' || printf('%02d', {p}) || '-' || printf('%03d', {n})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true", help="grava no banco (sem isto, só simula)")
    a = ap.parse_args()
    con = sqlite3.connect(BANCO)
    cols = [r[1] for r in con.execute("pragma table_info(questoes)")]
    tem_col = "codigo" in cols
    faltam = con.execute("select count(*) from questoes" + (" where codigo is null" if tem_col else "")).fetchone()[0]
    total = con.execute("select count(*) from questoes").fetchone()[0]
    print(f"questões: {total}; sem código: {faltam}; coluna existe: {tem_col}")
    if not a.aplicar:
        print("SIMULAÇÃO: nada foi gravado. Use --aplicar para gravar.")
        return
    dst = RAIZ / "banco" / "backup" / f"estudos_antes_codigo_questao_{datetime.datetime.now():%Y-%m-%d_%H%M}.db"
    out = sqlite3.connect(dst); con.backup(out); out.close(); print("cópia de segurança:", dst.name)
    if not tem_col:
        con.execute("alter table questoes add column codigo text")
    con.execute("update questoes set codigo = " + EXPR.format(p="prova_id", n="numero") + " where codigo is null")
    con.execute("create unique index if not exists ux_questoes_codigo on questoes(codigo)")
    con.execute("drop trigger if exists trg_questoes_codigo")
    con.execute("create trigger trg_questoes_codigo after insert on questoes when new.codigo is null begin "
                "update questoes set codigo = " + EXPR.format(p="new.prova_id", n="new.numero") + " where id = new.id; end")
    con.commit()
    sem = con.execute("select count(*) from questoes where codigo is null").fetchone()[0]
    unicos = con.execute("select count(distinct codigo) from questoes").fetchone()[0]
    print(f"gravado: {total} questões, {unicos} códigos distintos, {sem} sem código")
    if sem or unicos != total:
        sys.exit("ERRO: conferir o banco (restaurar a cópia acima se preciso)")


if __name__ == "__main__":
    main()
