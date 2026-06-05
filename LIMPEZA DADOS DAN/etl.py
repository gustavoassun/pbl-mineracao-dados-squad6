"""
ETL — Base limpa para dashboards
Empresa : Amor de Lar
Arquivo  : analise_vendas_produto.csv
Saída    : dados_limpos/vendas_dashboard.csv

Melhorias sobre etl_corrigido.py:
  1. Parsing completo da coluna Pagamento
     → forma_pagamento_principal, num_parcelas, is_parcelado, is_crediario
  2. Categoria de produto extraída do nome
     → categoria (33 grupos)
  3. ID único de transação por linha
     → id_transacao (para rastreabilidade no BI)
  4. Coluna documentos renomeada e explicada
     → id_pedido (chave de join com outros CSVs do Kaggle)
"""

import pandas as pd
import numpy as np
import re
import os
from datetime import datetime

CAMINHO_ENTRADA = "analise_vendas_produto.csv"
PASTA_SAIDA     = "dados_limpos"
ENCODING_IN     = "utf-8-sig"


# ─────────────────────────────────────────────
# EXTRACT
# ─────────────────────────────────────────────

def carregar(caminho: str) -> pd.DataFrame:
    df = pd.read_csv(caminho, encoding=ENCODING_IN)
    print(f"  ✔ {len(df)} linhas carregadas | {df.shape[1]} colunas")
    return df


# ─────────────────────────────────────────────
# TRANSFORM — limpeza base (mantida do etl_corrigido)
# ─────────────────────────────────────────────

def limpar_base(df: pd.DataFrame) -> pd.DataFrame:
    # Padronizar nomes de colunas
    df.columns = (
        df.columns
        .str.strip()
        .str.lower()
        .str.replace(" ", "_")
        .str.replace(r"[()$%]", "", regex=True)
        .str.normalize("NFKD")
        .str.encode("ascii", errors="ignore")
        .str.decode("ascii")
        .str.strip("_")
    )

    # Lucro original do sistema (vírgula → ponto)
    df["lucro_pct_sistema"] = (
        df["lucro"]
        .astype(str)
        .str.replace(",", ".", regex=False)
        .pipe(pd.to_numeric, errors="coerce")
    )

    # Valores numéricos
    df["venda_total_r"] = pd.to_numeric(df["venda_total_r"], errors="coerce")
    df["custo_total_r"] = pd.to_numeric(df["custo_total_r"], errors="coerce")

    # Lucro e margem recalculados
    df["lucro_calc"]  = df["venda_total_r"] - df["custo_total_r"]
    df["margem_calc"] = (
        df["lucro_calc"] / df["venda_total_r"].replace(0, pd.NA)
    ) * 100

    # Flag de erro de cadastro
    df["custo_zerado"] = df["custo_total_r"] == 0
    n = df["custo_zerado"].sum()
    if n:
        print(f"  ⚠ {n} registros com custo_total = R$ 0,00 (flag custo_zerado=True)")

    # Renomear documentos → id_pedido (chave de join com outros CSVs)
    df = df.rename(columns={"documentos": "id_pedido"})

    return df


# ─────────────────────────────────────────────
# MELHORIA 1 — Parsing da coluna Pagamento
# ─────────────────────────────────────────────

# Mapa de consolidação de formas de pagamento
_MAPA_FORMA = [
    (r"credi[aá]rio",              "Crediário"),
    (r"pix cobran[cç]a",           "Pix Cobrança"),
    (r"pix",                       "Pix"),
    (r"dinheiro|especie|espécie",  "Dinheiro"),
    (r"boleto",                    "Boleto"),
    (r"cr[eé]dito",                "Cartão Crédito"),
    (r"d[eé]bito",                 "Cartão Débito"),
    (r"ted|doc",                   "TED/DOC"),
    (r"infinitelink|linkblu",      "Link Digital"),
]

def _consolidar_forma(texto: str) -> str:
    t = texto.lower()
    for padrao, nome in _MAPA_FORMA:
        if re.search(padrao, t):
            return nome
    return "Outros"

def _parse_uma_parcela(trecho: str) -> tuple[str, int]:
    """Extrai (forma_consolidada, num_parcelas) de um trecho como '10X Cartão de Crédito'."""
    trecho = trecho.strip()
    m = re.match(r'^(\d+)[Xx]\s*(.+)$', trecho)
    if m:
        parcelas = int(m.group(1))
        forma    = _consolidar_forma(m.group(2))
    else:
        parcelas = 1
        forma    = _consolidar_forma(trecho)
    return forma, parcelas

