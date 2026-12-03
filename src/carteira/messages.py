"""All user-facing text (pt-BR) in one place. Edit strings here only."""

from __future__ import annotations

from decimal import Decimal

# --- Asset class labels -----------------------------------------------------
CLASS_LABELS = {
    "stock": "Ações",
    "fii": "FIIs",
    "fund": "Fundos",
    "fixed_income": "Renda Fixa",
}

# --- Table headers ----------------------------------------------------------
HDR_TICKER = "Ticker"
HDR_NAME = "Nome"
HDR_QUANTITY = "Qtde"
HDR_AVG_PRICE = "Preço médio"
HDR_VALUE = "Valor"
HDR_ISSUER = "Emissor"
HDR_RATE = "Taxa"
HDR_MATURITY = "Vencimento"
HDR_INVESTED = "Valor aplicado"

# --- show -------------------------------------------------------------------
SHOW_TITLE = "Carteira (valores a preço de custo)"
SHOW_CLASS_LINE = "{label}: {value} | atual {current}% | meta {target}%"
SHOW_NO_POSITIONS = "  (sem posições)"
SHOW_TOTAL = "Total: {total}"
SHOW_EMPTY = "Nenhuma posição cadastrada. Use o comando 'import' para carregar um CSV."
SHOW_TARGET_NOT_SET = "—"
SHOW_TARGETS_SUM_WARNING = (
    "Atenção: as metas somam {total}%, e não 100%. Ajuste com 'set-target'."
)

# --- import -----------------------------------------------------------------
IMPORT_DONE = "{count} linha(s) importada(s) de {path}."
IMPORT_ERRORS_HEADER = "{count} linha(s) inválida(s) ignorada(s):"
IMPORT_ERROR_LINE = "  linha {line}: {message}"
IMPORT_FILE_NOT_FOUND = "Arquivo não encontrado: {path}"
IMPORT_MISSING_COLUMNS = "Colunas obrigatórias ausentes no cabeçalho: {columns}"
IMPORT_EMPTY_FILE = "O arquivo está vazio ou sem cabeçalho."

# --- row validation errors --------------------------------------------------
ERR_INVALID_CLASS = "classe de ativo inválida '{value}' (use: {allowed})"
ERR_MISSING_FIELD = "campo obrigatório ausente: {field}"
ERR_INVALID_NUMBER = "valor numérico inválido em {field}: '{value}'"
ERR_NOT_POSITIVE = "{field} deve ser maior que zero"
ERR_NEGATIVE = "{field} não pode ser negativo"
ERR_INVALID_DATE = "data inválida em {field}: '{value}' (use AAAA-MM-DD)"
ERR_INVALID_INDEX = "indexador inválido '{value}' (use: {allowed})"
ERR_CLASS_CONFLICT = "o ativo '{key}' já está cadastrado com outra classe"
ERR_UNEXPECTED_COLUMNS = "número de colunas diferente do cabeçalho"

# --- targets ----------------------------------------------------------------
TARGET_SET = "Meta de {label} definida em {pct}%."
ERR_INVALID_PCT = "percentual inválido: '{value}'"
ERR_PCT_RANGE = "o percentual deve estar entre 0 e 100"
ERR_PCT_PRECISION = "use no máximo 2 casas decimais no percentual"
ERR_TARGETS_SUM_EXCEEDS = "as metas somariam {total}%, acima de 100%"
ERR_TARGETS_SUM_NOT_100 = "as metas devem somar 100% (soma atual: {total}%)"
ERR_UNKNOWN_CLASS_CLI = "classe desconhecida '{value}' (use: {allowed})"

# --- CLI --------------------------------------------------------------------
CLI_DESCRIPTION = "carteira — carteira de investimentos local"
CLI_HELP_DB = "caminho do banco SQLite (padrão: definido em config/carteira.json)"
CLI_HELP_IMPORT = "importa posições de um arquivo CSV"
CLI_HELP_IMPORT_FILE = "arquivo CSV a importar"
CLI_HELP_SHOW = "mostra posições por classe, com percentual atual e meta"
CLI_HELP_SET_TARGET = "define o percentual-alvo de uma classe de ativo"
CLI_HELP_CLASS = "classe de ativo ({allowed})"
CLI_HELP_PCT = "percentual-alvo (0 a 100)"
CLI_HELP_UPDATE = "atualiza preços, Tesouro Direto, taxas (Selic, CDI, IPCA) e dados da CVM"
CLI_HELP_ONLY = "executa apenas um coletor ({allowed})"
ERR_PREFIX = "Erro: {message}"

# --- update (collectors) ----------------------------------------------------
UPDATE_TITLE = "Atualização de dados de mercado"
UPDATE_LABELS = {
    "prices": "Preços",
    "distributions": "Proventos (dividendos, JCP, rendimentos)",
    "treasury": "Tesouro Direto",
    "rates": "Taxas (Selic, CDI, IPCA)",
    "universe": "Universo de mercado (cadastro CVM de FIIs e empresas)",
    "cvm": "CVM (FIIs e empresas)",
}
UNIVERSE_FILLED = "Preenchido a partir do cadastro da CVM (só campos vazios): {items}"
UNIVERSE_FILLED_ITEM = "{ticker} ({fields})"
UNIVERSE_SOURCE_FII = ("CVM, informe mensal de FII: {file} ({rows}). Ticker derivado do código ISIN. "
                       "Composição dos investimentos: informe de {mix}.")
UNIVERSE_SOURCE_STOCK = "CVM, formulário cadastral (FCA): {file} ({rows}; ticker em {ticker_rows})."
UNIVERSE_NO_MIX = "sem dados"
UNIVERSE_TITLE = "Universo de mercado (CVM)"
UNIVERSE_SUMMARY = ("{fiis} FIIs e {stocks} tickers de ações ({companies} empresas) no cadastro da CVM · "
                    "informes de FIIs até {fii_ref} · cadastro de empresas de {company_ref} · baixado em {fetched}")
UNIVERSE_AMBIGUOUS = ("{count} FII(s) ficaram sem ticker porque mais de um fundo informa o mesmo código ISIN; "
                      "eles não são sugeridos.")
UNIVERSE_EMPTY = ("O universo de mercado ainda não foi baixado. Rode 'carteira update --only universe' ou use "
                  "Dados → Atualizar.")
UNIVERSE_FII_TYPES = {"brick": "Tijolo", "paper": "Papel", "fof": "Fundo de fundos", "hybrid": "Híbrido",
                      "unknown": "sem dados"}
UNIVERSE_CLI_LINE = "{ticker:<8} {cls:<6} {name} · {group}{kind}"
UNIVERSE_CLI_KIND = " · {kind}"
UNIVERSE_CLI_MORE = "… mostrando os primeiros {limit}. Refine a busca."
CLI_HELP_UNIVERSE = "lista o universo de mercado (FIIs e ações do cadastro da CVM), com busca"
CLI_HELP_UNIVERSE_TEXT = "texto a procurar no ticker, nome ou setor"
CLI_HELP_UNIVERSE_CLASS = "só uma classe: stock ou fii"
# --- market ranking (candidate search, step 3) ----------------------------------------
RANK_CFG_BOOL = "config/candidates.toml: '{key}' deve ser true ou false"
RANK_CFG_LIST = "config/candidates.toml: '{key}' deve ser uma lista de textos, ex.: [\"A\", \"B\"]"
RANK_CFG_PUBLIC = "config/candidates.toml: público-alvo '{value}' desconhecido; use: {allowed}"
RANK_ANALYST_CFG = "{file} inválido: {detail}"
RANK_NO_STATEMENTS = ("As demonstrações (DFP/ITR) das empresas do universo ainda não foram baixadas. Rode "
                      "'carteira update --only universe' ou use Dados → Atualizar.")
RANK_NOTE_SOURCE = "CVM, informe mensal de FII {file} ({rows})"
RANK_NOTE_NAV = ("valor patrimonial da cota R$ {nav} = patrimônio líquido {worth} ÷ {shares} cotas em {month} "
                 "({source})")
RANK_NOTE_LEVERAGE = "passivo {liabilities} ÷ patrimônio líquido {worth} em {month} ({source})"
RANK_NOTE_DIVIDEND = ("dividendo por cota ESTIMADO = DY do mês informado à CVM × valor patrimonial da cota do mês "
                      "({source})")
RANK_NOTE_DY_ZERO = ("o fundo informa DY zero em todos os meses à CVM: tratado como não informado, não como "
                     "\"não pagou\" ({source})")
RANK_NOTE_NO_DATA = "sem dado utilizável"
RANK_NOTE_MISSING = {
    "vacancy_financial": "vacância só vem do relatório gerencial (PDF), que não existe para ativos do universo",
    "delinquency": "inadimplência só vem do relatório gerencial (PDF), que não existe para ativos do universo",
    "wale_years": "WALE só vem do relatório gerencial (PDF), que não existe para ativos do universo",
    "property_count": "número de imóveis só vem do relatório gerencial (PDF), que não existe para ativos do universo",
    "pvp": "sem preço: só os primeiros da lista curta têm cotação buscada",
    "dy_vs_cdi": "sem preço (ou sem 12 meses de dividendos, ou sem CDI): só a lista curta tem cotação buscada",
    "pe": "sem preço: só os primeiros da lista curta têm cotação buscada",
    "pb": "sem preço: só os primeiros da lista curta têm cotação buscada",
}
RANK_NOTE_SHARES_SOURCE = "CVM, composição do capital {type} de {ref}, arquivo {file} ({rows})"
RANK_SHARE_CLASSES = {"ordinary": "ON", "preferred": "PN"}
RANK_NOTE_CAP_PART = "{ticker} {price} em {date} (fonte {source}) × {shares} ações {cls}{estimated}"
RANK_NOTE_CAP_ESTIMATED = " (ESTIMADO: classe sem cotação própria, usado o preço da outra classe)"
RANK_NOTE_CAP = "valor de mercado {cap} = {parts}, sem ações em tesouraria ({source})"
RANK_NOTE_PE = "{cap} ÷ lucro líquido 12m {ni} ({source})"
RANK_NOTE_PE_LOSS = "lucro líquido 12m {ni} não positivo: P/L sem sentido ({source})"
RANK_NOTE_PB = "{cap} ÷ patrimônio líquido {equity} ({source})"
RANK_NOTE_NO_SHARES = "quantidade de ações não informada à CVM (composição do capital) até a última demonstração"
RANK_NOTE_NO_PRICE = "sem cotação recente das ações ON/PN da empresa"
RANK_STATUS = {"rated": "Pontuado", "not_rated": "Cobertura insuficiente", "no_criteria_set": "Tipo sem critérios",
               "pre_only": "Sem preço (fora da lista curta)",
               "no_price": "Sem cotação recente (pode não ser mais negociada)"}
RANK_STATUS_ICON = {"rated": "✓", "not_rated": "⚠", "no_criteria_set": "✗", "pre_only": "…", "no_price": "⚠"}
RANK_HOLDING = {"candidate": "já é candidato", "registered": "já cadastrado"}
RANK_EXCLUSIONS = {
    "registration": "registro na CVM não ativo",
    "issuer_status": "situação do emissor fora da lista (ex.: pré-operacional, recuperação judicial)",
    "unsupported_sector": "setor não avaliado pelo analista (bancos, seguradoras…)",
    "units_only": "só negociada como unit",
    "no_statements": "sem DFP/ITR",
    "old_statements": "última DFP/ITR antiga",
    "equity": "patrimônio líquido abaixo do mínimo ou negativo",
    "target_public": "público-alvo fora da lista",
    "exclusive": "fundo exclusivo",
    "fiagro": "FIAGRO",
    "no_report": "sem informe mensal",
    "old_report": "informe mensal antigo",
    "net_worth": "patrimônio abaixo do mínimo",
    "holders": "poucos cotistas",
}
RANK_TITLE = "Ranking do mercado: {class_name} (ranking #{run}, {date})"
RANK_SUMMARY = ("{ranked} ativo(s) passaram nos filtros; informe CVM mais recente: {reference}. "
                "Pesos e critérios do analista ({analyst}); cobertura mínima do universo: {coverage}.")
RANK_EXCLUDED = "Fora do ranking: {items}"
RANK_EXCLUDED_ITEM = "{count} {reason}"
RANK_PRICE_FAILURES = "Sem cotação para {count} ativo(s) da lista curta: {items}"
RANK_LIMITS = {
    "fii": ("Limitações: vacância, inadimplência e WALE só existem nos relatórios gerenciais (PDF), então a "
            "cobertura dos FIIs do universo é menor que a dos seus ativos; o dividendo por cota é estimado "
            "pelo DY informado à CVM. Nada aqui é recomendação: é uma lista para você examinar."),
    "stock": ("Limitações: bancos e seguradoras ficam de fora (o analista de ações não os avalia); o valor de mercado "
              "usa a última cotação de cada classe (ON/PN) × ações da composição do capital informada à CVM; não há "
              "dado de liquidez (volume negociado): confira antes de comprar. Nada aqui é recomendação: é uma lista "
              "para você examinar."),
}
RANK_CLI_LINE = "{pos:>3}. {ticker:<13} {score:>5}  cobertura {coverage:>4}  {status}{kind}{holding}"
RANK_CLI_KIND = " · {kind}"
RANK_CLI_HOLDING = " · {holding}"
RANK_CLI_CRITERION = "       {name}: {value} → nota {score} (peso {weight}) · {note}"
RANK_CLI_MORE = "… mais {count} ativo(s) fora da lista curta (sem cotação ou tipo sem critérios). Use --all para ver todos."
RANK_CLI_NONE = "Nenhum ranking calculado ainda. Rode 'carteira rank --class {asset_class}'."
RANK_RUNNING = "Calculando o ranking (cotação só para a lista curta de {count} ativo(s))…"
CLI_HELP_RANK = ("ranking do mercado: pontua os FIIs ou as ações do universo da CVM com os mesmos critérios do "
                 "analista")
CLI_HELP_RANK_CLASS = "classe: fii (padrão) ou stock (ações)"
CLI_HELP_RANK_NO_PRICES = "não busca cotações (sem internet): só a nota dos critérios que dispensam preço"
CLI_HELP_RANK_LAST = "só mostra o último ranking gravado, sem recalcular"
CLI_HELP_RANK_ALL = "mostra todos os ativos, inclusive os fora da lista curta"
CLI_HELP_RANK_DETAIL = "mostra os números e a fonte de cada critério"
UI_RANK_TITLE = "Ranking do mercado"
UI_RANK_CAPTION = ("FIIs e ações do cadastro da CVM pontuados com os mesmos critérios e pesos dos analistas "
                   "(config/analysts/). Filtros e tamanho da lista curta em config/candidates.toml. Renda fixa virá "
                   "depois.")
UI_RANK_CLASS = "Classe"
UI_RANK_RUN = "Calcular ranking"
UI_RANK_RUN_NO_PRICES = "Calcular sem cotações"
UI_RANK_RUN_HELP = ("Busca a cotação (Yahoo Finance) só da lista curta. 'Sem cotações' não usa a internet: P/VP e "
                    "DY (FIIs) ou P/L e P/VP (ações) ficam sem dado.")
