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
    "treasury": "Tesouro Direto",
    "rates": "Taxas (Selic, CDI, IPCA)",
    "cvm": "CVM (FIIs e empresas)",
}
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
CLI_HELP_ANALYZE = "pontua os FIIs (ou um ativo) com as regras locais e mostra o ranking"
CLI_HELP_ANALYZE_TICKER = "ticker de um único ativo (padrão: todos os FIIs)"
CLI_HELP_EXPLAIN = "mostra cada critério, valor, nota, peso, fonte e alertas da última análise"
CLI_HELP_EXPLAIN_TICKER = "ticker do ativo"
ANALYSIS_CONFIG_ERROR = "Configuração do analista inválida: {detail}"
ANALYZE_NONE = "Nenhum FII encontrado para analisar."
ANALYZE_TITLE = "Ranking de FIIs (análise #{run}, {count} ativo(s))"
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
}
NOTE_INDICATOR = "{label} {value} (indicador #{id}, ref. {reference})"
NOTE_PRICE = "preço {price} em {date} (fonte {source})"
NOTE_PVP = "{price} ÷ {nav}"
NOTE_TREND = "inclinação de {count} dividendos mensais ({first} a {last}); {reference}"
NOTE_DY = ("dividendos {first} a {last} somam R$ {total}; {price}; DY 12m {dy}%; CDI 12m {cdi}%; "
           "{reference}")
ALERT_TEXTS = {
    "dividend_falling": "dividendo em queda há {months} meses seguidos",
    "vacancy_rising": "vacância financeira em alta há {months} meses seguidos",
    "delinquency_high": "inadimplência de {value}% acima do limite de {limit}%",
    "pvp_high": "P/VP de {value} acima do teto de {limit}",
    "stale_data": "desatualizado: {items}",
}
ALERT_SHORT = {
    "dividend_falling": "dividendo caindo",
    "vacancy_rising": "vacância subindo",
    "delinquency_high": "inadimplência alta",
    "pvp_high": "P/VP alto",
    "stale_data": "desatualizado",
}


def format_alert(code: str, params: dict) -> str:
    fmt = {k: (format_decimal(v) if isinstance(v, float) else v) for k, v in params.items()}
    return ALERT_TEXTS[code].format(**fmt)