def parsear_pagamento(df: pd.DataFrame) -> pd.DataFrame:
    """
    A partir de 'pagamento' (ex: '1X Dinheiro, 9X Pix Cobrança'), gera:

    forma_pagamento_principal : forma com maior nº de parcelas (desempate: primeira)
    num_parcelas_total        : soma de todas as parcelas da venda
    num_formas_pagamento      : quantas formas diferentes foram usadas
    is_parcelado              : True se num_parcelas_total > 1
    is_crediario              : True se a forma principal for Crediário
    """
    formas_principais = []
    parcelas_totais   = []
    qtd_formas        = []

    for val in df["pagamento"]:
        trechos = str(val).split(",")
        parsed  = [_parse_uma_parcela(t) for t in trechos]

        # Forma com mais parcelas = principal
        forma_principal = max(parsed, key=lambda x: x[1])[0]
        total_parc      = sum(p for _, p in parsed)
        n_formas        = len(set(f for f, _ in parsed))

        formas_principais.append(forma_principal)
        parcelas_totais.append(total_parc)
        qtd_formas.append(n_formas)

    df["forma_pagamento_principal"] = formas_principais
    df["num_parcelas_total"]        = parcelas_totais
    df["num_formas_pagamento"]      = qtd_formas
    df["is_parcelado"]              = df["num_parcelas_total"] > 1
    df["is_crediario"]              = df["forma_pagamento_principal"] == "Crediário"

    print(f"  ✔ Formas encontradas: {sorted(df['forma_pagamento_principal'].unique())}")
    return df


# ─────────────────────────────────────────────
# MELHORIA 2 — Categoria de produto
# ─────────────────────────────────────────────

_CATEGORIAS = [
    ("Geladeira",        ["GELADEIRA", "REFRIGERADOR", "FRIGOBAR"]),
    ("Fogão",            ["FOGÃO", "FOGAO", "COOKTOP"]),
    ("Freezer",          ["FREEZER"]),
    ("Lavadora",         ["LAVADORA", "MÁQUINA DE LAVAR", "MAQUINA DE LAVAR",
                           "TANQUINHO", "LAVA E SECA", "CENTRIFUGA", "CENTRÍFUGA"]),
    ("Ar Condicionado",  ["AR CONDICIONADO", "AR-CONDICIONADO", "SPLIT"]),
    ("Micro-ondas",      ["MICRO-ONDAS", "MICROONDAS"]),
    ("Air Fryer",        ["AIR FRYER", "AIRFRYER"]),
    ("Fritadeira",       ["FRITADEIRA", "SANDUICHEIRA", "GRILL"]),
    ("Forno",            ["FORNO ELÉTRICO", "FORNO ELETRICO"]),
    ("Churrasqueira",    ["CHURRASQUEIRA"]),
    ("Adega",            ["ADEGA", "CERVEJEIRA"]),
    ("TV",               ["TELEVISÃO", "TELEVISAO", "SMART TV", "TV "]),
    ("Som",              ["SOM ", "CAIXA DE SOM", "SOUNDBAR", "SUBWOOFER"]),
    ("Ventilador",       ["VENTILADOR"]),
    ("Liquidificador",   ["LIQUIDIFICADOR", "LIQUIDIFICAR"]),
    ("Batedeira",        ["BATEDEIRA"]),
    ("Cafeteira",        ["CAFETEIRA", "ESPRESSO"]),
    ("Panela",           ["PANELA", "FRIGIDEIRA", "CAÇAROLA", "WOK"]),
    ("Ferro de Passar",  ["FERRO DE PASSAR"]),
    ("Sofá",             ["SOFÁ", "SOFA"]),
    ("Cama",             ["CAMA ", "CABECEIRA"]),
    ("Colchão",          ["COLCHÃO", "COLCHAO", "CONJUNTO BOX",
                           "BOX GAZIN", "BOX MERON", "BOX "]),
    ("Travesseiro/Roupa de Cama", ["TRAVESSEIRO", "COLCHA", "LENÇOL", "FRONHA"]),
    ("Guarda-Roupa",     ["GUARDA-ROUPA", "GUARDA ROUPA", "ROUPEIRO"]),
    ("Armário",          ["ARMÁRIO", "ARMARIO"]),
    ("Aéreo/Cozinha",    ["AEREO", "AÉREO", "BALCÃO", "BALCAO"]),
    ("Mesa",             ["MESA "]),
    ("Cadeira",          ["CADEIRA", "POLTRONA"]),
    ("Rack/Estante",     ["RACK", "ESTANTE", "PAINEL", "LIVREIRO"]),
    ("Espelheira",       ["ESPELHEIRA", "ESPELHO"]),
    ("Bicicleta",        ["BICICLETA"]),
    ("Mala",             ["MALA "]),
    ("Utilidades",       ["BULE", "POTE", "GARRAFA", "JOGO DE",
                           "CONJUNTO DE", "APARELHO DE"]),
]