UI_RANK_NONE = "Nenhum ranking calculado ainda."
UI_RANK_COL_POS = "#"
UI_RANK_COL_TICKER = "Ticker"
UI_RANK_COL_NAME = "Nome"
UI_RANK_COL_KIND = "Tipo"
UI_RANK_COL_SCORE = "Nota"
UI_RANK_COL_PRE = "Nota sem preço"
UI_RANK_COL_COVERAGE = "Cobertura"
UI_RANK_COL_STATUS = "Situação"
UI_RANK_COL_PRICE = "Cotação"
UI_RANK_COL_WORTH = "Patrimônio"
UI_RANK_COL_EQUITY = "Patrimônio líquido"
UI_RANK_COL_SECTOR = "Setor"
UI_RANK_COL_MARKET_CAP = "Valor de mercado"
UI_RANK_COL_HOLDING = "Na carteira"
UI_RANK_STATUS = "{icon} {label}"
UI_RANK_SHOW_ALL = "Mostrar também os fora da lista curta"
UI_RANK_DETAIL = "Ver números e fontes de"
UI_RANK_COL_CRITERION = "Critério"
UI_RANK_COL_VALUE = "Valor"
UI_RANK_COL_CSCORE = "Nota"
UI_RANK_COL_WEIGHT = "Peso"
UI_RANK_COL_SOURCE = "Números e fonte"
UI_RANK_STALE = " (desatualizado)"
UNIVERSE_FIELD_LABELS = {"cnpj": "CNPJ", "cvm_code": "código CVM", "sector": "setor"}
UPDATE_OK_LINE = "  {label}: {added} registro(s) novo(s)"
UPDATE_FAIL_LINE = "  {label}: {added} registro(s) novo(s), com falhas:"
UPDATE_FAIL_DETAIL = "    - {detail}"
UPDATE_SUMMARY_OK = "Tudo atualizado."
UPDATE_SUMMARY_FAIL = "Concluído com {count} falha(s). Os demais coletores foram executados."
UPDATE_WARN_LINE = "    ! {detail}"
UPDATE_NETWORK_ERROR = "falha de rede ({detail})"
UPDATE_BAD_PAYLOAD = "resposta inesperada da fonte ({detail})"
UPDATE_MISSING_COLUMNS = "colunas ausentes no arquivo da fonte: {columns}"
UPDATE_NO_PRICE_DATA = "nenhum preço retornado (ticker inexistente ou sem negociação)"
UPDATE_UNEXPECTED_ERROR = "erro inesperado ({detail})"

# --- CVM / set-id / status --------------------------------------------------
CVM_WARN_MISSING_ID = "{ticker}: sem CNPJ/código CVM; use 'set-id' (dados da CVM não coletados)"
CVM_WARN_NO_DATA = "{ticker}: nenhum dado encontrado na CVM para o identificador cadastrado"
CLI_HELP_SET_ID = "define o CNPJ e/ou o código CVM de um ativo"
CLI_HELP_TICKER = "ticker do ativo"
CLI_HELP_CNPJ = "CNPJ (com ou sem pontuação)"
CLI_HELP_CVM_CODE = "código CVM da companhia aberta"
CLI_HELP_STATUS = "mostra a data dos últimos dados de preço e CVM de cada ativo"
SET_ID_DONE = "Identificadores de {ticker} atualizados."
SET_ID_NOTHING = "Informe --cnpj e/ou --cvm-code."
ERR_UNKNOWN_TICKER = "ativo '{ticker}' não encontrado"
ERR_INVALID_CNPJ = "CNPJ inválido: '{value}' (são 14 dígitos)"
ERR_INVALID_CVM_CODE = "código CVM inválido: '{value}'"
STATUS_TITLE = "Situação dos dados (limites: preço {price_days} dias, CVM {cvm_days} dias)"
STATUS_EMPTY = "Nenhum ativo cadastrado."
HDR_LAST_PRICE = "Último preço"
HDR_LAST_CVM = "Último relatório CVM"
STATUS_NO_DATA = "sem dados"
STATUS_NOT_APPLICABLE = "—"
STATUS_STALE = "desatualizado"
STATUS_SUMMARY_STALE = "{count} ativo(s) com dados desatualizados. Rode 'update'."
STATUS_SUMMARY_OK = "Dados em dia."

# --- inbox / watch / documents -----------------------------------------------
CLI_HELP_INBOX = "processa uma vez os PDFs da pasta data/inbox"
CLI_HELP_WATCH = "monitora a pasta data/inbox periodicamente (Ctrl+C para parar)"
CLI_HELP_DOCUMENTS = "lista os documentos recebidos, com status e ativo"
CLI_HELP_STATUS_FILTER = "filtra por status ({allowed})"
INBOX_REASON_ENCRYPTED = "PDF protegido por senha"
INBOX_REASON_NO_PAGES = "PDF sem páginas"
INBOX_REASON_UNREADABLE = "PDF corrompido ou ilegível ({detail})"
INBOX_REASON_NO_TEXT = "PDF sem texto extraível nas primeiras páginas (talvez digitalizado)"
INBOX_REASON_NO_MATCH = "nenhum ativo cadastrado foi identificado (ticker ou CNPJ)"
INBOX_REASON_MULTIPLE = "mais de um ativo identificado: {tickers}"
INBOX_EMPTY = "Nenhum PDF na caixa de entrada."
INBOX_SUMMARY = ("{total} arquivo(s) processado(s): {identified} identificado(s), "
                 "{needs_review} para revisão, {duplicates} duplicado(s).")
INBOX_SKIPPED = "  Não foi possível mover (em uso?), tentará novamente: {name}"
WATCH_START = "Monitorando {path} a cada {seconds}s. Ctrl+C para parar."
WATCH_STOP = "Monitoramento encerrado."
DOCS_EMPTY = "Nenhum documento."
HDR_ID = "Id"
HDR_FILE = "Arquivo"
HDR_ASSET = "Ativo"
HDR_STATUS = "Status"
HDR_REFERENCE = "Referência"
HDR_REASON = "Motivo"
DOC_STATUS_LABELS = {
    "pending_extraction": "pendente de extração",
    "needs_review": "revisão necessária",
    "duplicate": "duplicado",
    "extracted": "extraído",
    "extraction_failed": "falha na extração",
}

# --- extract / indicators ----------------------------------------------------
CLI_HELP_EXTRACT = "extrai indicadores dos documentos pendentes de extração"
CLI_HELP_INDICATORS = "mostra os indicadores mais recentes de um ativo, com a página de origem"
EXTRACT_REASON_NO_EXTRACTOR = "nenhum extrator cadastrado para este gestor/ativo"
EXTRACT_REASON_LAYOUT = "layout do PDF não reconhecido pelo extrator '{extractor}'"
EXTRACT_NONE = "Nenhum documento pendente de extração."
EXTRACT_SUMMARY = "{total} documento(s) processado(s): {extracted} extraído(s), {failed} com falha."
EXTRACT_FAIL_LINE = "  {name}: {reason}"
INDICATORS_NONE = "Nenhum indicador extraído para {ticker}. Rode 'extract'."
INDICATORS_TITLE = "Indicadores de {ticker} (referência {reference})"
HDR_INDICATOR = "Indicador"
HDR_VALUE_COL = "Valor"
HDR_PAGE = "Página"
HDR_SNIPPET = "Trecho de origem"
INDICATOR_NOT_FOUND = "não encontrado"
INDICATOR_LABELS = {
    "vacancy_financial": "Vacância financeira",
    "vacancy_physical": "Vacância física",
    "delinquency": "Inadimplência",
    "dividend_per_share": "Dividendo por cota",
    "nav_per_share": "Valor patrimonial por cota",
    "property_count": "Número de imóveis",
    "leverage": "Alavancagem",
    "wale_years": "Prazo médio remanescente (WAULT)",
}


# --- Formatting helpers -----------------------------------------------------
def format_brl(cents: int) -> str:
    """Format integer cents as 'R$ 1.234,56'."""
    sign = "-" if cents < 0 else ""
    reais, rest = divmod(abs(cents), 100)
    return f"{sign}R$ {reais:,}".replace(",", ".") + f",{rest:02d}"


def format_decimal(value: Decimal | float | int, places: int = 2) -> str:
    """Format a number with a decimal comma and thousands dots."""
    text = f"{Decimal(str(value)):,.{places}f}"
    return text.replace(",", "\0").replace(".", ",").replace("\0", ".")


def format_indicator(value: float | None, unit: str | None) -> str:
    """Indicator value with its unit; None -> 'não encontrado'."""
    if value is None:
        return INDICATOR_NOT_FOUND
    if unit == "BRL":
        return f"R$ {format_decimal(value)}"
    if unit == "%":
        return f"{format_decimal(value)}%"
    if unit == "years":
        return f"{format_decimal(value)} anos"
    return format_decimal(value, 0) if float(value).is_integer() else format_decimal(value)


def format_quantity(value: float) -> str:
    """Quantities show up to 6 decimals, without trailing zeros."""
    text = f"{Decimal(str(value)):f}"
    whole, _, frac = text.partition(".")
    whole = f"{int(whole):,}".replace(",", ".")
    frac = frac.rstrip("0")
    return f"{whole},{frac}" if frac else whole


# --- validation / review -------------------------------------------------------
CLI_HELP_VALIDATE = "valida os indicadores pendentes (faixas, obrigatórios, saltos, consistência, CVM)"
CLI_HELP_REVIEW = "lista indicadores que precisam de revisão; use approve, reject ou set"
CLI_HELP_REVIEW_ACTION = "ação: approve <id>, reject <id> ou set <id> <valor>"
VALIDATION_STATUS_LABELS = {
    "pending": "pendente",
    "valid": "válido",
    "needs_review": "em revisão",
    "approved": "aprovado",
    "rejected": "rejeitado",
}
HDR_VALIDATION = "Validação"
HDR_ISSUE = "Problema"
VALIDATE_NONE = "Nenhum indicador pendente de validação."
VALIDATE_SUMMARY = ("{total} indicador(es) validado(s): {valid} válido(s), "
                    "{needs_review} em revisão ({issues} problema(s)).")
VALIDATE_HINT = "Use 'carteira review' para revisar."
VAL_OPEN = "sem limite"
VAL_RANGE = "valor {value} fora da faixa plausível ({min} a {max})"
VAL_REQUIRED = "indicador obrigatório ausente: {name}"
VAL_JUMP = "variação de {change}% vs. mês anterior ({previous} -> {value}; limite {limit}%)"
VAL_MISSING_SOURCE = "página ou trecho de origem ausente"
VAL_MONTH_MISMATCH = "mês de referência do indicador ({indicator}) difere do documento ({document})"
VAL_DUPLICATE = "valor {value} difere de outro(s) valor(es) extraído(s) para o mesmo mês: {others}"
VAL_CROSS = "valor {value} difere do dado da CVM ({cvm}) em {diff}% (tolerância {tol}%)"
REVIEW_NONE = "Nenhum indicador em revisão."
REVIEW_TITLE = "{count} indicador(es) em revisão:"
REVIEW_ITEM = "[{id}] {ticker} {reference} - {name}: {value}"
REVIEW_ITEM_ISSUE = "    problema: {issue}"
REVIEW_ITEM_SOURCE = "    origem: página {page} - {snippet}"
REVIEW_HINT = "Use 'review approve <id>', 'review reject <id>' ou 'review set <id> <valor>'."
REVIEW_NOT_FOUND = "Indicador {id} não encontrado."
REVIEW_NO_VALUE = "O indicador {id} não tem valor; use 'review set {id} <valor>' ou 'review reject {id}'."
REVIEW_INVALID_VALUE = "Valor inválido: '{value}'."
REVIEW_USAGE = "Uso: review [approve <id> | reject <id> | set <id> <valor>]."
REVIEW_APPROVED = "Indicador {id} aprovado."
REVIEW_REJECTED = "Indicador {id} rejeitado."
REVIEW_SET = "Indicador {id} corrigido para {value} e aprovado (valor extraído original: {original})."


# --- Analysis (scores, alerts, analyze / explain) ----------------------------
CLI_HELP_ANALYZE = "pontua ações, FIIs e renda fixa (ou um ativo) com as regras locais e mostra um ranking por classe"
CLI_HELP_ANALYZE_TICKER = "ticker, nome ou id de um único ativo (padrão: todos)"
CLI_HELP_EXPLAIN = "mostra cada critério, valor, nota, peso, fonte e alertas da última análise"
CLI_HELP_EXPLAIN_TICKER = "ticker, nome ou id do ativo"
ANALYSIS_CONFIG_ERROR = "Configuração do analista inválida: {detail}"
ANALYZE_NONE = "Nenhum ativo encontrado para analisar."
ANALYZE_CLASS_NAMES = {"stock": "Ações", "fii": "FIIs", "fixed_income": "Renda fixa"}
ANALYZE_TITLE = "Ranking de {class_name} (análise #{run}, {count} ativo(s))"
ANALYZE_CLASS_EMPTY = "{class_name}: nenhum ativo cadastrado."
ANALYZE_FUNDS_TITLE = "Fundos ({count} ativo(s))"
NOT_RATED_UNSUPPORTED_CLASS = "não avaliado: tipo ainda não suportado"
NOT_RATED_UNSUPPORTED_SECTOR = "não avaliado: setor ainda não suportado"
ANALYZE_PLACEHOLDER = ("Aviso: pesos e limiares são provisórios e ainda não foram calibrados por backtest.")
HDR_RANK = "#"
HDR_SECTOR = "Setor"
HDR_SCORE = "Nota"
HDR_COVERAGE = "Cobertura"
HDR_STATUS = "Situação"
HDR_ALERTS = "Alertas"
HDR_CRITERION = "Critério"
HDR_SCORE_CRIT = "Nota"
HDR_WEIGHT = "Peso"
HDR_SOURCE = "Fonte"
SCORE_STATUS_LABELS = {
    "rated": "avaliado",
    "not_rated": "sem nota (dados insuficientes)",
    "no_criteria_set": "sem critérios para o setor",
}
REASON_LABELS = {"unsupported_sector": NOT_RATED_UNSUPPORTED_SECTOR}
EXPLAIN_NONE = "Nenhuma análise encontrada para {ticker}. Rode 'analyze {ticker}'."
EXPLAIN_TITLE = "{ticker} - análise #{run} de {run_at} (critérios: {criteria_set}, config {config_hash})"
EXPLAIN_TOTAL = "Nota: {score} | Cobertura: {coverage} | Situação: {status}"
EXPLAIN_NO_SET = "O setor '{sector}' não tem conjunto de critérios na configuração do analista."
EXPLAIN_ALERTS_TITLE = "Alertas:"
EXPLAIN_NO_ALERTS = "Alertas: nenhum"
EXPLAIN_NO_DATA = "sem dado válido"
EXPLAIN_STALE = "desatualizado"
EXPLAIN_SOURCE_DOC = "{document}, p. {page}"
EXPLAIN_SOURCE_DOC_NO_PAGE = "{document}"
NO_ALERTS_SHORT = "-"
CRITERION_LABELS = {
    **INDICATOR_LABELS,
    "pvp": "P/VP (preço ÷ valor patrimonial)",
    "dy_vs_cdi": "Dividend yield 12m ÷ CDI 12m",
    "dividend_trend": "Tendência do dividendo (% ao mês)",
    "roe": "ROE 12m (%)",
    "net_margin": "Margem líquida 12m (%)",
    "revenue_growth": "Crescimento da receita 12m (%)",
    "earnings_growth": "Crescimento do lucro 12m (%)",
    "net_debt_ebit": "Dívida líquida / EBIT 12m (x)",
    "earnings_consistency": "Trimestres com lucro positivo (%)",
    "pe": "P/L (preço ÷ lucro por ação)",
    "pb": "P/VP da ação (preço ÷ patrimônio por ação)",
    "benchmark_spread": "Taxa contra a referência (p.p.)",
    "rate_percentile": "Percentil histórico da taxa (0-100)",
    "liquidity": "Liquidez",
    "maturity_fit": "Distância da faixa de prazo preferida (anos)",
    "credit_rating": "Rating de crédito (escala numérica)",
    "fgc": "Coberto pelo FGC (1 = sim)",
}
YES = "sim"
NO = "não"
LIQUIDITY_LABELS = {"daily": "diária", "at_maturity": "no vencimento"}
NOTE_STMT_SOURCE = "CVM {type} de {ref}, arquivo {file}"
NOTE_ROE = "lucro líquido 12m {ni} ÷ patrimônio líquido {equity} ({source})"
NOTE_MARGIN = "lucro líquido 12m {ni} ÷ receita 12m {revenue} ({source})"
NOTE_GROWTH = "12m até {end}: {now}; 12m até {end_before}: {before} ({source})"
NOTE_LEVERAGE = ("dívida líquida {net_debt} (dívida bruta {gross} - caixa {cash}) ÷ EBIT 12m {ebit}; "
                 "EBITDA indisponível na CVM ({source})")
