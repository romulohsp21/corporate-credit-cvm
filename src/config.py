"""Paths, URLs, account map and sector map. See docs/design.md for the rationale."""
from __future__ import annotations

import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
RESULTS = ROOT / "results"
FIG = RESULTS / "figures"
TAB = RESULTS / "tables"
MEMOS = RESULTS / "memos"

FIRST_YEAR = 2014          # loaded only to provide lags
PANEL_START = 2015
LAST_YEAR = 2025

DFP_URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/dfp_cia_aberta_{year}.zip"
CAD_URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv"
FRE_URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/FRE/DADOS/fre_cia_aberta_{year}.zip"
FRE_YEAR = 2025
SELIC_URL = ("https://api.bcb.gov.br/dados/serie/bcdata.sgs.4189/dados"
             "?formato=json&dataInicial=01/01/2013&dataFinal=31/12/2026")


def norm(s) -> str:
    """Lower-case, accent-free, whitespace-collapsed version of a string."""
    if s is None or (isinstance(s, float) and s != s):
        return ""
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.lower().split())


# item -> (statement, code, list of accepted normalized descriptions (prefix match))
ACCOUNTS = {
    "total_assets":   ("BPA", "1", ["ativo total"]),
    "current_assets": ("BPA", "1.01", ["ativo circulante"]),
    "cash":           ("BPA", "1.01.01", ["caixa e equivalentes de caixa"]),
    "st_investments": ("BPA", "1.01.02", ["aplicacoes financeiras"]),
    "total_liab_eq":  ("BPP", "2", ["passivo total"]),
    "current_liab":   ("BPP", "2.01", ["passivo circulante"]),
    "st_debt_parent": ("BPP", "2.01.04", ["emprestimos e financiamentos"]),
    "st_loans":       ("BPP", "2.01.04.01", ["emprestimos e financiamentos"]),
    "st_debentures":  ("BPP", "2.01.04.02", ["debentures"]),
    "st_leases":      ("BPP", "2.01.04.03", ["financiamento por arrendamento"]),
    "noncurrent_liab": ("BPP", "2.02", ["passivo nao circulante"]),
    "lt_debt_parent": ("BPP", "2.02.01", ["emprestimos e financiamentos"]),
    "lt_loans":       ("BPP", "2.02.01.01", ["emprestimos e financiamentos"]),
    "lt_debentures":  ("BPP", "2.02.01.02", ["debentures"]),
    "lt_leases":      ("BPP", "2.02.01.03", ["financiamento por arrendamento"]),
    "equity":         ("BPP", "2.03", ["patrimonio liquido"]),
    "revenue":        ("DRE", "3.01", ["receita de venda de bens e/ou servicos", "receita de venda"]),
    "gross_profit":   ("DRE", "3.03", ["resultado bruto"]),
    "ebit":           ("DRE", "3.05", ["resultado antes do resultado financeiro e dos tributos"]),
    "fin_result":     ("DRE", "3.06", ["resultado financeiro"]),
    "fin_income":     ("DRE", "3.06.01", ["receitas financeiras"]),
    "fin_expenses":   ("DRE", "3.06.02", ["despesas financeiras"]),
    "pretax_income":  ("DRE", "3.07", ["resultado antes dos tributos sobre o lucro"]),
    "net_income":     ("DRE", "3.11", ["lucro/prejuizo consolidado do periodo", "lucro/prejuizo do periodo",
                                       "lucro ou prejuizo"]),
    "ocf":            ("DFC", "6.01", ["caixa liquido atividades operacionais",
                                       "caixa liquido das atividades operacionais"]),
    "icf":            ("DFC", "6.02", ["caixa liquido atividades de investimento",
                                       "caixa liquido das atividades de investimento"]),
    "fcf_fin":        ("DFC", "6.03", ["caixa liquido atividades de financiamento",
                                       "caixa liquido das atividades de financiamento"]),
    "da_dva":         ("DVA", "7.04.01", ["depreciacao, amortizacao e exaustao"]),
}

DA_KEYWORDS = ("deprecia", "amortiza", "exaust")
# lines inside 6.01.01 that mention amortization but are NOT D&A of fixed/intangible assets
DA_EXCLUDE = ("custo de captacao", "custos de captacao", "custo de transacao", "custos de transacao",
              "desagio", "agio na", "premio", "juros", "emprestimo", "financiamento", "debenture",
              "baixa", "impairment", "perda", "provisao", "credito", "dividendo")

FINANCIAL_SECTORS = {norm(s) for s in [
    "Bancos", "Intermediação Financeira", "Seguradoras e Corretoras", "Arrendamento Mercantil",
    "Securitização de Recebíveis", "Crédito Imobiliário", "Bolsas de Valores/Mercadorias e Futuros",
    "Factoring", "Previdência", "Previdência Complementar", "Seguros", "Capitalização",
]}

SECTOR_GROUPS = {
    "Utilities - electric power": ["Energia Elétrica"],
    "Utilities - water & gas": ["Saneamento, Serv. Água e Gás"],
    "Oil, gas & petrochemicals": ["Petróleo e Gás", "Petroquímicos e Borracha", "Petroquímicos"],
    "Mining & metals": ["Extração Mineral", "Metalurgia e Siderurgia"],
    "Pulp & paper": ["Papel e Celulose", "Reflorestamento"],
    "Industrials & machinery": ["Máquinas, Equipamentos, Veículos e Peças", "Máqs., Equip., Veíc. e Peças",
                                "Outras Atividades Industriais", "Embalagens"],
    "Construction & real estate": ["Construção Civil, Mat. Constr. e Decoração",
                                   "Const. Civil, Mat. Const. e Decoração"],
    "Retail & wholesale": ["Comércio (Atacado e Varejo)", "Comércio Exterior"],
    "Consumer goods": ["Têxtil e Vestuário", "Brinquedos e Lazer", "Bebidas e Fumo",
                       "Farmacêutico e Higiene", "Gráficas e Editoras"],
    "Food & agribusiness": ["Alimentos", "Agricultura (Açúcar, Álcool e Cana)", "Pesca"],
    "Transport & logistics": ["Serviços Transporte e Logística"],
    "Telecom, media & tech": ["Telecomunicações", "Comunicação e Informática"],
    "Health & education": ["Serviços Médicos", "Serviços médicos", "Educação"],
}
_SECTOR_LOOKUP = {norm(v): k for k, vs in SECTOR_GROUPS.items() for v in vs}
HOLDING_PREFIX = "emp. adm. part. - "


def base_sector(setor_ativ) -> str:
    """Strip the holding-company prefix from a CVM sector label (normalized)."""
    s = norm(setor_ativ)
    if s.startswith(HOLDING_PREFIX):
        s = s[len(HOLDING_PREFIX):]
    return s


def sector_group(setor_ativ) -> str:
    return _SECTOR_LOOKUP.get(base_sector(setor_ativ), "Holdings & other")


def is_financial_sector(setor_ativ) -> bool:
    return base_sector(setor_ativ) in FINANCIAL_SECTORS


# sample thresholds (BRL thousands)
MIN_ASSETS = 50_000
IDENTITY_TOL = 0.01
STRESS_THRESHOLD = 1.5
MIN_LEVERAGE_REG = 0.05

MEMO_SECTORS = ["Utilities - electric power", "Retail & wholesale"]
MEMO_YEARS = list(range(2021, 2026))
MEMO_MIN_DEBT = 1_000_000  # BRL thousands = BRL 1 bn