def _categorizar(nome: str) -> str:
    n = nome.upper()
    for cat, keywords in _CATEGORIAS:
        if any(k in n for k in keywords):
            return cat
    return "Outros"

def adicionar_categoria(df: pd.DataFrame) -> pd.DataFrame:
    df["categoria"] = df["produto"].apply(_categorizar)
    cobertura = (df["categoria"] != "Outros").mean() * 100
    print(f"  ✔ {df['categoria'].nunique()} categorias | cobertura: {cobertura:.1f}%")
    return df


# ─────────────────────────────────────────────
# MELHORIA 3 — ID único de transação
# ─────────────────────────────────────────────

def adicionar_id_transacao(df: pd.DataFrame) -> pd.DataFrame:
    """
    Gera um ID sequencial único por linha: TRX-000001, TRX-000002...
    Útil para rastreabilidade no dashboard e joins com outras tabelas.
    """
    df.insert(0, "id_transacao", [f"TRX-{i:06d}" for i in range(1, len(df) + 1)])
    print(f"  ✔ IDs gerados: TRX-000001 → TRX-{len(df):06d}")
    return df


# ─────────────────────────────────────────────
# LOAD — salvar saída final
# ─────────────────────────────────────────────

# Ordem das colunas no arquivo final (lógica para o BI)
_ORDEM_COLUNAS = [
    "id_transacao",
    "id_pedido",
    "filial",
    "codigo",
    "produto",
    "categoria",
    "qtde",
    "custo_total_r",
    "venda_total_r",
    "lucro_calc",
    "margem_calc",
    "lucro_pct_sistema",
    "custo_zerado",
    "pagamento",
    "forma_pagamento_principal",
    "num_parcelas_total",
    "num_formas_pagamento",
    "is_parcelado",
    "is_crediario",
]

def salvar(df: pd.DataFrame):
    os.makedirs(PASTA_SAIDA, exist_ok=True)

    # Reordenar — só colunas que existem no df
    colunas_finais = [c for c in _ORDEM_COLUNAS if c in df.columns]
    df_final = df[colunas_finais]

    caminho = os.path.join(PASTA_SAIDA, "vendas_dashboard.csv")
    df_final.to_csv(caminho, index=False, encoding="utf-8-sig", sep=";")
    print(f"\n  💾 Salvo em: {caminho}")
    print(f"     {df_final.shape[0]} linhas | {df_final.shape[1]} colunas")
    return df_final


# ─────────────────────────────────────────────
# PIPELINE
# ─────────────────────────────────────────────

def executar():
    print("\n" + "="*55)
    print("  ETL Dashboard-Ready — Amor de Lar")
    print("  " + datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
    print("="*55)

    print("\n[1/6] Carregando...")
    df = carregar(CAMINHO_ENTRADA)

    print("\n[2/6] Limpeza base...")
    df = limpar_base(df)

    print("\n[3/6] Parsing de pagamento...")
    df = parsear_pagamento(df)

    print("\n[4/6] Categorizando produtos...")
    df = adicionar_categoria(df)

    print("\n[5/6] Gerando IDs de transação...")
    df = adicionar_id_transacao(df)

    print("\n[6/6] Salvando...")
    df_final = salvar(df)

    # Resumo
    print("\n" + "="*55)
    print("  RESUMO DA SAÍDA")
    print("="*55)
    print(f"  Colunas entregues : {df_final.shape[1]}")
    print(f"  Linhas            : {df_final.shape[0]}")
    print(f"\n  Tipos de dado:")
    for col, dtype in df_final.dtypes.items():
        print(f"    {col:<35} {dtype}")

    print(f"\n  Formas de pagamento:")
    for forma, n in df_final["forma_pagamento_principal"].value_counts().items():
        print(f"    {forma:<25} {n:>5} transações")

    print(f"\n  Top 5 categorias por faturamento:")
    resumo = (df_final.groupby("categoria")["venda_total_r"].sum()
              .sort_values(ascending=False).head(5))
    for cat, val in resumo.items():
        print(f"    {cat:<25} R$ {val:>12,.2f}")

    print("\n  ✅ ETL concluído — base pronta para Power BI / Metabase / Excel\n")
    return df_final


if __name__ == "__main__":
    df = executar()
    print("\n--- Prévia das primeiras linhas ---")
    print(df.head(3).to_string(index=False))