NOTE_CONSISTENCY = "{positive} de {total} trimestres com lucro líquido positivo até {end} ({source})"
NOTE_NO_SHARES = "quantidade de ações indisponível nos dados da CVM carregados: critério ignorado"
NOTE_MATURITY = "vencimento {date} (em {years} anos); faixa preferida de {lo} a {hi} anos"
NOTE_MANUAL = "informado manualmente na posição de {asof}"
NOTE_LIQUIDITY = "liquidez {value}; {manual}"
NOTE_FGC = "coberto pelo FGC: {value}; {manual}"
NOTE_RATING = "rating {value}; {manual}"
NOTE_SPREAD_CDI = "{rate}% do CDI contra a referência configurada de {ref}% do CDI"
NOTE_BOND = "{bond} venc. {maturity}, taxa de compra {rate}% em {date} (tabela treasury_bonds)"
NOTE_SPREAD_TREASURY = "taxa da posição {rate}% contra {bond}"
NOTE_PERCENTILE = ("taxa {rate}% contra {count} cotações de {bond} desde {since}: "
                   "percentil {pct} (tabela treasury_bonds)")
NOTE_INDICATOR = "{label} {value} (indicador #{id}, ref. {reference})"
NOTE_PRICE = "preço {price} em {date} (fonte {source})"
NOTE_PVP = "{price} ÷ {nav}"
NOTE_TREND = "inclinação de {count} dividendos mensais ({first} a {last}); {reference}"
NOTE_DY = ("dividendos {first} a {last} somam R$ {total}; {price}; DY 12m {dy}%; CDI 12m {cdi}%; "
           "{reference}")
NOTE_DY_CVM = ("meses {months} pelo informe mensal da CVM (dividendo estimado: rendimento do mês × "
               "valor patrimonial por cota)")
ALERT_TEXTS = {
    "dividend_falling": "dividendo em queda há {months} meses seguidos",
    "vacancy_rising": "vacância financeira em alta há {months} meses seguidos",
    "delinquency_high": "inadimplência de {value}% acima do limite de {limit}%",
    "pvp_high": "P/VP de {value} acima do teto de {limit}",
    "stale_data": "desatualizado: {items}",
    "issuer_concentration": "exposição de {exposure} ao emissor {issuer} acima do limite de {limit}",
    "maturity_soon": "vence em {days} dias: decidir a reaplicação",
    "rate_below_benchmark": "taxa {spread} p.p. abaixo da referência",
}
ALERT_SHORT = {
    "dividend_falling": "dividendo caindo",
    "vacancy_rising": "vacância subindo",
    "delinquency_high": "inadimplência alta",
    "pvp_high": "P/VP alto",
    "stale_data": "desatualizado",
    "issuer_concentration": "emissor concentrado",
    "maturity_soon": "vence em breve",
    "rate_below_benchmark": "taxa abaixo da referência",
}


def format_need(code: str, params: dict) -> str:
    """Text of a candidate-needs signal, with its numbers."""
    p = dict(params)
    for key in ("gap",):
        if key in p:
            p[key] = format_decimal(p[key], 1)
    for key in ("current", "target", "pct", "max"):
        if key in p:
            p[key] = format_pct(p[key])
    if "kind" in p:
        p["kind"] = NEEDS_GROUP_KINDS[p["kind"]]
    if code == "few_eligible" and p["count"] == 0:
        code = "few_eligible_none"
    return NEEDS_SIGNALS[code].format(**p)


def format_need_look_for(code: str, params: dict, asset_class: str) -> str:
    kind = NEEDS_GROUP_KINDS.get(params.get("kind", ""), "")
    if code == "group_concentration" and asset_class == "fixed_income":
        code = "group_concentration_fi"
    return NEEDS_LOOK_FOR[code].format(class_name=CLASS_LABELS[asset_class], kind_lower=kind.lower(),
                                       **{k: v for k, v in params.items() if k != "kind"})


def format_need_source(code: str, run_id: int | None, run_at: str | None, min_gap, min_score,
                       min_coverage) -> str:
    run = NEEDS_RUN.format(id=run_id, date=format_date(run_at)) if run_id else NEEDS_NO_RUN
    return NEEDS_SOURCES[code].format(run=run, min_gap=format_decimal(min_gap, 1),
                                      min_score=format_decimal(min_score, 1),
                                      min_coverage=format_pct(Decimal(str(min_coverage)) * 100, 0))


def format_need_group(kind: str, name: str | None) -> str:
    return name if name is not None else NEEDS_GROUP_UNKNOWN[kind]


def format_alert(code: str, params: dict) -> str:
    fmt = {k: (format_decimal(v) if isinstance(v, float) else v) for k, v in params.items()}
    if code == "issuer_concentration":
        fmt["exposure"], fmt["limit"] = format_brl(params["exposure"]), format_brl(params["limit"])
    if code == "rate_below_benchmark":
        fmt["spread"] = format_decimal(abs(params["spread"]))
    return ALERT_TEXTS[code].format(**fmt)


# --- Fixed income manual fields (set-fi) --------------------------------------
CLI_HELP_SET_FI = "informa rating, cobertura do FGC e liquidez de um ativo de renda fixa"
CLI_HELP_SET_FI_ASSET = "nome ou id do ativo de renda fixa"
CLI_HELP_RATING = "rating de crédito (ex.: AAA, AA+)"
CLI_HELP_FGC = "coberto pelo FGC: sim ou nao"
CLI_HELP_LIQUIDITY = "liquidez: daily (diária) ou at_maturity (no vencimento)"
SET_FI_NOT_FOUND = "Ativo de renda fixa '{key}' não encontrado."
SET_FI_NOTHING = "Nada a alterar: informe --rating, --fgc e/ou --liquidity."
SET_FI_BAD_FGC = "Valor inválido para --fgc: use sim ou nao."
SET_FI_NO_POSITION = "O ativo '{key}' não tem posição importada."
SET_FI_DONE = "Campos de renda fixa de '{name}' atualizados."


# --- Contribution allocation (candidate / aporte) ---------------------------
CLI_HELP_CANDIDATE = ("marca ou desmarca um ativo como candidato a novos aportes, ou mostra onde faltam "
                      "candidatos (needs)")
CLI_HELP_CANDIDATE_ACTION = "add (marcar), remove (desmarcar) ou needs (onde faltam candidatos)"
CLI_HELP_CANDIDATE_TICKER = "ticker (ou nome, na renda fixa) do ativo; não usado em needs"
CANDIDATE_TICKER_REQUIRED = "informe o ticker (ou nome) do ativo"
CLI_HELP_CANDIDATE_CLASS = "classe, para cadastrar um ativo ainda desconhecido: {allowed}"
CLI_HELP_CANDIDATE_NAME = "nome, para cadastrar um ativo ainda desconhecido"
CLI_HELP_CANDIDATE_SECTOR = "setor, para cadastrar um ativo ainda desconhecido"
CLI_HELP_APORTE = "recomenda como dividir um novo aporte (só recomenda; não faz ordens nem vendas)"
CLI_HELP_APORTE_VALUE = "valor do aporte no formato brasileiro (ex.: 1.500,00)"
CLI_HELP_APORTE_EXPLAIN = "mostra as lacunas por classe e por que cada ativo entrou ou ficou de fora"

CANDIDATE_ADDED = "'{label}' marcado como candidato."
CANDIDATE_REMOVED = "'{label}' não é mais candidato."
CANDIDATE_CREATED = "'{label}' cadastrado ({class_name}) e marcado como candidato."
CANDIDATE_UNKNOWN = ("Ativo '{key}' não encontrado. Para cadastrar um ativo novo informe "
                     "--class (e, se quiser, --name e --sector).")
CANDIDATE_CREATED_FROM_UNIVERSE = ("{label} cadastrado como candidato ({class_name}: {name}). Classe, nome, CNPJ e "
                                   "setor vieram da CVM (FIIs: setor = tipo calculado pelo que o fundo tem "
                                   "investido).")
CANDIDATE_CLASS_MISMATCH = "{key} está no cadastro da CVM como {found}, não como {given}. Deixe a classe em branco."
CANDIDATE_REMOVE_UNKNOWN = "Ativo '{key}' não encontrado."
CANDIDATE_HAS_POSITION = " (ele continua na lista por ter posição)"

# Candidate needs (where the portfolio needs new candidates; config/candidates.toml)
NEEDS_CFG_INVALID = "config/candidates.toml: texto TOML inválido ({detail})"
NEEDS_CFG_UNKNOWN = "config/candidates.toml: chave desconhecida '{key}'"
NEEDS_CFG_MISSING = "config/candidates.toml: falta a chave '{key}'"
NEEDS_CFG_RANGE = "config/candidates.toml: '{key}' deve ser um número entre {low} e {high}"
NEEDS_CFG_NOT_FOUND = "arquivo de configuração não encontrado: {path}"
NEEDS_TITLE = "Onde faltam candidatos"
NEEDS_INTRO = ("Compara a carteira com as metas e com os ativos que podem receber aporte (com posição ou "
               "candidatos). Só usa as suas posições, as metas e a última análise: nada de notícias ou opiniões.")
NEEDS_EMPTY = "Nenhuma meta definida para ações, FIIs ou renda fixa. Defina as metas para ver o diagnóstico."
NEEDS_LEVELS = {
    "need": "⛔ precisa de candidatos",
    "attention": "⚠ atenção",
    "ok": "✓ sem necessidade agora",
}
NEEDS_CLASS_HEADER = "{class_name} · {level}"
NEEDS_CLASS_SUMMARY = ("Hoje {current} da carteira · meta {target} · {positions} posição(ões) · "
                       "{eligible} ativo(s) elegível(is) para aporte")
NEEDS_ELIGIBLE_LIST = "Elegíveis: {labels}"
NEEDS_ELIGIBLE_NONE = "Elegíveis: nenhum"
NEEDS_SIGNALS = {
    "few_eligible": "Só {count} ativo(s) pode(m) receber aporte nesta classe; o mínimo desejado é {min}.",
    "few_eligible_none": "Nenhum ativo pode receber aporte nesta classe; o mínimo desejado é {min}.",
    "below_target": "Está {gap} p.p. abaixo da meta ({current} hoje × {target} de meta).",
    "asset_concentration": "{label} sozinho é {pct} da classe (limite: {max}).",
    "group_concentration": "{kind} {group} é {pct} da classe (limite: {max}).",
}
NEEDS_GROUP_KINDS = {"sector": "Setor", "issuer": "Emissor", "index": "Indexador"}
NEEDS_GROUP_UNKNOWN = {"sector": "sem setor informado", "issuer": "sem emissor informado",
                       "index": "sem indexador informado"}
NEEDS_LOOK_FOR = {
    "few_eligible": "Procure mais {missing} ativo(s) de {class_name} com nota e cobertura acima do mínimo.",
    "below_target": "Os próximos aportes vão priorizar {class_name}: vale ter boas opções nesta classe.",
    "asset_concentration": "Um ou mais ativos de {class_name} para diluir {label}.",
    "group_concentration": "{class_name} de {kind_lower} diferente de {group}.",
    "group_concentration_fi": "Títulos de {kind_lower} diferente de {group}.",
}
NEEDS_SOURCES = {
    "few_eligible": ("Elegibilidade: {run} e regras de config/allocation.toml [eligibility] (nota mínima {min_score}, "
                     "cobertura mínima {min_coverage}). Mínimo desejado: config/candidates.toml."),
    "below_target": ("Posições do último CSV importado, valorizadas pela última cotação (renda fixa a valor "
                     "aplicado). Meta: página Carteira → Metas. Mínimo para alertar: {min_gap} p.p. "
                     "(config/candidates.toml)."),
    "asset_concentration": ("Posições valorizadas pela última cotação (renda fixa a valor aplicado). Limite: "
                            "config/candidates.toml."),
    "group_concentration": ("Setor do cadastro do ativo; emissor e indexador do CSV da carteira. Valores pela "
                            "última cotação (renda fixa a valor aplicado). Limite: config/candidates.toml."),
}
NEEDS_RUN = "análise #{id} de {date}"
NEEDS_NO_RUN = "nenhuma análise executada ainda (sem análise, nenhum ativo é elegível)"
NEEDS_LOOK_FOR_TITLE = "O que procurar"
NEEDS_SOURCE_LABEL = "Fonte: {text}"
NEEDS_NOTHING = "Nada a procurar agora nesta classe."
NEEDS_GROUPS_TITLE = "Composição da classe"
NEEDS_CLI_LINE = "  • {text}"
NEEDS_CLI_LOOK = "    → {text}"
NEEDS_CLI_SOURCE = "    Fonte: {text}"

