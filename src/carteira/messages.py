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


def format_quantity(value: float) -> str:
    """Quantities show up to 6 decimals, without trailing zeros."""
    text = f"{Decimal(str(value)):f}"
    whole, _, frac = text.partition(".")
    whole = f"{int(whole):,}".replace(",", ".")
    frac = frac.rstrip("0")
    return f"{whole},{frac}" if frac else whole