ALLOC_BAD_VALUE = "valor inválido: '{value}' (use o formato brasileiro, ex.: 1.500,00)"
ALLOC_VALUE_NOT_POSITIVE = "o aporte deve ser maior que zero"
ALLOC_CFG_NOT_FOUND = "arquivo de configuração do aporte não encontrado: {path}"
ALLOC_CFG_INVALID = "configuração do aporte inválida: {detail}"
ALLOC_CFG_MISSING = "configuração do aporte: falta a chave '{key}'"
ALLOC_CFG_UNKNOWN = "configuração do aporte: chave desconhecida '{key}'"
ALLOC_CFG_RANGE = "configuração do aporte: '{key}' deve ser um número entre {low} e {high}"
ALLOC_CFG_ALERTS = "configuração do aporte: blocking_alerts deve usar apenas estes códigos: {valid}"
ALLOC_CFG_FALLBACK = "configuração do aporte: fallback.mode deve ser um de: {valid}"

APORTE_STALE_WARNING = ("!!! ATENÇÃO: {share}% dos ativos ({count} de {total}) estão com dados "
                        "desatualizados (limite: {limit}%). Atualize os dados antes de decidir. !!!")
APORTE_STALE_ITEM = "    desatualizado: {label}"
APORTE_TITLE = "Aporte de {contribution} (carteira atual {portfolio}; após o aporte {after})"
APORTE_NO_ASSETS = "Nenhum ativo com posição ou marcado como candidato: nada a recomendar."
APORTE_CLASS_TITLE = "Orçamento por classe"
APORTE_LINES_TITLE = "Compras recomendadas (só recomendação; nenhuma ordem é enviada)"
APORTE_NO_LINES = "  (nenhuma compra recomendada)"
APORTE_RESERVE_TITLE = "Reserva"
APORTE_LEFTOVER_TITLE = "Sobra"
APORTE_TOTAL = "Total recomendado em compras: {bought} | reserva: {reserve} | sobra: {leftover} | aporte: {contribution}"
APORTE_SAVED = "Recomendação #{id} gravada no histórico."
APORTE_CLASS_VALUE_NOTE = "valor para a classe"
APORTE_APPROX = "(*) valor aproximado: renda fixa a valor aplicado ou ativo sem cotação (preço de custo)"

HDR_CLASS = "Classe"
HDR_TARGET = "Meta"
HDR_CURRENT = "Atual"
HDR_BUDGET = "Orçamento"
HDR_TARGET_AFTER = "Meta após aporte"
HDR_GAP = "Lacuna"
HDR_UNITS = "Qtde"
HDR_AMOUNT = "Valor"
HDR_REASON = "Motivo"
HDR_DECISION = "Decisão"
HDR_ASSET = "Ativo"
HDR_POSITION = "Posição"

BASIS_LABELS = {
    "gap": "proporcional à lacuna",
    "target": "sem lacuna: proporcional à meta",
    "none": "sem orçamento",
}
EXPLAIN_CLASS_TITLE = "Lacunas por classe (valores após o aporte)"
EXPLAIN_CLASS_MOVED = "  {class_name}: orçamento de {amount} redistribuído para outras classes (sem ativo elegível)"
EXPLAIN_ASSETS_TITLE = "Elegibilidade dos ativos"
EXPLAIN_INCLUDED = "incluído"
EXPLAIN_EXCLUDED = "excluído"
EXPLAIN_WITH_POSITION = "sim"
EXPLAIN_WITHOUT_POSITION = "candidato"
EXPLAIN_ELIGIBLE_OK = "nota {score}, cobertura {coverage}%, sem alerta bloqueante"
EXCLUSION_TEXTS = {
    "class_unsupported": "classe sem analista (fundos não são avaliados)",
    "no_analysis": "sem análise: rode 'carteira analyze'",
    "not_rated": "sem nota (não avaliado)",
    "score_below": "nota {score} abaixo do mínimo de {min}",
    "coverage_below": "cobertura {coverage}% abaixo do mínimo de {min}%",
    "blocking_alert": "alerta bloqueante: {alert}",
    "no_price": "sem cotação na tabela prices",
}

RESERVE_TEXTS = {
    "no_eligible_asset": "{class_name}: {amount} mantidos em reserva — nenhum ativo elegível na classe "
                         "(não foi forçada uma escolha fraca)",
    "no_targets": "{amount} mantidos em reserva — não há metas de alocação definidas (use set-target)",
}
LEFTOVER_TEXT = "{class_name}: {amount} (sobra: não cabe em unidades inteiras, no valor mínimo da ordem ou nos limites por ativo)"

LINE_REASON = ("nota {score}, cobertura {coverage}%, {weight}% do orçamento da classe; "
               "{price}; análise #{run}")
LINE_REASON_FIXED = "melhor nota elegível da classe: nota {score}, cobertura {coverage}%; análise #{run}"
LINE_PRICE = "cotação {price} em {date} (tabela prices)"
LINE_CAP = {"asset": "limitado pelo teto por ativo", "class": "limitado pelo teto por ativo na classe"}
LINE_CARRY = "inclui {units} un. da sobra repassada"


def format_pct(value: Decimal | float | int, places: int = 1) -> str:
    """'12,5%'."""
    return f"{format_decimal(value, places)}%"


def format_date(iso: str | None) -> str:
    """'2026-12-02' (or a longer ISO timestamp) -> '02/12/2026'."""
    if not iso:
        return "—"
    parts = iso[:10].split("-")
    return f"{parts[2]}/{parts[1]}/{parts[0]}" if len(parts) == 3 else iso


def format_line_reason(kind: str, r: dict) -> str:
    """Short reason of a recommended line (r = first stored reason)."""
    score, coverage = format_decimal(r["score"], 1), format_decimal(r["coverage"] * 100, 0)
    if kind == "class_value":
        return LINE_REASON_FIXED.format(score=score, coverage=coverage, run=r["run_id"])
    parts = [LINE_REASON.format(
        score=score, coverage=coverage, weight=format_decimal(r["weight_pct"], 1),
        price=LINE_PRICE.format(price=format_brl(r["price_cents"]), date=r["price_date"]), run=r["run_id"])]
    if r.get("cap"):
        parts.append(LINE_CAP[r["cap"]])
    if r.get("carried_units"):
        parts.append(LINE_CARRY.format(units=r["carried_units"]))
    return "; ".join(parts)


def format_exclusion(code: str, params: dict) -> str:
    fmt = dict(params)
    if code == "blocking_alert":
        fmt["alert"] = ALERT_SHORT[params["code"]]
    for key in ("score", "min"):
        if key in fmt:
            fmt[key] = format_decimal(fmt[key], 1)
    if code == "coverage_below":
        fmt["coverage"] = format_decimal(params["coverage"] * 100, 0)
        fmt["min"] = format_decimal(params["min"] * 100, 0)
    return EXCLUSION_TEXTS[code].format(**fmt)


# --- Contribution report (report / relatorio / historico) -------------------
CLI_HELP_APORTE_REPORT = "também grava o relatório (Markdown e HTML) em data/reports"
CLI_HELP_RELATORIO = "regenera o relatório de uma recomendação passada, só com os dados gravados"
CLI_HELP_RELATORIO_ID = "número da recomendação (veja 'historico')"
CLI_HELP_HISTORICO = "lista as recomendações passadas ou mostra uma delas"
CLI_HELP_HISTORICO_ID = "número da recomendação a mostrar (opcional)"

REPORT_FILES = "Relatório gravado:\n  {md}\n  {html}"
REPORT_NOT_FOUND = "recomendação #{id} não encontrada"
REPORT_NO_SNAPSHOT = ("a recomendação #{id} foi gravada antes do relatório existir e não tem os dados "
                      "necessários; rode 'aporte' de novo")
HISTORY_EMPTY = "Nenhuma recomendação gravada ainda."
HISTORY_HEADERS = ["Id", "Data", "Aporte", "Linhas"]

REPORT_DOC_TITLE = "Relatório de aporte #{id} - {date}"
REPORT_SECTION_TITLES = {
    "summary": "Resumo",
    "warnings": "Avisos",
    "lines": "Linhas recomendadas",
    "detail": "Detalhe por ativo",
    "changes": "Mudanças desde a recomendação anterior",
    "method": "Nota de método",
}
REPORT_SUMMARY_AMOUNT = "Aporte: {amount}"
REPORT_SUMMARY_DATE = "Data: {date}"
REPORT_SUMMARY_PORTFOLIO = "Carteira antes do aporte: {before}; depois: {after}"
REPORT_SUMMARY_INVESTED = "Investido em compras: {amount}"
REPORT_SUMMARY_RESERVE = "Reserva (não investida): {amount}"
REPORT_SUMMARY_LEFTOVER = "Sobra: {amount}"
REPORT_CLASS_HEADERS = ["Classe", "Meta", "Atual (antes)", "Atual (depois)", "Compras"]
REPORT_CLASS_NOTE = "Percentuais sobre a carteira; 'depois' considera a carteira já com o aporte de {amount}."
REPORT_STALE_TITLE = "Dados desatualizados"
REPORT_STALE_ITEM = "{label}: último dado de preço em {date}"
REPORT_STALE_NO_DATE = "{label}: sem cotação registrada"
REPORT_STALE_OVER_LIMIT = ("{share} dos ativos ({count} de {total}) estão desatualizados, acima do limite de "
                           "{limit}. Atualize os dados antes de decidir.")
REPORT_EXCLUDED_TITLE = "Ativos sem nota ou excluídos"
REPORT_EXCLUDED_ITEM = "{label} ({class_name}): {why}"
REPORT_ALERTS_TITLE = "Alertas nos ativos recomendados"
REPORT_ALERT_ITEM = "{label}: {message}"
REPORT_NO_WARNINGS = "Nenhum aviso."
REPORT_LINE_HEADERS = ["Ativo", "Classe", "Qtde", "Valor", "Nota", "Cobertura", "Motivo"]
REPORT_NO_LINES = "Nenhuma compra recomendada."
REPORT_RESERVE_TITLE = "Reserva e sobra"
REPORT_DETAIL_SUMMARY = "{label} - nota {score}, cobertura {coverage}"
REPORT_DETAIL_ANALYSIS = "Análise #{run} de {run_at}; critérios: {criteria_set}."
REPORT_DETAIL_PRICE = "Preço: {price} em {date} (provedor: {source})."
REPORT_DETAIL_NO_PRICE = "Renda fixa: valorizada pelo valor aplicado (sem cotação de mercado)."
REPORT_CRIT_HEADERS = ["Critério", "Valor usado", "Nota", "Peso", "Fonte"]
REPORT_CRIT_NO_DATA = "sem dado válido"
REPORT_CRIT_STALE = "desatualizado"
REPORT_SRC_DOC = "documento {document}, p. {page}"
REPORT_SRC_DOC_NO_PAGE = "documento {document}"
REPORT_SRC_APPROVED = "indicador aprovado manualmente"
REPORT_SRC_CORRECTED = "indicador corrigido manualmente (valor extraído: {original})"
REPORT_RATES_TITLE = "Séries de taxas públicas (última leitura na data da recomendação)"
REPORT_RATE_ITEM = "{name}: {value} em {date} (provedor: {source})"
REPORT_CHANGES_PREV = "Comparado com a recomendação #{id} de {date}."
REPORT_CHANGES_ENTERED = "Entraram na lista: {items}"
REPORT_CHANGES_LEFT = "Saíram da lista: {items}"
REPORT_CHANGES_SCORE = "{label}: nota {before} → {after} ({delta})"
REPORT_CHANGES_SCORE_TITLE = "Mudanças relevantes de nota (a partir de {limit} ponto(s))"
REPORT_CHANGES_NONE = "Nenhuma mudança relevante."
REPORT_METHOD = [
    "Esta recomendação usa apenas fundamentos, relatórios de gestão, releases de resultados, cotações "
    "e taxas públicas. Não usa notícias, boatos nem sentimento de mercado. A análise é feita localmente, "
    "sem IA e sem chamadas a serviços externos.",
    "Este relatório é apoio à decisão: não é recomendação de investimento nem garantia de retorno. "
    "Revise os números e as fontes antes de investir.",
]
REPORT_HTML_FOOTER = "Gerado localmente a partir dos dados gravados na recomendação #{id}."
REPORT_CLASS_RESERVE = "Reserva e sobra"

# --- backtest -------------------------------------------------------------------------------
BT_CFG_NOT_FOUND = "arquivo de configuração do backtest não encontrado: {path}"
BT_CFG_INVALID = "configuração do backtest inválida: {detail}"
BT_CFG_MISSING = "configuração do backtest: falta a chave '{key}'"
BT_CFG_UNKNOWN = "configuração do backtest: chave desconhecida '{key}'"
BT_CFG_INT = "configuração do backtest: '{key}' deve ser um número inteiro maior ou igual a {low}"
BT_CFG_MONTH = "configuração do backtest: '{key}' deve estar no formato AAAA-MM (recebido: {value})"
BT_CFG_HORIZONS = "configuração do backtest: simulation.horizons_months deve ser uma lista de inteiros positivos"
BT_CONFIG_DIR_NOT_FOUND = "pasta de configuração alternativa não encontrada: {path}"
BT_CONFIG_ERROR = "configuração inválida para o backtest: {detail}"
BT_NO_PRICES = "não há cotações de ações ou FIIs no banco: rode `carteira update` antes do backtest"
BT_BAD_MONTH = "{option} deve estar no formato AAAA-MM (recebido: {value})"
BT_START_AFTER_END = "o início ({start}) é posterior ao fim ({end})"
BT_SYNTHETIC_FI = "CDI (renda fixa simulada)"
BT_SAVED = "Backtest #{id} gravado. Relatório: {path}"
BT_LIST_EMPTY = "Nenhum backtest gravado ainda. Rode `carteira backtest`."
BT_LIST_HEADERS = ["#", "Data", "Período", "Config", "Calibração", "Teste", "Relatório"]
BT_SAMPLE_OK = "amostra ok"
BT_SAMPLE_SMALL = "amostra insuficiente"
BT_NO_PERIOD = "sem meses"
CLI_HELP_BACKTEST = "testa as regras de nota com dados históricos (teste de sanidade, não otimização)"
CLI_HELP_BACKTEST_ACTION = "'list' mostra os backtests gravados"
CLI_HELP_BACKTEST_CONFIG = ("pasta com configuração alternativa (analysts/<nome>.toml, allocation.toml, "
                            "backtest.toml); arquivos ausentes usam a configuração atual. Nada é gravado nela")
CLI_HELP_BACKTEST_START = "primeiro mês (AAAA-MM); padrão: primeira cotação"
CLI_HELP_BACKTEST_END = "último mês (AAAA-MM); padrão: último mês completo de cotações"

BT_PERIOD_LABELS = {"calibration": "Calibração", "test": "Teste"}
BT_STRATEGY_LABELS = {
    "model": "Modelo (alocação real com notas)",
    "equal_eligible": "(i) Igual entre elegíveis",
    "equal_all": "(ii) Igual entre todos, sem nota",
    "cdi": "(iii) 100% CDI",
}
BT_METHOD_LABELS = {
    "cvm": "informe mensal da CVM",
    "provider": "proventos do Yahoo Finance",
    "none": "sem proventos (só preço)",
}
BT_REPORT_TITLE = "# Backtest #{id} — {date}"
BT_REPORT_INTRO = ("> Teste de sanidade das regras de nota com dados históricos. Não é otimização, "
                   "não ajusta pesos e não é recomendação de investimento.")
BT_LIMITS_TITLE = "## Limitações (leia antes dos números)"
BT_LIMIT_SURVIVORSHIP = ("**Viés de sobrevivência:** só entram os ativos que estão hoje no banco (carteira + "
                         "candidatos). Ativos deslistados, incorporados ou abandonados ficam de fora, o que "
                         "tende a deixar os resultados melhores do que seriam.")
BT_LIMIT_SAMPLE = ("**Tamanho da amostra:** {period}: {assets} ativo(s) com nota e retorno futuro, {months} "
                   "mês(es) (mínimo: {min_assets} ativos e {min_months} meses) — {verdict}.")
BT_LIMIT_SAMPLE_NONE = "**Tamanho da amostra:** {period}: nenhum mês no período — sem conclusões."
BT_VERDICT_OK = "amostra suficiente"
BT_VERDICT_SMALL = "**amostra insuficiente: nenhuma conclusão é apresentada**"
BT_LIMIT_UNTESTED = ("**Critérios não testados** (sem dado público em nenhuma data do período; retirados "
                     "e os pesos restantes renormalizados): {items}.")
BT_LIMIT_UNTESTED_NONE = "**Critérios não testados:** nenhum."
BT_LIMIT_LAGS = ("**Defasagens de publicação** (dias após o fim do período de referência ou do dia da "
                 "cotação): informe mensal FII {fii_monthly_days}, ITR {itr_days}, DFP {dfp_days}, "
                 "indicadores de relatórios de gestão {indicator_days}, preços {price_days}, CDI/Selic "
                 "{rates_days}, Tesouro {treasury_days}. Prazos reais variam por emissor.")
BT_LIMIT_RETURNS = ("**Retorno total:** fechamento bruto (sem ajuste) + proventos reinvestidos no próprio "
                    "ativo. Fonte por ativo: {items}. Proventos de FIIs da CVM são derivados "
                    "(dividend yield do mês × patrimônio por cota) e creditados no fim do mês de referência.")
BT_LIMIT_FIXED = ("**Renda fixa:** as posições de renda fixa não têm série de preço; ficam fora das métricas "
                  "de ordenação e, na simulação, a parte de renda fixa, reservas, sobras e proventos rendem "
                  "100% do CDI.{cdi_gap}")
BT_LIMIT_CDI_GAP = " Atenção: a série de CDI não cobre todo o período ({periods}); onde falta, rende 0%."
BT_LIMIT_TARGETS = ("**Metas por classe:** as metas atuais ({items}) valem para todo o período; a classe "
                    "Fundos não tem analista e sua parte fica em caixa (CDI).")
BT_LIMIT_TARGETS_NONE = "**Metas por classe:** nenhuma meta definida: todo aporte simulado vira reserva (CDI)."
BT_LIMIT_COSTS = ("**Custos ignorados:** corretagem, emolumentos, spread, impostos (IR, IOF) e "
                  "come-cotas não são considerados.")
BT_LIMIT_RESTATEMENTS = ("**Reapresentações:** só a versão mais recente de cada documento da CVM fica no "
                         "banco; números corrigidos depois podem aparecer em datas passadas. Indicadores "
                         "validados hoje são tratados como conhecidos na data de referência + defasagem.")
BT_PARAMS_TITLE = "## Parâmetros"
BT_PARAM_PERIOD = "- Período: {start} a {end} ({months} meses). Calibração: antes de {test_start}; teste: de {test_start} em diante."
BT_PARAM_CONTRIB = "- Aporte mensal simulado: {value}. Horizontes de retorno futuro: {horizons} meses."
BT_PARAM_FILES = "- Arquivos de configuração (hash {hash}):"
BT_PARAM_FILE = "  - {role}: `{path}` ({kind}, sha256 {sha})"
BT_FILE_ALT = "alternativo"
BT_FILE_LIVE = "atual"
BT_SPEARMAN_TITLE = "## Correlação de Spearman: nota × retorno total futuro"
BT_SPEARMAN_NOTE = ("Calculada em cada data entre os ativos da mesma classe (notas de classes diferentes "
                    "não são comparáveis) e resumida no tempo. Datas com menos de 3 ativos são ignoradas.")
BT_SPEARMAN_HEADERS = ["Período", "Classe", "Horizonte", "Média", "Mediana", "% datas > 0", "Datas"]
BT_THIRDS_TITLE = "## Terço superior × terço inferior por nota"
BT_THIRDS_NOTE = "Retorno total futuro médio (média das datas) dos ativos no terço de maior e de menor nota."
BT_THIRDS_HEADERS = ["Período", "Classe", "Horizonte", "Terço superior", "Terço inferior", "Diferença", "% datas > 0", "Datas"]
BT_SIM_TITLE = "## Simulação de aportes mensais"
BT_SIM_NOTE = ("Mesmo aporte todo fim de mês, dividido pelo código real de alocação. Retorno anualizado = "
               "TIR mensal dos aportes anualizada. Queda máxima medida no índice de cota (TWR).")
BT_SIM_HEADERS = ["Período", "Estratégia", "Investido", "Valor final", "Retorno total", "Retorno anualizado", "Queda máxima"]
BT_READING_TITLE = "## Leitura"
BT_READING_SMALL = "- {period}: amostra insuficiente ({assets} ativos, {months} meses): nenhuma conclusão é apresentada."
BT_READING_RHO = "- {period}, {cls}, {h} meses: Spearman médio {mean} (positivo em {share} das {n} datas)."
BT_READING_SIM = ("- {period}: retorno anualizado do modelo {model} contra {eq} (igual entre elegíveis), "
                  "{all} (sem nota) e {cdi} (CDI).")
BT_READING_FOOT = ("- Estes números descrevem o passado deste banco de dados. Compare calibração e teste: "
                   "uma regra que só funciona na calibração provavelmente está sobreajustada.")
BT_CRITERIA_TITLE = "## Critérios"
BT_CRITERIA_HEADERS = ["Analista", "Conjunto", "Critério", "Observações (data × ativo)"]
BT_CRITERIA_UNTESTED = "Não testados: {items}"
BT_DIST_TITLE = "## Proventos de FIIs: CVM × Yahoo Finance (por cota, no período)"
BT_DIST_HEADERS = ["FII", "CVM", "Yahoo", "Diferença"]
BT_DIST_NONE = "Nenhum FII no universo."
BT_NA = "—"
UPDATE_NO_PROVIDER_ANSWER = "o provedor não respondeu"


# --- Web interface (carteira ui) ----------------------------------------------------------
CLI_HELP_UI = "abre a interface web local (somente em 127.0.0.1)"
CLI_HELP_UI_PORT = "porta local da interface (padrão: {port})"
CLI_HELP_UI_NO_BROWSER = "não abre o navegador automaticamente"
UI_STARTING = "Interface em http://127.0.0.1:{port} (Ctrl+C para encerrar)."

UI_APP_TITLE = "Carteira"
UI_SIDEBAR_LOCAL = "Execução 100% local · sem IA · sem serviços externos"
UI_SIDEBAR_DB = "Banco de dados: {path}"
UI_PAGE_TITLES = {
    "painel": "Painel",
    "tutorial": "Tutorial",
    "carteira": "Carteira",
    "dados": "Dados",
    "revisao": "Revisão",
    "analises": "Análises",
    "aporte": "Aporte",
    "historico": "Histórico",
    "backtest": "Backtest",
    "configuracoes": "Configurações",
    "ajuda": "Ajuda",
}

# status badges: icon + text, never color alone
UI_BADGE_OK = "✓ {text}"
UI_BADGE_WARN = "⚠ {text}"
UI_BADGE_BLOCK = "⛔ {text}"
UI_BADGE_APPROX = "≈ {text}"
UI_YES = "Sim"
UI_NO = "Não"
UI_NONE = "—"

# Painel
UI_PAINEL_CAPTION = "Visão geral da carteira, valorizada pela última cotação registrada."
UI_EMPTY_PORTFOLIO = "Nenhuma posição cadastrada ainda. Importe um CSV na página Carteira."
UI_LINK_CARTEIRA = "Ir para Carteira"
UI_STALE_BANNER = ("⚠ Dados desatualizados: {count} ativo(s) com cotação ou relatório CVM fora do prazo "
                   "(preço {price_days} dias, CVM {cvm_days} dias). Atualize antes de decidir.")
UI_STALE_LINK = "Ver situação dos dados"
UI_CARD_TOTAL = "Valor da carteira"
UI_CARD_TOTAL_APPROX = "≈ {value}"
UI_CARD_TOTAL_HELP = ("Ações e FIIs pela última cotação. Renda fixa (e ativos sem cotação) a valor "
                      "aplicado/preço de custo, por isso o total é aproximado.")
UI_CARD_POSITIONS = "Posições"
UI_CARD_TARGETS = "Soma das metas"
UI_CARD_TARGETS_OK = "✓ 100%"
UI_CARD_TARGETS_BAD = "⚠ {total}"
UI_APPROX_NOTE = "≈ {amount} do total são valores aproximados (renda fixa a valor aplicado ou ativo sem cotação)."
UI_ALLOC_TITLE = "Alocação por classe: atual × meta"
UI_SERIES_CURRENT = "Atual"
UI_SERIES_TARGET = "Meta"
UI_COL_CLASS = "Classe"
UI_COL_VALUE = "Valor"
UI_COL_CURRENT = "Atual"
UI_COL_TARGET = "Meta"
UI_COL_GAP = "Diferença"
UI_COL_PCT = "Percentual"
UI_GAP_BELOW = "▼ {gap} p.p. abaixo"
UI_GAP_ABOVE = "▲ {gap} p.p. acima"
UI_GAP_EQUAL = "= na meta"
UI_GAP_NO_TARGET = "sem meta"
UI_TARGETS_SUM_WARNING = "⚠ As metas somam {total}, e não 100%. Ajuste em Carteira → Metas."
UI_ALERTS_TITLE = "Alertas principais"
UI_ALERTS_NONE = "✓ Nenhum alerta nas últimas análises."
UI_ALERT_BLOCKING = "bloqueia aporte"
UI_ALERT_ATTENTION = "atenção"
UI_ALERT_ITEM = "{badge} **{label}** — {message}"
UI_LAST_REC_TITLE = "Última recomendação"
UI_LAST_REC_NONE = "Nenhuma recomendação gravada ainda."
UI_LAST_REC_SUMMARY = "Recomendação #{id} de {date} · aporte de {amount}"
UI_LINK_APORTE = "Ir para Aporte"

# Carteira
UI_TAB_POSITIONS = "Posições"
UI_TAB_IMPORT = "Importar CSV"
UI_TAB_TARGETS = "Metas"
UI_TAB_CANDIDATES = "Candidatos"
UI_FILTER_CLASS = "Classes"
UI_FILTER_SEARCH = "Buscar ticker ou nome"
UI_POSITIONS_CAPTION = "Valores a preço de custo (renda fixa a valor aplicado), como em 'carteira show'."
UI_POSITIONS_NONE_MATCH = "Nenhuma posição corresponde ao filtro."
UI_CLASS_HEADER = "{label} · {value} · {pct} da carteira"
UI_POSITIONS_TOTAL = "Total a preço de custo: {total}"
UI_COL_TICKER = "Ticker"
UI_COL_NAME = "Nome"
UI_COL_SECTOR = "Setor"
UI_COL_QTY = "Qtde"
UI_COL_AVG_PRICE = "Preço médio"
UI_COL_ISSUER = "Emissor"
UI_COL_RATE = "Taxa"
UI_COL_MATURITY = "Vencimento"
UI_COL_INVESTED = "Valor aplicado"
UI_RATE = "{rate}% {index}"
UI_IMPORT_HELP = ("Envie um CSV no formato descrito em docs/csv_format.md. Importar o mesmo arquivo de novo "
                  "não duplica posições.")
UI_IMPORT_FILE = "Arquivo CSV"
UI_IMPORT_BUTTON = "Importar"
UI_IMPORT_DONE = "✓ {count} linha(s) importada(s) de {name}."
UI_IMPORT_FATAL = "⛔ Arquivo não importado: {message}"
UI_IMPORT_ERRORS = "⚠ {count} linha(s) inválida(s) ignorada(s):"
UI_COL_LINE = "Linha"
UI_COL_ERROR = "Erro"
UI_TARGETS_HELP = "Percentual de cada classe na carteira. Use vírgula ou ponto (ex.: 27,5). Em branco = 0."
UI_TARGETS_SUM = "Soma: {total}"
UI_TARGETS_SUM_MISSING = "⚠ Soma: {total} — faltam {diff} p.p. para 100%."
UI_TARGETS_SUM_EXCESS = "⚠ Soma: {total} — passa {diff} p.p. de 100%."
UI_TARGETS_SUM_OK = "✓ Soma: 100%"
UI_TARGETS_SAVE = "Salvar metas"
UI_TARGETS_SAVED = "✓ Metas salvas."
UI_TARGETS_FIELD_ERROR = "{label}: {message}"
UI_CANDIDATES_HELP = ("Candidatos podem receber aportes mesmo sem posição. Ativos com posição já participam "
                      "do aporte.")
UI_CANDIDATES_NONE = "Nenhum candidato marcado."
UI_COL_ASSET = "Ativo"
UI_COL_HAS_POSITION = "Tem posição"
UI_CAND_ADD_TITLE = "Adicionar candidato"
UI_CAND_KEY = "Ticker (ou nome, na renda fixa)"
UI_CAND_CLASS = "Classe (só para ativo novo)"
UI_CAND_CLASS_EXISTING = "Já cadastrado"
UI_CAND_NAME = "Nome (opcional)"
UI_CAND_SECTOR = "Setor (opcional)"
UI_CAND_ADD = "Adicionar"
UI_CAND_REMOVE_TITLE = "Remover candidato"
UI_CAND_REMOVE_SELECT = "Candidato"
UI_CAND_REMOVE = "Remover"
UI_NEEDS_COL_GROUP = "Grupo"
UI_NEEDS_COL_SHARE = "% da classe"
UI_NEEDS_CANDIDATES_TITLE = "Candidatos marcados"
UI_UNIVERSE_TITLE = "Procurar no mercado"
UI_UNIVERSE_CAPTION = ("Todos os FIIs negociados em bolsa e as ações de empresas com registro ativo, segundo o cadastro "
                       "público da CVM. Só cadastro e composição: notas e ranking vêm no próximo passo.")
UI_UNIVERSE_SEARCH = "Buscar por ticker, nome ou setor"
UI_UNIVERSE_CLASS = "Classe"
UI_UNIVERSE_ALL = "Todas"
UI_UNIVERSE_COL_GROUP = "Setor / segmento (CVM)"
UI_UNIVERSE_COL_TYPE = "Tipo (FII)"
UI_UNIVERSE_COL_MIX = "Imóveis · Papel · FIIs"
UI_UNIVERSE_COL_REF = "Informe"
UI_UNIVERSE_MIX = "{real_estate} · {receivables} · {fii_shares}"
UI_UNIVERSE_LIMIT = "Mostrando os primeiros {limit} resultados. Refine a busca."
UI_UNIVERSE_NONE = "Nenhum ativo do universo corresponde à busca."
UI_UNIVERSE_ADD_TIP = ("Para usar um destes ativos, digite o ticker em **Adicionar candidato** e deixe a classe em "
                       "branco: classe, nome, CNPJ e setor são preenchidos pela CVM (nos FIIs, o setor é o tipo).")
UI_UNIVERSE_TYPE_HELP = ("Tipo calculado pelo que o fundo tem investido (informe mensal da CVM): Tijolo = imóveis, "
                         "Papel = CRI/LCI/debêntures, Fundo de fundos = cotas de outros FIIs; abaixo do mínimo de "
                         "config/candidates.toml em todos, Híbrido.")
UI_UNIVERSE_EMPTY_LINK = "Ir para Dados"
UI_CAND_KEY_REQUIRED = "informe o ticker ou o nome do ativo"
UI_CAND_UNKNOWN = "Ativo '{key}' não encontrado. Para cadastrar um ativo novo escolha a classe."

# Aporte
UI_APORTE_CAPTION = "Só recomendação: nenhuma ordem é enviada e nada é vendido."
UI_APORTE_VALUE = "Valor do aporte (R$)"
UI_APORTE_VALUE_PLACEHOLDER = "1.500,00"
UI_APORTE_VALUE_HELP = "Formato brasileiro: ponto para milhar e vírgula para centavos."
UI_APORTE_CALC = "Calcular"
UI_APORTE_STALE = ("⚠ {share}% dos ativos ({count} de {total}) estão com dados desatualizados (limite: "
                   "{limit}%). Atualize os dados antes de decidir: {items}")
UI_APORTE_APPROX = "≈ Valores aproximados: renda fixa a valor aplicado ou ativo sem cotação (preço de custo)."
UI_CARD_CONTRIBUTION = "Aporte"
UI_CARD_BOUGHT = "Em compras"
UI_CARD_RESERVE = "Reserva"
UI_CARD_LEFTOVER = "Sobra"
UI_APORTE_PORTFOLIO = "Carteira atual {portfolio}; após o aporte {after}."
UI_BUDGET_TITLE = "Orçamento por classe"
UI_BUDGET_LABEL = "{label} · {amount}"
UI_LINES_TITLE = "Compras recomendadas"
UI_COL_UNITS = "Unidades"
UI_COL_AMOUNT = "Valor"
UI_COL_SCORE = "Nota"
UI_COL_COVERAGE = "Cobertura"
UI_COL_REASON = "Motivo"
UI_COL_BUDGET = "Orçamento"
UI_COL_TARGET_AFTER = "Meta após aporte"
UI_COL_POSITION = "Posição"
UI_COL_DECISION = "Decisão"
UI_DECISION_IN = "✓ incluído"
UI_DECISION_OUT = "✗ excluído"
UI_RESERVE_TITLE = "Reserva e sobra"
UI_EXPLAIN = "Explicar"
UI_SAVE = "Salvar recomendação"
UI_SAVED = "✓ Recomendação #{id} gravada no histórico."
UI_REPORT = "Gerar relatório HTML"
UI_REPORT_DONE = "✓ Relatório gravado em {path}"
UI_REPORT_DOWNLOAD = "Baixar relatório (HTML)"

# Dados
UI_DADOS_CAPTION = "Atualize cotações e dados oficiais, confira o que está desatualizado e envie relatórios em PDF."
UI_TAB_UPDATE = "Atualizar"
UI_TAB_STATUS = "Situação"
UI_TAB_IDS = "CNPJ / código CVM"
UI_TAB_UPLOAD = "Enviar PDFs"
UI_TAB_DOCUMENTS = "Documentos"
UI_UPDATE_HELP = ("Busca os dados nas fontes oficiais configuradas em config/sources.toml (o mesmo que "
                  "'carteira update'). Pode levar alguns minutos.")
UI_UPDATE_ALL = "Atualizar tudo"
UI_UPDATE_ONE = "Só {label}"
UI_UPDATE_RUNNING = "Atualizando dados…"
UI_UPDATE_STEP = "{index}/{total} · {label}…"
UI_UPDATE_DONE_OK = "✓ Atualização concluída sem falhas."
UI_UPDATE_DONE_FAIL = "⚠ Atualização concluída com {count} falha(s). As demais fontes foram atualizadas."
UI_UPDATE_UNKNOWN_SOURCE = "fonte desconhecida: {name}"
UI_UPDATE_RESULT_OK = "✓ ok"
UI_UPDATE_RESULT_FAIL = "⛔ falhou"
UI_COL_SOURCE = "Fonte"
UI_COL_ADDED = "Registros novos"
UI_COL_RESULT = "Resultado"
UI_COL_DETAILS = "Detalhes"
UI_STATUS_HELP = "Limites configurados: preço {price_days} dias, relatório CVM {cvm_days} dias (config/carteira.json)."
UI_STATUS_STALE_ONLY = "Só desatualizados"
UI_STATUS_EMPTY = "Nenhum ativo cadastrado. Importe a carteira na página Carteira."
UI_STATUS_NONE_MATCH = "Nenhum ativo corresponde ao filtro."
UI_STATUS_SUMMARY_STALE = "⚠ {count} ativo(s) desatualizado(s). Use a aba Atualizar."
UI_STATUS_SUMMARY_OK = "✓ Dados em dia."
UI_COL_LAST_PRICE = "Último preço"
UI_COL_LAST_CVM = "Último relatório CVM"
UI_COL_LAST_INDICATOR = "Último indicador (mês)"
UI_COL_SITUATION = "Situação"
UI_FRESH = "✓ em dia"
UI_STALE = "⚠ desatualizado"
UI_NOT_APPLICABLE = "não se aplica"
UI_NO_DATA = "sem dados"
UI_IDS_HELP = ("Sem CNPJ (FIIs) ou sem CNPJ/código CVM (ações), os dados da CVM do ativo não são coletados. "
               "Edite as células e salve. O código CVM vale só para ações.")
UI_IDS_NONE = "✓ Todas as ações e FIIs têm identificadores para a CVM."
UI_IDS_SAVE = "Salvar identificadores"
UI_IDS_NO_CHANGES = "Nada a salvar: preencha o CNPJ ou o código CVM de algum ativo."
UI_COL_CNPJ = "CNPJ"
UI_COL_CVM_CODE = "Código CVM"
UI_UPLOAD_HELP = ("Arraste relatórios gerenciais ou de resultados em PDF (até {limit} MB cada). Eles são gravados "
                  "em data/inbox e processados na hora: o ativo é identificado pelo ticker ou CNPJ.")
UI_UPLOAD_FILES = "Arquivos PDF"
UI_UPLOAD_BUTTON = "Enviar e processar"
UI_UPLOAD_RUNNING = "Processando PDFs…"
UI_UPLOAD_INBOX_BUTTON = "Processar a pasta data/inbox"
UI_UPLOAD_INBOX_EMPTY = "Nenhum PDF na pasta data/inbox."
UI_UPLOAD_NOT_PDF_NAME = "só são aceitos arquivos .pdf"
UI_UPLOAD_TOO_BIG = "arquivo maior que o limite de {limit} MB"
UI_UPLOAD_BAD_MAGIC = "o conteúdo não é um PDF (não começa com %PDF-)"
UI_UPLOAD_SKIPPED = "arquivo em uso; será processado na próxima vez"
UI_UPLOAD_RESULTS = "Resultado por arquivo"
UI_FILE_RESULT_LABELS = {
    "identified": "✓ ativo identificado",
    "needs_review": "⚠ revisão necessária",
    "duplicate": "≈ duplicado (já recebido)",
    "skipped": "⚠ não processado",
    "rejected": "⛔ recusado",
}
UI_COL_FILE = "Arquivo"
UI_COL_SAVED_AS = "Gravado como"
UI_DOCS_FILTER = "Status"
UI_DOCS_ALL = "Todos"
UI_DOCS_EMPTY = "Nenhum documento recebido ainda. Envie PDFs na aba Enviar PDFs."
UI_DOCS_NONE_MATCH = "Nenhum documento com este status."
UI_DOC_STATUS_BADGES = {
    "pending_extraction": "⏳ pendente de extração",
    "needs_review": "⚠ revisão necessária",
    "duplicate": "≈ duplicado",
    "extracted": "✓ extraído",
    "extraction_failed": "⛔ falha na extração",
}
UI_COL_ID = "Id"
UI_COL_REFERENCE = "Referência"
UI_COL_STATUS = "Status"
UI_ASSIGN_TITLE = "Atribuir ativo a um documento em revisão"
UI_ASSIGN_HELP = "O arquivo vai para data/processed/<TICKER>/ e fica pendente de extração."
UI_ASSIGN_DOC = "Documento"
UI_ASSIGN_ASSET = "Ativo correto"
UI_ASSIGN_BUTTON = "Atribuir"
UI_ASSIGN_NO_ASSETS = "Cadastre ativos (página Carteira) para poder atribuir documentos."
UI_ASSIGN_DOC_NOT_FOUND = "Documento {id} não encontrado."
UI_ASSIGN_NOT_REVIEW = "O documento {id} não está em revisão (status: {status})."
UI_ASSIGN_ASSET_NOT_FOUND = "Ativo não encontrado (é preciso um ativo com ticker)."
UI_ASSIGN_FILE_MISSING = "Arquivo do documento não encontrado em data/{path}."
UI_ASSIGN_DONE = "{name} atribuído a {ticker}; pendente de extração."
UI_EXTRACT_TITLE = "Extração de indicadores"
UI_EXTRACT_PENDING = "{count} documento(s) pendente(s) de extração."
UI_EXTRACT_BUTTON = "Extrair indicadores dos pendentes"
UI_EXTRACT_RUNNING = "Extraindo e validando indicadores…"
UI_EXTRACT_SUMMARY = ("{total} documento(s) processado(s): {extracted} extraído(s), {failed} com falha. "
                      "Indicadores: {valid} válido(s), {needs_review} para revisão.")
UI_EXTRACT_REVIEW_LINK = "Revisar indicadores"

# Revisão
UI_REVISAO_CAPTION = ("Indicadores que a validação automática barrou. Confira o número na página do PDF e aprove, "
                      "rejeite ou corrija. Só indicadores válidos ou aprovados entram na análise.")
UI_REVIEW_COUNT = "Para revisar"
UI_REVIEW_NONE = "✓ Nenhum indicador para revisar."
UI_REVIEW_SELECT = "Indicador em revisão"
UI_REVIEW_OPTION = "#{id} · {ticker} · {reference} · {name}"
UI_REVIEW_VALUE = "Valor extraído"
UI_REVIEW_ISSUES = "Problemas encontrados"
UI_REVIEW_ISSUE_ITEM = "⚠ {issue}"
UI_REVIEW_NO_ISSUES = "Nenhum problema registrado."
UI_REVIEW_SOURCE = "Origem: {document}, página {page}"
UI_REVIEW_SNIPPET = "Trecho de origem"
UI_REVIEW_APPROVE = "Aprovar"
UI_REVIEW_REJECT = "Rejeitar"
UI_REVIEW_CORRECT_VALUE = "Valor correto"
UI_REVIEW_CORRECT_HELP = "Use vírgula ou ponto para decimais. O valor extraído original fica guardado para auditoria."
UI_REVIEW_CORRECT = "Corrigir e aprovar"
UI_REVIEW_CORRECT_EMPTY = "Informe o valor correto."
UI_REVIEW_PAGE_TITLE = "Página do PDF"
UI_REVIEW_PAGE_CAPTION = "{document} · página {page}"
UI_REVIEW_PAGE_MISSING = "Página do PDF indisponível (arquivo não encontrado, página ausente ou PDF ilegível)."
UI_COL_MONTH = "Mês"
UI_COL_INDICATOR = "Indicador"
UI_COL_ISSUES = "Problemas"
UI_COL_DOCUMENT = "Documento"
UI_COL_PAGE = "Página"
UI_COL_SNIPPET = "Trecho"

# Análises
UI_ANALISES_CAPTION = "Notas de 0 a 10 por classe, calculadas localmente com as regras de config/analysts/."
UI_ANALYZE_BUTTON = "Rodar análise"
UI_ANALYZE_RUNNING = "Analisando ativos…"
UI_ANALYZE_DONE = "✓ Análise concluída: {count} ativo(s) avaliado(s)."
UI_ANALYZE_NO_ASSETS = "Nenhum ativo de ações, FIIs ou renda fixa para analisar."
UI_TAB_RANKING = "Ranking"
UI_TAB_DRILL = "Detalhe do ativo"
UI_TAB_FI_FIELDS = "Renda fixa: campos manuais"
UI_RANKING_EMPTY = "Nenhum ativo cadastrado. Importe a carteira na página Carteira."
UI_RANKING_NOTE = ("As notas são apoio à decisão, baseadas apenas em fundamentos (relatórios gerenciais, "
                   "demonstrações da CVM, preços e taxas oficiais), sem notícias nem opiniões. A cobertura mostra "
                   "quanto do peso dos critérios tinha dados válidos: nota com cobertura baixa merece menos "
                   "confiança. " + ANALYZE_PLACEHOLDER)
UI_RANKING_TITLE = "{class_name} · {count} ativo(s)"
UI_RANKING_LAST_RUN = "Última análise: #{run} em {date}"
UI_CLASS_NAMES_PLURAL = {"stock": "Ações", "fii": "FIIs", "fixed_income": "Renda fixa", "fund": "Fundos"}
UI_COL_RANK = "#"
UI_COL_ALERTS = "Alertas"
UI_SCORE_STATUS = {
    "rated": "✓ avaliado",
    "not_rated": "⚠ não avaliado: dados insuficientes (cobertura abaixo do mínimo)",
    "no_criteria_set": "⚠ não avaliado: sem critérios para o setor",
    "unsupported_sector": "⚠ não avaliado: setor ainda não suportado",
    "unsupported_class": "⚠ não avaliado: tipo de ativo ainda não suportado",
    "not_analyzed": "○ não avaliado: análise ainda não executada",
}
UI_ALERT_SHORT_BLOCK = "⛔ {text}"
UI_ALERT_SHORT_WARN = "⚠ {text}"
UI_NO_ALERTS = "✓ nenhum"
UI_DRILL_SELECT = "Ativo"
UI_DRILL_NONE = "Nenhum ativo analisado ainda. Clique em Rodar análise."
UI_DRILL_HEADER = "Análise #{run} de {date} · critérios: {criteria_set} · config {config_hash}"
UI_CARD_SCORE = "Nota"
UI_CARD_COVERAGE = "Cobertura"
UI_CARD_STATUS = "Situação"
UI_DRILL_CRITERIA = "Critérios"
UI_DRILL_NO_CRITERIA = "Nenhum critério calculado para este ativo."
UI_DRILL_NO_SET = "O setor '{sector}' não tem conjunto de critérios na configuração do analista."
UI_DRILL_CHART_TITLE = "Nota por critério (0 a 10)"
UI_DRILL_ALERTS = "Alertas"
UI_DRILL_HISTORY = "Nota total ao longo das análises"
UI_DRILL_HISTORY_ONE = "O gráfico aparece quando o ativo tiver nota em pelo menos duas análises."
UI_COL_CRITERION = "Critério"
UI_COL_VALUE_USED = "Valor usado"
UI_COL_WEIGHT = "Peso"
UI_COL_SOURCE_DOC = "Fonte (documento)"
UI_COL_SOURCE_NOTE = "Números e fontes usados"
UI_COL_RUN = "Análise"
UI_SOURCE_DOC = "{document}, p. {page}"
UI_SOURCE_NONE = "dados de mercado / CVM (ver detalhe)"
UI_FI_HELP = ("Rating de crédito, cobertura do FGC e liquidez não vêm de fontes oficiais: informe-os aqui "
              "(o mesmo que 'carteira set-fi'). Sem eles, os critérios correspondentes ficam sem dado.")
UI_FI_NONE = "Nenhuma posição de renda fixa importada."
UI_FI_SELECT = "Posição"
UI_FI_RATING = "Rating de crédito"
UI_FI_RATING_HELP = "Ex.: AAA, AA+, brA-. Em branco = não alterar."
UI_FI_FGC = "Coberto pelo FGC"
UI_FI_LIQUIDITY = "Liquidez"
UI_FI_UNCHANGED = "— (não informado / não alterar)"
UI_FI_SAVE = "Salvar campos"
UI_FI_NOTHING = "Nada a alterar: informe rating, FGC e/ou liquidez."
UI_FI_BAD_RATING = "rating '{value}' não reconhecido; use a escala {allowed} (com +/- ou prefixo br, se quiser)"
UI_FI_BAD_LIQUIDITY = "liquidez inválida: '{value}'"
UI_FI_ANALYZE_HINT = "Rode a análise de novo para que a nota use os novos valores."
UI_COL_RATING = "Rating"
UI_COL_FGC = "FGC"
UI_COL_LIQUIDITY = "Liquidez"
UI_COL_AS_OF = "Posição de"



# --- Web interface, part 3: Histórico, Backtest, Configurações, Ajuda, polish -------------------
# friendly errors (every page)
UI_ERROR_GENERIC = ("Algo deu errado ao montar esta página. Nenhum dado foi alterado por este erro. "
                    "Tente recarregar; se continuar, veja os detalhes técnicos abaixo.")
UI_ERROR_DETAILS = "Detalhes técnicos"
UI_ERROR_ACTION = "Não foi possível concluir a ação: {message}"

# Painel: first steps
UI_STEPS_TITLE = "Primeiros passos"
UI_STEPS_CAPTION = "{done} de {total} etapas concluídas. O status é atualizado a cada visita."
UI_STEP_DONE = "✓ feito"
UI_STEP_TODO = "○ pendente"
UI_STEP_LABELS = {
    "portfolio": "Importar a carteira (CSV)",
    "targets": "Definir as metas por classe (somando 100%)",
    "data": "Atualizar preços, dados da CVM e taxas",
    "pdfs": "Enviar e processar os relatórios gerenciais (PDF)",
    "review": "Revisar os indicadores pendentes",
    "analysis": "Rodar a análise",
    "recommendation": "Gerar a primeira recomendação de aporte",
}
UI_STEP_GO = "Abrir {page}"
UI_STEPS_TUTORIAL_LINK = "Perdido? Veja o tutorial passo a passo"

# Histórico
UI_HIST_CAPTION = ("Recomendações gravadas. O conteúdo é remontado apenas com os dados guardados no momento "
                   "da recomendação: nada é recalculado.")
UI_HIST_EMPTY = "Nenhuma recomendação gravada ainda. Calcule e salve uma na página Aporte."
UI_HIST_TAB_LIST = "Recomendações"
UI_HIST_TAB_COMPARE = "Comparar duas"
UI_HIST_SELECT = "Recomendação"
UI_HIST_OPTION = "#{id} · {date} · {amount}"
UI_HIST_COL_ID = "#"
UI_HIST_COL_DATE = "Data"
UI_HIST_COL_AMOUNT = "Aporte"
UI_HIST_COL_LINES = "Linhas"
UI_HIST_COL_HASH = "Config (hash)"
UI_HIST_COL_REPORT = "Relatório"
UI_HIST_NO_REPORT = "⚠ sem dados de relatório"
UI_HIST_HAS_REPORT = "✓ disponível"
UI_HIST_DOWNLOAD_MD = "Baixar Markdown"
UI_HIST_DOWNLOAD_HTML = "Baixar HTML"
UI_HIST_REGENERATE = "Gerar arquivos do relatório"
UI_HIST_REGENERATED = "✓ Relatório gerado: {md} e {html}"
UI_HIST_CONFIG = "Configuração usada (hash de allocation.toml): {hash}"
UI_HIST_COMPARE_BASE = "Recomendação anterior (base)"
UI_HIST_COMPARE_OTHER = "Recomendação comparada"
UI_HIST_COMPARE_NEED_TWO = "É preciso ter pelo menos duas recomendações gravadas para comparar."
UI_HIST_COMPARE_SAME = "Escolha duas recomendações diferentes."
UI_HIST_ENTERED = "Entraram"
UI_HIST_LEFT = "Saíram"
UI_HIST_NONE = "nenhum"
UI_HIST_SCORES = "Mudanças de nota (ativos nas duas)"
UI_HIST_SCORES_NONE = "Nenhuma nota mudou entre as duas."
UI_HIST_AMOUNTS = "Mudanças de valor por ativo"
UI_HIST_AMOUNTS_NONE = "Nenhum valor por ativo mudou."
UI_HIST_TOTALS = "Aporte: {a} → {b}"
UI_COL_BEFORE = "Antes"
UI_COL_AFTER = "Depois"
UI_COL_DELTA = "Variação"
UI_DELTA_UP = "▲ +{value}"
UI_DELTA_DOWN = "▼ −{value}"
UI_DELTA_ZERO = "= 0"

# Backtest
UI_BT_CAPTION = ("Teste de sanidade das regras de nota com dados históricos. Não é otimização: nenhum peso é "
                 "ajustado e nada é gravado em config/.")
UI_BT_TAB_RUN = "Rodar"
UI_BT_TAB_RUNS = "Execuções"
UI_BT_TAB_COMPARE = "Comparar duas"
UI_BT_START = "Mês inicial (AAAA-MM)"
UI_BT_END = "Mês final (AAAA-MM)"
UI_BT_SPLIT = "Início do período de teste (AAAA-MM)"
UI_BT_RANGE_HELP = "Em branco = desde a primeira cotação / até o último mês completo de cotações."
UI_BT_SPLIT_HELP = "Calibração = meses antes desta data; teste = desta data em diante. Padrão: config/backtest.toml."
UI_BT_VERSION = "Configuração"
UI_BT_VERSION_LIVE = "Atual (config/)"
UI_BT_VERSION_OPTION = "Versão salva de {date} [{id}] ({files})"
UI_BT_VERSION_HELP = ("Versões salvas são as cópias feitas antes de cada alteração na página Configurações. Os "
                      "arquivos da versão substituem os atuais só nesta execução; os demais usam a configuração atual.")
UI_BT_RUN = "Rodar backtest"
UI_BT_RUNNING = "Rodando backtest (pode levar alguns minutos)…"
UI_BT_DONE = "✓ {message}"
UI_BT_EMPTY = "Nenhum backtest gravado ainda. Preencha o formulário e clique em Rodar backtest."
UI_BT_SELECT = "Execução"
UI_BT_OPTION = "#{id} · {date} · {start} a {end}"
UI_BT_LIMITS = "Limitações (leia antes dos números)"
UI_BT_REFUSED = ("Amostra insuficiente em todos os períodos: os números ficam gravados, mas nenhuma conclusão "
                 "é apresentada.")
UI_BT_PERIOD_SMALL = "⚠ {period}: amostra insuficiente ({assets} ativos, {months} meses): sem conclusões."
UI_BT_PERIOD_NONE = "○ {period}: nenhum mês no período."
UI_BT_PERIOD_HEAD = "{period}: {start} a {end} · {months} meses · {assets} ativos"
UI_BT_METRICS = "Simulação de aportes mensais"
UI_BT_COL_METRIC = "Medida"
UI_BT_METRIC_LABELS = {
    "annualized": "Retorno anualizado",
    "total_return": "Retorno total",
    "max_drawdown": "Queda máxima",
    "final_cents": "Valor final",
    "invested_cents": "Investido",
}
UI_BT_RANK = "Nota × retorno futuro (Spearman e terços)"
UI_BT_COL_CLASS_H = "Classe · horizonte"
UI_BT_RANK_CELL = "ρ {rho} · terços {spread}"
UI_BT_CHART = "Valor acumulado: estratégia × referências"
UI_BT_CHART_NONE = "Esta execução não tem a série mensal (gravada antes desta versão). Rode de novo para ver o gráfico."
UI_BT_SERIES_STRATEGY = "Estratégia"
UI_BT_SERIES_MONTH = "Mês"
UI_BT_SERIES_VALUE = "Valor (R$)"
UI_BT_READING = "Leitura (somente fatos)"
UI_BT_CRITERIA = "Critérios testados e não testados"
UI_BT_COL_ANALYST = "Analista"
UI_BT_COL_SET = "Conjunto"
UI_BT_COL_CRIT = "Critério"
UI_BT_COL_OBS = "Observações"
UI_BT_UNTESTED = "Não testados (sem dado público no período): {items}"
UI_BT_UNTESTED_NONE = "✓ Todos os critérios tiveram dados no período."
UI_BT_REPORT = "Relatório Markdown: {path}"
UI_BT_COL_SAMPLE = "{period}"
UI_BT_SAMPLE = {True: "✓ amostra ok", False: "⚠ amostra insuficiente", None: "○ sem meses"}
UI_BT_COMPARE_A = "Execução A"
UI_BT_COMPARE_B = "Execução B"
UI_BT_COMPARE_NEED_TWO = "É preciso ter pelo menos duas execuções gravadas para comparar."
UI_BT_COMPARE_METRICS = "Medidas lado a lado"
UI_BT_COMPARE_CONFIG = "Diferenças de configuração"
UI_BT_COMPARE_CONFIG_NONE = "✓ Mesma configuração e parâmetros."
UI_BT_COL_PERIOD = "Período"
UI_BT_COL_STRATEGY = "Estratégia"
UI_BT_COL_KEY = "Parâmetro"
UI_BT_COL_A = "A (#{id})"
UI_BT_COL_B = "B (#{id})"

# Configurações
UI_CFG_CAPTION = "Pesos, limites e parâmetros usados pelas análises, pelo aporte, pela validação e pelo backtest."
UI_CFG_PLACEHOLDER = ("Os valores atuais são **provisórios**: foram escolhidos à mão e ainda não foram "
                      "calibrados. Trate as notas como apoio à decisão.")
UI_CFG_HASH = "Hash da configuração de aporte (gravado em cada recomendação): `{allocation}` · conjunto completo (backtest): `{config_set}`"
UI_CFG_WEIGHTS_WARNING = ("Mudar pesos e limites muda as **próximas** recomendações. As recomendações já gravadas "
                          "não mudam: cada uma guarda o hash da configuração que usou.")
UI_CFG_FILE = "Arquivo"
UI_CFG_FILE_LABELS = {
    "analysts/fii.toml": "Analista de FIIs",
    "analysts/stock.toml": "Analista de ações",
    "analysts/fixed_income.toml": "Analista de renda fixa",
    "allocation.toml": "Aporte (alocação)",
    "validation.toml": "Validação de indicadores",
    "backtest.toml": "Backtest",
    "sources.toml": "Fontes de dados",
    "candidates.toml": "Busca de candidatos",
}
UI_CFG_TAB_EDIT = "Editar"
UI_CFG_TAB_BACKUPS = "Cópias de segurança"
UI_CFG_TAB_SOURCES = "Fontes de dados"
UI_CFG_SET = "Conjunto de critérios: {name}"
UI_CFG_DIRECTION = "{direction}"
UI_CFG_FIELD_LABELS = {
    "weight": "Peso",
    "worst": "Pior (nota 0)",
    "best": "Melhor (nota 10)",
    "non_blocking": "Não bloqueante",
    "min_score": "Nota mínima (0 a 10)",
    "min_coverage": "Cobertura mínima (0 a 1)",
    "blocking_alerts": "Alertas que excluem o ativo",
    "score_exponent": "Expoente da nota",
    "max_pct_per_asset": "Máximo por ativo (% da carteira)",
    "max_pct_of_class": "Máximo por ativo (% da classe)",
    "min_order_cents": "Ordem mínima (centavos)",
    "mode": "Classe sem ativo elegível",
    "max_stale_pct": "Máximo de ativos desatualizados (%)",
    "test_start": "Início do teste (AAAA-MM)",
    "horizons_months": "Horizontes (meses, separados por vírgula)",
    "tolerance_pct": "Tolerância (%)",
    "min": "Mínimo",
    "max": "Máximo",
    "min_gap_pp": "Distância mínima da meta (p.p.)",
    "min_eligible": "Mínimo de ativos elegíveis por classe",
    "max_asset_pct_of_class": "Máximo de um ativo (% da classe)",
    "max_group_pct_of_class": "Máximo de um setor/emissor/indexador (% da classe)",
    "fii_type_min_share": "Fração mínima para classificar o FII (0,5 a 1)",
    "target_public": "Público-alvo aceito",
    "include_exclusive": "Incluir fundos exclusivos",
    "max_report_age_months": "Informe mensal mais antigo aceito (meses)",
    "min_net_worth_brl": "Patrimônio líquido mínimo (R$)",
    "min_holders": "Mínimo de cotistas",
    "include_fiagro": "Incluir FIAGRO",
    "shortlist_per_class": "Tamanho da lista curta (cotações buscadas por classe)",
}
UI_CFG_NON_BLOCKING_HELP = "Marcado: a falta deste dado não reduz a cobertura."
UI_CFG_SECTION_LABELS = {
    "eligibility": "Elegibilidade",
    "split": "Divisão do aporte",
    "orders": "Ordens",
    "fallback": "Sem ativo elegível",
    "data_guard": "Dados desatualizados",
    "lags": "Defasagens de publicação (dias)",
    "sample": "Amostra mínima",
    "simulation": "Simulação",
    "jump": "Salto máximo mês a mês (%)",
    "cross_check": "Conferência CVM × relatório",
    "range": "Faixas plausíveis",
    "diagnosis": "Onde faltam candidatos",
    "universe": "Universo de mercado",
    "universe_filters": "Ranking do mercado: filtros",
    "universe_rank": "Ranking do mercado: pontuação",
}
UI_CFG_FALLBACK_LABELS = {"reserve": "Guardar como reserva", "redistribute": "Redistribuir para outras classes"}
UI_CFG_NO_FIELDS = "Este arquivo é editado apenas como texto (seção Avançado)."
UI_CFG_REVIEW = "Revisar alterações"
UI_CFG_NO_CHANGES = "Nenhuma alteração em relação ao arquivo atual."
UI_CFG_INVALID = "⛔ Não é possível salvar: {errors}"
UI_CFG_DIFF_TITLE = "Alterações que serão gravadas"
UI_CFG_DIFF_TEXT = "Diferença no texto do arquivo"
UI_CFG_COL_KEY = "Chave"
UI_CFG_SAVE = "Salvar (com cópia de segurança)"
UI_CFG_CANCEL = "Descartar alterações"
UI_CFG_ADVANCED = "Avançado: texto TOML"
UI_CFG_RAW_HELP = "O texto é validado (sintaxe e esquema) antes de salvar."
UI_CFG_RAW_CHECK = "Validar e revisar texto"
UI_CFG_RAW_OK = "✓ Texto válido."
UI_CFG_BACKUPS_EMPTY = "Nenhuma cópia de segurança ainda. Elas são criadas automaticamente antes de cada gravação."
UI_CFG_BACKUP_OPTION = "{date} [{id}] · {files}"
UI_CFG_BACKUP_SELECT = "Cópia de segurança"
UI_CFG_COL_CREATED = "Criada em"
UI_CFG_COL_FILES = "Arquivos"
UI_CFG_RESTORE = "Restaurar esta cópia"
UI_CFG_RESTORE_HELP = "O arquivo atual também ganha uma cópia de segurança antes de ser substituído."
UI_CFG_RESTORE_PREVIEW = "Diferença entre o arquivo atual e a cópia ({path})"
UI_CFG_SOURCES_HELP = "Endereços públicos usados por 'Atualizar dados'. Somente leitura até você ativar a edição."
UI_CFG_SOURCES_EDIT = "Editar"
UI_CFG_SOURCES_URL = "Endereço"
UI_CFG_SOURCES_SECTION = "Fonte"
UI_CFG_SOURCES_KEY = "Chave"
UI_CFG_DIRECTION_LABELS = {"higher_is_better": "↑ maior é melhor", "lower_is_better": "↓ menor é melhor"}

# config service (pt-BR validation messages)
CFG_NOT_EDITABLE = "arquivo não editável pela interface: {path}"
CFG_SYNTAX = "texto TOML inválido: {detail}"
CFG_SCHEMA = "configuração inválida: {detail}"
CFG_MISSING = "falta a chave '{key}'"
CFG_UNKNOWN = "chave desconhecida ou mal formada '{key}'"
CFG_NUMBER = "'{key}': pior, melhor e peso devem ser números"
CFG_BOOL = "'{key}' deve ser verdadeiro ou falso"
CFG_DIRECTION = "'{key}': direção deve ser uma de {valid}"
CFG_WEIGHT = "'{key}': o peso deve ser maior que zero"
CFG_WORST_EQ_BEST = "'{key}': pior e melhor devem ser diferentes"
CFG_WORST_BEST = "'{key}': pior e melhor não combinam com a direção ({direction})"
CFG_CHOICE = "'{key}': valores aceitos: {valid}"
CFG_MIN_MAX = "'{key}': o mínimo deve ser menor ou igual ao máximo"
CFG_PCT_POSITIVE = "'{key}' deve ser um percentual maior ou igual a zero"
CFG_PCT_RANGE = "'{key}' deve ser um percentual entre 0 e 100"
CFG_FIELD_RANGE = "'{key}' deve estar entre {low} e {high}"
CFG_TABLE_NOT_FOUND = "seção [{table}] não encontrada no arquivo"
CFG_SAVE_INVALID = "nada foi gravado: {errors}"
CFG_SAVE_UNCHANGED = "nada foi gravado: o texto é igual ao arquivo atual"
CFG_SAVED = "✓ {path} salvo. Cópia de segurança da versão anterior: config/backups/{backup}/"
CFG_BACKUP_NOT_FOUND = "cópia de segurança não encontrada: {id}"
CFG_BACKUP_EMPTY = "a cópia de segurança {id} não tem arquivos editáveis"
CFG_RESTORE_INVALID = "nada foi restaurado: {path} na cópia é inválido ({errors})"
CFG_RESTORED = "✓ Cópia {id} restaurada ({files}). Versão anterior guardada em config/backups/{backup}/"

# Tutorial
UI_TUTORIAL_CAPTION = "Um roteiro passo a passo: o que fazer, em que ordem e em qual página."
UI_TUTORIAL_INTRO = ("Não precisa usar todas as páginas. O uso normal é sempre o mesmo caminho, da esquerda "
                     "para a direita. O resto é opcional ou só para conferir.")
UI_TUTORIAL_FLOW_TITLE = "O caminho principal"
UI_TUTORIAL_FLOW = [  # (page, what you do there), in order
    ("carteira", "o que você tem e quanto quer de cada classe"),
    ("dados", "buscar cotações, dados da CVM e enviar PDFs"),
    ("revisao", "conferir números que pareceram estranhos"),
    ("analises", "dar nota de 0 a 10 a cada ativo"),
    ("aporte", "dividir o dinheiro novo entre os ativos"),
]
UI_TUTORIAL_FLOW_STEP = "**{n}. {page}**"
UI_TUTORIAL_GO = "Abrir {page}"
UI_TUTORIAL_FIRST_TITLE = "Primeira vez (configuração, feita uma vez só)"
UI_TUTORIAL_FIRST_STEPS = [  # (page, instruction)
    ("carteira", "Aba **Importar CSV**: envie o arquivo com as suas posições (formato em docs/csv_format.md). "
                 "Confira o resultado na aba **Posições**."),
    ("carteira", "Aba **Metas**: digite o percentual de cada classe (ações, FIIs, renda fixa…) até a soma "
                 "dar **100%** e clique em **Salvar metas**."),
    ("carteira", "Aba **Candidatos**: veja em **Onde faltam candidatos** quais classes precisam de mais opções, "
                 "procure ativos em **Procurar no mercado**, veja os FIIs mais bem pontuados em **Ranking do mercado** "
                 "e adicione os que aceitaria comprar."),
    ("dados", "Aba **CNPJ / código CVM**: preencha os identificadores que faltarem. Sem eles o app não "
              "consegue buscar os dados oficiais do ativo."),
]
UI_TUTORIAL_ROUTINE_TITLE = "A cada aporte (rotina de 5 minutos)"
UI_TUTORIAL_ROUTINE_STEPS = [  # (page, instruction)
    ("dados", "Aba **Atualizar** → **Atualizar tudo**. Pode levar alguns minutos. Depois, a aba **Situação** "
              "deve mostrar ✓ dados em dia."),
    ("dados", "Chegou relatório gerencial novo (PDF)? Aba **Enviar PDFs** → arraste os arquivos → "
              "**Enviar e processar**."),
    ("revisao", "Se houver indicadores para revisar, compare o número com a página do PDF mostrada ao lado e "
                "clique em **Aprovar**, **Corrigir e aprovar** ou **Rejeitar**."),
    ("analises", "Clique em **Rodar análise**. Veja o **Ranking**; para entender uma nota, use a aba "
                 "**Detalhe do ativo**."),
    ("aporte", "Digite o valor (ex.: 1.500,00) → **Calcular**. Leia as **Compras recomendadas** e o motivo de "
               "cada uma. Gostou? **Salvar recomendação** guarda tudo no Histórico."),
]
UI_TUTORIAL_ROUTINE_NOTE = ("O app só recomenda: nenhuma ordem é enviada e nada é vendido. As compras você faz na "
                            "sua corretora, se concordar.")
UI_TUTORIAL_PAGES_TITLE = "Para que serve cada página"
UI_TUTORIAL_PAGES = {  # page -> (what it is for, when to open it)
    "painel": ("Resumo: valor da carteira, alocação atual × meta, alertas e a última recomendação.",
               "Sempre que abrir o app. Ele avisa se algo está desatualizado."),
    "carteira": ("Suas posições, as metas por classe, os candidatos a compra e onde faltam candidatos.",
                 "Na primeira vez e quando comprar/vender algo (importe o CSV de novo) ou mudar as metas."),
    "dados": ("Busca cotações, demonstrações da CVM e taxas; recebe os PDFs dos relatórios.",
              "Antes de cada aporte."),
    "revisao": ("Fila de números lidos dos PDFs que a validação automática barrou.",
                "Quando o Painel ou a página Dados indicar itens pendentes."),
    "analises": ("Calcula a nota de 0 a 10 de cada ativo e mostra de onde veio cada número.",
                 "Antes de cada aporte, depois de atualizar os dados."),
    "aporte": ("Divide o valor do aporte entre classes e ativos e explica cada decisão.",
               "Quando tiver dinheiro novo para investir."),
    "historico": ("Recomendações salvas, com os números da época. Permite comparar duas.",
                  "Opcional: para rever uma decisão passada ou baixar o relatório."),
    "backtest": ("Testa as regras de nota com dados antigos (teste de sanidade, não promessa de retorno).",
                 "Opcional e avançado: pode ignorar no começo."),
    "configuracoes": ("Pesos, limites e parâmetros das análises e do aporte, com cópia de segurança.",
                      "Opcional e avançado: os valores padrão funcionam para começar."),
    "ajuda": ("Explica os conceitos: nota, cobertura, validação, de onde vêm os dados.",
              "Quando quiser entender o porquê de algum número."),
}
UI_TUTORIAL_WHAT = "**Para que serve:** {text}"
UI_TUTORIAL_WHEN = "**Quando usar:** {text}"
UI_TUTORIAL_STUCK_TITLE = "Travou? Problemas comuns"
UI_TUTORIAL_STUCK = [  # (symptom, what to do, page)
    ("Aviso de **dados desatualizados**.",
     "Página Dados, aba **Atualizar** → **Atualizar tudo**.", "dados"),
    ("Ativo aparece como **não avaliado: dados insuficientes**.",
     "Faltam dados recentes para os critérios. Atualize os dados, envie o relatório gerencial em PDF e "
     "confira na aba **CNPJ / código CVM** se o ativo tem identificador.", "dados"),
    ("A **soma das metas** não dá 100%.",
     "Página Carteira, aba **Metas**: ajuste até aparecer ✓ Soma: 100%.", "carteira"),
    ("O aporte foi quase todo para **reserva**.",
     "Não havia ativo elegível na classe (nota ou cobertura abaixo do mínimo, ou alerta que bloqueia). "
     "Rode a análise de novo depois de atualizar os dados, ou adicione candidatos na página Carteira.",
     "analises"),
    ("Um PDF ficou **sem atribuição** ou com **falha na extração**.",
     "Página Dados, aba **Documentos**: atribua o PDF ao ativo certo e clique em **Extrair indicadores dos "
     "pendentes**. Se a falha disser \"nenhum extrator\", o app ainda não conhece o layout daquele gestor.",
     "dados"),
]
UI_TUTORIAL_STUCK_ITEM = "⚠ {symptom}  \n→ {fix}"
UI_TUTORIAL_MORE = "Quer entender os conceitos por trás das notas? Veja a página Ajuda."

# Ajuda
UI_HELP_CAPTION = "Como o app funciona, em linguagem simples."
UI_HELP_DISCLAIMER = ("**Aviso:** este app é uma ferramenta de **apoio à decisão**. Ele **não** é recomendação "
                      "de investimento, consultoria ou análise profissional, e **não** garante retorno. "
                      "Rentabilidade passada não garante rentabilidade futura. A decisão final é sempre sua.")
UI_HELP_SECTIONS = [
    ("O que o app faz",
     "Lê os dados dos seus ativos (ações, FIIs e renda fixa), dá uma nota de 0 a 10 para cada um com regras "
     "locais e sugere como dividir cada novo aporte entre eles, respeitando as suas metas por classe. "
     "Tudo roda no seu computador: sem IA, sem serviços de terceiros na análise."),
    ("Quais dados entram (e quais nunca entram)",
     "Entram somente: **fundamentos** (demonstrações da CVM), **relatórios gerenciais** e **comunicados de "
     "resultado** (PDFs que você envia), **preços** de fechamento e **taxas públicas** (CDI, Selic, IPCA, "
     "Tesouro Direto). **Nunca** entram notícias, rumores, opiniões ou sentimento de mercado."),
    ("De onde vêm os dados",
     "Preços e proventos: Yahoo Finance. Demonstrações e informes de FIIs: dados abertos da CVM. Taxas: "
     "Banco Central (SGS) e Tesouro Transparente. Relatórios gerenciais: os PDFs que você coloca na página "
     "Dados. Os endereços ficam em config/sources.toml (veja em Configurações)."),
    ("Validação",
     "Cada indicador lido de um PDF passa por regras fixas (faixa plausível, campo obrigatório, salto grande "
     "em relação ao mês anterior, conferência com a CVM). O que parecer estranho vai para a página Revisão, "
     "onde você aprova, corrige ou rejeita olhando a página do PDF."),
    ("Nota (0 a 10)",
     "Cada critério (por exemplo, vacância, P/VP, ROE) vira uma nota de 0 a 10 entre um valor 'pior' e um "
     "'melhor'. A nota do ativo é a média ponderada pelos pesos. Pesos e limites ficam em config/analysts/ "
     "e ainda são **provisórios** (não calibrados)."),
    ("Cobertura",
     "Cobertura é a parte do peso dos critérios que tinha dado válido e recente. Cobertura de 60% significa "
     "que 40% do peso ficou sem dado. Abaixo do mínimo configurado, o ativo fica 'não avaliado': o app "
     "prefere não dar nota a dar uma nota sem base."),
    ("Divisão do aporte",
     "O aporte é dividido primeiro entre as classes, para aproximar a carteira das suas metas. Dentro de cada "
     "classe, vai para os ativos elegíveis (nota e cobertura mínimas, sem alertas que bloqueiam), em proporção "
     "à nota, respeitando limites por ativo e ordem mínima. Sem ativo elegível, o valor fica como reserva. "
     "O app nunca vende e nunca envia ordens."),
    ("Histórico e backtest",
     "Cada recomendação salva guarda os números e fontes usados, e o hash da configuração: mudar pesos depois "
     "não altera o passado. O backtest é um teste de sanidade com dados históricos, com limitações "
     "importantes (viés de sobrevivência, amostra pequena, custos ignorados)."),
]

# demo branch (hosted preview)
UI_DEMO_BANNER = ("Demonstração com dados fictícios. Não use para decisões. Alterações feitas aqui são "
                  "temporárias e somem quando o servidor reinicia.")
