# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Calculadora de Preços"
# description = "Calcula o custo real e o preço de venda sugerido de peças impressas em 3D: filamento, energia, desgaste, mão de obra, embalagem, materiais extras, falhas, taxas e lucro. Lê gramas, tempo e preço do filamento do último fatiamento. Salve a conta de cada peça e carregue de volta quando quiser; ao abrir o projeto, ela reconhece a peça e oferece a conta salva de volta. Feita para o público brasileiro: em português, em reais e com a conta de luz daqui — e funciona para todo mundo, em 23 idiomas."
# author = "Allan Johnny"
# version = "0.8.4"
# ///
"""Calculadora de Preços - plugin para o OrcaSlicer 2.5+.

Calcula o custo real e o preço de venda sugerido de peças
impressas em 3D: filamento, energia, desgaste da impressora,
mão de obra de preparo/acabamento, embalagem, materiais
extras, margem para falhas, taxas de venda e lucro. Ao fatiar,
lê gramas, tempo estimado e preço do filamento do G-code
temporário do Orca; se a leitura falhar, os campos continuam
manuais e editáveis. A conta de cada peça pode ser salva pelo
nome e carregada de volta; ao abrir um projeto conhecido, o
plugin reconhece a peça e oferece a conta salva. Interface em
23 idiomas, com a moeda acompanhando o idioma. Os parâmetros e
as peças salvas ficam na configuração do plugin, no próprio
computador - nada sai da máquina.

Versão 0.8.4 - Autor: Allan Johnny

© 2026 Allan Johnny. Plugin gratuito: pode ser usado, inclusive
comercialmente, para precificar as suas próprias peças. Não
republique nem redistribua este plugin (nem versão modificada
dele) como se fosse seu, e não venda o plugin. Mantenha este
aviso de autoria.

© 2026 Allan Johnny. Free plugin: you may use it, including
commercially, to price your own parts. Please do not republish
or redistribute this plugin (or a modified version of it) as
your own, and do not sell the plugin. Keep this authorship
notice.
"""

import datetime
import json
import locale
import os
import re
import tempfile
import time

import orca

# Versão do plugin, exibida no rodapé das Configurações.
# Fonte única do número mostrado na aba: a página recebe este
# valor por substituição do marcador __VERSAO_PLUGIN__ no fim da
# definição de PAGINA. Ao subir a versão, troque aqui, no
# metadado "# version =" do topo do arquivo (literal, é o que o
# Orca lê), sempre juntos.
VERSAO_PLUGIN = "0.8.4"

# Raiz temporária de fatiamento do Orca, calculada na importação do
# módulo (antes de qualquer escopo de auditoria), como recomenda a
# documentação/prática dos plugins 2.5. No Windows não há sufixo de uid.
if os.name == "nt":
    _RAIZ_TEMP = os.path.join(tempfile.gettempdir(), "orcaslicer_model")
else:
    _RAIZ_TEMP = os.path.join(
        tempfile.gettempdir(), "orcaslicer_%d" % os.getuid(), "orcaslicer_model"
    )
_PADRAO_LEITURA = os.path.join(_RAIZ_TEMP, "*")
# Ícone da aba: calculadorinha SVG embutida neste arquivo, gravada
# num arquivo temporário porque get_icon() espera um caminho.
_ICONE_CAMINHO = os.path.join(tempfile.gettempdir(), "calculadora_precos_icone.svg")
# Desenho pensado para 16-20 px: corpo verde PREENCHIDO (traço fino
# some no tamanho da aba), visor
# claro bem marcado em cima e teclinhas grandes embaixo. O verde
# diferencia das outras abas do Orca.
_ICONE_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="6" y="2" width="20" height="28" rx="4" fill="#009688"/>'
    '<rect x="10" y="6" width="12" height="5.5" rx="1.5" fill="#ffffff"/>'
    '<g fill="#ffffff">'
    '<circle cx="11" cy="16.5" r="2"/><circle cx="16" cy="16.5" r="2"/>'
    '<circle cx="21" cy="16.5" r="2"/>'
    '<circle cx="11" cy="22" r="2"/><circle cx="16" cy="22" r="2"/>'
    '<circle cx="21" cy="22" r="2"/>'
    '<circle cx="11" cy="27" r="1.6"/><circle cx="16" cy="27" r="1.6"/>'
    '<circle cx="21" cy="27" r="1.6"/>'
    '</g></svg>'
)

PADRAO = {
    "preco_kg": 100.0,        # R$ por kg de filamento (padrão redondo; leitura do fatiamento corrige)
    "gramas": 50.0,           # gramas da peça (lido do fatiamento)
    "horas": 2.0,             # tempo de impressão - horas
    "minutos": 0.0,           # tempo de impressão - minutos
    "impressora": "ender3_v3_ke",  # impressora selecionada
    "potencia_w": 130.0,      # potência média da impressora (W)
    "preco_kwh": 1.03,        # R$ por kWh (tarifa residencial com impostos; editável)
    "valor_impressora": 2000.0,  # quanto a impressora custou (sugestão)
    "vida_util_h": 5000.0,    # horas de impressão que ela deve aguentar
    "desgaste_h": 1.50,       # R$ por hora de desgaste (valor ÷ vida útil ao editar)
    "preparo_min": 10.0,      # minutos de preparo/acabamento
    "mao_obra_h": 15.0,       # R$ por hora de mão de obra
    "embalagem": 0.0,         # R$ de embalagem da mesa/lote inteiro
    "materiais_extras": 0.0,  # R$ de materiais à parte da mesa/lote inteiro (argola, ímã, parafuso...)
    "falhas_pct": 5.0,        # margem para falhas (%)
    "taxas_pct": 5.0,         # taxas de venda/pagamento (%)
    "lucro_pct": 50.0,        # lucro sobre o custo (%)
    "idioma": "pt",           # idioma: pt, pt-PT, en, es, fr, de, it, ja, zh, sv, tr, vi
    "moeda": "BRL",           # moeda: BRL, USD, EUR, GBP, MXN, ARS, COP, CLP, PEN, JPY, CNY, SEK, TRY, VND (só o símbolo)
    "tema": "auto",           # tema da aba: auto (segue o Orca), claro, escuro
    "grafico_tipo": "rosca",  # gráfico da divisão: rosca, colunas ou area
    # (valor antigo "barras"/"barrinhas" é lido como colunas)
}

# Peças salvas ficam na mesma config, na chave "pecas_salvas" (lista de
# snapshots da conta por nome de peça). Limite para a config não crescer
# sem fim; salvar nome já existente atualiza, não conta como peça nova.
MAX_PECAS = 200
# Versão dos valores padrão já aplicados à config salva. Cada
# migração troca o padrão antigo pelo novo só se o valor salvo for
# exatamente o padrão antigo; depois disso o marcador impede
# repetir, mesmo se a pessoa voltar manualmente ao valor antigo.
# Migração 1: energia R$ 0,90 -> R$ 1,03/kWh.
# Migração 2: filamento R$ 65,90 -> R$ 100/kg.
# Migração 3: falhas 10% -> 5%, preparo 15 -> 10 min,
# mão de obra R$ 25/h -> R$ 15/h.
# Migração 4: vida útil 2.000 h -> 5.000 h (só as horas; o
# desgaste por hora não muda sozinho na migração).
_VERSAO_PADROES = 4
_ENERGIA_PADRAO_ANTIGO = 0.90
_FILAMENTO_PADRAO_ANTIGO = 65.90
_PADROES_ANTIGOS_V3 = {"falhas_pct": 10.0, "preparo_min": 15.0, "mao_obra_h": 25.0}
_VIDA_UTIL_PADRAO_ANTIGO = 2000.0
_IDIOMAS = ("pt", "pt-PT", "en", "es", "fr", "de", "it", "ja", "zh",
            "sv", "tr", "vi", "ca", "cs", "hu", "ko", "lt", "nl", "pl",
            "ru", "uk", "zh-TW", "ar")
_MOEDA_DO_IDIOMA = {"pt": "BRL", "pt-PT": "EUR", "en": "USD", "es": "EUR",
                    "fr": "EUR", "de": "EUR", "it": "EUR", "ja": "JPY",
                    "zh": "CNY", "sv": "SEK", "tr": "TRY", "vi": "VND",
                    "ca": "EUR", "cs": "CZK", "hu": "HUF", "ko": "KRW",
                    "lt": "EUR", "nl": "EUR", "pl": "PLN", "ru": "RUB",
                    "uk": "UAH", "zh-TW": "TWD", "ar": "SAR"}
# Nome da aba do Orca em cada idioma (get_name() é o rótulo da
# aba, segundo a documentação de Pages). Curto e natural; nenhum
# pode conter ";" (separador reservado nas referências de preset,
# nome com ";" derruba o carregamento do plugin).
_NOMES_ABA = {
    "pt": "Calculadora de Preços",
    "pt-PT": "Calculadora de preços",
    "en": "Price Calculator",
    "es": "Calculadora de precios",
    "fr": "Calculateur de prix",
    "de": "Preisrechner",
    "it": "Calcolatore di prezzi",
    "ja": "価格計算",
    "zh": "价格计算器",
    "sv": "Priskalkylator",
    "tr": "Fiyat Hesaplayıcı",
    "vi": "Máy tính giá",
    "ca": "Calculadora de Preus",
    "cs": "Cenová kalkulačka",
    "hu": "Árkalkulátor",
    "ko": "가격 계산기",
    "lt": "Kainų skaičiuoklė",
    "nl": "Prijscalculator",
    "pl": "Kalkulator cen",
    "ru": "Калькулятор цен",
    "uk": "Калькулятор цін",
    "zh-TW": "價格計算器",
    "ar": "حاسبة الأسعار",
}


# Nomes de idioma por extenso e códigos ISO de 3 letras, para o
# caso de alguma fonte devolver "Portuguese"/"por" em vez de "pt".
_NOMES_IDIOMA = {
    "portuguese": "pt", "português": "pt", "portugues": "pt",
    "brazilian_portuguese": "pt", "por": "pt",
    "portuguese_portugal": "pt-PT", "european_portuguese": "pt-PT",
    "english": "en", "eng": "en",
    "spanish": "es", "español": "es", "espanol": "es", "spa": "es",
    "french": "fr", "français": "fr", "francais": "fr", "fra": "fr",
    "german": "de", "deutsch": "de", "deu": "de", "ger": "de",
    "italian": "it", "italiano": "it", "ita": "it",
    "japanese": "ja", "日本語": "ja", "jpn": "ja",
    "chinese": "zh", "中文": "zh", "zho": "zh", "chi": "zh",
    "traditional_chinese": "zh-TW",
    "swedish": "sv", "svenska": "sv", "swe": "sv",
    "turkish": "tr", "türkçe": "tr", "turkce": "tr", "tur": "tr",
    "vietnamese": "vi", "tiếng_việt": "vi", "vie": "vi",
    "catalan": "ca", "català": "ca", "cat": "ca",
    "czech": "cs", "čeština": "cs", "ces": "cs", "cze": "cs",
    "hungarian": "hu", "magyar": "hu", "hun": "hu",
    "korean": "ko", "한국어": "ko", "kor": "ko",
    "lithuanian": "lt", "lietuvių": "lt", "lit": "lt",
    "dutch": "nl", "nederlands": "nl", "nld": "nl", "dut": "nl",
    "polish": "pl", "polski": "pl", "pol": "pl",
    "russian": "ru", "русский": "ru", "rus": "ru",
    "ukrainian": "uk", "українська": "uk", "ukr": "uk",
    "arabic": "ar", "العربية": "ar", "ara": "ar",
}


def _mapear_idioma(codigo):
    """Código de idioma do Orca/sistema -> idioma da calculadora.

    Aceita formatos tipo "pt_BR", "pt-PT", "en", "zh_CN", "ja",
    com codificação ("pt_BR.UTF-8"), nome por extenso
    ("Portuguese") e ISO de 3 letras ("por"). Português de
    Portugal só quando o código diz PT; outro português cai no
    Brasil. Fora da lista -> None.
    """
    if isinstance(codigo, (list, tuple)):
        codigo = codigo[0] if codigo else None
    if isinstance(codigo, bytes):
        codigo = codigo.decode("utf-8", "ignore")
    # Enum/objeto do host: aproveita .name/.value se houver.
    for atributo in ("name", "value"):
        valor = getattr(codigo, atributo, None)
        if isinstance(valor, str) and valor.strip():
            codigo = valor
            break
    texto = str(codigo or "").strip().lower()
    texto = texto.split(".")[0].split("@")[0]
    texto = texto.replace("-", "_").replace(" ", "_").strip("_()")
    if not texto or texto in ("c", "posix", "default", "auto", "system"):
        return None
    if texto in _NOMES_IDIOMA:
        return _NOMES_IDIOMA[texto]
    if texto in ("pt_pt", "ptpt"):
        return "pt-PT"
    # Chinês tradicional (Taiwan/Hong Kong/Macau/Hant) tem
    # tradução própria; o resto do chinês cai no simplificado.
    if texto.startswith(("zh_tw", "zh_hant", "zh_hk", "zh_mo")):
        return "zh-TW"
    prefixo = texto.split("_")[0]
    if prefixo == "pt":
        return "pt"
    if prefixo in ("en", "es", "fr", "de", "it", "ja", "zh", "sv", "tr", "vi",
                   "ca", "cs", "hu", "ko", "lt", "nl", "pl", "ru", "uk", "ar"):
        return prefixo
    return None


def _idioma_do_orca():
    """Idioma da interface do Orca, pela API oficial do host.

    orca.host.app_language() é documentado justamente para o
    plugin se localizar (devolve código tipo "en_US"). Atenção:
    os entry points do host levantam RuntimeError se forem
    chamados antes de a interface estar pronta - e
    get_name()/get_default_config() podem rodar cedo demais.
    Por isso quem chama tenta de novo ao abrir a aba
    (_ler_config) e não grava o fallback como escolha manual.
    Qualquer falha/ausência vira None.
    """
    try:
        return _mapear_idioma(orca.host.app_language())
    except Exception:
        return None


def _idioma_do_sistema():
    """Reserva: idioma do sistema operacional, sem mexer nele.

    Variáveis de ambiente (LANGUAGE/LC_ALL/LC_MESSAGES/LANG -
    no Windows costumam não existir) e o locale do Python
    (getlocale/getdefaultlocale leem a configuração regional;
    no Windows, getdefaultlocale consulta o idioma do usuário).
    Nada aqui chama setlocale: só leitura, qualquer falha vira
    None.
    """
    candidatos = []
    for variavel in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        valor = os.environ.get(variavel) or ""
        candidatos.extend(valor.split(":"))
    try:
        candidatos.append(locale.getlocale()[0])
    except Exception:
        pass
    try:
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            candidatos.append(locale.getdefaultlocale()[0])
    except Exception:
        pass
    for candidato in candidatos:
        achado = _mapear_idioma(candidato)
        if achado:
            return achado
    return None


def _idioma_detectado():
    """Idioma inicial: o do Orca vence; senão, o do sistema."""
    return _idioma_do_orca() or _idioma_do_sistema()


# Sem detecção nenhuma, abre em português do Brasil: o plugin é
# feito para o público brasileiro (antes caía em inglês e quem
# instalava com o Orca em português estranhava).
_IDIOMA_FALLBACK = "pt"


_CAMPOS_TEXTO = ("impressora", "idioma", "moeda", "tema", "grafico_tipo")
_CAMPOS_NUMERICOS = [c for c in PADRAO if c not in _CAMPOS_TEXTO]
# Campos que entram no snapshot de uma peça (idioma/moeda ficam de fora:
# são preferência da aba, não da peça).
_CAMPOS_PECA = _CAMPOS_NUMERICOS + ["impressora"]


def _limpar_valores(valores):
    """Snapshot da conta só com campos conhecidos e tipos certos."""
    limpos = {}
    if not isinstance(valores, dict):
        valores = {}
    for chave in _CAMPOS_PECA:
        if chave == "impressora":
            limpos[chave] = str(valores.get(chave, PADRAO[chave]))
            continue
        try:
            limpos[chave] = float(valores.get(chave, PADRAO[chave]))
        except (TypeError, ValueError):
            limpos[chave] = PADRAO[chave]
    return limpos


def _limpar_pecas(bruto):
    """Valida a lista de peças vinda da config (config antiga = vazia)."""
    pecas = []
    if not isinstance(bruto, list):
        return pecas
    for item in bruto[:MAX_PECAS]:
        if not isinstance(item, dict):
            continue
        nome = str(item.get("nome", "")).strip()[:80]
        if not nome:
            continue
        try:
            custo = float(item.get("custo", 0))
            preco = float(item.get("preco", 0))
        except (TypeError, ValueError):
            custo = preco = 0.0
        pecas.append(
            {
                "nome": nome,
                "valores": _limpar_valores(item.get("valores")),
                "custo": custo,
                "preco": preco,
                "data": str(item.get("data", "")),
            }
        )
    return pecas

# ---------------------------------------------------------------------------
# Leitura do G-code temporário do fatiamento
# ---------------------------------------------------------------------------

_RE_TOTAL_G = re.compile(r"^;\s*total filament used \[g\]\s*=\s*([\d.]+)", re.M)
_RE_USADO_G = re.compile(r"^;\s*filament used \[g\]\s*=\s*(.+)$", re.M)
_RE_TEMPO = re.compile(
    r"^;\s*estimated printing time \(normal mode\)\s*=\s*(.+)$", re.M
)
_RE_TEMPO_BAMBU = re.compile(r"total estimated time:\s*([^;\n]+)")
_RE_CUSTO_KG = re.compile(r"^;\s*filament_cost\s*=\s*(.+)$", re.M)
_RE_MODELO = re.compile(r"^;\s*printer_model\s*=\s*(.+)$", re.M)
_RE_FILAMENTO = re.compile(r"^;\s*filament_settings_id\s*=\s*(.+)$", re.M)
# Nome da placa dado pela pessoa no Orca, quando o G-code o
# traz (plate_name no despejo de config). Sem ele, a lista
# do dropdown usa "Placa 1, Placa 2...".
_RE_PLACA_NOME = re.compile(
    r"^;\s*plate[_ ]name\s*[:=]\s*(.+)$", re.M | re.I
)
_RE_PLACA_NOME_GENERICO = re.compile(
    r"^(plate|placa|mesa|untitled|sem[ _-]?titulo)[ _-]?\d*$", re.I
)


def _limpar_nome_placa(bruto):
    """Nome real da placa ou None (genérico/vazio não serve)."""
    nome = str(bruto or "").strip().strip('"').strip()
    nome = nome.split(";")[0].strip().strip('"').strip()[:60]
    if not nome or not any(c.isalpha() for c in nome):
        return None
    if _RE_PLACA_NOME_GENERICO.match(nome.replace(" ", "_")):
        return None
    return nome
_RE_DHMS = re.compile(r"(?:(\d+)\s*d)?\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*(?:(\d+)\s*s)?")


def _segundos(texto):
    m = _RE_DHMS.search(texto or "")
    if not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(g) if g else 0 for g in m.groups())
    total = d * 86400 + h * 3600 + mi * 60 + s
    return total or None


def _primeiro_numero(texto):
    for parte in re.split(r"[;,]", texto or ""):
        try:
            valor = float(parte.strip().strip('"'))
        except ValueError:
            continue
        if valor > 0:
            return valor
    return None


def analisar_gcode(texto):
    """Extrai gramas, tempo (s), preço/kg e nomes dos comentários do G-code."""
    dados = {}

    m = _RE_TOTAL_G.search(texto)
    if m:
        dados["gramas"] = float(m.group(1))
    else:
        m = _RE_USADO_G.search(texto)
        if m:
            valores = []
            for parte in re.split(r"[;,]", m.group(1)):
                try:
                    valores.append(float(parte.strip()))
                except ValueError:
                    pass
            if valores:
                dados["gramas"] = round(sum(valores), 2)

    m = _RE_TEMPO.search(texto) or _RE_TEMPO_BAMBU.search(texto)
    if m:
        segundos = _segundos(m.group(1))
        if segundos:
            dados["segundos"] = segundos

    m = _RE_CUSTO_KG.search(texto)
    if m:
        preco = _primeiro_numero(m.group(1))
        if preco:
            dados["preco_kg"] = preco

    m = _RE_MODELO.search(texto)
    if m:
        nome = m.group(1).strip().strip('"').split(";")[0].strip().strip('"')
        if nome:
            dados["impressora_nome"] = nome

    m = _RE_FILAMENTO.search(texto)
    if m:
        nome = m.group(1).strip().split(";")[0].strip().strip('"')
        if nome:
            dados["filamento_nome"] = nome

    m = _RE_PLACA_NOME.search(texto)
    if m:
        nome = _limpar_nome_placa(m.group(1))
        if nome:
            dados["nome_placa"] = nome

    return dados


# Nome do objeto que o Orca escreve no G-code quando "label objects"
# está ligado (padrão fora de Bambu): comentário no início de cada
# objeto e, em impressoras Marlin, o comando M486.
_RE_OBJETO = re.compile(
    r"^;\s*printing object\s+(.+?)\s+id:\d+\s+copy\s+\d+\s*$", re.M
)
_RE_OBJETO_SOLTO = re.compile(r"^;\s*printing object\s+(.+?)\s*$", re.M)
_RE_M486 = re.compile(r"^M486\s+A(.+?)\s*$", re.M)
_RE_OBJETO_B = re.compile(
    rb"(?m)^;\s*printing object\s+(.+?)\s+id:\d+\s+copy\s+\d+\s*$"
)
_RE_M486_B = re.compile(rb"(?m)^M486\s+A(.+?)\s*$")
_RE_NOME_GENERICO = re.compile(
    r"^(plate|temp|tmp|untitled|sem[ _-]?titulo|result|resultado|output|"
    r"object|objeto|model|modelo|mesh|solid|body|corpo|part|peca|peça)"
    r"[ _-]?\d*$|"
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$|"
    r"^[0-9a-f]{16,}$",
    re.I,
)
_RE_EXTENSAO_MODELO = re.compile(r"\.(stl|3mf|obj|step|stp|amf)$", re.I)


def _limpar_nome_peca(bruto):
    """Limpa e valida um nome de peça candidato; None se não servir.

    Rejeita nome sem letras (só números, ponto, hífen, underscore -
    ex.: "123.45", que escapava do filtro antigo), hexadecimal longo,
    UUID e nomes genéricos (plate_1, temp, "result" - nome que
    objetos importados costumam trazer).
    Nesses casos o campo fica vazio para a pessoa digitar.
    """
    nome = str(bruto or "").strip().strip('"').strip()
    # Asterisco na frente é o marcador de projeto mexido e não
    # salvo ("*Ralo de pia"); não faz parte do nome.
    nome = nome.lstrip("*").strip()
    nome = nome.replace("\\", "/").rsplit("/", 1)[-1]  # só o nome, sem pasta
    # Tira sufixo id:/copy e extensão .stl/.3mf em qualquer ordem
    # (ex.: "result.stl id:0 copy 0" -> "result", que é rejeitado).
    anterior = None
    while nome != anterior:
        anterior = nome
        nome = re.sub(r"(?:\s+(?:id:\d+|copy\s+\d+))+\s*$", "", nome).strip()
        nome = _RE_EXTENSAO_MODELO.sub("", nome).strip().strip('"').strip()
    nome = nome.replace("_", " ").strip()[:80]
    if not nome or not any(c.isalpha() for c in nome):
        return None
    if _RE_NOME_GENERICO.match(nome.replace(" ", "_")):
        return None
    return nome


def _nome_do_texto(texto):
    """Nome do objeto a partir dos comentários/comandos do G-code."""
    for regex in (_RE_OBJETO, _RE_M486, _RE_OBJETO_SOLTO):
        for m in regex.finditer(texto or ""):
            nome = _limpar_nome_peca(m.group(1))
            if nome:
                return nome
    return None


def _procurar_nome_objeto(caminho, limite=64 * 1024 * 1024):
    """Varre o G-code até achar a linha do objeto (com limite).

    A leitura rápida pega só começo e fim do arquivo; a primeira
    linha "; printing object" pode ficar depois das miniaturas
    embutidas no cabeçalho, então aqui a busca vai em blocos.
    """
    lidos = 0
    resto = b""
    with open(caminho, "rb") as arq:
        while lidos < limite:
            bloco = arq.read(1024 * 1024)
            if not bloco:
                break
            lidos += len(bloco)
            dados = resto + bloco
            for regex in (_RE_OBJETO_B, _RE_M486_B):
                for m in regex.finditer(dados):
                    nome = _limpar_nome_peca(m.group(1).decode("utf-8", "ignore"))
                    if nome:
                        return nome
            resto = dados[-4096:]
    return None


def ler_arquivo_gcode(caminho):
    """Lê só o começo e o fim do arquivo (onde ficam os comentários)."""
    tamanho = os.path.getsize(caminho)
    with open(caminho, "rb") as arq:
        inicio = arq.read(512 * 1024)
        if tamanho > 1024 * 1024:
            arq.seek(tamanho - 1024 * 1024)
            fim = arq.read()
        else:
            fim = b""
    texto = (inicio + b"\n" + fim).decode("utf-8", "ignore")
    dados = analisar_gcode(texto)
    # Nome do objeto na placa, escrito no G-code (varrendo o
    # arquivo se ele não estiver no começo/fim). Guardado
    # separado em nome_objeto: quem decide a sugestão final é
    # _completar_nome, na prioridade definida (arquivo/projeto
    # primeiro, objeto depois). O nome do G-code temporário
    # (plate_1.gcode e afins) não sugere nada.
    nome = _nome_do_texto(texto)
    if not nome:
        try:
            nome = _procurar_nome_objeto(caminho)
        except OSError:
            nome = None
    if nome:
        dados["nome_objeto"] = nome
        dados["nome_sugerido"] = nome
    return dados


# ---------------------------------------------------------------------------
# Várias mesas ("fatiar tudo"): somar gramas e tempo do lote inteiro
# ---------------------------------------------------------------------------
# O Orca grava um G-code temporário por mesa. Nome real
# conferido no Orca 2.5.5 (31/12/2026):
# "Metadata/.1528.0.gcode", ".1528.1.gcode", ".1528.2.gcode"
# na pasta da sessão - o número antes de ".gcode" é o índice
# da mesa. A documentação
# dos eventos de ciclo de vida (Orca 2.5) NÃO entrega índice de
# placa nos eventos de fatiamento (SliceStarted/GCodeExport*/
# SlicingJobComplete trazem id/nome do modelo e o caminho em
# msg; index só vem em PlateCreated/Deleted/Selected/Renamed) e
# o host não expõe a placa atual. Ou seja: não há sinal oficial
# que distinga "fatiar tudo" de "fatiar a placa" - a mesa é
# identificada pelo índice no nome do temporário
# (.<pid>.<indice>.gcode; plate_N por compatibilidade).
#
# Sequência real testada (3 placas): individual
# exportou .0 (0,08 g); "fatiar tudo" selecionou a placa 0,
# exportou .1 (6,21 g), selecionou a 1 e concluiu VAZIA
# (já fatiada, pulada), selecionou a 2 e exportou .2
# (9,86 g) - total 16,15 g. A memória de mesas conhecidas
# estava vazia porque o nome real não casava com plate_N:
# nenhuma individual era registrada e a varredura achava
# "0 plate_N". Com o índice reconhecido, TODA placa
# fatiada (isolada ou em rajada) entra na memória; a
# rajada soma memória + exportadas + disco da sessão, e a
# conclusão vazia em rajada mantém o lote conhecido.
#
# Regra da rajada (discriminador entre "fatiar tudo" e
# fatiar uma placa): conclusões/exportações em rajada curta
# - um job começando logo depois que o anterior concluiu
# (máquina, sem clique no meio), conclusões de placas
# distintas em sequência rápida, várias mesas exportadas na
# mesma conclusão ou jobs em paralelo - são "fatiar tudo":
# soma mesas conhecidas da sessão + exportadas agora +
# plate_N recentes do disco. Conclusão ISOLADA (uma placa,
# com pausa de clique antes) é só aquela placa, substituindo
# a leitura: fatiar individual toda hora, a mesma ou outra
# placa, mostra só ela; refatiar a mesma placa substitui,
# nunca acumula. Clique/seleção de placa NÃO decide nada
# (ver a reversão mais abaixo). O botão "Ler último
# fatiamento" usa o agrupamento por horário dos arquivos
# recentes (rajada = lote, arquivo isolado = placa única) e
# a releitura agendada consolida respeitando o modo.
#
# Teste real que calibrou esta regra (4 placas): o Allan
# fatiou as placas 4 (0,08 g) e 1 (9,86 g) individualmente,
# depois "fatiar tudo" - e a conta somou só as placas 2 e 3
# (6,29 g / 25 min, contra 47min13s do Orca), mesmo
# refatiando tudo. Ou seja: no "fatiar tudo" o Orca só
# reexporta as placas que mudaram ou ainda não estavam
# fatiadas; placa já fatiada e sem mudança é pulada, sem
# evento e sem arquivo novo. E o arquivo dela pode estar
# noutra pasta temporária (cada job/projeto usa a sua),
# fora do alcance do antigo fallback de "irmãos da mesma
# pasta". Por isso:
# - a identidade da mesa é SÓ o número da placa (plate_N),
#   sem a pasta: o mesmo número em pastas diferentes é a
#   mesma mesa, o arquivo mais novo manda;
# - a página guarda as mesas já fatiadas na sessão/projeto
#   (_mesas_conhecidas): numa rajada ("fatiar tudo"), o lote
#   é a união das mesas conhecidas com as exportadas agora
#   e com os plate_N recentes do disco - placa pulada pelo
#   Orca entra pela memória. Conclusão isolada não usa a
#   memória: mostra só a placa fatiada;
# - a varredura de disco cobre toda a raiz temporária
#   (subpastas incluídas), janela generosa em torno do
#   arquivo de referência e só a sequência contígua de
#   placas em volta dele (placa 5 velha de outro projeto,
#   com as placas 1-2 novas, fica fora pelo buraco), além
#   do corte "desde o início da sessão/projeto" que quem
#   chama passa - placa de outro projeto fatiada antes de
#   abrir este não ressuscita.
#
# REVERSÃO após o reteste real no Orca 2.5.5: mesmo assim o
# "fatiar tudo" de 4 placas mostrou UMA placa (0,25 g / 2 min).
# A heurística "clique numa placa = fatiar a placa" era a
# culpada: durante o "fatiar tudo" o Orca seleciona placas
# internamente entre um job e outro, com o contador de jobs
# ativos zerado e mais de 1,5 s desde a conclusão anterior -
# indistinguível de um clique manual pelos eventos
# documentados (PlateSelected traz só nome/index; o Host não
# expõe nº de placas nem placa atual; SliceStarted/
# SlicingJobComplete não dizem quantas placas o job fatia).
# Como não há sinal oficial confiável, o clique NÃO decide
# mais nada. A primeira saída (toda conclusão soma o lote)
# foi REJEITADA no teste real: quem fatia placas individuais
# toda hora via as anteriores somando. O discriminador que
# sobrou é o tempo: no "fatiar tudo" os jobs vêm em rajada
# (o próximo começa logo após o anterior concluir, sem
# clique no meio); fatiar uma placa tem pausa de clique
# antes. Rajada soma o lote; conclusão isolada mostra só
# aquela placa. Refatiar a mesma placa em sequência rápida
# continua placa única (mesma mesa substitui).
# Consolidação tardia: após cada conclusão a página agenda
# uma releitura do disco alguns segundos depois (debounce),
# respeitando o modo: rajada completa o lote se ainda
# exportava; isolada não vira lote por arquivo velho (só
# sobe para lote se o disco mostrar rajada de arquivos em
# volta da conclusão, evento que não chegou).
_JANELA_LOTE_ARQUIVOS_S = 1800.0  # janela dos plate_N em volta da referência
# Rajada do "fatiar tudo": conclusões de placas distintas
# (ou arquivos plate_N) a até isto de distância uma da
# outra são o mesmo lote. Jobs de placas pequenas concluem
# em segundos; fatiar individual tem pausa de clique e de
# conferir os valores entre um e outro.
_JANELA_RAJADA_S = 12.0
# Sinal mais forte de rajada: o próximo job começa a até
# isto depois da conclusão anterior - é a máquina emendando
# as placas do "fatiar tudo", sem clique no meio. Protege
# placa lenta no meio do lote (a conclusão dela pode vir
# bem depois da anterior, mas o início foi emendado).
_JANELA_INICIO_RAJADA_S = 3.5
# Espera da releitura agendada após uma conclusão: tempo
# para o "fatiar tudo" terminar de exportar as mesas
# restantes antes de reler o disco e consolidar a soma.
_RELEITURA_AGENDADA_MS = 3500
# Nome REAL do temporário no Orca 2.5.5 (teste do
# Allan, 31/12/2026): NÃO é plate_N - é
# "Metadata/.1528.0.gcode", ".1528.1.gcode", ".1528.2.gcode"
# dentro da pasta da sessão
# (orcaslicer_model/Thu_Dec_31/00_43_41#1528#7/): o número
# antes de ".gcode" é o índice da mesa (0, 1, 2...). Era por
# isso que a varredura de disco achava "0 plate_N" e nunca
# somava. plate_N continua aceito por compatibilidade
# (plate_1.gcode, plate-1.gcode, projeto_plate_1.gcode),
# sem casar "template_1" e afins.
_RE_PLACA_GCODE = re.compile(
    r"(?:^|[^a-z])plate[_-]?(\d+)(?:[._-].*)?\.gcode$", re.I
)
_RE_INDICE_GCODE = re.compile(r"^\.?\d+\.(\d+)\.gcode$", re.I)


def _numero_placa(caminho):
    """Índice da mesa pelo nome do G-code temporário.

    Padrão real: ".<pid>.<indice>.gcode" (ex.: .1528.2.gcode
    = mesa 2). Compatibilidade: plate_N.
    """
    nome = os.path.basename(caminho or "")
    m = _RE_INDICE_GCODE.match(nome)
    if m:
        return int(m.group(1))
    m = _RE_PLACA_GCODE.search(nome)
    return int(m.group(1)) if m else None


def _pasta_sessao(caminho):
    """Pasta da sessão do temporário (pai da Metadata)."""
    pasta = os.path.dirname(os.path.abspath(caminho or ""))
    if os.path.basename(pasta).lower() == "metadata":
        pasta = os.path.dirname(pasta)
    return pasta


def _chave_mesa(caminho, indice=None):
    """Identidade da mesa no lote: o número da placa, sem pasta.

    A pasta temporária muda entre jobs (fatiar uma placa,
    depois "fatiar tudo"): incluir a pasta fazia a mesma
    placa virar duas mesas ou o lote zerar ao trocar de
    pasta. Sem número reconhecível, o próprio caminho
    identifica a mesa (refatiar o mesmo arquivo substitui,
    não duplica).
    """
    # O número no nome do arquivo (plate_N) manda: é a mesma
    # identidade que a varredura de disco e a memória da
    # sessão usam, então evento, arquivo e memória da mesma
    # mesa não duplicam. O índice do evento (não documentado
    # no fatiamento) só entra sem número.
    numero = _numero_placa(caminho)
    if numero is not None:
        return ("placa", numero)
    pasta = os.path.dirname(os.path.abspath(caminho or ""))
    if isinstance(indice, int) and indice >= 0:
        return (pasta, "indice", indice)
    return (pasta, "arquivo", os.path.basename(caminho or "").lower())


def _ordem_mesa(chave):
    """Ordem das mesas no lote: placa 1, 2, 3...; resto depois."""
    if chave and chave[0] == "placa":
        return (0, chave[1], "")
    return (1, 0, str(chave))


def somar_fatiamentos(lista):
    """Soma gramas e tempo das mesas do lote numa conta só.

    Preço do filamento: média ponderada pelas gramas de cada mesa
    (mesas podem usar filamentos de preços diferentes); sem
    gramas, o primeiro preço conhecido. Nome do objeto: o
    primeiro nome válido na ordem das mesas - nunca nome de
    placa genérico (já filtrado na leitura de cada arquivo).
    """
    mesas = [d for d in (lista or []) if d]
    if not mesas:
        return {}
    total = {"mesas": len(mesas)}
    gramas = [d["gramas"] for d in mesas if d.get("gramas") is not None]
    if gramas:
        total["gramas"] = round(sum(gramas), 2)
    segundos = [d["segundos"] for d in mesas if d.get("segundos")]
    if segundos:
        total["segundos"] = sum(segundos)
    precos = [
        (d["preco_kg"], d.get("gramas") or 0)
        for d in mesas if d.get("preco_kg")
    ]
    if precos:
        peso = sum(g for _p, g in precos)
        if peso > 0:
            total["preco_kg"] = round(
                sum(p * g for p, g in precos) / peso, 2
            )
        else:
            total["preco_kg"] = precos[0][0]
    for chave in ("nome_objeto", "impressora_nome", "filamento_nome"):
        for d in mesas:
            if d.get(chave):
                total[chave] = d[chave]
                break
    if total.get("nome_objeto"):
        total["nome_sugerido"] = total["nome_objeto"]
    return total


def _detalhe_placas(lote, nomes_placas=None):
    """Lista por placa do lote para o dropdown da página.

    [{numero, nome, gramas, segundos, preco_kg}] na ordem das
    mesas; numero é a posição (1, 2, 3...), nome é o nome da
    placa no Orca quando o G-code/evento o traz (senão None e
    a página mostra "Placa {numero}"). Só com 2+ placas.
    """
    if not lote or len(lote) < 2:
        return []
    detalhe = []
    for pos, chave in enumerate(sorted(lote, key=_ordem_mesa), 1):
        dados_mesa = lote[chave] or {}
        nome = dados_mesa.get("nome_placa")
        if not nome and nomes_placas and chave[0] == "placa":
            nome = nomes_placas.get(chave[1])
        item = {"numero": pos, "nome": nome or None}
        for campo in ("gramas", "segundos", "preco_kg"):
            if dados_mesa.get(campo) is not None:
                item[campo] = dados_mesa[campo]
        detalhe.append(item)
    return detalhe


def _com_detalhe_placas(dados, lote, nomes_placas=None):
    if dados:
        dados["placas_detalhe"] = _detalhe_placas(lote, nomes_placas)
    return dados


def _arquivos_gcode_temp():
    """Todos os .gcode temporários com caminho e horário."""
    achados = []
    for raiz, _pastas, arquivos in os.walk(_RAIZ_TEMP):
        for nome in arquivos:
            if nome.lower().endswith(".gcode"):
                caminho = os.path.join(raiz, nome)
                try:
                    achados.append((os.path.getmtime(caminho), caminho))
                except OSError:
                    continue
    return achados


def _lote_de_arquivos(mtime_ref, com_mtime=False, desde=0.0):
    """Mesas recentes da pasta de sessão, por índice.

    Varre as subpastas (cada job/projeto grava na sua), fica
    com o arquivo mais novo de cada número de placa dentro
    da janela generosa em volta da referência e nunca antes
    de `desde` (início da sessão/projeto: placa de outro
    projeto fatiada antes não ressuscita). Do resultado, só
    a sequência contígua de placas em volta da placa do
    arquivo mais próximo da referência: placa velha solta
    além de um buraco de numeração fica fora. Devolve
    {chave_da_mesa: dados} na ordem das mesas (com
    com_mtime, {chave: (dados, mtime)}).
    """
    piso = max(mtime_ref - _JANELA_LOTE_ARQUIVOS_S, desde or 0.0)
    teto = mtime_ref + _JANELA_LOTE_ARQUIVOS_S
    candidatos = []
    for mtime, caminho in _arquivos_gcode_temp():
        if mtime < piso or mtime > teto:
            continue
        n = _numero_placa(caminho)
        if n is None or n > 36:  # teto de mesas do Orca
            continue
        candidatos.append((mtime, caminho, n))
    if not candidatos:
        return {}
    # Mesma pasta de sessão do arquivo de referência (o mais
    # próximo do horário): índice de mesa só é comparável
    # dentro da sessão - outra sessão/projeto tem os mesmos
    # índices 0, 1, 2 com outras peças.
    _mt, caminho_ref, _n = min(
        candidatos,
        key=lambda c: (c[0] > mtime_ref, abs(c[0] - mtime_ref)),
    )
    pasta_ref = _pasta_sessao(caminho_ref)
    da_sessao = [
        c for c in candidatos if _pasta_sessao(c[1]) == pasta_ref
    ]
    if da_sessao:
        candidatos = da_sessao
    por_numero = {}
    for mtime, caminho, n in candidatos:
        if n not in por_numero or mtime > por_numero[n][0]:
            por_numero[n] = (mtime, caminho)
    if not por_numero:
        return {}
    # Âncora: a placa do arquivo mais novo que não passe da
    # referência (ou o mais próximo dela); a sequência
    # contígua em volta dela é o lote.
    ancora = min(
        por_numero,
        key=lambda n: (
            por_numero[n][0] > mtime_ref,
            abs(por_numero[n][0] - mtime_ref),
        ),
    )
    numeros = {ancora}
    n = ancora - 1
    while n in por_numero:
        numeros.add(n)
        n -= 1
    n = ancora + 1
    while n in por_numero:
        numeros.add(n)
        n += 1
    mesas = {}
    for n in sorted(numeros):  # nome vem da 1ª mesa
        mtime, caminho = por_numero[n]
        try:
            dados = ler_arquivo_gcode(caminho)
        except OSError:
            dados = None
        if dados:
            mesas[("placa", n)] = (
                (dados, mtime) if com_mtime else dados
            )
    return mesas


def _irmaos_recentes(caminho_ref, desde=0.0):
    """Mesas recentes em volta do G-code exportado.

    Vale mesmo se o exportado não for plate_N (nome de
    arquivo diferente): a referência é o horário dele.
    """
    try:
        mtime_ref = os.path.getmtime(caminho_ref)
    except OSError:
        return {}
    return _lote_de_arquivos(mtime_ref, desde=desde)


def _cluster_rajada(mtimes):
    """Chaves dos arquivos em rajada em volta do mais novo.

    Agrupa por horário: a partir do arquivo mais novo, entram
    os que estiverem a até _JANELA_RAJADA_S do anterior mais
    próximo (corrente). Rajada com 2+ mesas distintas é a
    assinatura do "fatiar tudo" no disco; arquivo isolado
    (pausa de clique antes dele) é fatiamento de uma placa.
    """
    ordenados = sorted(mtimes.items(), key=lambda kv: kv[1],
                         reverse=True)
    if not ordenados:
        return set()
    cluster = {ordenados[0][0]}
    anterior = ordenados[0][1]
    for chave, mtime in ordenados[1:]:
        if anterior - mtime <= _JANELA_RAJADA_S:
            cluster.add(chave)
            anterior = mtime
        else:
            break
    return cluster


def ler_lote_recente(desde=0.0):
    """Lê o último fatiamento dos arquivos, somando as mesas.

    Agrupa os temporários recentes (.pid.indice.gcode)
    temporária (subpastas incluídas, um por número de placa).
    Devolve (dados, mtime_do_mais_recente) para comparar com
    o cache de eventos e nunca mostrar leitura mais velha
    que o disco.
    """
    detalhe = ler_lote_recente_detalhado(desde=desde)
    return detalhe["dados"], detalhe["mtime"]


def ler_lote_recente_detalhado(desde=0.0):
    """Como ler_lote_recente, com as mesas e horários separados.

    Devolve {"dados": soma, "mtime": horário do arquivo mais
    novo, "mesas": {chave: dados}, "mtimes": {chave: mtime}}.
    Quem relê pelo botão usa os horários por mesa para saber
    o que é arquivo novo desde a leitura em cache: uma placa
    nova sozinha troca os valores; várias placas novas somam
    (fatiar tudo com evento perdido). `desde` corta arquivo
    anterior ao início da sessão/projeto.
    """
    vazio = {"dados": {}, "mtime": 0.0, "mesas": {}, "mtimes": {}}
    achados = [
        (mtime, caminho)
        for mtime, caminho in _arquivos_gcode_temp()
        if mtime >= (desde or 0.0)
    ]
    if not achados:
        return vazio
    achados.sort(reverse=True)
    mtime, mais_recente = achados[0]
    com_mtime = _lote_de_arquivos(mtime, com_mtime=True, desde=desde)
    if com_mtime:
        mesas = {
            chave: dados for chave, (dados, _mt) in com_mtime.items()
        }
        return {
            "dados": _com_detalhe_placas(
                somar_fatiamentos(list(mesas.values())), mesas
            ),
            "mtime": max(
                [mtime] + [mt for _d, mt in com_mtime.values()]
            ),
            "mesas": mesas,
            "mtimes": {
                chave: mt for chave, (_dados, mt) in com_mtime.items()
            },
        }
    # Nenhuma mesa recente: lê só o arquivo mais novo,
    # qualquer que seja o nome dele.
    try:
        dados_mesa = ler_arquivo_gcode(mais_recente)
    except OSError:
        dados_mesa = None
    if not dados_mesa:
        return vazio
    chave = _chave_mesa(mais_recente)
    return {
        "dados": _com_detalhe_placas(
            somar_fatiamentos([dados_mesa]), {chave: dados_mesa}
        ),
        "mtime": mtime,
        "mesas": {chave: dados_mesa},
        "mtimes": {chave: mtime},
    }

PAGINA = r"""
<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>Calculadora de Preços</title>
<style>
  :root { color-scheme: dark;
    --fundo:#17191d; --texto:#e8eaed; --forte:#ffffff; --suave:#a7adb8;
    --rotulo:#c3c9d4; --dica:#8b929e; --cartao:#1e2127; --borda:#31363f;
    --campo:#23262d; --campo-borda:#3a3f4a; --celula:#d5d9e0; --linha:#2b3038;
    --verde:#26a69a; --verde-hover:#2ec4b6; --verde-texto:#03211d; --verde-titulo:#2ec4b6;
    --status-bg:#1f2a24; --status-borda:#2e5c44; --status-texto:#b9e8cf;
    --aviso-bg:#2c2618; --aviso-borda:#6b5a26; --aviso-texto:#f0dcab;
    --custo-bg:#26221a; --custo-borda:#8a6d2f; --custo-rotulo:#e8c877; --custo-numero:#ffb340;
    --preco-bg:#122723; --preco-borda:#009688; --preco-rotulo:#7fd8cf; --preco-numero:#2ec4b6;
    --excluir-borda:#6b3a3a; --excluir-texto:#e8a0a0; --excluir-hover:#2c1a1a;
    --tip-bg:#2b3038; --tip-texto:#e8eaed; --tip-borda:#454c59; }
  html[data-tema="claro"] { color-scheme: light;
    --fundo:#f4f5f7; --texto:#1c1f24; --forte:#111318; --suave:#5a6270;
    --rotulo:#3c434e; --dica:#6b7280; --cartao:#ffffff; --borda:#d8dce2;
    --campo:#ffffff; --campo-borda:#c3c9d4; --celula:#2b3038; --linha:#e4e7ec;
    --verde:#00796b; --verde-hover:#00695c; --verde-texto:#ffffff; --verde-titulo:#00695c;
    --status-bg:#e3f4ea; --status-borda:#7fc79c; --status-texto:#14532d;
    --aviso-bg:#fdf3d7; --aviso-borda:#d9b84a; --aviso-texto:#6b5410;
    --custo-bg:#fdf6e3; --custo-borda:#d9a83c; --custo-rotulo:#8a6210; --custo-numero:#9c6206;
    --preco-bg:#e5f0ee; --preco-borda:#009688; --preco-rotulo:#00695c; --preco-numero:#00695c;
    --excluir-borda:#d8a0a0; --excluir-texto:#b3261e; --excluir-hover:#fdecec;
    --tip-bg:#ffffff; --tip-texto:#1c1f24; --tip-borda:#c3c9d4; }

  * { box-sizing: border-box; }
  /* Fundo explícito cobrindo a aba inteira: sem isso, com o tema
     forçado diferente do Orca, o host mantém o fundo dele por trás
     do conteúdo (bug da 0.3.4: claro forçado com fundo escuro). */
  html { min-height: 100%; background: var(--fundo); }
  html[data-tema="claro"], html[data-tema="claro"] body {
    background: #f4f5f7 !important; }
  html[data-tema="escuro"], html[data-tema="escuro"] body {
    background: #17191d !important; }
  html, body { max-width: 100%; overflow-x: hidden; }
  body { font-family: "Segoe UI", sans-serif; margin: 0;
         padding: clamp(10px, 3vw, 22px);
         min-height: 100vh;
         background: var(--fundo); color: var(--texto); }
  /* Teto bem generoso para aproveitar a tela toda: 1560px só
     evita esparramar demais em ultrawide; abaixo disso o
     conteúdo usa a largura toda. */
  .caixa { max-width: 1560px; width: 100%; margin: 0 auto; min-width: 0; }
  img, svg { max-width: 100%; }
  h1 { font-size: clamp(19px, 4.5vw, 23px); margin: 0 0 5px 0; color: var(--forte);
       display: flex; align-items: center; gap: 11px; flex-wrap: wrap; }
  h1 .verde { color: var(--verde-titulo); }
  /* Bandeirinha do Brasil na frente do título, levemente
     inclinada (-15 graus). */
  h1 .bandeira-titulo { width: 30px; height: 21px; flex: none; display: block;
                        border-radius: 3px; transform: rotate(-15deg);
                        margin: 3px 1px 3px 3px; }
  /* Frase do público brasileiro logo abaixo do título, com um
     pouquinho mais de destaque, sem poluir o resultado. */
  p.publico-br { margin: 0 0 4px 0; color: var(--texto);
                 font-size: 13.5px; font-weight: 600; line-height: 1.45; }
  p.sub { margin: 0 0 14px 0; color: var(--suave); font-size: 13px;
          line-height: 1.45; }
  /* Leitura do fatiamento: sem tarja permanente. Só um botão
     discreto nas Configurações e um avisinho pequeno se falhar. */
  .leitura-acoes { display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
                   margin-top: 20px; }
  .btn-discreto { display: inline-flex; align-items: center; background: transparent;
                  border: 1px solid var(--preco-borda); color: var(--preco-rotulo);
                  border-radius: 8px; padding: 8px 14px; font-size: 14px; cursor: pointer; }
  .btn-discreto:hover { background: var(--preco-bg); }
  #status_texto { font-size: 13px; color: var(--suave);
                  transition: opacity .35s ease; }
  #status_texto.aviso { background: var(--aviso-bg); border: 1px solid var(--aviso-borda);
                        color: var(--aviso-texto); border-radius: 8px; padding: 6px 10px; }
  #status_texto[hidden] { display: none; }
  /* Mensagem transitória expirando: fade discreto antes
     de sumir, igual nos dois elementos de status. */
  #status_texto.sumindo, #pecas_aviso.sumindo { opacity: 0; }
  /* Rodapé discreto das Configurações: versão instalada sem
     precisar abrir a janela de Plugins.
     Pequeno e suave nos dois temas, sem competir com os campos;
     a tela principal continua limpa, sem rodapé. */
  .rodape-versao { margin: 26px 0 2px 0; padding-top: 12px;
                   border-top: 1px solid var(--linha);
                   color: var(--dica); font-size: 12px; line-height: 1.45; }
  .grade { display: grid; gap: 14px 22px;
           grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); }
  .grade > div { min-width: 0; }
  label { display: block; font-size: 13px; margin-bottom: 5px; color: var(--rotulo); }
  input, select { width: 100%; min-width: 0; padding: 9px 10px; font-size: 15px; color: var(--forte);
                  background: var(--campo); border: 1px solid var(--campo-borda); border-radius: 8px; }
  input:focus, select:focus { outline: none; border-color: var(--verde); }
  .tempo { display: grid; grid-template-columns: minmax(0,1fr) minmax(0,1fr); gap: 8px; }
  .dica { font-size: 12px; color: var(--dica); margin-top: 5px; }
  /* Notinha "{n} mesas somadas": amarelinho no mesmo tom do
     nome da peça ao lado de "Resultado" (--custo-numero:
     #ffb340 no escuro, #9c6206 legível no claro). */
  .dica-mesas { color: var(--custo-numero); }
  /* Linha informativa "Quantidade de placas" na lista de
     custos: mesmo amarelinho, fora do gráfico e da conta. */
  .resultado-itens tr.linha-placas td,
  .resultado-itens tr.linha-placas td.valor { color: var(--custo-numero); }
  /* Setinha que abre a lista de placas (dropdown fechado por
     padrão, para a lista de custos continuar clean). */
  .btn-placas { background: transparent; border: none; cursor: pointer;
                color: var(--custo-numero); font-size: 13px; line-height: 1;
                padding: 2px 4px; margin-inline-start: 2px;
                vertical-align: baseline; }
  .btn-placas .seta { display: inline-block; transition: transform .15s ease; }
  .btn-placas[aria-expanded="true"] .seta { transform: rotate(90deg); }
  /* Lista de placas aberta: altura delimitada no tamanho
     padrão atual da lista de custos (9 fileiras); passando
     disso, aparece o scrollzinho e a tela não estica. */
  .placas-lista { max-height: 288px; overflow-y: auto;
                  padding-inline-start: 14px; }
  .placa-item { display: flex; justify-content: space-between; gap: 12px;
                padding: 5px 4px; border-bottom: 1px solid var(--linha);
                font-size: 14px; color: var(--celula); }
  .placa-item:last-child { border-bottom: none; }
  .placa-item .placa-info { color: var(--suave); white-space: nowrap; }
  .placa-item .placa-valor { color: var(--custo-numero);
                             font-variant-numeric: tabular-nums;
                             white-space: nowrap; }
  .placas-dica { padding-inline-start: 14px; }
  /* Notinha visível: embalagem/extras são da
     mesa/lote inteiro; ao multiplicar as peças, o valor precisa
     acompanhar a quantidade nova. Discreta, com barrinha verde
     no início (lógica, espelha no árabe RTL). */
  .dica-lote { grid-column: 1 / -1; margin-top: -4px; line-height: 1.45;
               padding-inline-start: 10px;
               border-inline-start: 3px solid var(--verde); }
  .cartao { background: var(--cartao); border: 1px solid var(--borda); border-radius: 12px;
            padding: 16px 18px; }
  table { width: 100%; border-collapse: collapse; font-size: 15px; }
  td { padding: 7px 4px; border-bottom: 1px solid var(--linha); color: var(--celula); }
  td.valor { text-align: end; font-variant-numeric: tabular-nums; color: var(--forte); }
  .destaques { display: grid; gap: 14px; margin-top: 16px;
               grid-template-columns: repeat(auto-fit, minmax(min(210px, 100%), 1fr)); }
  .destaque { border-radius: 12px; padding: 24px 16px; text-align: center;
              min-height: 118px; min-width: 0; display: flex; flex-direction: column;
              align-items: center; justify-content: center; }
  .destaque .rotulo { font-size: 15px; text-transform: uppercase; letter-spacing: .06em;
                      line-height: 1.3; }
  .destaque .numero { font-size: clamp(26px, 6vw, 36px); font-weight: 700; margin-top: 8px; line-height: 1.15;
                      font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
  .custo { background: var(--custo-bg); border: 1px solid var(--custo-borda); }
  .custo .rotulo { color: var(--custo-rotulo); }
  .custo .numero { color: var(--custo-numero); }
  .preco { background: var(--preco-bg); border: 1px solid var(--preco-borda); }
  .preco .rotulo { color: var(--preco-rotulo); }
  .preco .numero { color: var(--preco-numero); }
  h2 { font-size: 16px; margin: 22px 0 12px 0; color: var(--forte); }
  h2 .verde { color: var(--verde-titulo); }
  /* "Resultado - nome da peça": nome
     ao lado do título, em amarelinho no mesmo tom do número
     do cartão Custo total (variável --custo-numero: #ffb340
     no escuro, #9c6206 legível no claro). Nome longo corta
     com reticências sem empurrar o layout; o traço é ::before
     no início lógico, então espelha certo no árabe RTL e some
     junto quando não há nome (span hidden). */
  h2.titulo-resultado { display: flex; align-items: center; min-width: 0; }
  h2.titulo-resultado > span[data-i18n] { flex: none; }
  .resultado-nome-peca { color: var(--custo-numero); min-width: 0;
                         margin-inline-start: .4em; overflow: hidden;
                         text-overflow: ellipsis; white-space: nowrap;
                         unicode-bidi: isolate; }
  .resultado-nome-peca::before { content: "— "; color: var(--suave); }
  .resultado-nome-peca[hidden] { display: none; }
  .nota { margin-top: 16px; font-size: 13px; color: var(--dica); line-height: 1.55; }
  .pecas-topo { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
  .pecas-topo .campo-nome { flex: 1 1 min(260px, 100%); min-width: 0; }
  .btn-salvar { background: var(--verde); color: var(--verde-texto); border: none; border-radius: 8px;
                padding: 10px 18px; font-size: 15px; font-weight: 600; cursor: pointer; }
  .btn-salvar:hover { background: var(--verde-hover); }
  #pecas_aviso { font-size: 13px; color: var(--preco-rotulo); margin-top: 10px; min-height: 18px;
                 transition: opacity .35s ease; }
  #pecas_aviso.erro { color: var(--aviso-texto); }
  .peca { display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
          padding: 10px 4px; border-bottom: 1px solid var(--linha); }
  .peca:last-child { border-bottom: none; }
  .peca-info { flex: 1 1 min(240px, 100%); min-width: 0; }
  .peca-nome { font-size: 15px; font-weight: 600; color: var(--forte); overflow-wrap: anywhere; }
  .peca-detalhe { font-size: 13px; color: var(--suave); margin-top: 2px;
                  font-variant-numeric: tabular-nums; }
  .btn-peca { background: transparent; border: 1px solid var(--preco-borda); color: var(--preco-rotulo);
              border-radius: 8px; padding: 7px 14px; font-size: 14px; cursor: pointer; }
  .btn-peca:hover { background: var(--preco-bg); }
  .btn-peca.excluir { border-color: var(--excluir-borda); color: var(--excluir-texto); }
  .btn-peca.excluir:hover { background: var(--excluir-hover); }
  .sem-pecas { font-size: 14px; color: var(--dica); padding: 6px 4px; }
  .pecas-backup { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 12px; }
  .pecas-backup .btn-peca { display: inline-flex; align-items: center; }
  .abas { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 18px 0; border-bottom: 1px solid var(--borda); }
  .aba-btn { background: transparent; border: 1px solid transparent; border-bottom: none;
             color: var(--suave); font-size: clamp(14px, 4vw, 16px); font-weight: 600; cursor: pointer;
             padding: 10px clamp(8px, 3vw, 22px); border-radius: 10px 10px 0 0;
             margin-bottom: -1px; flex: 1 1 0; min-width: 0;
             white-space: normal; overflow-wrap: anywhere; }
  .aba-btn:hover { color: var(--forte); }
  .aba-btn.ativa { background: var(--cartao); border-color: var(--borda);
                   color: var(--verde-titulo); box-shadow: inset 0 3px 0 var(--verde); }
  .painel[hidden] { display: none; }
  .icone { width: 16px; height: 16px; flex: none; vertical-align: -3px; margin-inline-end: 7px; }
  .aba-btn .icone { width: 17px; height: 17px; color: var(--verde-titulo); }
  h2 .icone { width: 18px; height: 18px; color: var(--verde-titulo); }
  .grafico-titulo .icone { width: 14px; height: 14px; margin-inline-end: 5px; color: var(--verde-titulo); }
  .btn-salvar, .btn-peca { display: inline-flex; align-items: center; }
  .btn-peca .icone { width: 14px; height: 14px; margin-inline-end: 6px; }
  label .icone { width: 14px; height: 14px; margin-inline-end: 6px; color: var(--verde-titulo); }
  /* Gráfico com mais destaque à esquerda; a listinha de itens
     fica discreta ao lado, sem competir com ele. */
  .resultado-grade { display: grid; align-items: start; gap: 8px 28px;
                     grid-template-columns: minmax(0, 1.15fr) minmax(0, .85fr); }
  .resultado-grade > div { min-width: 0; }
  .resultado-itens { min-width: 0; }
  .resultado-itens table { font-size: 13.5px; }
  .resultado-itens td { padding: 5px 4px; color: var(--suave); }
  .resultado-itens td.valor { color: var(--celula); white-space: nowrap; }
  .grafico { text-align: center; min-width: 0; }
  .grafico-topo { display: flex; align-items: center; justify-content: space-between;
                  gap: 10px; flex-wrap: wrap; margin: 4px 0 10px 0; }
  .grafico-tipo { display: inline-flex; border: 1px solid var(--borda);
                  border-radius: 999px; overflow: hidden; }
  .grafico-tipo button { background: transparent; border: none; cursor: pointer;
                         color: var(--suave); font-size: 12.5px; font-weight: 600;
                         padding: 5px 12px; }
  .grafico-tipo button.ativa { background: var(--preco-bg); color: var(--verde-titulo); }
  /* Colunas em pé: coluninhas verticais, valor/% em cima e nome
     embaixo, para ver de cara qual custo está mais alto/baixo. */
  .colunas { display: flex; align-items: stretch; gap: clamp(3px, 1.5vw, 10px);
             height: clamp(190px, 42vw, 216px); padding-top: 2px; }
  .coluna { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column;
            align-items: center; }
  /* Valor com altura fixa de duas linhas: mesmo se o valor
     quebrar em janela estreita, o trilho (e a base) de todas
     as colunas continua alinhado. */
  .coluna-valor { font-size: clamp(10px, 2.8vw, 11.5px); font-weight: 700; color: var(--forte);
                  font-variant-numeric: tabular-nums; text-align: center;
                  line-height: 1.25; overflow-wrap: anywhere;
                  min-height: 2.5em; display: flex; align-items: flex-end;
                  justify-content: center; width: 100%; }
  .coluna-pct { font-size: 11px; color: var(--suave); line-height: 1.3;
                font-variant-numeric: tabular-nums; white-space: nowrap; }
  .coluna-trilho { flex: 1 1 auto; width: 100%; display: flex;
                   align-items: flex-end; justify-content: center;
                   border-bottom: 2px solid var(--borda); margin-top: 4px;
                   min-height: 0; }
  .coluna-preenchida { width: min(34px, 78%); border-radius: 6px 6px 0 0;
                       min-height: 3px; }
  /* Nome curto com altura fixa de duas linhas, preso logo abaixo
     da base: nenhum rótulo sobe nem desalinha dos outros. */
  .coluna-nome { font-size: clamp(10px, 2.8vw, 11.5px); color: var(--celula); text-align: center;
                 line-height: 1.25; margin-top: 6px; height: 2.6em;
                 display: flex; align-items: flex-start; justify-content: center;
                 width: 100%; overflow: hidden;
                 overflow-wrap: anywhere; hyphens: auto; }
  .grafico-titulo { font-size: 13px; font-weight: 700; text-transform: uppercase;
                    letter-spacing: .06em; color: var(--verde-titulo);
                    margin: 0; text-align: start; }
  .grafico svg { width: min(248px, 100%); height: auto; }
  /* Gráfico de área: ocupa a largura toda do gráfico (responsivo
     pelo viewBox), área no verde do Orca e ponto por custo. */
  .grafico svg.grafico-area { width: 100%; }
  .grafico .area-pct { fill: var(--forte); font-size: 10.5px; font-weight: 700;
                       font-variant-numeric: tabular-nums; }
  .grafico .centro { fill: var(--forte); font-size: 15px; font-weight: 700;
                     font-variant-numeric: tabular-nums; }
  .legenda { text-align: start; margin-top: 10px; }
  .legenda-item { display: flex; align-items: center; gap: 8px; font-size: 13px;
                  padding: 3px 2px; color: var(--celula); flex-wrap: wrap; }
  .legenda-cor { width: 11px; height: 11px; border-radius: 3px; flex: none; }
  .legenda-nome { flex: 1 1 90px; min-width: 0; overflow-wrap: anywhere; }
  .legenda-valor { color: var(--forte); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .legenda-pct { color: var(--suave); font-variant-numeric: tabular-nums;
                 white-space: nowrap; text-align: end; }
  .legenda-vazia { font-size: 13px; color: var(--dica); text-align: center; padding: 6px 0; }
  #tooltip { position: fixed; z-index: 50; max-width: min(300px, calc(100vw - 16px)); pointer-events: none;
             background: var(--tip-bg); color: var(--tip-texto);
             border: 1px solid var(--tip-borda); border-radius: 8px;
             padding: 8px 11px; font-size: 13px; line-height: 1.45;
             box-shadow: 0 6px 18px rgba(0,0,0,.28); opacity: 0;
             transition: opacity .12s ease; }
  #tooltip.visivel { opacity: 1; }
  /* Avisinho (toast) ao trocar o idioma: no topo da aba
     (0.6.0, pedido do Allan; antes ficava no rodapé), no canto
     superior direito para não cobrir o título com a bandeirinha
     nem o seletor de idioma; some sozinho ou no x. Fundo no
     verde do Orca (tom mais escuro da mesma família, #00695c,
     para a letra amarelo-âmbar #ffe082 ter contraste de 5,1:1;
     sobre o #009688 puro o amarelo ficava em ~2,8:1) e borda
     no verde #26a69a, nos dois temas. */
  .toast-idioma { position: fixed; inset-inline-end: 16px; top: 14px; z-index: 70;
                  transform: translateY(-10px); opacity: 0;
                  width: min(430px, calc(100vw - 24px));
                  display: flex; align-items: flex-start; gap: 10px;
                  background: #00695c; color: #ffe082; font-weight: 600;
                  border: 1.5px solid #26a69a; border-radius: 10px;
                  padding: 11px 12px 11px 14px; font-size: 14px; line-height: 1.45;
                  box-shadow: 0 10px 28px rgba(0,0,0,.35);
                  transition: opacity .18s ease, transform .18s ease; }
  .toast-idioma[hidden] { display: none; }
  .toast-idioma.visivel { opacity: 1; transform: translateY(0); }
  .toast-idioma .icone { color: #ffeb3b; margin: 2px 0 0 0; }
  #toast_idioma_texto { flex: 1 1 auto; min-width: 0; }
  #toast_idioma_fechar { flex: none; background: transparent; border: none;
                         color: #ffe082; cursor: pointer; padding: 2px;
                         border-radius: 6px; line-height: 0; }
  #toast_idioma_fechar:hover { color: #ffffff; background: rgba(255,255,255,.18); }
  #toast_idioma_fechar .icone { width: 15px; height: 15px; margin: 0; color: inherit; }
  /* Avisinho de peça salva reconhecida: mesmo toast
     verde/amarelo no topo, com botões Carregar / Agora não.
     Não some sozinho - espera a pessoa decidir ou fechar no x. */
  .toast-peca-conteudo { flex: 1 1 auto; min-width: 0; display: flex;
                         flex-direction: column; gap: 9px; }
  .toast-peca-acoes { display: flex; flex-wrap: wrap; gap: 8px; }
  .toast-peca-btn { font: inherit; font-size: 13.5px; font-weight: 700;
                    cursor: pointer; border-radius: 7px; padding: 6px 13px;
                    background: transparent; color: #ffe082;
                    border: 1.5px solid rgba(255,224,130,.75); }
  .toast-peca-btn:hover { background: rgba(255,255,255,.16); color: #ffffff; }
  .toast-peca-btn.principal { background: #ffe082; color: #004d40;
                              border-color: #ffe082; }
  .toast-peca-btn.principal:hover { background: #ffecb3; color: #004d40; }
  #toast_peca_fechar { flex: none; background: transparent; border: none;
                       color: #ffe082; cursor: pointer; padding: 2px;
                       border-radius: 6px; line-height: 0; }
  #toast_peca_fechar:hover { color: #ffffff; background: rgba(255,255,255,.18); }
  #toast_peca_fechar .icone { width: 15px; height: 15px; margin: 0; color: inherit; }
  @media (max-width: 560px) {
    .toast-idioma { left: 12px; right: 12px; top: 10px; width: auto;
                    font-size: 13.5px; }
    h1 .bandeira-titulo { width: 26px; height: 18px; }
  }
  /* Seletor de idioma próprio, com bandeirinhas SVG: o <select>
     nativo não aceita desenho nas opções e emoji de bandeira no
     Windows vira duas letrinhas. Mesmo visual dos outros campos. */
  .seletor-idioma { position: relative; min-width: 0; }
  .idioma-btn { width: 100%; min-width: 0; display: flex; align-items: center;
                gap: 9px; padding: 9px 10px; font-size: 15px; font-family: inherit;
                color: var(--forte); background: var(--campo);
                border: 1px solid var(--campo-borda); border-radius: 8px;
                cursor: pointer; text-align: start; }
  .idioma-btn:focus-visible, .idioma-btn.aberto {
    outline: none; border-color: var(--verde); }
  .idioma-btn .idioma-nome { flex: 1 1 auto; min-width: 0;
                             white-space: nowrap; overflow: hidden;
                             text-overflow: ellipsis; }
  .idioma-btn .setinha { width: 15px; height: 15px; flex: none;
                         color: var(--suave); margin: 0;
                         transition: transform .15s ease; }
  .idioma-btn.aberto .setinha { transform: rotate(180deg); }
  .bandeira { width: 20px; height: 14px; flex: none; display: block;
              border-radius: 3px; }
  #idioma_bandeira { display: inline-flex; flex: none; }
  .idioma-lista { position: absolute; top: calc(100% + 6px); left: 0; right: 0;
                  z-index: 60; background: var(--cartao);
                  border: 1px solid var(--campo-borda); border-radius: 10px;
                  padding: 6px; box-shadow: 0 10px 28px rgba(0,0,0,.35);
                  max-height: min(330px, 65vh); overflow-y: auto; }
  .idioma-lista[hidden] { display: none; }
  .idioma-opcao { width: 100%; min-width: 0; display: flex; align-items: center;
                  gap: 9px; padding: 8px 9px; border: none; border-radius: 7px;
                  background: transparent; color: var(--texto);
                  font-size: 15px; font-family: inherit; cursor: pointer;
                  text-align: left; }
  .idioma-opcao .idioma-nome { flex: 1 1 auto; min-width: 0;
                               white-space: nowrap; overflow: hidden;
                               text-overflow: ellipsis; }
  .idioma-opcao:hover, .idioma-opcao:focus-visible {
    background: var(--preco-bg); outline: none; }
  .idioma-opcao.ativa { background: var(--preco-bg);
                        color: var(--verde-titulo); font-weight: 600; }
  .idioma-opcao .marca { flex: none; width: 16px; height: 16px; margin: 0;
                         color: var(--verde-titulo); visibility: hidden; }
  .idioma-opcao.ativa .marca { visibility: visible; }
  /* Árabe: dir="rtl" espelha o layout (flex/grid e as
     propriedades lógicas acima cuidam da maior parte). Ajustes:
     letter-spacing desconecta as letras árabes, então sai nos
     títulos em caixa alta; campos numéricos/de dinheiro ficam
     LTR e alinhados à esquerda, como é comum em interfaces
     árabes (algarismos ocidentais, ver LOCAIS). */
  html[dir="rtl"] .destaque .rotulo,
  html[dir="rtl"] .grafico-titulo { letter-spacing: normal;
                                    text-transform: none; }
  html[dir="rtl"] input[type="number"],
  html[dir="rtl"] input.dinheiro { direction: ltr; text-align: left; }
  /* Responsivo: em janela estreita tudo empilha e encolhe sem
     cortar, sem sobrepor e sem rolagem horizontal. */
  @media (max-width: 760px) {
    .resultado-grade { grid-template-columns: minmax(0, 1fr); }
    .resultado-itens { margin-top: 14px; }
    .grafico svg { width: min(248px, 88vw); }
    .grafico svg.grafico-area { width: 100%; }
  }
  @media (max-width: 560px) {
    .cartao { padding: 13px 12px; }
    .grade { gap: 12px 14px; }
    .grafico-topo { justify-content: center; text-align: center; }
    .grafico-titulo { text-align: center; width: 100%; }
    .grafico-tipo { max-width: 100%; flex-wrap: wrap; justify-content: center;
                    border-radius: 12px; }
    .grafico-tipo button { padding: 5px 9px; font-size: 12px; }
    .pecas-topo .btn-salvar { flex: 1 1 100%; justify-content: center; }
    .peca .btn-peca { flex: 1 1 0; justify-content: center; }
    .leitura-acoes .btn-discreto { flex: 1 1 100%; justify-content: center; }
    td { overflow-wrap: anywhere; }
    .resultado-itens td.valor { white-space: normal; }
  }
  @media (max-width: 460px) {
    .destaques { grid-template-columns: minmax(0, 1fr); }
    .destaque { min-height: 96px; padding: 18px 12px; }
    .colunas { height: 196px; }
    .legenda-item { font-size: 12.5px; }
    input, select { font-size: 15px; padding: 9px 8px; }
  }
  /* Janela larga: o conteúdo se espalha pela largura toda da
     aba, com respiro - não é só esticar. Cartões, gráfico e
     campos crescem e se distribuem. Só min-width: a janela
     estreita acima continua como está. */
  @media (min-width: 900px) {
    .cartao { padding: 20px 24px; }
    .grafico svg { width: min(300px, 100%); }
    .grafico svg.grafico-area { width: 100%; }
    .colunas { height: 244px; }
    .destaque { min-height: 132px; }
    .destaque .numero { font-size: 40px; }
  }
  @media (min-width: 1100px) {
    body { padding: 26px clamp(28px, 3.5vw, 48px) 34px; }
    h1 { font-size: 27px; }
    p.publico-br { font-size: 14.5px; max-width: 110ch; }
    p.sub { font-size: 13.5px; max-width: 110ch; margin-bottom: 18px; }
    .abas { gap: 10px; }
    /* Abinhas com largura de aba, sem virar duas metades da tela. */
    .aba-btn { flex: 0 1 340px; font-size: 16px; padding: 11px 26px; }
    h2 { font-size: 18px; margin: 28px 0 14px 0; }
    .cartao { padding: 24px 28px; border-radius: 14px; }
    .resultado-grade { grid-template-columns: minmax(0, 1.25fr) minmax(0, .75fr);
                       gap: 12px 48px; }
    .grafico svg { width: min(360px, 100%); }
    .grafico svg.grafico-area { width: 100%; }
    .colunas { height: 284px; gap: 12px; }
    .coluna-preenchida { width: min(52px, 78%); }
    .coluna-valor, .coluna-nome { font-size: 12.5px; }
    /* Legenda em grade ao lado do gráfico maior, sem espremer. */
    .legenda { display: grid; gap: 2px 22px; margin-top: 14px;
               grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); }
    .legenda-item { font-size: 14px; padding: 5px 2px; }
    .resultado-itens table { font-size: 15.5px; }
    .resultado-itens td { padding: 9px 6px; }
    .destaques { gap: 20px; margin-top: 22px; }
    .destaque { min-height: 148px; padding: 32px 24px; border-radius: 14px; }
    .destaque .rotulo { font-size: 16px; }
    .destaque .numero { font-size: 46px; }
    /* Configurações: mais colunas de campos, com respiro. */
    .grade { gap: 18px 28px;
             grid-template-columns: repeat(auto-fit, minmax(min(262px, 100%), 1fr)); }
    label { font-size: 14px; }
    input, select, .idioma-btn { padding: 11px 12px; }
    .pecas-topo .campo-nome { flex: 1 1 min(460px, 100%); }
    /* Peças salvas em duas colunas, em vez de uma lista esticada. */
    #lista_pecas { display: grid; gap: 0 40px;
                   grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .sem-pecas { grid-column: 1 / -1; }
    .nota { max-width: 110ch; font-size: 14px; }
  }
  @media (min-width: 1500px) {
    .grafico svg { width: min(400px, 100%); }
    .grafico svg.grafico-area { width: 100%; }
    .colunas { height: 312px; }
    .destaque .numero { font-size: 52px; }
  }
  /* Tema claro reforçado: o CSS do Orca sobrescreve parte da
     página, então o claro usa !important; o escuro fica como
     está.
     Letras escuras/verde-escuras, íconezinhos pretos e caixas
     em verde suave legível. */
  html[data-tema="claro"] body { color: #1c1f24 !important; }
  html[data-tema="claro"] h1, html[data-tema="claro"] h2,
  html[data-tema="claro"] .peca-nome { color: #111318 !important; }
  html[data-tema="claro"] h1 .verde, html[data-tema="claro"] h2 .verde,
  html[data-tema="claro"] .aba-btn.ativa { color: #00695c !important; }
  html[data-tema="claro"] .resultado-nome-peca,
  html[data-tema="claro"] .dica-mesas,
  html[data-tema="claro"] tr.linha-placas td,
  html[data-tema="claro"] tr.linha-placas td.valor,
  html[data-tema="claro"] .btn-placas,
  html[data-tema="claro"] .placa-item .placa-valor {
    color: var(--custo-numero) !important; }
  html[data-tema="claro"] p.sub, html[data-tema="claro"] .dica,
  html[data-tema="claro"] .nota, html[data-tema="claro"] .peca-detalhe,
  html[data-tema="claro"] .sem-pecas, html[data-tema="claro"] .legenda-pct,
  html[data-tema="claro"] .coluna-pct { color: #4b5563 !important; }
  /* Título da divisão em negrito no verde escuro do Orca (claro). */
  html[data-tema="claro"] .grafico-titulo {
    color: #00695c !important; font-weight: 700 !important; }
  html[data-tema="claro"] label { color: #00695c !important; }
  html[data-tema="claro"] td, html[data-tema="claro"] .legenda-item,
  html[data-tema="claro"] .coluna-nome { color: #2b3038 !important; }
  html[data-tema="claro"] td.valor, html[data-tema="claro"] .legenda-valor,
  html[data-tema="claro"] .coluna-valor { color: #111318 !important; }
  html[data-tema="claro"] .grafico .centro { fill: #111318 !important; }
  html[data-tema="claro"] .grafico .area-pct { fill: #111318 !important; }
  html[data-tema="claro"] label .icone, html[data-tema="claro"] h2 .icone,
  html[data-tema="claro"] .aba-btn .icone,
  html[data-tema="claro"] .grafico-titulo .icone { color: #111318 !important; }
  html[data-tema="claro"] input, html[data-tema="claro"] select,
  html[data-tema="claro"] .idioma-btn {
    background: #e5f0ee !important; color: #14231a !important;
    border-color: #009688 !important; }
  html[data-tema="claro"] .idioma-lista {
    background: #ffffff !important; border-color: #009688 !important; }
  html[data-tema="claro"] .idioma-opcao { color: #14231a !important; }
  html[data-tema="claro"] .idioma-opcao:hover,
  html[data-tema="claro"] .idioma-opcao:focus-visible,
  html[data-tema="claro"] .idioma-opcao.ativa {
    background: #cce8e3 !important; }
  html[data-tema="claro"] .idioma-opcao.ativa { color: #00695c !important; }
  html[data-tema="claro"] .toast-idioma {
    background: #00695c !important; color: #ffe082 !important;
    border-color: #009688 !important; }
  html[data-tema="claro"] .toast-idioma .icone { color: #ffeb3b !important; }
  html[data-tema="claro"] #toast_idioma_fechar { color: #ffe082 !important; }
  html[data-tema="claro"] #toast_idioma_fechar .icone {
    color: inherit !important; }
  html[data-tema="claro"] #toast_idioma_fechar:hover {
    color: #ffffff !important; background: rgba(255,255,255,.18) !important; }
  html[data-tema="claro"] #toast_peca_fechar { color: #ffe082 !important; }
  html[data-tema="claro"] #toast_peca_fechar .icone {
    color: inherit !important; }
  html[data-tema="claro"] #toast_peca_fechar:hover {
    color: #ffffff !important; background: rgba(255,255,255,.18) !important; }
  html[data-tema="claro"] .toast-peca-btn {
    background: transparent !important; color: #ffe082 !important;
    border-color: rgba(255,224,130,.75) !important; }
  html[data-tema="claro"] .toast-peca-btn.principal {
    background: #ffe082 !important; color: #004d40 !important;
    border-color: #ffe082 !important; }
  html[data-tema="claro"] input::placeholder { color: #4b5563 !important; }
  html[data-tema="claro"] option { background: #ffffff; color: #14231a; }
  html[data-tema="claro"] .cartao, html[data-tema="claro"] .aba-btn.ativa {
    background: #ffffff !important; }
  html[data-tema="claro"] .aba-btn { color: #4b5563 !important; }
  html[data-tema="claro"] .grafico-tipo button { color: #4b5563 !important; }
  html[data-tema="claro"] .grafico-tipo button.ativa {
    background: #cce8e3 !important; color: #00695c !important; }
  html[data-tema="claro"] .btn-peca, html[data-tema="claro"] .btn-discreto {
    background: #e5f0ee !important; color: #00695c !important; }
  html[data-tema="claro"] .btn-peca.excluir {
    background: #fdecec !important; color: #b3261e !important; }
  html[data-tema="claro"] .custo { background: #fdf6e3 !important; }
  html[data-tema="claro"] .preco { background: #e5f0ee !important; }
</style>
</head>
<body>
<div class="caixa">
<h1><svg class="bandeira bandeira-titulo" viewBox="0 0 20 14" aria-hidden="true" focusable="false"><defs><clipPath id="recorte-bandeira-brasil-topo"><rect width="20" height="14" rx="2.5"/></clipPath></defs><g clip-path="url(#recorte-bandeira-brasil-topo)"><rect width="20" height="14" fill="#009739"/><polygon points="10,1.7 18.1,7 10,12.3 1.9,7" fill="#fedf00"/><circle cx="10" cy="7" r="2.7" fill="#012169"/><path d="M7.5 6.1Q10 7.9 12.6 7.3" fill="none" stroke="#ffffff" stroke-width=".7"/></g><rect x=".4" y=".4" width="19.2" height="13.2" rx="2.2" fill="none" stroke="rgba(0,0,0,.28)" stroke-width=".8"/></svg><span id="titulo_principal">Calculadora de <span class="verde">Preços</span></span></h1>
<p class="publico-br"><span data-i18n="publico_br">Feita para o público brasileiro — em português, em reais e com a conta de luz daqui. Funciona para todo mundo, em 23 idiomas.</span></p>
<p class="sub" data-i18n="sub">Custo real e preço de venda da peça. Ao fatiar, as gramas, o tempo e o preço do filamento são lidos automaticamente. Salve a conta de cada peça e carregue de volta quando quiser — ao abrir o projeto, ela reconhece a peça e oferece a conta salva de volta.</p>

<div class="abas" role="tablist">
  <button id="aba_btn_calculadora" class="aba-btn ativa" type="button" role="tab"
          aria-selected="true"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="2" width="14" height="20" rx="2"/><line x1="8.5" y1="6.5" x2="15.5" y2="6.5"/><path d="M8.5 11h.01M12 11h.01M15.5 11h.01M8.5 14.5h.01M12 14.5h.01M15.5 14.5h.01M8.5 18h.01M12 18h.01M15.5 18h.01"/></svg><span data-i18n="aba_calculadora">Calculadora</span></button>
  <button id="aba_btn_ajustes" class="aba-btn" type="button" role="tab"
          aria-selected="false"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.5 5.5l2.1 2.1M16.4 16.4l2.1 2.1M18.5 5.5l-2.1 2.1M7.6 16.4l-2.1 2.1"/></svg><span data-i18n="aba_ajustes">Configurações</span></button>
</div>

<div id="painel_calculadora" class="painel">
<h2 class="titulo-resultado"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" transform="translate(-1 0)"/></svg><span data-i18n="resultado">Resultado</span><span id="resultado_nome_peca" class="resultado-nome-peca" hidden></span></h2>
<div class="cartao">
<div class="resultado-grade">
<div class="grafico">
  <div class="grafico-topo">
    <div class="grafico-titulo"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v9l7.8 4.5A9 9 0 1 1 12 3z"/><path d="M15.5 2.6A9 9 0 0 1 21.4 8.5H15.5z"/></svg><span data-i18n="grafico_titulo">Divisão do custo</span></div>
    <div class="grafico-tipo" role="group">
      <button id="grafico_btn_rosca" type="button" class="ativa" aria-pressed="true"><span data-i18n="grafico_rosca">Pizza</span></button>
      <button id="grafico_btn_colunas" type="button" aria-pressed="false"><span data-i18n="grafico_colunas">Colunas</span></button>
      <button id="grafico_btn_area" type="button" aria-pressed="false"><span data-i18n="grafico_area">Área</span></button>
    </div>
  </div>
  <div id="grafico_rosca"></div>
  <div class="legenda" id="grafico_legenda"></div>
</div>
<div class="resultado-itens">
<table>
  <tr><td data-i18n="r_filamento_lbl">Filamento</td><td class="valor" id="r_filamento">-</td></tr>
  <tr><td data-i18n="r_energia_lbl">Energia</td><td class="valor" id="r_energia">-</td></tr>
  <tr><td data-i18n="r_desgaste_lbl">Desgaste da impressora</td><td class="valor" id="r_desgaste">-</td></tr>
  <tr><td data-i18n="r_mao_obra_lbl">Mão de obra</td><td class="valor" id="r_mao_obra">-</td></tr>
  <tr><td data-i18n="r_falhas_lbl">Margem para falhas</td><td class="valor" id="r_falhas">-</td></tr>
  <tr><td data-i18n="r_embalagem_lbl">Embalagem</td><td class="valor" id="r_embalagem">-</td></tr>
  <tr><td data-i18n="r_materiais_lbl">Materiais extras</td><td class="valor" id="r_materiais_extras">-</td></tr>
  <tr><td data-i18n="r_taxas_lbl">Taxas incluídas no preço</td><td class="valor" id="r_taxas">-</td></tr>
  <tr class="linha-placas" id="linha_placas" hidden><td><span data-i18n="r_placas_lbl">Quantidade de placas</span> <span id="r_placas_qtd">(0)</span><button id="btn_placas" class="btn-placas" type="button" aria-expanded="false" aria-controls="linha_placas_detalhe" title="Ver cada placa"><span class="seta" aria-hidden="true">&#9656;</span></button></td><td class="valor" id="r_placas">-</td></tr>
  <tr id="linha_placas_detalhe" hidden><td colspan="2"><div class="placas-lista" id="placas_lista"></div><div class="dica placas-dica" data-i18n="r_placas_dica">Valor de cada placa: filamento, energia e desgaste dela, com mão de obra, embalagem e extras rateados igualmente entre as placas.</div></td></tr>
</table>
</div>
</div>
<div class="destaques">
  <div class="destaque custo"><div class="rotulo" data-i18n="custo_total">Custo total da peça</div>
    <div class="numero" id="r_custo">-</div></div>
  <div class="destaque preco"><div class="rotulo" data-i18n="preco_sugerido">Preço de venda sugerido</div>
    <div class="numero" id="r_preco">-</div></div>
</div>
<div class="dica dica-mesas" id="mesas_somadas_resultado" hidden></div>
</div>

<h2><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12a1 1 0 0 1 1 1v17l-7-4.5L5 21V4a1 1 0 0 1 1-1z"/></svg><span data-i18n="pecas_salvas">Peças salvas</span></h2>
<div class="cartao">
  <div class="pecas-topo">
    <div class="campo-nome"><label data-i18n="lbl_nome_peca">Nome da peça</label>
      <input id="nome_peca" type="text" maxlength="80" data-i18n-ph="ph_nome_peca" placeholder="Nome da sua peça"></div>
    <button id="btn_salvar_peca" class="btn-salvar" type="button"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 3h11l3 3v15H5z"/><path d="M8 3v5h7V3M8 21v-7h8v7"/></svg><span data-i18n="btn_salvar_peca">Salvar peça</span></button>
  </div>
  <div class="dica" data-i18n="dica_pecas">Guarda a conta completa com o nome da peça. Salvar com um nome que já existe atualiza aquela peça.</div>
  <div class="pecas-backup">
    <button id="btn_exportar_pecas" class="btn-peca" type="button"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v11"/><path d="m7 11 5 5 5-5"/><path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/></svg><span data-i18n="btn_exportar_pecas">Exportar peças</span></button>
    <button id="btn_importar_pecas" class="btn-peca" type="button"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15V4"/><path d="m7 8 5-5 5 5"/><path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/></svg><span data-i18n="btn_importar_pecas">Importar peças</span></button>
    <input id="arquivo_backup" type="file" accept=".json,application/json" hidden>
  </div>
  <div class="dica" data-i18n="dica_backup">Backup das peças salvas e das configurações em um arquivo JSON, para guardar ou levar para outra instalação. Importar mescla sem apagar: nome repetido atualiza a peça.</div>
  <div id="pecas_aviso"></div>
  <div id="lista_pecas"></div>
</div>

<p class="nota" data-i18n="nota">Como a conta é feita: custo = filamento + energia + desgaste + mão de obra,
mais a margem de falhas, a embalagem e os materiais extras. O preço sugerido aplica o lucro sobre o custo e já embute as taxas,
para você receber o lucro mesmo depois de pagar a taxa da venda.</p>

</div>

<div id="painel_ajustes" class="painel" hidden>
<h2><span data-i18n="configuracoes">Configurações</span> <span class="verde" data-i18n="da_conta">da conta</span></h2>
<div class="grade">
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.7 3.8 9S14.5 18.4 12 21c-2.5-2.6-3.8-5.7-3.8-9S9.5 5.6 12 3z"/></svg><span data-i18n="lbl_idioma">Idioma</span></label>
    <div class="seletor-idioma" id="seletor_idioma">
      <button id="idioma" class="idioma-btn" type="button"
              aria-haspopup="listbox" aria-expanded="false">
        <span id="idioma_bandeira" aria-hidden="true"></span>
        <span class="idioma-nome" id="idioma_nome">Português (Brasil)</span>
        <svg class="setinha" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 9 7 7 7-7"/></svg>
      </button>
      <div id="idioma_lista" class="idioma-lista" role="listbox" hidden></div>
    </div></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 6.5v11M15 8.8c-.6-1-1.7-1.5-3-1.5-1.7 0-3 .9-3 2.2 0 2.9 6 1.6 6 4.3 0 1.3-1.3 2.2-3 2.2-1.4 0-2.6-.6-3.2-1.7"/></svg><span data-i18n="lbl_moeda">Moeda</span></label>
    <select id="moeda">
      <option value="BRL">Real (BRL) R$</option>
      <option value="USD">Dólar (USD) $</option>
      <option value="EUR">Euro (EUR) €</option>
      <option value="GBP">Libra (GBP) £</option>
      <option value="MXN">Peso mexicano (MXN) $</option>
      <option value="ARS">Peso argentino (ARS) $</option>
      <option value="COP">Peso colombiano (COP) $</option>
      <option value="CLP">Peso chileno (CLP) $</option>
      <option value="PEN">Sol peruano (PEN) S/</option>
      <option value="JPY">Iene (JPY) ¥</option>
      <option value="CNY">Yuan (CNY) ¥</option>
      <option value="SEK">Coroa sueca (SEK) kr</option>
      <option value="TRY">Lira turca (TRY) ₺</option>
      <option value="VND">Dong vietnamita (VND) ₫</option>
    </select>
    <div class="dica" data-i18n="dica_moeda">Ao trocar o idioma, a moeda acompanha. Troca só o símbolo, não converte os valores.</div></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 13.5A8.5 8.5 0 1 1 10.5 4a7 7 0 0 0 9.5 9.5z"/></svg><span data-i18n="lbl_tema">Tema</span></label>
    <select id="tema">
      <option value="auto" data-i18n="tema_auto">Automático (segue o Orca)</option>
      <option value="claro" data-i18n="tema_claro">Claro</option>
      <option value="escuro" data-i18n="tema_escuro">Escuro</option>
    </select></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 8V3h10v5"/><rect x="3" y="8" width="18" height="8" rx="2"/><path d="M7 13h10v8H7z"/></svg><span data-i18n="lbl_impressora">Impressora</span></label>
    <select id="impressora">
      <option value="ender3_v3_ke" data-w="130">Creality Ender-3 V3 KE — 130 W</option>
      <option value="ender3_v3_se" data-w="110">Creality Ender-3 V3 SE — 110 W</option>
      <option value="ender3_s1" data-w="110">Creality Ender-3 S1 / S1 Pro — 110 W</option>
      <option value="k1" data-w="120">Creality K1 — 120 W</option>
      <option value="k1_max" data-w="180">Creality K1 Max — 180 W</option>
      <option value="cr10" data-w="130">Creality CR-10 — 130 W</option>
      <option value="sparkx_i7" data-w="110">Creality SPARKX i7 — 110 W</option>
      <option value="sparkx_i8" data-w="120">Creality SPARKX i8 — 120 W</option>
      <option value="bambu_a1" data-w="95">Bambu Lab A1 — 95 W</option>
      <option value="bambu_a1_mini" data-w="70">Bambu Lab A1 mini — 70 W</option>
      <option value="bambu_p1s" data-w="105">Bambu Lab P1S — 105 W</option>
      <option value="bambu_x1c" data-w="105">Bambu Lab X1 Carbon — 105 W</option>
      <option value="prusa_mk4" data-w="90">Prusa MK4 / MK4S — 90 W</option>
      <option value="prusa_mini" data-w="65">Prusa MINI+ — 65 W</option>
      <option value="neptune4" data-w="175">Elegoo Neptune 4 — 175 W</option>
      <option value="kobra2" data-w="150">Anycubic Kobra 2 — 150 W</option>
      <option value="kobra3" data-w="190">Anycubic Kobra 3 — 190 W</option>
      <option value="kobra_x" data-w="150">Anycubic Kobra X — 150 W</option>
      <option value="outra" data-w="" data-i18n="outra">Outra (manual)</option>
    </select>
    <div class="dica" data-i18n="dica_impressora">Potência média estimada imprimindo PLA — pode ajustar no campo ao lado.</div>
  </div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 2 4.5 13.5H11L9.5 22 19 10h-6.5z"/></svg><span data-i18n="lbl_potencia">Potência média da impressora (W)</span></label><input id="potencia_w" type="number" step="1" min="0">
    <div class="dica" data-i18n="dica_potencia">Preenchida pela impressora escolhida; continua editável.</div></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/><path d="M12 3v6M12 15v6M3 12h6M15 12h6"/></svg><span data-i18n="lbl_preco_kg">Preço do filamento (R$/kg)</span></label><input id="preco_kg" class="dinheiro" type="text" inputmode="decimal" autocomplete="off"></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 7a3 3 0 0 1 6 0"/><path d="M6.5 7h11l1.8 13a1.5 1.5 0 0 1-1.5 1.7H6.2A1.5 1.5 0 0 1 4.7 20z"/></svg><span data-i18n="lbl_gramas">Gramas da peça (g)</span></label><input id="gramas" type="number" step="0.1" min="0"></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/></svg><span data-i18n="lbl_tempo">Tempo de impressão (horas e minutos)</span></label>
    <div class="tempo"><input id="horas" type="number" step="1" min="0"><input id="minutos" type="number" step="1" min="0" max="59"></div>
    <div class="dica dica-mesas" id="mesas_somadas" hidden></div></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 2v6M15 2v6M6 8h12v3a6 6 0 0 1-12 0zM12 17v5"/></svg><span data-i18n="lbl_energia">Preço da energia (R$/kWh)</span></label><input id="preco_kwh" class="dinheiro" type="text" inputmode="decimal" autocomplete="off"></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="7" width="18" height="12" rx="2"/><circle cx="12" cy="13" r="3"/><path d="M6.5 10.5h.01M17.5 15.5h.01"/></svg><span data-i18n="lbl_valor_impressora">Valor da impressora (R$)</span></label><input id="valor_impressora" class="dinheiro" type="text" inputmode="decimal" autocomplete="off">
    <div class="dica" data-i18n="dica_valor_impressora">Quanto você pagou nela. Ao mudar, o desgaste por hora se ajusta sozinho.</div></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/></svg><span data-i18n="lbl_vida_util">Vida útil da impressora (horas)</span></label><input id="vida_util_h" type="number" step="100" min="0"></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.5 5.5l2.1 2.1M16.4 16.4l2.1 2.1M18.5 5.5l-2.1 2.1M7.6 16.4l-2.1 2.1"/></svg><span data-i18n="lbl_desgaste">Desgaste da impressora (R$/h)</span></label><input id="desgaste_h" class="dinheiro" type="text" inputmode="decimal" autocomplete="off"></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 6.5a4 4 0 0 1 5.3-3.7l-3 3 1.4 2.6 3.6-.6a4 4 0 0 1-5.3 3.7L7 21l-3-3z"/></svg><span data-i18n="lbl_preparo">Preparo e acabamento (minutos)</span></label><input id="preparo_min" type="number" step="1" min="0"></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="7.5" r="3.5"/><path d="M4.5 21a7.5 7.5 0 0 1 15 0"/></svg><span data-i18n="lbl_mao_obra">Mão de obra (R$/h)</span></label><input id="mao_obra_h" class="dinheiro" type="text" inputmode="decimal" autocomplete="off"></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 3 7.5v9L12 21l9-4.5v-9z"/><path d="M3 7.5 12 12l9-4.5M12 12v9"/></svg><span data-i18n="lbl_embalagem">Embalagem (R$)</span></label><input id="embalagem" class="dinheiro" type="text" inputmode="decimal" autocomplete="off">
    <div class="dica" data-i18n="dica_embalagem">Caixa, saquinho, etiqueta — o que você gasta para embalar a peça.</div></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 4h4a2.5 2.5 0 1 1 5 0h2v5a2.5 2.5 0 1 0 0 5v6H9a2.5 2.5 0 1 1-5 0H2v-5a2.5 2.5 0 1 0 0-5V4z" transform="translate(1 0) scale(.92)"/></svg><span data-i18n="lbl_materiais">Materiais extras (R$)</span></label><input id="materiais_extras" class="dinheiro" type="text" inputmode="decimal" autocomplete="off">
    <div class="dica" data-i18n="dica_materiais">Materiais à parte: argola, ímã, parafuso, tinta...</div></div>
  <div class="dica dica-lote" data-i18n="dica_lote_mesa">Valores para a mesa inteira: se multiplicar as peças, ajuste embalagem e extras para a quantidade nova.</div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 2.5 20h19z"/><path d="M12 10v4.5M12 17.5h.01"/></svg><span data-i18n="lbl_falhas">Margem para falhas (%)</span></label><input id="falhas_pct" type="number" step="1" min="0"></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12v18l-2-1.5L14 21l-2-1.5L10 21l-2-1.5L6 21z"/><path d="M9.5 8h5M9.5 12h5"/></svg><span data-i18n="lbl_taxas">Taxas de venda/pagamento (%)</span></label><input id="taxas_pct" type="number" step="0.5" min="0" max="99"></div>
  <div><label><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8.5 15.5 15.5 8.5M8.8 8.8h.01M15.2 15.2h.01"/></svg><span data-i18n="lbl_lucro">Lucro sobre o custo (%)</span></label><input id="lucro_pct" type="number" step="1" min="0"></div>
</div>
<div class="leitura-acoes">
  <button id="btn_atualizar" class="btn-discreto" type="button"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.3-5.6"/><path d="M20 3v4.5h-4.5"/></svg><span data-i18n="btn_ler">Ler último fatiamento</span></button>
  <span id="status_texto" hidden></span>
</div>
<p id="rodape_versao" class="rodape-versao">Calculadora de Preços v__VERSAO_PLUGIN__ · © 2026–2026 Allan Johnny</p>

</div>
</div>

<div id="tooltip" role="tooltip" hidden></div>
<div id="toast_idioma" class="toast-idioma" role="status" aria-live="polite" hidden>
  <svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5h.01"/></svg>
  <span id="toast_idioma_texto"></span>
  <button id="toast_idioma_fechar" type="button" aria-label="Fechar"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg></button>
</div>
<div id="toast_peca" class="toast-idioma toast-peca" role="status" aria-live="polite" hidden>
  <svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12a1 1 0 0 1 1 1v17l-7-4.5L5 21V4a1 1 0 0 1 1-1z"/></svg>
  <div class="toast-peca-conteudo">
    <span id="toast_peca_texto"></span>
    <div class="toast-peca-acoes">
      <button id="toast_peca_carregar" class="toast-peca-btn principal" type="button">Carregar</button>
      <button id="toast_peca_agora_nao" class="toast-peca-btn" type="button">Agora não</button>
    </div>
  </div>
  <button id="toast_peca_fechar" type="button" aria-label="Fechar"><svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg></button>
</div>
<script>
const CAMPOS = ["preco_kg","gramas","horas","minutos","potencia_w","preco_kwh",
                "valor_impressora","vida_util_h","desgaste_h","preparo_min",
                "mao_obra_h","embalagem","materiais_extras",
                "falhas_pct","taxas_pct","lucro_pct"];
// Campos com máscara de dinheiro tipo banco (2 casas, vírgula
// andando sozinha ao digitar). Os demais aceitam vírgula decimal.
const CAMPOS_DINHEIRO = ["preco_kg","preco_kwh","valor_impressora","desgaste_h",
                         "mao_obra_h","embalagem","materiais_extras"];
const PADRAO = {preco_kg:100, gramas:0, horas:0, minutos:0, potencia_w:130,
                preco_kwh:1.03, valor_impressora:2000, vida_util_h:5000,
                desgaste_h:1.50, preparo_min:10, mao_obra_h:15,
                embalagem:0, materiais_extras:0,
                falhas_pct:5, taxas_pct:5, lucro_pct:50, impressora:"ender3_v3_ke", idioma:"", moeda:"", tema:"auto", grafico_tipo:"rosca"};


const SIMBOLOS = {BRL:"R$ ", USD:"$ ", EUR:"€ ", GBP:"£ ", MXN:"$ ",
                  ARS:"$ ", COP:"$ ", CLP:"$ ", PEN:"S/ ", JPY:"¥ ", CNY:"¥ ",
                  SEK:"kr ", TRY:"₺ ", VND:"₫ ", CZK:"Kč ", HUF:"Ft ",
                  KRW:"₩ ", PLN:"zł ", RUB:"₽ ", UAH:"₴ ", TWD:"NT$ ",
                  SAR:"ر.س "};
const LOCAIS = {pt:"pt-BR", "pt-PT":"pt-PT", en:"en-US", es:"es-ES",
                fr:"fr-FR", de:"de-DE", it:"it-IT", ja:"ja-JP", zh:"zh-CN",
                sv:"sv-SE", tr:"tr-TR", vi:"vi-VN", ca:"ca-ES", cs:"cs-CZ",
                hu:"hu-HU", ko:"ko-KR", lt:"lt-LT", nl:"nl-NL", pl:"pl-PL",
                ru:"ru-RU", uk:"uk-UA", "zh-TW":"zh-TW",
                // nu-latn: algarismos ocidentais no árabe, como é
                // comum em software (o ar-SA puro usa ١٢٣).
                ar:"ar-SA-u-nu-latn"};
// Ao trocar o idioma, a moeda acompanha (só o símbolo, sem converter).
// Depois dá para trocar a moeda manualmente sem mudar o idioma.
const MOEDA_DO_IDIOMA = {pt:"BRL", "pt-PT":"EUR", en:"USD", es:"EUR",
                         fr:"EUR", de:"EUR", it:"EUR", ja:"JPY", zh:"CNY",
                         sv:"SEK", tr:"TRY", vi:"VND", ca:"EUR", cs:"CZK",
                         hu:"HUF", ko:"KRW", lt:"EUR", nl:"EUR", pl:"PLN",
                         ru:"RUB", uk:"UAH", "zh-TW":"TWD", ar:"SAR"};
// Nome de cada moeda em cada idioma. O seletor mostra nome +
// código + símbolo (ex.: "Peso mexicano (MXN) $") para
// diferenciar pesos e os dois ¥ (iene/yuan).
const NOMES_MOEDA = {
  "pt":{"BRL": "Real", "USD": "Dólar", "EUR": "Euro", "GBP": "Libra", "MXN": "Peso mexicano", "ARS": "Peso argentino", "COP": "Peso colombiano", "CLP": "Peso chileno", "PEN": "Sol peruano", "JPY": "Iene", "CNY": "Yuan", "SEK": "Coroa sueca", "TRY": "Lira turca", "VND": "Dong vietnamita", "CZK": "Coroa tcheca", "HUF": "Forint húngaro", "KRW": "Won sul-coreano", "PLN": "Zloty polonês", "RUB": "Rublo russo", "UAH": "Hryvnia ucraniana", "TWD": "Dólar de Taiwan", "SAR": "Riyal saudita"},
  "pt-PT":{"BRL": "Real brasileiro", "USD": "Dólar", "EUR": "Euro", "GBP": "Libra", "MXN": "Peso mexicano", "ARS": "Peso argentino", "COP": "Peso colombiano", "CLP": "Peso chileno", "PEN": "Sol peruano", "JPY": "Iene", "CNY": "Yuan", "SEK": "Coroa sueca", "TRY": "Lira turca", "VND": "Dong vietnamita", "CZK": "Coroa checa", "HUF": "Forint húngaro", "KRW": "Won sul-coreano", "PLN": "Zloty polaco", "RUB": "Rublo russo", "UAH": "Hryvnia ucraniana", "TWD": "Dólar de Taiwan", "SAR": "Rial saudita"},
  "en":{"BRL": "Brazilian real", "USD": "US dollar", "EUR": "Euro", "GBP": "British pound", "MXN": "Mexican peso", "ARS": "Argentine peso", "COP": "Colombian peso", "CLP": "Chilean peso", "PEN": "Peruvian sol", "JPY": "Japanese yen", "CNY": "Chinese yuan", "SEK": "Swedish krona", "TRY": "Turkish lira", "VND": "Vietnamese dong", "CZK": "Czech koruna", "HUF": "Hungarian forint", "KRW": "South Korean won", "PLN": "Polish zloty", "RUB": "Russian ruble", "UAH": "Ukrainian hryvnia", "TWD": "Taiwan dollar", "SAR": "Saudi riyal"},
  "es":{"BRL": "Real brasileño", "USD": "Dólar", "EUR": "Euro", "GBP": "Libra", "MXN": "Peso mexicano", "ARS": "Peso argentino", "COP": "Peso colombiano", "CLP": "Peso chileno", "PEN": "Sol peruano", "JPY": "Yen japonés", "CNY": "Yuan chino", "SEK": "Corona sueca", "TRY": "Lira turca", "VND": "Dong vietnamita", "CZK": "Corona checa", "HUF": "Forinto húngaro", "KRW": "Won surcoreano", "PLN": "Zloty polaco", "RUB": "Rublo ruso", "UAH": "Grivna ucraniana", "TWD": "Dólar taiwanés", "SAR": "Riyal saudí"},
  "fr":{"BRL": "Réal brésilien", "USD": "Dollar américain", "EUR": "Euro", "GBP": "Livre sterling", "MXN": "Peso mexicain", "ARS": "Peso argentin", "COP": "Peso colombien", "CLP": "Peso chilien", "PEN": "Sol péruvien", "JPY": "Yen japonais", "CNY": "Yuan chinois", "SEK": "Couronne suédoise", "TRY": "Livre turque", "VND": "Dong vietnamien", "CZK": "Couronne tchèque", "HUF": "Forint hongrois", "KRW": "Won sud-coréen", "PLN": "Zloty polonais", "RUB": "Rouble russe", "UAH": "Hryvnia ukrainienne", "TWD": "Dollar taïwanais", "SAR": "Riyal saoudien"},
  "de":{"BRL": "Brasilianischer Real", "USD": "US-Dollar", "EUR": "Euro", "GBP": "Britisches Pfund", "MXN": "Mexikanischer Peso", "ARS": "Argentinischer Peso", "COP": "Kolumbianischer Peso", "CLP": "Chilenischer Peso", "PEN": "Peruanischer Sol", "JPY": "Japanischer Yen", "CNY": "Chinesischer Yuan", "SEK": "Schwedische Krone", "TRY": "Türkische Lira", "VND": "Vietnamesischer Dong", "CZK": "Tschechische Krone", "HUF": "Ungarischer Forint", "KRW": "Südkoreanischer Won", "PLN": "Polnischer Złoty", "RUB": "Russischer Rubel", "UAH": "Ukrainische Hrywnja", "TWD": "Taiwan-Dollar", "SAR": "Saudi-Riyal"},
  "it":{"BRL": "Real brasiliano", "USD": "Dollaro USA", "EUR": "Euro", "GBP": "Sterlina", "MXN": "Peso messicano", "ARS": "Peso argentino", "COP": "Peso colombiano", "CLP": "Peso cileno", "PEN": "Sol peruviano", "JPY": "Yen giapponese", "CNY": "Yuan cinese", "SEK": "Corona svedese", "TRY": "Lira turca", "VND": "Dong vietnamita", "CZK": "Corona ceca", "HUF": "Fiorino ungherese", "KRW": "Won sudcoreano", "PLN": "Zloty polacco", "RUB": "Rublo russo", "UAH": "Grivnia ucraina", "TWD": "Dollaro taiwanese", "SAR": "Riyal saudita"},
  "ja":{"BRL": "ブラジルレアル", "USD": "米ドル", "EUR": "ユーロ", "GBP": "英ポンド", "MXN": "メキシコペソ", "ARS": "アルゼンチンペソ", "COP": "コロンビアペソ", "CLP": "チリペソ", "PEN": "ペルーソル", "JPY": "日本円", "CNY": "中国元", "SEK": "スウェーデンクローナ", "TRY": "トルコリラ", "VND": "ベトナムドン", "CZK": "チェココルナ", "HUF": "ハンガリーフォリント", "KRW": "韓国ウォン", "PLN": "ポーランドズウォティ", "RUB": "ロシアルーブル", "UAH": "ウクライナフリヴニャ", "TWD": "台湾ドル", "SAR": "サウジリヤル"},
  "zh":{"BRL": "巴西雷亚尔", "USD": "美元", "EUR": "欧元", "GBP": "英镑", "MXN": "墨西哥比索", "ARS": "阿根廷比索", "COP": "哥伦比亚比索", "CLP": "智利比索", "PEN": "秘鲁索尔", "JPY": "日元", "CNY": "人民币", "SEK": "瑞典克朗", "TRY": "土耳其里拉", "VND": "越南盾", "CZK": "捷克克朗", "HUF": "匈牙利福林", "KRW": "韩国元", "PLN": "波兰兹罗提", "RUB": "俄罗斯卢布", "UAH": "乌克兰格里夫纳", "TWD": "新台币", "SAR": "沙特里亚尔"},
  "sv":{"BRL": "Brasiliansk real", "USD": "Amerikansk dollar", "EUR": "Euro", "GBP": "Brittiskt pund", "MXN": "Mexikansk peso", "ARS": "Argentinsk peso", "COP": "Colombiansk peso", "CLP": "Chilensk peso", "PEN": "Peruansk sol", "JPY": "Japansk yen", "CNY": "Kinesisk yuan", "SEK": "Svensk krona", "TRY": "Turkisk lira", "VND": "Vietnamesisk dong", "CZK": "Tjeckisk krona", "HUF": "Ungersk forint", "KRW": "Sydkoreansk won", "PLN": "Polsk zloty", "RUB": "Rysk rubel", "UAH": "Ukrainsk hryvnia", "TWD": "Taiwandollar", "SAR": "Saudisk riyal"},
  "tr":{"BRL": "Brezilya reali", "USD": "ABD doları", "EUR": "Euro", "GBP": "İngiliz sterlini", "MXN": "Meksika pesosu", "ARS": "Arjantin pesosu", "COP": "Kolombiya pesosu", "CLP": "Şili pesosu", "PEN": "Peru solu", "JPY": "Japon yeni", "CNY": "Çin yuanı", "SEK": "İsveç kronu", "TRY": "Türk lirası", "VND": "Vietnam dongu", "CZK": "Çek korunası", "HUF": "Macar forinti", "KRW": "Güney Kore wonu", "PLN": "Polonya zlotisi", "RUB": "Rus rublesi", "UAH": "Ukrayna grivnası", "TWD": "Tayvan doları", "SAR": "Suudi riyali"},
  "vi":{"BRL": "Real Brazil", "USD": "Đô la Mỹ", "EUR": "Euro", "GBP": "Bảng Anh", "MXN": "Peso Mexico", "ARS": "Peso Argentina", "COP": "Peso Colombia", "CLP": "Peso Chile", "PEN": "Sol Peru", "JPY": "Yên Nhật", "CNY": "Nhân dân tệ", "SEK": "Krona Thụy Điển", "TRY": "Lira Thổ Nhĩ Kỳ", "VND": "Đồng Việt Nam", "CZK": "Koruna Séc", "HUF": "Forint Hungary", "KRW": "Won Hàn Quốc", "PLN": "Zloty Ba Lan", "RUB": "Rúp Nga", "UAH": "Hryvnia Ukraina", "TWD": "Đô la Đài Loan", "SAR": "Riyal Ả Rập Xê Út"},
  "ca":{"BRL": "Real", "USD": "Dòlar", "EUR": "Euro", "GBP": "Lliura", "MXN": "Peso mexicà", "ARS": "Peso argentí", "COP": "Peso colombià", "CLP": "Peso xilè", "PEN": "Sol", "JPY": "Ien", "CNY": "Iuan", "SEK": "Corona sueca", "TRY": "Lira turca", "VND": "Dong", "CZK": "Corona txeca", "HUF": "Fòrint", "KRW": "Won", "PLN": "Zloty", "RUB": "Ruble", "UAH": "Grívnia", "TWD": "Dòlar taiwanès", "SAR": "Rial saudita"},
  "cs":{"BRL": "Real", "USD": "Dolar", "EUR": "Euro", "GBP": "Libra", "MXN": "Mexické peso", "ARS": "Argentinské peso", "COP": "Kolumbijské peso", "CLP": "Chilské peso", "PEN": "Sol", "JPY": "Jen", "CNY": "Jüan", "SEK": "Švédská koruna", "TRY": "Turecká lira", "VND": "Dong", "CZK": "Česká koruna", "HUF": "Forint", "KRW": "Won", "PLN": "Zlotý", "RUB": "Rubl", "UAH": "Hřivna", "TWD": "Tchajwanský dolar", "SAR": "Saúdský rijál"},
  "hu":{"BRL": "Brazil real", "USD": "Dollár", "EUR": "Euró", "GBP": "Font", "MXN": "Mexikói peso", "ARS": "Argentin peso", "COP": "Kolumbiai peso", "CLP": "Chilei peso", "PEN": "Sol", "JPY": "Jen", "CNY": "Jüan", "SEK": "Svéd korona", "TRY": "Török líra", "VND": "Dong", "CZK": "Cseh korona", "HUF": "Forint", "KRW": "Von", "PLN": "Zloty", "RUB": "Rubel", "UAH": "Hrivnya", "TWD": "Tajvani dollár", "SAR": "Szaúdi riál"},
  "ko":{"BRL": "브라질 헤알", "USD": "미국 달러", "EUR": "유로", "GBP": "영국 파운드", "MXN": "멕시코 페소", "ARS": "아르헨티나 페소", "COP": "콜롬비아 페소", "CLP": "칠레 페소", "PEN": "페루 솔", "JPY": "일본 엔", "CNY": "중국 위안", "SEK": "스웨덴 크로나", "TRY": "튀르키예 리라", "VND": "베트남 동", "CZK": "체코 코루나", "HUF": "헝가리 포린트", "KRW": "한국 원", "PLN": "폴란드 즈워티", "RUB": "러시아 루블", "UAH": "우크라이나 흐리우냐", "TWD": "대만 달러", "SAR": "사우디 리얄"},
  "lt":{"BRL": "Brazilijos realas", "USD": "JAV doleris", "EUR": "Euras", "GBP": "Didžiosios Britanijos svaras", "MXN": "Meksikos pesas", "ARS": "Argentinos pesas", "COP": "Kolumbijos pesas", "CLP": "Čilės pesas", "PEN": "Peru solis", "JPY": "Japonijos jena", "CNY": "Kinijos juanis", "SEK": "Švedijos krona", "TRY": "Turkijos lira", "VND": "Vietnamo dongas", "CZK": "Čekijos krona", "HUF": "Vengrijos forintas", "KRW": "Pietų Korėjos vonas", "PLN": "Lenkijos zlotas", "RUB": "Rusijos rublis", "UAH": "Ukrainos grivina", "TWD": "Taivano doleris", "SAR": "Saudo Arabijos rialas"},
  "nl":{"BRL": "Braziliaanse real", "USD": "Amerikaanse dollar", "EUR": "Euro", "GBP": "Britse pond", "MXN": "Mexicaanse peso", "ARS": "Argentijnse peso", "COP": "Colombiaanse peso", "CLP": "Chileense peso", "PEN": "Peruaanse sol", "JPY": "Japanse yen", "CNY": "Chinese yuan", "SEK": "Zweedse kroon", "TRY": "Turkse lira", "VND": "Vietnamese dong", "CZK": "Tsjechische kroon", "HUF": "Hongaarse forint", "KRW": "Zuid-Koreaanse won", "PLN": "Poolse zloty", "RUB": "Russische roebel", "UAH": "Oekraïense hryvnia", "TWD": "Taiwanese dollar", "SAR": "Saoedische riyal"},
  "pl":{"BRL": "real brazylijski", "USD": "dolar amerykański", "EUR": "euro", "GBP": "funt brytyjski", "MXN": "peso meksykańskie", "ARS": "peso argentyńskie", "COP": "peso kolumbijskie", "CLP": "peso chilijskie", "PEN": "sol peruwiański", "JPY": "jen japoński", "CNY": "juan chiński", "SEK": "korona szwedzka", "TRY": "lira turecka", "VND": "dong wietnamski", "CZK": "korona czeska", "HUF": "forint węgierski", "KRW": "won południowokoreański", "PLN": "złoty polski", "RUB": "rubel rosyjski", "UAH": "hrywna ukraińska", "TWD": "dolar tajwański", "SAR": "rial saudyjski"},
  "ru":{"BRL": "бразильский реал", "USD": "доллар США", "EUR": "евро", "GBP": "британский фунт", "MXN": "мексиканское песо", "ARS": "аргентинское песо", "COP": "колумбийское песо", "CLP": "чилийское песо", "PEN": "перуанский соль", "JPY": "японская иена", "CNY": "китайский юань", "SEK": "шведская крона", "TRY": "турецкая лира", "VND": "вьетнамский донг", "CZK": "чешская крона", "HUF": "венгерский форинт", "KRW": "южнокорейская вона", "PLN": "польский злотый", "RUB": "российский рубль", "UAH": "украинская гривна", "TWD": "тайваньский доллар", "SAR": "саудовский риял"},
  "uk":{"BRL": "бразильський реал", "USD": "долар США", "EUR": "євро", "GBP": "британський фунт", "MXN": "мексиканське песо", "ARS": "аргентинське песо", "COP": "колумбійське песо", "CLP": "чилійське песо", "PEN": "перуанський соль", "JPY": "японська єна", "CNY": "китайський юань", "SEK": "шведська крона", "TRY": "турецька ліра", "VND": "в'єтнамський донг", "CZK": "чеська крона", "HUF": "угорський форинт", "KRW": "південнокорейська вона", "PLN": "польський злотий", "RUB": "російський рубль", "UAH": "українська гривня", "TWD": "тайванський долар", "SAR": "саудівський ріал"},
  "zh-TW":{"BRL": "巴西雷亞爾", "USD": "美元", "EUR": "歐元", "GBP": "英鎊", "MXN": "墨西哥披索", "ARS": "阿根廷披索", "COP": "哥倫比亞披索", "CLP": "智利披索", "PEN": "秘魯索爾", "JPY": "日圓", "CNY": "人民幣", "SEK": "瑞典克朗", "TRY": "土耳其里拉", "VND": "越南盾", "CZK": "捷克克朗", "HUF": "匈牙利福林", "KRW": "韓元", "PLN": "波蘭茲羅提", "RUB": "俄羅斯盧布", "UAH": "烏克蘭格里夫納", "TWD": "新台幣", "SAR": "沙烏地里亞爾"},
  "ar":{"BRL": "ريال برازيلي", "USD": "دولار أمريكي", "EUR": "يورو", "GBP": "جنيه إسترليني", "MXN": "بيزو مكسيكي", "ARS": "بيزو أرجنتيني", "COP": "بيزو كولومبي", "CLP": "بيزو تشيلي", "PEN": "سول بيروفي", "JPY": "ين ياباني", "CNY": "يوان صيني", "SEK": "كرونة سويدية", "TRY": "ليرة تركية", "VND": "دونغ فيتنامي", "CZK": "كرونة تشيكية", "HUF": "فورنت مجري", "KRW": "وون كوري", "PLN": "زلوتي بولندي", "RUB": "روبل روسي", "UAH": "هريفنيا أوكرانية", "TWD": "دولار تايواني جديد", "SAR": "ريال سعودي"}
};
// Ordem das opções por idioma: as moedas daquele idioma primeiro,
// as demais depois (nenhuma fica escondida).
const ORDEM_MOEDAS = {
  "pt":["BRL", "USD", "EUR", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "pt-PT":["EUR", "BRL", "USD", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "en":["USD", "GBP", "EUR", "BRL", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "es":["EUR", "MXN", "ARS", "COP", "CLP", "PEN", "USD", "BRL", "GBP", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "fr":["EUR", "USD", "GBP", "BRL", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "de":["EUR", "USD", "GBP", "BRL", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "it":["EUR", "USD", "GBP", "BRL", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "ja":["JPY", "USD", "EUR", "CNY", "GBP", "BRL", "MXN", "ARS", "COP", "CLP", "PEN", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "zh":["CNY", "USD", "EUR", "JPY", "GBP", "BRL", "MXN", "ARS", "COP", "CLP", "PEN", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "sv":["SEK", "EUR", "USD", "GBP", "BRL", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "tr":["TRY", "EUR", "USD", "GBP", "BRL", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "vi":["VND", "USD", "EUR", "JPY", "CNY", "GBP", "BRL", "MXN", "ARS", "COP", "CLP", "PEN", "SEK", "TRY", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "ca":["EUR", "BRL", "USD", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "cs":["CZK", "BRL", "USD", "EUR", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "hu":["HUF", "BRL", "USD", "EUR", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "ko":["KRW", "BRL", "USD", "EUR", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "lt":["EUR", "BRL", "USD", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "nl":["EUR", "BRL", "USD", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD", "SAR"],
  "pl":["PLN", "BRL", "USD", "EUR", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "RUB", "UAH", "TWD", "SAR"],
  "ru":["RUB", "BRL", "USD", "EUR", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "UAH", "TWD", "SAR"],
  "uk":["UAH", "BRL", "USD", "EUR", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "TWD", "SAR"],
  "zh-TW":["TWD", "BRL", "USD", "EUR", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "SAR"],
  "ar":["SAR", "BRL", "USD", "EUR", "GBP", "MXN", "ARS", "COP", "CLP", "PEN", "JPY", "CNY", "SEK", "TRY", "VND", "CZK", "HUF", "KRW", "PLN", "RUB", "UAH", "TWD"]
};
let idiomaAtual = "pt", moedaAtual = "BRL", temaAtual = "auto", graficoAtual = "rosca";
// Escolha manual de idioma/moeda: só ela é gravada como
// definitiva; o automático segue a detecção a cada abertura.
let idiomaManual = false, moedaManual = false;
// Seletor de idioma próprio com bandeirinhas SVG embutidas (sem
// emoji, que no Windows vira letrinhas; sem arquivo externo nem
// rede). Nome de cada idioma na própria língua, para a pessoa se
// achar mesmo com a tela em outro idioma.
const IDIOMAS = [
  ["pt", "Português (Brasil)"], ["pt-PT", "Português (Portugal)"],
  ["en", "English"], ["es", "Español"], ["fr", "Français"],
  ["de", "Deutsch"], ["it", "Italiano"], ["ja", "日本語"],
  ["zh", "中文（简体）"], ["sv", "Svenska"], ["tr", "Türkçe"],
  ["vi", "Tiếng Việt"],
  ["ca", "Català"], ["cs", "Čeština"], ["hu", "Magyar"], ["ko", "한국어"], ["lt", "Lietuvių"], ["nl", "Nederlands"], ["pl", "polski"], ["ru", "русский"], ["uk", "українська"], ["zh-TW", "繁體中文（台灣）"], ["ar", "العربية"]];
// Título principal em cada idioma (mesmos nomes da aba do Orca).
// Versão exibida no rodapé das Configurações: o Python substitui
// o marcador pela constante VERSAO_PLUGIN ao montar a página.
const VERSAO_PLUGIN = "__VERSAO_PLUGIN__";
const TITULOS = {pt:"Calculadora de Preços", "pt-PT":"Calculadora de preços",
  en:"Price Calculator", es:"Calculadora de precios", fr:"Calculateur de prix",
  de:"Preisrechner", it:"Calcolatore di prezzi", ja:"価格計算", zh:"价格计算器",
  sv:"Priskalkylator", tr:"Fiyat Hesaplayıcı", vi:"Máy tính giá",
  "ca":"Calculadora de Preus", "cs":"Cenová kalkulačka", "hu":"Árkalkulátor", "ko":"가격 계산기", "lt":"Kainų skaičiuoklė", "nl":"Prijscalculator", "pl":"Kalkulator cen", "ru":"Калькулятор цен", "uk":"Калькулятор цін", "zh-TW":"價格計算器", "ar":"حاسبة الأسعار"};
const BANDEIRAS = {
  "pt": '<rect width="20" height="14" fill="#009739"/><polygon points="10,1.7 18.1,7 10,12.3 1.9,7" fill="#fedf00"/><circle cx="10" cy="7" r="2.7" fill="#012169"/><path d="M7.5 6.1Q10 7.9 12.6 7.3" fill="none" stroke="#ffffff" stroke-width=".7"/>',
  "pt-PT": '<rect width="20" height="14" fill="#da291c"/><rect width="8" height="14" fill="#046a38"/><circle cx="8" cy="7" r="2.8" fill="#ffe900"/><circle cx="8" cy="7" r="1.6" fill="#da291c"/><rect x="7.3" y="6" width="1.4" height="2" fill="#ffffff"/>',
  "en": '<rect width="20" height="14" fill="#ffffff"/><g fill="#b22234"><rect width="20" height="2"/><rect y="4" width="20" height="2"/><rect y="8" width="20" height="2"/><rect y="12" width="20" height="2"/></g><rect width="9" height="8" fill="#3c3b6e"/><g fill="#ffffff"><circle cx="2" cy="2" r=".65"/><circle cx="4.5" cy="2" r=".65"/><circle cx="7" cy="2" r=".65"/><circle cx="2" cy="4" r=".65"/><circle cx="4.5" cy="4" r=".65"/><circle cx="7" cy="4" r=".65"/><circle cx="2" cy="6" r=".65"/><circle cx="4.5" cy="6" r=".65"/><circle cx="7" cy="6" r=".65"/></g>',
  "es": '<rect width="20" height="14" fill="#aa151b"/><rect y="3.5" width="20" height="7" fill="#f1bf00"/><rect x="4" y="5.2" width="2.2" height="3.6" rx=".6" fill="#aa151b"/><rect x="4.6" y="5.8" width="1" height="1.6" fill="#f1bf00"/>',
  "fr": '<rect width="20" height="14" fill="#ffffff"/><rect width="6.7" height="14" fill="#0055a4"/><rect x="13.3" width="6.7" height="14" fill="#ef4135"/>',
  "de": '<rect width="20" height="14" fill="#ffce00"/><rect width="20" height="9.4" fill="#dd0000"/><rect width="20" height="4.7" fill="#000000"/>',
  "it": '<rect width="20" height="14" fill="#ffffff"/><rect width="6.7" height="14" fill="#009246"/><rect x="13.3" width="6.7" height="14" fill="#ce2b37"/>',
  "ja": '<rect width="20" height="14" fill="#ffffff"/><circle cx="10" cy="7" r="3.1" fill="#bc002d"/>',
  "zh": '<rect width="20" height="14" fill="#de2910"/><polygon points="4,1.8 4.5,3.2 6,3.2 4.8,4.1 5.2,5.5 4,4.6 2.8,5.5 3.2,4.1 2,3.2 3.5,3.2" fill="#ffde00"/><g fill="#ffde00"><circle cx="7.2" cy="1.8" r=".5"/><circle cx="8.3" cy="3.1" r=".5"/><circle cx="8.3" cy="4.8" r=".5"/><circle cx="7.2" cy="6" r=".5"/></g>',
  "sv": '<rect width="20" height="14" fill="#006aa7"/><rect x="5" width="3" height="14" fill="#fecc00"/><rect y="5.5" width="20" height="3" fill="#fecc00"/>',
  "tr": '<rect width="20" height="14" fill="#e30a17"/><circle cx="7.8" cy="7" r="3.6" fill="#ffffff"/><circle cx="8.8" cy="7" r="2.9" fill="#e30a17"/><polygon points="13.4,5.2 13.9,6.5 15.3,6.5 14.2,7.3 14.6,8.6 13.4,7.8 12.3,8.6 12.7,7.3 11.6,6.5 13,6.5" fill="#ffffff"/>',
  "vi": '<rect width="20" height="14" fill="#da251d"/><polygon points="10,3.4 11,6.2 14,6.3 11.6,8.1 12.4,11 10,9.3 7.6,11 8.4,8.1 6,6.3 9,6.2" fill="#ffff00"/>',
  "ca": '<rect width="20" height="14" fill="#fcdd09"/><g fill="#da121a"><rect y="1.6" width="20" height="1.6"/><rect y="4.7" width="20" height="1.6"/><rect y="7.8" width="20" height="1.6"/><rect y="10.9" width="20" height="1.6"/></g>',
  "cs": '<rect width="20" height="14" fill="#ffffff"/><rect y="7" width="20" height="7" fill="#d7141a"/><polygon points="0,0 9,7 0,14" fill="#11457e"/>',
  "hu": '<rect width="20" height="14" fill="#ffffff"/><rect width="20" height="4.7" fill="#ce2939"/><rect y="9.3" width="20" height="4.7" fill="#477050"/>',
  "ko": '<rect width="20" height="14" fill="#ffffff"/><path d="M10 3.4a3.6 3.6 0 0 1 0 7.2 1.8 1.8 0 0 1 0-3.6 1.8 1.8 0 0 0 0-3.6z" fill="#cd2e3a"/><path d="M10 10.6a3.6 3.6 0 0 1 0-7.2 1.8 1.8 0 0 1 0 3.6 1.8 1.8 0 0 0 0 3.6z" fill="#0047a0"/><g stroke="#000000" stroke-width=".9"><path d="M2.2 2.2l2.4 1.6M2.8 1.4l2.4 1.6M1.6 3l2.4 1.6"/><path d="M15.4 10.2l2.4 1.6M16 9.4l2.4 1.6M14.8 11l2.4 1.6"/><path d="M17.8 2.2l-2.4 1.6M17.2 1.4l-2.4 1.6M18.4 3l-2.4 1.6"/><path d="M4.6 10.2L2.2 11.8M5.2 9.4l-2.4 1.6M4 11l-2.4 1.6"/></g>',
  "lt": '<rect width="20" height="14" fill="#c1272d"/><rect width="20" height="9.4" fill="#006a44"/><rect width="20" height="4.7" fill="#fdb913"/>',
  "nl": '<rect width="20" height="14" fill="#ffffff"/><rect width="20" height="4.7" fill="#ae1c28"/><rect y="9.3" width="20" height="4.7" fill="#21468b"/>',
  "pl": '<rect width="20" height="14" fill="#ffffff"/><rect y="7" width="20" height="7" fill="#dc143c"/>',
  "ru": '<rect width="20" height="14" fill="#d52b1e"/><rect width="20" height="9.4" fill="#0039a6"/><rect width="20" height="4.7" fill="#ffffff"/>',
  "uk": '<rect width="20" height="14" fill="#ffd500"/><rect width="20" height="7" fill="#005bbb"/>',
  "zh-TW": '<rect width="20" height="14" fill="#fe0000"/><rect width="10" height="7" fill="#000095"/><g stroke="#ffffff" stroke-width=".8"><path d="M5 .8v5.4M2.3 3.5h5.4M3.1 1.6l3.8 3.8M6.9 1.6L3.1 5.4"/></g><circle cx="5" cy="3.5" r="1.5" fill="#ffffff"/>',
  "ar": '<rect width="20" height="14" fill="#165d31"/><g fill="#ffffff"><rect x="3" y="3.4" width="14" height="1.5" rx=".7"/><rect x="4.5" y="5.6" width="11" height="1.1" rx=".5"/><rect x="3" y="9.6" width="12.5" height=".9" rx=".45"/><polygon points="15.5,9.2 17.6,10 15.5,10.9"/></g>'};
let _seqBandeira = 0;
function svgBandeira(codigo) {
  // Cantos arredondados por recorte + bordinha discreta, para a
  // bandeira clara (Japão) não sumir no tema claro.
  const recorte = "recorte-bandeira-" + (++_seqBandeira);
  return '<svg class="bandeira" viewBox="0 0 20 14" aria-hidden="true" focusable="false">'
    + '<defs><clipPath id="' + recorte + '"><rect width="20" height="14" rx="2.5"/></clipPath></defs>'
    + '<g clip-path="url(#' + recorte + ')">' + (BANDEIRAS[codigo] || "") + '</g>'
    + '<rect x=".4" y=".4" width="19.2" height="13.2" rx="2.2" fill="none"'
    + ' stroke="rgba(0,0,0,.28)" stroke-width=".8"/></svg>';
}
function nomeIdioma(codigo) {
  const achado = IDIOMAS.find(([c]) => c === codigo);
  return achado ? achado[1] : codigo;
}
function atualizarSeletorIdioma() {
  document.getElementById("idioma_bandeira").innerHTML = svgBandeira(idiomaAtual);
  document.getElementById("idioma_nome").textContent = nomeIdioma(idiomaAtual);
  document.getElementById("idioma").setAttribute("aria-label",
    T("lbl_idioma") + ": " + nomeIdioma(idiomaAtual));
  document.querySelectorAll("#idioma_lista .idioma-opcao").forEach(op => {
    const ativa = op.dataset.idioma === idiomaAtual;
    op.classList.toggle("ativa", ativa);
    op.setAttribute("aria-selected", ativa ? "true" : "false");
  });
}
function montarListaIdiomas() {
  const lista = document.getElementById("idioma_lista");
  lista.innerHTML = "";
  IDIOMAS.forEach(([codigo, nome]) => {
    const op = document.createElement("button");
    op.type = "button";
    op.className = "idioma-opcao";
    op.dataset.idioma = codigo;
    op.setAttribute("role", "option");
    op.setAttribute("aria-selected", codigo === idiomaAtual ? "true" : "false");
    if (codigo === idiomaAtual) op.classList.add("ativa");
    op.innerHTML = svgBandeira(codigo)
      + '<span class="idioma-nome"></span>'
      + '<svg class="marca" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m4.5 12.5 5 5 10-11"/></svg>';
    op.querySelector(".idioma-nome").textContent = nome;
    op.addEventListener("click", () => escolherIdioma(codigo));
    lista.appendChild(op);
  });
}
function listaIdiomasAberta() {
  return !document.getElementById("idioma_lista").hidden;
}
function fecharListaIdiomas(devolverFoco) {
  if (!listaIdiomasAberta()) return;
  document.getElementById("idioma_lista").hidden = true;
  const btn = document.getElementById("idioma");
  btn.classList.remove("aberto");
  btn.setAttribute("aria-expanded", "false");
  if (devolverFoco) btn.focus();
}
function abrirListaIdiomas() {
  esconderTip();
  const lista = document.getElementById("idioma_lista");
  lista.hidden = false;
  const btn = document.getElementById("idioma");
  btn.classList.add("aberto");
  btn.setAttribute("aria-expanded", "true");
  const ativa = lista.querySelector(".idioma-opcao.ativa");
  if (ativa) ativa.focus();
}
// Avisinho ao trocar o idioma: o nome da aba do Orca só
// acompanha ao reabrir, então avisa na
// hora, já no idioma novo. Só na troca manual de verdade:
// escolherIdioma sai antes se o idioma já é o ativo, e o
// carregamento inicial/carregar peça não passam por aqui.
let timerToastIdioma = null;
// Fila simples entre o avisinho de idioma e o de peça salva
// reconhecida: um de cada vez no topo, sem se atropelar.
// Quem chega com o outro na tela espera a vez.
let toastIdiomaPendente = false;
let pecaToastAtual = null;    // peça salva oferecida no avisinho
let pecaToastPendente = null; // próxima peça a oferecer, se houver
// Peças que a pessoa já ignorou (ou carregou/salvou) nesta
// sessão: não oferece de novo. Chave = nome normalizado.
const pecasIgnoradasSessao = new Set();
let pecaAtualNome = "";       // nome normalizado da conta atual
let nomeSalvandoPendente = ""; // nome enviado ao salvar, aguardando retorno
function toastIdiomaVisivel() {
  const el = document.getElementById("toast_idioma");
  return !!(el && !el.hidden);
}
function esconderToastIdioma() {
  const el = document.getElementById("toast_idioma");
  if (!el) return;
  clearTimeout(timerToastIdioma);
  timerToastIdioma = null;
  el.classList.remove("visivel");
  el.hidden = true;
  // Vez do avisinho de peça que estava esperando na fila.
  if (pecaToastPendente && !pecaToastAtual) {
    const peca = pecaToastPendente;
    pecaToastPendente = null;
    mostrarToastPeca(peca);
  }
}
function mostrarToastIdioma() {
  const el = document.getElementById("toast_idioma");
  if (!el) return;
  if (pecaToastAtual) { toastIdiomaPendente = true; return; }
  toastIdiomaPendente = false;
  document.getElementById("toast_idioma_texto").textContent =
    T("aviso_idioma_reabrir");
  document.getElementById("toast_idioma_fechar")
    .setAttribute("aria-label", T("btn_fechar"));
  el.hidden = false;
  el.classList.remove("visivel");
  // Dois frames para a transição de entrada rodar.
  if (window.requestAnimationFrame) {
    requestAnimationFrame(() => requestAnimationFrame(
      () => el.classList.add("visivel")));
  } else {
    el.classList.add("visivel");
  }
  clearTimeout(timerToastIdioma);
  timerToastIdioma = setTimeout(esconderToastIdioma, 6000);
}
// Reconhecimento de peça salva (com aviso, sem carregar
// direto). Normaliza só caixa, espaços, underscore e hífen -
// sem inventar equivalência de palavras: "suporte_de_parede"
// vira "suporte de parede" e NÃO casa com "suporte da parede".
function normalizarNomePeca(nome) {
  return String(nome || "").normalize("NFKC").toLowerCase()
    .replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
}
function atualizarTextoToastPeca() {
  if (!pecaToastAtual) return;
  document.getElementById("toast_peca_texto").textContent =
    T("aviso_peca_reconhecida").replace("{nome}", pecaToastAtual.nome);
  document.getElementById("toast_peca_carregar").textContent =
    T("btn_carregar");
  document.getElementById("toast_peca_agora_nao").textContent =
    T("btn_agora_nao");
  document.getElementById("toast_peca_fechar")
    .setAttribute("aria-label", T("btn_fechar"));
}
function mostrarToastPeca(peca) {
  const el = document.getElementById("toast_peca");
  if (!el || !peca) return;
  if (toastIdiomaVisivel() || pecaToastAtual) {
    // Espera a vez na fila (vale a peça mais recente).
    if (!pecaToastAtual ||
        normalizarNomePeca(peca.nome) !==
          normalizarNomePeca(pecaToastAtual.nome)) {
      pecaToastPendente = peca;
    }
    return;
  }
  pecaToastAtual = peca;
  atualizarTextoToastPeca();
  el.hidden = false;
  el.classList.remove("visivel");
  if (window.requestAnimationFrame) {
    requestAnimationFrame(() => requestAnimationFrame(
      () => el.classList.add("visivel")));
  } else {
    el.classList.add("visivel");
  }
}
function esconderToastPeca() {
  const el = document.getElementById("toast_peca");
  if (el) {
    el.classList.remove("visivel");
    el.hidden = true;
  }
  pecaToastAtual = null;
  // Vez de quem estava esperando: primeiro o avisinho de
  // idioma, depois outra peça reconhecida (se ainda valer).
  if (toastIdiomaPendente) {
    toastIdiomaPendente = false;
    mostrarToastIdioma();
    return;
  }
  if (pecaToastPendente) {
    const peca = pecaToastPendente;
    pecaToastPendente = null;
    const chave = normalizarNomePeca(peca.nome);
    if (chave && chave !== pecaAtualNome &&
        !pecasIgnoradasSessao.has(chave) &&
        pecasSalvas.some(p => normalizarNomePeca(p.nome) === chave)) {
      mostrarToastPeca(peca);
    }
  }
}
function reconhecerPecaSalva(nomeSugerido) {
  const chave = normalizarNomePeca(nomeSugerido);
  if (!chave || chave === pecaAtualNome ||
      pecasIgnoradasSessao.has(chave)) return;
  const peca = pecasSalvas.find(
    p => normalizarNomePeca(p.nome) === chave);
  if (!peca) return;
  if (pecaToastAtual &&
      normalizarNomePeca(pecaToastAtual.nome) === chave) return;
  mostrarToastPeca(peca);
}
function escolherIdioma(codigo) {
  fecharListaIdiomas(true);
  if (codigo === idiomaAtual) { atualizarSeletorIdioma(); return; }
  idiomaAtual = codigo;
  idiomaManual = true;
  moedaManual = false;
  // A moeda acompanha o idioma (pt→R$, pt-PT/fr/de/it/es→€,
  // en→$, ja→¥ iene, zh→¥ yuan, sv→kr, tr→₺, vi→₫).
  moedaAtual = MOEDA_DO_IDIOMA[idiomaAtual] || moedaAtual;
  document.getElementById("moeda").value = moedaAtual;
  aplicarTextos(); salvar(); mostrarToastIdioma();
}
let ultimoResultado = {custo: 0, preco: 0};
let pecasSalvas = [];
let ultimoAviso = null;       // {chave, erro} - redesenha no idioma atual
let ultimaSugestaoNome = "";  // sugestão automática atual (arquivo > objeto)
let mesasSomadas = 0;         // mesas somadas no último fatiamento lido
let placasDetalhe = [];       // [{numero,nome,gramas,segundos,preco_kg}]
let placasAberto = false;     // dropdown de placas (fechado = clean)
// Nasce true: na carga do plugin (inclusive com projeto já
// aberto, sem evento ProjectOpened) gramas/tempo começam
// zerados até fatiar, carregar peça salva ou digitar à mão.
// A config salva não ressuscita os valores da peça anterior.
let leituraZeradaProjetoNovo = true;
let nomeManual = false;       // nome digitado à mão nesta sessão
const TEXTOS = {
pt:{sub:"Custo real e preço de venda da peça. Ao fatiar, as gramas, o tempo e o preço do filamento são lidos automaticamente. Salve a conta de cada peça e carregue de volta quando quiser — ao abrir o projeto, ela reconhece a peça e oferece a conta salva de volta.",
publico_br:"Feita para o público brasileiro — em português, em reais e com a conta de luz daqui. Funciona para todo mundo, em 23 idiomas.",
rodape_autor:"© {anos} Allan Johnny",
btn_ler:"Ler último fatiamento", resultado:"Resultado", configuracoes:"Configurações", da_conta:"da conta",
r_filamento_lbl:"Filamento", r_energia_lbl:"Energia", r_desgaste_lbl:"Desgaste da impressora",
r_mao_obra_lbl:"Mão de obra", r_falhas_lbl:"Margem para falhas",
r_embalagem_lbl:"Embalagem", r_materiais_lbl:"Materiais extras", r_taxas_lbl:"Taxas incluídas no preço",
custo_total:"Custo total da peça", preco_sugerido:"Preço de venda sugerido",
lbl_idioma:"Idioma", lbl_moeda:"Moeda", dica_moeda:"Ao trocar o idioma, a moeda acompanha. Troca só o símbolo, não converte os valores.",
lbl_impressora:"Impressora", outra:"Outra (manual)",
dica_impressora:"Potência média estimada imprimindo PLA — pode ajustar no campo ao lado.",
lbl_potencia:"Potência média da impressora (W)", dica_potencia:"Preenchida pela impressora escolhida; continua editável.",
lbl_preco_kg:"Preço do filamento ({s}/kg)", lbl_gramas:"Gramas da peça (g)",
lbl_tempo:"Tempo de impressão (horas e minutos)", lbl_energia:"Preço da energia ({s}/kWh)",
lbl_desgaste:"Desgaste da impressora ({s}/h)", lbl_preparo:"Preparo e acabamento (minutos)",
lbl_mao_obra:"Mão de obra ({s}/h)", lbl_embalagem:"Embalagem ({s})",
dica_embalagem:"Caixa, saquinho, etiqueta — o que você gasta para embalar a peça.",
lbl_materiais:"Materiais extras ({s})", dica_materiais:"Materiais à parte: argola, ímã, parafuso, tinta...", dica_lote_mesa:"Valores para a mesa inteira: se multiplicar as peças, ajuste embalagem e extras para a quantidade nova.",
lbl_falhas:"Margem para falhas (%)", lbl_taxas:"Taxas de venda/pagamento (%)", lbl_lucro:"Lucro sobre o custo (%)",
nota:"Como a conta é feita: custo = filamento + energia + desgaste + mão de obra, mais a margem de falhas, a embalagem e os materiais extras. O preço sugerido aplica o lucro sobre o custo e já embute as taxas, para você receber o lucro mesmo depois de pagar a taxa da venda.",
lendo:"Lendo o último fatiamento...",
sem_fatiamento:"Não consegui ler o último fatiamento — digite as gramas e o tempo manualmente.",
pecas_salvas:"Peças salvas", lbl_nome_peca:"Nome da peça", ph_nome_peca:"Nome da sua peça",
btn_salvar_peca:"Salvar peça", dica_pecas:"Guarda a conta completa com o nome da peça. Salvar com um nome que já existe atualiza aquela peça.",
sem_pecas:"Nenhuma peça salva ainda. Monte a conta e clique em Salvar peça.",
btn_carregar:"Carregar", btn_excluir:"Excluir", btn_confirmar:"Confirmar exclusão?",
custo_curto:"Custo", preco_curto:"Preço",
aviso_salva:"Peça salva.", aviso_atualizada:"Peça atualizada.", aviso_excluida:"Peça excluída.",
aviso_carregada:"Peça carregada — a conta dela está aqui na aba Calculadora.",
aviso_limite:"Limite de 200 peças salvas atingido. Exclua uma peça para salvar outra.",
aviso_sem_nome:"Dê um nome para a peça antes de salvar.",
aviso_idioma_reabrir:"Idioma alterado. Feche e abra o Orca novamente para o nome da aba acompanhar.", btn_fechar:"Fechar", aviso_peca_reconhecida:"Peça salva encontrada: {nome}. Carregar a conta dela?", btn_agora_nao:"Agora não",
lbl_tema:"Tema", tema_auto:"Automático (segue o Orca)", tema_claro:"Claro", tema_escuro:"Escuro",
grafico_titulo:"Divisão do custo", grafico_sem_dados:"Sem valores ainda.", grafico_rosca:"Pizza", grafico_colunas:"Colunas", grafico_area:"Área",
tip_idioma:"Idioma da calculadora. Ao trocar, a moeda acompanha.",
tip_moeda:"Moeda dos valores. Troca só o símbolo, não converte os valores.",
tip_tema:"Tema da aba: automático segue o Orca, ou force claro/escuro.",
tip_impressora:"Escolha a impressora para preencher a potência média dela.",
tip_potencia:"Consumo médio da impressora imprimindo, em watts. É o que entra na conta da energia.",
tip_preco_kg:"Quanto você pagou no quilo do filamento. Ao fatiar, vem do perfil do Orca.",
tip_gramas:"Peso da peça já fatiada, em gramas. Vem da leitura do fatiamento.",
tip_tempo:"Quanto a peça demora para imprimir. Vem da leitura do fatiamento.",
tip_energia:"Preço de 1 kWh na sua conta de luz. Para descobrir: pegue o valor total da fatura, tire a iluminação pública e divida pelos kWh consumidos no mês.",
tip_desgaste:"Reserva por hora para a máquina se pagar e para manutenção. Conta simples: preço da impressora ÷ horas que ela aguenta. Ex.: R$ 2.000 ÷ 5.000 h = R$ 0,40/h.",
tip_preparo:"Tempo que você gasta preparando e dando acabamento na peça.",
tip_mao_obra:"Quanto vale a sua hora de trabalho. Conta só o preparo e o acabamento, não o tempo que a impressora trabalha sozinha.",
tip_embalagem:"Tudo que envolve embalar a peça: caixinha, plástico bolha, saquinho, etiqueta. Some e coloque o valor aqui. Valor total para a mesa/lote inteiro, não por peça. Se multiplicar as peças, ajuste para a quantidade nova.",
tip_materiais:"O que vai junto na peça: argola, correntinha de chaveiro, ímã, parafuso, tinta, cola, lixa. Valor total para a mesa/lote inteiro, não por peça. Ex.: 10 peças com 1 parafuso cada = valor de 10 parafusos.",
tip_falhas:"Porcentagem para cobrir impressões que dão errado e precisam ser refeitas.",
tip_taxas:"Taxa que a venda cobra (plataforma, cartão, Pix...). Já vem embutida no preço sugerido.",
tip_lucro:"Porcentagem de lucro sobre o custo. O padrão é 50%; ajuste para o seu mercado.",
tip_nome_peca:"Nome para guardar esta conta nas Peças salvas. Vem do nome do arquivo do projeto; se não tiver, do objeto na placa.",
aba_calculadora:"Calculadora", aba_ajustes:"Configurações"},
en:{sub:"Real cost and selling price of the part. When you slice, grams, time and filament price are read automatically. Save each part's calculation and load it back whenever you like — open the project and it recognizes the part and offers the saved calculation back.",
publico_br:"Made for Brazilian users — in Portuguese, in reais, with local electricity prices. Works for everyone, in 23 languages.",
rodape_autor:"© {anos} Allan Johnny",
btn_ler:"Read last slice", resultado:"Result", configuracoes:"Settings", da_conta:"for the calculation",
r_filamento_lbl:"Filament", r_energia_lbl:"Energy", r_desgaste_lbl:"Printer wear",
r_mao_obra_lbl:"Labor", r_falhas_lbl:"Failure margin",
r_embalagem_lbl:"Packaging", r_materiais_lbl:"Extra materials", r_taxas_lbl:"Fees included in the price",
custo_total:"Total part cost", preco_sugerido:"Suggested selling price",
lbl_idioma:"Language", lbl_moeda:"Currency", dica_moeda:"Changing the language also changes the currency. Changes only the symbol, does not convert values.",
lbl_impressora:"Printer", outra:"Other (manual)",
dica_impressora:"Estimated average power printing PLA — adjustable in the next field.",
lbl_potencia:"Average printer power (W)", dica_potencia:"Filled in by the chosen printer; still editable.",
lbl_preco_kg:"Filament price ({s}/kg)", lbl_gramas:"Part weight (g)",
lbl_tempo:"Print time (hours and minutes)", lbl_energia:"Energy price ({s}/kWh)",
lbl_desgaste:"Printer wear ({s}/h)", lbl_preparo:"Setup and finishing (minutes)",
lbl_mao_obra:"Labor ({s}/h)", lbl_embalagem:"Packaging ({s})",
dica_embalagem:"Box, bag, label — what you spend to package the part.",
lbl_materiais:"Extra materials ({s})", dica_materiais:"Extra materials: keyring, magnet, screw, paint...", dica_lote_mesa:"Values for the whole plate: if you duplicate the parts, adjust packaging and extras for the new quantity.",
lbl_falhas:"Failure margin (%)", lbl_taxas:"Selling/payment fees (%)", lbl_lucro:"Profit over cost (%)",
nota:"How it is calculated: cost = filament + energy + wear + labor, plus the failure margin, packaging and extra materials. The suggested price applies profit over the cost and already includes the fees, so you keep the profit after paying the selling fee.",
lendo:"Reading the last slice...",
sem_fatiamento:"Could not read the last slice — type the grams and time manually.",
pecas_salvas:"Saved parts", lbl_nome_peca:"Part name", ph_nome_peca:"Your part name",
btn_salvar_peca:"Save part", dica_pecas:"Stores the full calculation under the part name. Saving with an existing name updates that part.",
sem_pecas:"No saved parts yet. Set up the calculation and click Save part.",
btn_carregar:"Load", btn_excluir:"Delete", btn_confirmar:"Confirm delete?",
custo_curto:"Cost", preco_curto:"Price",
aviso_salva:"Part saved.", aviso_atualizada:"Part updated.", aviso_excluida:"Part deleted.",
aviso_carregada:"Part loaded — its calculation is here in the Calculator tab.",
aviso_limite:"Limit of 200 saved parts reached. Delete a part to save another.",
aviso_sem_nome:"Give the part a name before saving.",
aviso_idioma_reabrir:"Language changed. Close and reopen Orca for the tab name to follow.", btn_fechar:"Close", aviso_peca_reconhecida:"Saved part found: {nome}. Load its calculation?", btn_agora_nao:"Not now",
lbl_tema:"Theme", tema_auto:"Automatic (follows Orca)", tema_claro:"Light", tema_escuro:"Dark",
grafico_titulo:"Cost breakdown", grafico_sem_dados:"No values yet.", grafico_rosca:"Pie", grafico_colunas:"Columns", grafico_area:"Area",
tip_idioma:"Calculator language. Changing it also changes the currency.",
tip_moeda:"Currency of the values. Changes only the symbol, does not convert values.",
tip_tema:"Tab theme: automatic follows Orca, or force light/dark.",
tip_impressora:"Pick the printer to fill in its average power.",
tip_potencia:"Average power draw while printing, in watts. This goes into the energy cost.",
tip_preco_kg:"What you paid per kilo of filament. When you slice, it comes from the Orca profile.",
tip_gramas:"Weight of the sliced part, in grams. Comes from reading the slice.",
tip_tempo:"How long the part takes to print. Comes from reading the slice.",
tip_energia:"Price of 1 kWh on your electricity bill. To find it: take the bill total, subtract public lighting fees, and divide by the kWh used that month.",
tip_desgaste:"Hourly reserve so the machine pays for itself and covers maintenance. Simple math: printer price ÷ hours it lasts. E.g.: $400 ÷ 5,000 h = $0.08/h.",
tip_preparo:"Time you spend setting up and finishing the part.",
tip_mao_obra:"What your working hour is worth. Counts only setup and finishing, not the time the printer works alone.",
tip_embalagem:"Everything involved in packaging the part: box, bubble wrap, bag, label. Add it up and put the value here. Total value for the whole plate/batch, not per part. If you duplicate the parts, adjust it for the new quantity.",
tip_materiais:"What goes with the part: keyring, keychain chain, magnet, screw, paint, glue, sandpaper. Total value for the whole plate/batch, not per part. E.g. 10 parts with 1 screw each = the cost of 10 screws.",
tip_falhas:"Percentage to cover prints that fail and need to be redone.",
tip_taxas:"Fee charged on the sale (platform, card, etc.). Already included in the suggested price.",
tip_lucro:"Profit percentage over the cost. Default is 50%; adjust to your market.",
tip_nome_peca:"Name to store this calculation in Saved parts. It comes from the project file name; if there is none, from the object on the plate.",
aba_calculadora:"Calculator", aba_ajustes:"Settings"},
es:{sub:"Costo real y precio de venta de la pieza. Al laminar, los gramos, el tiempo y el precio del filamento se leen automáticamente. Guarda el cálculo de cada pieza y vuelve a cargarlo cuando quieras: al abrir el proyecto, reconoce la pieza y ofrece cargar el cálculo guardado.",
publico_br:"Hecha para el público brasileño: en portugués, en reales y con la factura de luz de allí. Funciona para todos, en 23 idiomas.",
rodape_autor:"© {anos} Allan Johnny",
btn_ler:"Leer última laminación", resultado:"Resultado", configuracoes:"Configuración", da_conta:"del cálculo",
r_filamento_lbl:"Filamento", r_energia_lbl:"Energía", r_desgaste_lbl:"Desgaste de la impresora",
r_mao_obra_lbl:"Mano de obra", r_falhas_lbl:"Margen para fallos",
r_embalagem_lbl:"Embalaje", r_materiais_lbl:"Materiales extra", r_taxas_lbl:"Tasas incluidas en el precio",
custo_total:"Costo total de la pieza", preco_sugerido:"Precio de venta sugerido",
lbl_idioma:"Idioma", lbl_moeda:"Moneda", dica_moeda:"Al cambiar el idioma, la moneda acompaña. Cambia solo el símbolo, no convierte los valores.",
lbl_impressora:"Impresora", outra:"Otra (manual)",
dica_impressora:"Potencia media estimada imprimiendo PLA — ajustable en el campo de al lado.",
lbl_potencia:"Potencia media de la impresora (W)", dica_potencia:"Completada por la impresora elegida; sigue editable.",
lbl_preco_kg:"Precio del filamento ({s}/kg)", lbl_gramas:"Gramos de la pieza (g)",
lbl_tempo:"Tiempo de impresión (horas y minutos)", lbl_energia:"Precio de la energía ({s}/kWh)",
lbl_desgaste:"Desgaste de la impresora ({s}/h)", lbl_preparo:"Preparación y acabado (minutos)",
lbl_mao_obra:"Mano de obra ({s}/h)", lbl_embalagem:"Embalaje ({s})",
dica_embalagem:"Caja, bolsita, etiqueta — lo que gastas para embalar la pieza.",
lbl_materiais:"Materiales extra ({s})", dica_materiais:"Materiales aparte: argolla, imán, tornillo, pintura...", dica_lote_mesa:"Valores para toda la bandeja: si multiplicas las piezas, ajusta el embalaje y los extras a la nueva cantidad.",
lbl_falhas:"Margen para fallos (%)", lbl_taxas:"Tasas de venta/pago (%)", lbl_lucro:"Ganancia sobre el costo (%)",
nota:"Cómo se calcula: costo = filamento + energía + desgaste + mano de obra, más el margen para fallos, el embalaje y los materiales extra. El precio sugerido aplica la ganancia sobre el costo y ya incluye las tasas, para que recibas la ganancia después de pagar la tasa de venta.",
lendo:"Leyendo la última laminación...",
sem_fatiamento:"No pude leer la última laminación — escribe los gramos y el tiempo manualmente.",
pecas_salvas:"Piezas guardadas", lbl_nome_peca:"Nombre de la pieza", ph_nome_peca:"Nombre de tu pieza",
btn_salvar_peca:"Guardar pieza", dica_pecas:"Guarda el cálculo completo con el nombre de la pieza. Guardar con un nombre que ya existe actualiza esa pieza.",
sem_pecas:"Ninguna pieza guardada todavía. Arma el cálculo y haz clic en Guardar pieza.",
btn_carregar:"Cargar", btn_excluir:"Eliminar", btn_confirmar:"¿Confirmar eliminación?",
custo_curto:"Costo", preco_curto:"Precio",
aviso_salva:"Pieza guardada.", aviso_atualizada:"Pieza actualizada.", aviso_excluida:"Pieza eliminada.",
aviso_carregada:"Pieza cargada — su cálculo está aquí en la pestaña Calculadora.",
aviso_limite:"Límite de 200 piezas guardadas alcanzado. Elimina una pieza para guardar otra.",
aviso_sem_nome:"Ponle un nombre a la pieza antes de guardarla.",
aviso_idioma_reabrir:"Idioma cambiado. Cierra y vuelve a abrir Orca para que el nombre de la pestaña acompañe.", btn_fechar:"Cerrar", aviso_peca_reconhecida:"Pieza guardada encontrada: {nome}. ¿Cargar su cálculo?", btn_agora_nao:"Ahora no",
lbl_tema:"Tema", tema_auto:"Automático (sigue a Orca)", tema_claro:"Claro", tema_escuro:"Oscuro",
grafico_titulo:"División del costo", grafico_sem_dados:"Sin valores todavía.", grafico_rosca:"Pizza", grafico_colunas:"Columnas", grafico_area:"Área",
tip_idioma:"Idioma de la calculadora. Al cambiarlo, la moneda acompaña.",
tip_moeda:"Moneda de los valores. Cambia solo el símbolo, no convierte los valores.",
tip_tema:"Tema de la pestaña: automático sigue a Orca, o fuerza claro/oscuro.",
tip_impressora:"Elige la impresora para completar su potencia media.",
tip_potencia:"Consumo medio de la impresora imprimiendo, en vatios. Es lo que entra en el costo de energía.",
tip_preco_kg:"Cuánto pagaste por el kilo de filamento. Al laminar, viene del perfil de Orca.",
tip_gramas:"Peso de la pieza laminada, en gramos. Viene de la lectura de la laminación.",
tip_tempo:"Cuánto tarda la pieza en imprimirse. Viene de la lectura de la laminación.",
tip_energia:"Precio de 1 kWh en tu factura de luz. Para descubrirlo: toma el valor total de la factura, quita el alumbrado público y divide por los kWh consumidos en el mes.",
tip_desgaste:"Reserva por hora para que la máquina se pague y para mantenimiento. Cuenta simple: precio de la impresora ÷ horas que aguanta. Ej.: 400 ÷ 5.000 h = 0,08/h.",
tip_preparo:"Tiempo que gastas preparando y dando acabado a la pieza.",
tip_mao_obra:"Cuánto vale tu hora de trabajo. Cuenta solo la preparación y el acabado, no el tiempo que la impresora trabaja sola.",
tip_embalagem:"Todo lo que implica embalar la pieza: cajita, plástico de burbujas, bolsita, etiqueta. Suma y pon el valor aquí. Valor total para toda la bandeja/lote, no por pieza. Si multiplicas las piezas, ajústalo a la nueva cantidad.",
tip_materiais:"Lo que va junto con la pieza: argolla, cadenita de llavero, imán, tornillo, pintura, pegamento, lija. Valor total para toda la bandeja/lote, no por pieza. Ej.: 10 piezas con 1 tornillo cada una = el valor de 10 tornillos.",
tip_falhas:"Porcentaje para cubrir impresiones que salen mal y hay que repetir.",
tip_taxas:"Tasa que cobra la venta (plataforma, tarjeta, etc.). Ya viene incluida en el precio sugerido.",
tip_lucro:"Porcentaje de ganancia sobre el costo. El estándar es 50%; ajústalo a tu mercado.",
tip_nome_peca:"Nombre para guardar este cálculo en Piezas guardadas. Viene del nombre del archivo del proyecto; si no hay, del objeto en la placa.",
aba_calculadora:"Calculadora", aba_ajustes:"Configuración"}
};
// Chaves de valor/vida útil da impressora e rótulos curtos
// dos gráficos, mais os idiomas abaixo.
Object.assign(TEXTOS.pt, {"lbl_valor_impressora": "Valor da impressora ({s})", "dica_valor_impressora": "Quanto você pagou nela. Ao mudar, o desgaste por hora se ajusta sozinho.", "lbl_vida_util": "Vida útil da impressora (horas)", "tip_valor_impressora": "Quanto custou a sua impressora. Junto com a vida útil, calcula o desgaste por hora: valor ÷ horas. Sugestão inicial: 2.000.", "tip_vida_util": "Quantas horas de impressão a impressora deve aguentar (padrão: 5.000 h). Junto com o valor dela, calcula o desgaste por hora. Depois você ainda pode ajustar o desgaste na mão.", "g_filamento": "Filamento", "g_energia": "Energia", "g_desgaste": "Desgaste", "g_mao_obra": "Mão de obra", "g_falhas": "Falhas", "g_embalagem": "Embalagem", "g_materiais": "Materiais"});
Object.assign(TEXTOS.en, {"lbl_valor_impressora": "Printer price ({s})", "dica_valor_impressora": "What you paid for it. Changing it adjusts the hourly wear automatically.", "lbl_vida_util": "Printer lifespan (hours)", "tip_valor_impressora": "What your printer cost. Together with its lifespan, it calculates hourly wear: price ÷ hours. Starting suggestion: 2,000.", "tip_vida_util": "How many printing hours the printer should last (default: 5,000 h). Together with its price, it calculates hourly wear. You can still adjust wear manually afterwards.", "g_filamento": "Filament", "g_energia": "Energy", "g_desgaste": "Wear", "g_mao_obra": "Labor", "g_falhas": "Failures", "g_embalagem": "Packaging", "g_materiais": "Materials"});
Object.assign(TEXTOS.es, {"lbl_valor_impressora": "Valor de la impresora ({s})", "dica_valor_impressora": "Cuánto pagaste por ella. Al cambiarlo, el desgaste por hora se ajusta solo.", "lbl_vida_util": "Vida útil de la impresora (horas)", "tip_valor_impressora": "Cuánto costó tu impresora. Junto con la vida útil, calcula el desgaste por hora: valor ÷ horas. Sugerencia inicial: 2.000.", "tip_vida_util": "Cuántas horas de impresión debería aguantar la impresora (por defecto: 5.000 h). Junto con su valor, calcula el desgaste por hora. Después aún puedes ajustar el desgaste a mano.", "g_filamento": "Filamento", "g_energia": "Energía", "g_desgaste": "Desgaste", "g_mao_obra": "Mano de obra", "g_falhas": "Fallos", "g_embalagem": "Embalaje", "g_materiais": "Materiales"});
TEXTOS["pt-PT"] = {"sub": "Custo real e preço de venda da peça. Ao fatiar, as gramas, o tempo e o preço do filamento são lidos automaticamente. Guarde a conta de cada peça e carregue-a de volta quando quiser — ao abrir o projeto, reconhece a peça e oferece a conta guardada de volta.", "publico_br": "Feita para o público brasileiro — em português, em reais e com a fatura de eletricidade de lá. Funciona para toda a gente, em 23 idiomas.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Ler último fatiamento", "resultado": "Resultado", "configuracoes": "Definições", "da_conta": "da conta", "r_filamento_lbl": "Filamento", "r_energia_lbl": "Energia", "r_desgaste_lbl": "Desgaste da impressora", "r_mao_obra_lbl": "Mão de obra", "r_falhas_lbl": "Margem para falhas", "r_embalagem_lbl": "Embalagem", "r_materiais_lbl": "Materiais extra", "r_taxas_lbl": "Taxas incluídas no preço", "custo_total": "Custo total da peça", "preco_sugerido": "Preço de venda sugerido", "lbl_idioma": "Idioma", "lbl_moeda": "Moeda", "dica_moeda": "Ao mudar o idioma, a moeda acompanha. Muda só o símbolo, não converte os valores.", "lbl_impressora": "Impressora", "outra": "Outra (manual)", "dica_impressora": "Potência média estimada a imprimir PLA — pode ajustar no campo ao lado.", "lbl_potencia": "Potência média da impressora (W)", "dica_potencia": "Preenchida pela impressora escolhida; continua editável.", "lbl_preco_kg": "Preço do filamento ({s}/kg)", "lbl_gramas": "Gramas da peça (g)", "lbl_tempo": "Tempo de impressão (horas e minutos)", "lbl_energia": "Preço da energia ({s}/kWh)", "lbl_desgaste": "Desgaste da impressora ({s}/h)", "lbl_preparo": "Preparação e acabamento (minutos)", "lbl_mao_obra": "Mão de obra ({s}/h)", "lbl_embalagem": "Embalagem ({s})", "dica_embalagem": "Caixa, saquinho, etiqueta — o que gasta para embalar a peça.", "lbl_materiais": "Materiais extra ({s})", "dica_materiais": "Materiais à parte: argola, íman, parafuso, tinta...", "dica_lote_mesa": "Valores para a mesa inteira: se multiplicar as peças, ajuste a embalagem e os extras para a nova quantidade.", "lbl_falhas": "Margem para falhas (%)", "lbl_taxas": "Taxas de venda/pagamento (%)", "lbl_lucro": "Lucro sobre o custo (%)", "nota": "Como a conta é feita: custo = filamento + energia + desgaste + mão de obra, mais a margem de falhas, a embalagem e os materiais extra. O preço sugerido aplica o lucro sobre o custo e já inclui as taxas, para receber o lucro mesmo depois de pagar a taxa da venda.", "lendo": "A ler o último fatiamento...", "sem_fatiamento": "Não consegui ler o último fatiamento — escreva as gramas e o tempo manualmente.", "pecas_salvas": "Peças guardadas", "lbl_nome_peca": "Nome da peça", "ph_nome_peca": "Nome da sua peça", "btn_salvar_peca": "Guardar peça", "dica_pecas": "Guarda a conta completa com o nome da peça. Guardar com um nome que já existe atualiza essa peça.", "sem_pecas": "Ainda não há peças guardadas. Monte a conta e clique em Guardar peça.", "btn_carregar": "Carregar", "btn_excluir": "Eliminar", "btn_confirmar": "Confirmar eliminação?", "custo_curto": "Custo", "preco_curto": "Preço", "aviso_salva": "Peça guardada.", "aviso_atualizada": "Peça atualizada.", "aviso_excluida": "Peça eliminada.", "aviso_carregada": "Peça carregada — a conta dela está aqui no separador Calculadora.", "aviso_limite": "Limite de 200 peças guardadas atingido. Elimine uma peça para guardar outra.", "aviso_sem_nome": "Dê um nome à peça antes de guardar.", "aviso_idioma_reabrir": "Idioma alterado. Feche e abra o Orca novamente para o nome do separador acompanhar.", "btn_fechar": "Fechar", "aviso_peca_reconhecida": "Peça guardada encontrada: {nome}. Carregar a conta dela?", "btn_agora_nao": "Agora não", "lbl_tema": "Tema", "tema_auto": "Automático (segue o Orca)", "tema_claro": "Claro", "tema_escuro": "Escuro", "grafico_titulo": "Divisão do custo", "grafico_sem_dados": "Ainda sem valores.", "grafico_rosca": "Pizza", "grafico_colunas": "Colunas", "grafico_area": "Área", "tip_idioma": "Idioma da calculadora. Ao mudar, a moeda acompanha.", "tip_moeda": "Moeda dos valores. Muda só o símbolo, não converte os valores.", "tip_tema": "Tema do separador no ecrã: automático segue o Orca, ou force claro/escuro.", "tip_impressora": "Escolha a impressora para preencher a potência média dela.", "tip_potencia": "Consumo médio da impressora a imprimir, em watts. É o que entra na conta da energia.", "tip_preco_kg": "Quanto pagou pelo quilo do filamento. Ao fatiar, vem do perfil do Orca.", "tip_gramas": "Peso da peça já fatiada, em gramas. Vem da leitura do fatiamento.", "tip_tempo": "Quanto tempo a peça demora a imprimir. Vem da leitura do fatiamento.", "tip_energia": "Preço de 1 kWh na sua fatura de eletricidade. Para descobrir: pegue no valor total da fatura, retire a iluminação pública e divida pelos kWh consumidos no mês.", "tip_desgaste": "Reserva por hora para a máquina se pagar e para manutenção. Conta simples: preço da impressora ÷ horas que ela aguenta. Ex.: 2.000 € ÷ 5.000 h = 0,40 €/h.", "tip_preparo": "Tempo que gasta a preparar e a dar acabamento à peça.", "tip_mao_obra": "Quanto vale a sua hora de trabalho. Conta só a preparação e o acabamento, não o tempo em que a impressora trabalha sozinha.", "tip_embalagem": "Tudo o que envolve embalar a peça: caixinha, plástico bolha, saquinho, etiqueta. Some e coloque o valor aqui. Valor total para a mesa/lote inteiro, não por peça. Se multiplicar as peças, ajuste-o para a nova quantidade.", "tip_materiais": "O que vai junto com a peça: argola, correntinha de porta-chaves, íman, parafuso, tinta, cola, lixa. Valor total para a mesa/lote inteiro, não por peça. Ex.: 10 peças com 1 parafuso cada = valor de 10 parafusos.", "tip_falhas": "Percentagem para cobrir impressões que correm mal e têm de ser refeitas.", "tip_taxas": "Taxa cobrada pela venda (plataforma, cartão, etc.). Já vem incluída no preço sugerido.", "tip_lucro": "Percentagem de lucro sobre o custo. O padrão é 50%; ajuste para o seu mercado.", "tip_nome_peca": "Nome para guardar esta conta nas Peças guardadas. Vem do nome do arquivo do projeto; se não tiver, do objeto na placa.", "aba_calculadora": "Calculadora", "aba_ajustes": "Definições", "lbl_valor_impressora": "Valor da impressora ({s})", "dica_valor_impressora": "Quanto pagou por ela. Ao mudar, o desgaste por hora ajusta-se sozinho.", "lbl_vida_util": "Vida útil da impressora (horas)", "tip_valor_impressora": "Quanto custou a sua impressora. Juntamente com a vida útil, calcula o desgaste por hora: valor ÷ horas. Sugestão inicial: 2.000.", "tip_vida_util": "Quantas horas de impressão a impressora deve aguentar (predefinição: 5.000 h). Juntamente com o valor dela, calcula o desgaste por hora. Depois ainda pode ajustar o desgaste à mão.", "g_filamento": "Filamento", "g_energia": "Energia", "g_desgaste": "Desgaste", "g_mao_obra": "Mão de obra", "g_falhas": "Falhas", "g_embalagem": "Embalagem", "g_materiais": "Materiais"};
TEXTOS["fr"] = {"sub": "Coût réel et prix de vente de la pièce. Au tranchage, les grammes, le temps et le prix du filament sont lus automatiquement. Enregistrez le calcul de chaque pièce et rechargez-le quand vous voulez — à l’ouverture du projet, elle reconnaît la pièce et propose de recharger le calcul enregistré.", "publico_br": "Pensée pour le public brésilien — en portugais, en réais, avec les prix de l'électricité du Brésil. Fonctionne pour tout le monde, en 23 langues.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Lire le dernier tranchage", "resultado": "Résultat", "configuracoes": "Réglages", "da_conta": "du calcul", "r_filamento_lbl": "Filament", "r_energia_lbl": "Énergie", "r_desgaste_lbl": "Usure de l'imprimante", "r_mao_obra_lbl": "Main-d'œuvre", "r_falhas_lbl": "Marge pour échecs", "r_embalagem_lbl": "Emballage", "r_materiais_lbl": "Matériaux supplémentaires", "r_taxas_lbl": "Frais inclus dans le prix", "custo_total": "Coût total de la pièce", "preco_sugerido": "Prix de vente suggéré", "lbl_idioma": "Langue", "lbl_moeda": "Devise", "dica_moeda": "Changer de langue change aussi la devise. Seul le symbole change, les valeurs ne sont pas converties.", "lbl_impressora": "Imprimante", "outra": "Autre (manuel)", "dica_impressora": "Puissance moyenne estimée en PLA — ajustable dans le champ voisin.", "lbl_potencia": "Puissance moyenne de l'imprimante (W)", "dica_potencia": "Remplie par l'imprimante choisie ; toujours modifiable.", "lbl_preco_kg": "Prix du filament ({s}/kg)", "lbl_gramas": "Poids de la pièce (g)", "lbl_tempo": "Temps d'impression (heures et minutes)", "lbl_energia": "Prix de l'énergie ({s}/kWh)", "lbl_desgaste": "Usure de l'imprimante ({s}/h)", "lbl_preparo": "Préparation et finition (minutes)", "lbl_mao_obra": "Main-d'œuvre ({s}/h)", "lbl_embalagem": "Emballage ({s})", "dica_embalagem": "Boîte, sachet, étiquette — ce que vous dépensez pour emballer la pièce.", "lbl_materiais": "Matériaux supplémentaires ({s})", "dica_materiais": "Matériaux à part : anneau, aimant, vis, peinture...", "dica_lote_mesa": "Valeurs pour tout le plateau : si vous multipliez les pièces, ajustez l’emballage et les extras pour la nouvelle quantité.", "lbl_falhas": "Marge pour échecs (%)", "lbl_taxas": "Frais de vente/paiement (%)", "lbl_lucro": "Bénéfice sur le coût (%)", "nota": "Calcul : coût = filament + énergie + usure + main-d'œuvre, plus la marge pour échecs, l'emballage et les matériaux supplémentaires. Le prix suggéré applique le bénéfice sur le coût et inclut déjà les frais, pour garder le bénéfice après les frais de vente.", "lendo": "Lecture du dernier tranchage...", "sem_fatiamento": "Impossible de lire le dernier tranchage — saisissez les grammes et le temps manuellement.", "pecas_salvas": "Pièces enregistrées", "lbl_nome_peca": "Nom de la pièce", "ph_nome_peca": "Nom de votre pièce", "btn_salvar_peca": "Enregistrer la pièce", "dica_pecas": "Enregistre le calcul complet sous le nom de la pièce. Enregistrer avec un nom existant met à jour cette pièce.", "sem_pecas": "Aucune pièce enregistrée. Préparez le calcul et cliquez sur Enregistrer la pièce.", "btn_carregar": "Charger", "btn_excluir": "Supprimer", "btn_confirmar": "Confirmer la suppression ?", "custo_curto": "Coût", "preco_curto": "Prix", "aviso_salva": "Pièce enregistrée.", "aviso_atualizada": "Pièce mise à jour.", "aviso_excluida": "Pièce supprimée.", "aviso_carregada": "Pièce chargée — son calcul est ici dans l'onglet Calculatrice.", "aviso_limite": "Limite de 200 pièces enregistrées atteinte. Supprimez une pièce pour en enregistrer une autre.", "aviso_sem_nome": "Donnez un nom à la pièce avant de l'enregistrer.", "aviso_idioma_reabrir": "Langue modifiée. Fermez puis rouvrez Orca pour que le nom de l'onglet suive.", "btn_fechar": "Fermer", "aviso_peca_reconhecida": "Pièce enregistrée trouvée : {nome}. Charger son calcul ?", "btn_agora_nao": "Pas maintenant", "lbl_tema": "Thème", "tema_auto": "Automatique (suit Orca)", "tema_claro": "Clair", "tema_escuro": "Sombre", "grafico_titulo": "Répartition du coût", "grafico_sem_dados": "Pas encore de valeurs.", "grafico_rosca": "Camembert", "grafico_colunas": "Colonnes", "grafico_area": "Aire", "tip_idioma": "Langue de la calculatrice. La changer change aussi la devise.", "tip_moeda": "Devise des valeurs. Seul le symbole change, les valeurs ne sont pas converties.", "tip_tema": "Thème de l'onglet : automatique suit Orca, ou forcez clair/sombre.", "tip_impressora": "Choisissez l'imprimante pour remplir sa puissance moyenne.", "tip_potencia": "Consommation moyenne pendant l'impression, en watts. Elle entre dans le coût d'énergie.", "tip_preco_kg": "Ce que vous avez payé le kilo de filament. Au tranchage, il vient du profil Orca.", "tip_gramas": "Poids de la pièce tranchée, en grammes. Vient de la lecture du tranchage.", "tip_tempo": "Durée d'impression de la pièce. Vient de la lecture du tranchage.", "tip_energia": "Prix de 1 kWh sur votre facture d'électricité. Pour le trouver : prenez le total de la facture, retirez l'éclairage public et divisez par les kWh du mois.", "tip_desgaste": "Réserve horaire pour amortir la machine et l'entretien. Calcul simple : prix de l'imprimante ÷ heures de vie. Ex. : 2 000 € ÷ 5 000 h = 0,40 €/h.", "tip_preparo": "Temps passé à préparer et finir la pièce.", "tip_mao_obra": "Valeur de votre heure de travail. Compte seulement la préparation et la finition, pas le temps où l'imprimante travaille seule.", "tip_embalagem": "Tout ce qui sert à emballer la pièce : boîte, papier bulle, sachet, étiquette. Additionnez et mettez la valeur ici. Valeur totale pour tout le plateau/lot, pas par pièce. Si vous multipliez les pièces, ajustez-la pour la nouvelle quantité.", "tip_materiais": "Ce qui va avec la pièce : anneau, chaînette de porte-clés, aimant, vis, peinture, colle, papier de verre. Valeur totale pour tout le plateau/lot, pas par pièce. Ex. : 10 pièces avec 1 vis chacune = le prix de 10 vis.", "tip_falhas": "Pourcentage pour couvrir les impressions ratées à refaire.", "tip_taxas": "Frais prélevés sur la vente (plateforme, carte, etc.). Déjà inclus dans le prix suggéré.", "tip_lucro": "Pourcentage de bénéfice sur le coût. Par défaut 50 % ; ajustez à votre marché.", "tip_nome_peca": "Nom pour enregistrer ce calcul dans les Pièces enregistrées. Il vient du nom du fichier du projet ; sinon, de l'objet sur le plateau.", "aba_calculadora": "Calculatrice", "aba_ajustes": "Réglages", "lbl_valor_impressora": "Prix de l'imprimante ({s})", "dica_valor_impressora": "Ce que vous l'avez payée. Le changer ajuste l'usure horaire automatiquement.", "lbl_vida_util": "Durée de vie de l'imprimante (heures)", "tip_valor_impressora": "Combien a coûté votre imprimante. Avec sa durée de vie, elle calcule l'usure horaire : prix ÷ heures. Suggestion de départ : 2 000.", "tip_vida_util": "Combien d'heures d'impression l'imprimante devrait durer (par défaut : 5 000 h). Avec son prix, elle calcule l'usure horaire. Vous pouvez ensuite ajuster l'usure à la main.", "g_filamento": "Filament", "g_energia": "Énergie", "g_desgaste": "Usure", "g_mao_obra": "Main-d'œuvre", "g_falhas": "Échecs", "g_embalagem": "Emballage", "g_materiais": "Matériaux"};
TEXTOS["de"] = {"sub": "Echte Kosten und Verkaufspreis des Teils. Beim Slicen werden Gramm, Zeit und Filamentpreis automatisch gelesen. Speichern Sie die Berechnung jedes Teils und laden Sie sie jederzeit wieder — beim Öffnen des Projekts erkennt sie das Teil und bietet die gespeicherte Berechnung wieder an.", "publico_br": "Für brasilianische Nutzer gemacht — auf Portugiesisch, in Reais und mit den dortigen Strompreisen. Funktioniert für alle, in 23 Sprachen.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Letzten Slice lesen", "resultado": "Ergebnis", "configuracoes": "Einstellungen", "da_conta": "für die Berechnung", "r_filamento_lbl": "Filament", "r_energia_lbl": "Energie", "r_desgaste_lbl": "Druckerverschleiß", "r_mao_obra_lbl": "Arbeitszeit", "r_falhas_lbl": "Fehlermarge", "r_embalagem_lbl": "Verpackung", "r_materiais_lbl": "Zusatzmaterialien", "r_taxas_lbl": "Im Preis enthaltene Gebühren", "custo_total": "Gesamtkosten des Teils", "preco_sugerido": "Empfohlener Verkaufspreis", "lbl_idioma": "Sprache", "lbl_moeda": "Währung", "dica_moeda": "Mit der Sprache wechselt auch die Währung. Nur das Symbol ändert sich, Werte werden nicht umgerechnet.", "lbl_impressora": "Drucker", "outra": "Anderer (manuell)", "dica_impressora": "Geschätzte mittlere Leistung bei PLA — im Feld daneben anpassbar.", "lbl_potencia": "Mittlere Druckerleistung (W)", "dica_potencia": "Wird vom gewählten Drucker ausgefüllt; weiterhin editierbar.", "lbl_preco_kg": "Filamentpreis ({s}/kg)", "lbl_gramas": "Teilegewicht (g)", "lbl_tempo": "Druckzeit (Stunden und Minuten)", "lbl_energia": "Energiepreis ({s}/kWh)", "lbl_desgaste": "Druckerverschleiß ({s}/h)", "lbl_preparo": "Vorbereitung und Nacharbeit (Minuten)", "lbl_mao_obra": "Arbeitszeit ({s}/h)", "lbl_embalagem": "Verpackung ({s})", "dica_embalagem": "Schachtel, Beutel, Etikett — was Sie für die Verpackung ausgeben.", "lbl_materiais": "Zusatzmaterialien ({s})", "dica_materiais": "Zusatzmaterialien: Ring, Magnet, Schraube, Farbe...", "dica_lote_mesa": "Werte für die ganze Druckplatte: Wenn Sie die Teile vervielfältigen, passen Sie Verpackung und Zusatzmaterialien an die neue Menge an.", "lbl_falhas": "Fehlermarge (%)", "lbl_taxas": "Verkaufs-/Zahlungsgebühren (%)", "lbl_lucro": "Gewinn auf die Kosten (%)", "nota": "So wird gerechnet: Kosten = Filament + Energie + Verschleiß + Arbeitszeit, plus Fehlermarge, Verpackung und Zusatzmaterialien. Der empfohlene Preis schlägt den Gewinn auf die Kosten und enthält bereits die Gebühren, damit der Gewinn nach der Verkaufsgebühr bleibt.", "lendo": "Letzter Slice wird gelesen...", "sem_fatiamento": "Letzter Slice konnte nicht gelesen werden — Gramm und Zeit manuell eingeben.", "pecas_salvas": "Gespeicherte Teile", "lbl_nome_peca": "Teilename", "ph_nome_peca": "Name Ihres Teils", "btn_salvar_peca": "Teil speichern", "dica_pecas": "Speichert die ganze Berechnung unter dem Teilenamen. Speichern mit vorhandenem Namen aktualisiert dieses Teil.", "sem_pecas": "Noch keine gespeicherten Teile. Berechnung einrichten und auf Teil speichern klicken.", "btn_carregar": "Laden", "btn_excluir": "Löschen", "btn_confirmar": "Löschen bestätigen?", "custo_curto": "Kosten", "preco_curto": "Preis", "aviso_salva": "Teil gespeichert.", "aviso_atualizada": "Teil aktualisiert.", "aviso_excluida": "Teil gelöscht.", "aviso_carregada": "Teil geladen — seine Berechnung ist hier im Reiter Rechner.", "aviso_limite": "Limit von 200 gespeicherten Teilen erreicht. Löschen Sie ein Teil, um ein weiteres zu speichern.", "aviso_sem_nome": "Geben Sie dem Teil vor dem Speichern einen Namen.", "aviso_idioma_reabrir": "Sprache geändert. Schließen und öffnen Sie Orca erneut, damit der Reitername folgt.", "btn_fechar": "Schließen", "aviso_peca_reconhecida": "Gespeichertes Teil gefunden: {nome}. Seine Berechnung laden?", "btn_agora_nao": "Nicht jetzt", "lbl_tema": "Design", "tema_auto": "Automatisch (folgt Orca)", "tema_claro": "Hell", "tema_escuro": "Dunkel", "grafico_titulo": "Kostenaufteilung", "grafico_sem_dados": "Noch keine Werte.", "grafico_rosca": "Kuchen", "grafico_colunas": "Säulen", "grafico_area": "Fläche", "tip_idioma": "Sprache des Rechners. Mit ihr wechselt auch die Währung.", "tip_moeda": "Währung der Werte. Nur das Symbol ändert sich, Werte werden nicht umgerechnet.", "tip_tema": "Design des Reiters: automatisch folgt Orca, oder hell/dunkel erzwingen.", "tip_impressora": "Drucker wählen, um seine mittlere Leistung auszufüllen.", "tip_potencia": "Mittlere Leistungsaufnahme beim Drucken, in Watt. Sie geht in die Energiekosten ein.", "tip_preco_kg": "Was Sie pro Kilo Filament bezahlt haben. Beim Slicen kommt er aus dem Orca-Profil.", "tip_gramas": "Gewicht des geslicten Teils, in Gramm. Kommt aus dem gelesenen Slice.", "tip_tempo": "Wie lange das Teil zum Drucken braucht. Kommt aus dem gelesenen Slice.", "tip_energia": "Preis für 1 kWh auf Ihrer Stromrechnung. So finden Sie ihn: Rechnungsbetrag nehmen, Straßenbeleuchtung abziehen und durch die kWh des Monats teilen.", "tip_desgaste": "Stundenreserve, damit sich die Maschine bezahlt macht und Wartung abgedeckt ist. Einfache Rechnung: Druckerpreis ÷ Lebensdauer in Stunden. Z. B. 2.000 € ÷ 5.000 h = 0,40 €/h.", "tip_preparo": "Zeit, die Sie für Vorbereitung und Nacharbeit des Teils brauchen.", "tip_mao_obra": "Was Ihre Arbeitsstunde wert ist. Zählt nur Vorbereitung und Nacharbeit, nicht die Zeit, in der der Drucker allein arbeitet.", "tip_embalagem": "Alles zum Verpacken des Teils: Schachtel, Luftpolsterfolie, Beutel, Etikett. Zusammenzählen und Wert hier eintragen. Gesamtwert für die ganze Druckplatte/Charge, nicht pro Teil. Wenn Sie die Teile vervielfältigen, passen Sie ihn an die neue Menge an.", "tip_materiais": "Was zum Teil dazugehört: Ring, Schlüsselanhänger-Kette, Magnet, Schraube, Farbe, Kleber, Schleifpapier. Gesamtwert für die ganze Druckplatte/Charge, nicht pro Teil. Z. B. 10 Teile mit je 1 Schraube = Kosten für 10 Schrauben.", "tip_falhas": "Prozentsatz für Fehldrucke, die wiederholt werden müssen.", "tip_taxas": "Gebühr auf den Verkauf (Plattform, Karte usw.). Bereits im empfohlenen Preis enthalten.", "tip_lucro": "Gewinnprozentsatz auf die Kosten. Standard ist 50 %; an Ihren Markt anpassen.", "tip_nome_peca": "Name, um diese Berechnung bei den gespeicherten Teilen abzulegen. Er kommt vom Dateinamen des Projekts; sonst vom Objekt auf der Platte.", "aba_calculadora": "Rechner", "aba_ajustes": "Einstellungen", "lbl_valor_impressora": "Druckerpreis ({s})", "dica_valor_impressora": "Was Sie dafür bezahlt haben. Ändern passt den Verschleiß pro Stunde automatisch an.", "lbl_vida_util": "Drucker-Lebensdauer (Stunden)", "tip_valor_impressora": "Was Ihr Drucker gekostet hat. Zusammen mit der Lebensdauer berechnet er den Verschleiß pro Stunde: Preis ÷ Stunden. Startvorschlag: 2.000.", "tip_vida_util": "Wie viele Druckstunden der Drucker halten sollte (Standard: 5.000 h). Zusammen mit seinem Preis berechnet er den Verschleiß pro Stunde. Danach können Sie den Verschleiß noch von Hand anpassen.", "g_filamento": "Filament", "g_energia": "Energie", "g_desgaste": "Verschleiß", "g_mao_obra": "Arbeitszeit", "g_falhas": "Fehler", "g_embalagem": "Verpackung", "g_materiais": "Materialien"};
TEXTOS["it"] = {"sub": "Costo reale e prezzo di vendita del pezzo. Allo slicing, grammi, tempo e prezzo del filamento vengono letti automaticamente. Salva il calcolo di ogni pezzo e ricaricalo quando vuoi: aprendo il progetto, riconosce il pezzo e propone di ricaricare il calcolo salvato.", "publico_br": "Pensata per il pubblico brasiliano — in portoghese, in real e con i prezzi dell'elettricità locali. Funziona per tutti, in 23 lingue.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Leggi ultimo slicing", "resultado": "Risultato", "configuracoes": "Impostazioni", "da_conta": "del calcolo", "r_filamento_lbl": "Filamento", "r_energia_lbl": "Energia", "r_desgaste_lbl": "Usura della stampante", "r_mao_obra_lbl": "Manodopera", "r_falhas_lbl": "Margine per errori", "r_embalagem_lbl": "Imballaggio", "r_materiais_lbl": "Materiali extra", "r_taxas_lbl": "Commissioni incluse nel prezzo", "custo_total": "Costo totale del pezzo", "preco_sugerido": "Prezzo di vendita consigliato", "lbl_idioma": "Lingua", "lbl_moeda": "Valuta", "dica_moeda": "Cambiando lingua cambia anche la valuta. Cambia solo il simbolo, i valori non vengono convertiti.", "lbl_impressora": "Stampante", "outra": "Altra (manuale)", "dica_impressora": "Potenza media stimata stampando PLA — regolabile nel campo accanto.", "lbl_potencia": "Potenza media della stampante (W)", "dica_potencia": "Compilata dalla stampante scelta; resta modificabile.", "lbl_preco_kg": "Prezzo del filamento ({s}/kg)", "lbl_gramas": "Peso del pezzo (g)", "lbl_tempo": "Tempo di stampa (ore e minuti)", "lbl_energia": "Prezzo dell'energia ({s}/kWh)", "lbl_desgaste": "Usura della stampante ({s}/h)", "lbl_preparo": "Preparazione e finitura (minuti)", "lbl_mao_obra": "Manodopera ({s}/h)", "lbl_embalagem": "Imballaggio ({s})", "dica_embalagem": "Scatola, bustina, etichetta — quanto spendi per imballare il pezzo.", "lbl_materiais": "Materiali extra ({s})", "dica_materiais": "Materiali a parte: anello, magnete, vite, vernice...", "dica_lote_mesa": "Valori per tutto il piatto: se moltiplichi i pezzi, regola imballaggio ed extra per la nuova quantità.", "lbl_falhas": "Margine per errori (%)", "lbl_taxas": "Commissioni di vendita/pagamento (%)", "lbl_lucro": "Profitto sul costo (%)", "nota": "Come si calcola: costo = filamento + energia + usura + manodopera, più margine per errori, imballaggio e materiali extra. Il prezzo consigliato applica il profitto sul costo e include già le commissioni, così il profitto resta dopo la commissione di vendita.", "lendo": "Lettura dell'ultimo slicing...", "sem_fatiamento": "Impossibile leggere l'ultimo slicing — inserisci grammi e tempo manualmente.", "pecas_salvas": "Pezzi salvati", "lbl_nome_peca": "Nome del pezzo", "ph_nome_peca": "Nome del tuo pezzo", "btn_salvar_peca": "Salva pezzo", "dica_pecas": "Salva il calcolo completo con il nome del pezzo. Salvare con un nome esistente aggiorna quel pezzo.", "sem_pecas": "Nessun pezzo salvato. Prepara il calcolo e clicca Salva pezzo.", "btn_carregar": "Carica", "btn_excluir": "Elimina", "btn_confirmar": "Confermare l'eliminazione?", "custo_curto": "Costo", "preco_curto": "Prezzo", "aviso_salva": "Pezzo salvato.", "aviso_atualizada": "Pezzo aggiornato.", "aviso_excluida": "Pezzo eliminato.", "aviso_carregada": "Pezzo caricato — il suo calcolo è qui nella scheda Calcolatrice.", "aviso_limite": "Limite di 200 pezzi salvati raggiunto. Elimina un pezzo per salvarne un altro.", "aviso_sem_nome": "Dai un nome al pezzo prima di salvarlo.", "aviso_idioma_reabrir": "Lingua cambiata. Chiudi e riapri Orca perché il nome della scheda si aggiorni.", "btn_fechar": "Chiudi", "aviso_peca_reconhecida": "Pezzo salvato trovato: {nome}. Caricare il suo calcolo?", "btn_agora_nao": "Non ora", "lbl_tema": "Tema", "tema_auto": "Automatico (segue Orca)", "tema_claro": "Chiaro", "tema_escuro": "Scuro", "grafico_titulo": "Suddivisione del costo", "grafico_sem_dados": "Ancora nessun valore.", "grafico_rosca": "Torta", "grafico_colunas": "Colonne", "grafico_area": "Area", "tip_idioma": "Lingua della calcolatrice. Cambiandola cambia anche la valuta.", "tip_moeda": "Valuta dei valori. Cambia solo il simbolo, i valori non vengono convertiti.", "tip_tema": "Tema della scheda: automatico segue Orca, oppure forza chiaro/scuro.", "tip_impressora": "Scegli la stampante per compilare la sua potenza media.", "tip_potencia": "Consumo medio durante la stampa, in watt. Entra nel costo dell'energia.", "tip_preco_kg": "Quanto hai pagato il chilo di filamento. Allo slicing viene dal profilo Orca.", "tip_gramas": "Peso del pezzo slicato, in grammi. Viene dalla lettura dello slicing.", "tip_tempo": "Quanto impiega il pezzo a stamparsi. Viene dalla lettura dello slicing.", "tip_energia": "Prezzo di 1 kWh nella bolletta elettrica. Per trovarlo: prendi il totale della bolletta, togli l'illuminazione pubblica e dividi per i kWh del mese.", "tip_desgaste": "Riserva oraria perché la macchina si ripaghi e per la manutenzione. Conto semplice: prezzo della stampante ÷ ore di vita. Es.: 2.000 € ÷ 5.000 h = 0,40 €/h.", "tip_preparo": "Tempo che spendi a preparare e rifinire il pezzo.", "tip_mao_obra": "Quanto vale la tua ora di lavoro. Conta solo preparazione e finitura, non il tempo in cui la stampante lavora da sola.", "tip_embalagem": "Tutto ciò che serve per imballare il pezzo: scatolina, pluriball, bustina, etichetta. Somma e metti il valore qui. Valore totale per tutto il piatto/lotto, non per pezzo. Se moltiplichi i pezzi, regolalo per la nuova quantità.", "tip_materiais": "Ciò che va insieme al pezzo: anello, catenina portachiavi, magnete, vite, vernice, colla, carta vetrata. Valore totale per tutto il piatto/lotto, non per pezzo. Es.: 10 pezzi con 1 vite ciascuno = costo di 10 viti.", "tip_falhas": "Percentuale per coprire stampe andate male da rifare.", "tip_taxas": "Commissione sulla vendita (piattaforma, carta, ecc.). Già inclusa nel prezzo consigliato.", "tip_lucro": "Percentuale di profitto sul costo. Il predefinito è 50%; regolalo per il tuo mercato.", "tip_nome_peca": "Nome per salvare questo calcolo nei Pezzi salvati. Viene dal nome del file del progetto; se non c'è, dall'oggetto sul piatto.", "aba_calculadora": "Calcolatrice", "aba_ajustes": "Impostazioni", "lbl_valor_impressora": "Prezzo della stampante ({s})", "dica_valor_impressora": "Quanto l'hai pagata. Cambiandolo, l'usura oraria si regola da sola.", "lbl_vida_util": "Vita utile della stampante (ore)", "tip_valor_impressora": "Quanto è costata la tua stampante. Insieme alla vita utile calcola l'usura oraria: prezzo ÷ ore. Suggerimento iniziale: 2.000.", "tip_vida_util": "Quante ore di stampa la stampante dovrebbe durare (predefinito: 5.000 h). Insieme al suo prezzo calcola l'usura oraria. Poi puoi ancora regolare l'usura a mano.", "g_filamento": "Filamento", "g_energia": "Energia", "g_desgaste": "Usura", "g_mao_obra": "Manodopera", "g_falhas": "Errori", "g_embalagem": "Imballaggio", "g_materiais": "Materiali"};
TEXTOS["ja"] = {"sub": "部品の実際のコストと販売価格です。スライスすると、グラム数、時間、フィラメント価格が自動で読み取られます。部品ごとの計算を保存しておくと、プロジェクトを開いたときに部品を認識して、保存済みの計算を読み戻すか尋ねます。", "publico_br": "ブラジルのユーザー向けに作られました — ポルトガル語、レアル表示、現地の電気料金に対応。23言語で、誰でも使えます。", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "最後のスライスを読む", "resultado": "結果", "configuracoes": "設定", "da_conta": "計算の", "r_filamento_lbl": "フィラメント", "r_energia_lbl": "電気", "r_desgaste_lbl": "プリンターの消耗", "r_mao_obra_lbl": "人件費", "r_falhas_lbl": "失敗の余裕", "r_embalagem_lbl": "梱包", "r_materiais_lbl": "追加材料", "r_taxas_lbl": "価格に含まれる手数料", "custo_total": "部品の合計コスト", "preco_sugerido": "おすすめ販売価格", "lbl_idioma": "言語", "lbl_moeda": "通貨", "dica_moeda": "言語を変えると通貨も変わります。記号だけが変わり、金額は換算されません。", "lbl_impressora": "プリンター", "outra": "その他（手動）", "dica_impressora": "PLA印刷時の推定平均電力 — 隣の欄で調整できます。", "lbl_potencia": "プリンターの平均電力 (W)", "dica_potencia": "選んだプリンターで自動入力されます。変更もできます。", "lbl_preco_kg": "フィラメント価格 ({s}/kg)", "lbl_gramas": "部品の重さ (g)", "lbl_tempo": "印刷時間（時間と分）", "lbl_energia": "電気料金 ({s}/kWh)", "lbl_desgaste": "プリンターの消耗 ({s}/h)", "lbl_preparo": "準備と仕上げ（分）", "lbl_mao_obra": "人件費 ({s}/h)", "lbl_embalagem": "梱包 ({s})", "dica_embalagem": "箱、袋、ラベルなど、梱包にかかる費用です。", "lbl_materiais": "追加材料 ({s})", "dica_materiais": "追加材料：リング、磁石、ねじ、塗料など。", "dica_lote_mesa": "プレート全体の金額です。部品を増やしたら、新しい数量に合わせて梱包と追加材料も調整してください。", "lbl_falhas": "失敗の余裕 (%)", "lbl_taxas": "販売・決済手数料 (%)", "lbl_lucro": "コストに対する利益 (%)", "nota": "計算方法：コスト = フィラメント + 電気 + 消耗 + 人件費に、失敗の余裕、梱包、追加材料を加えます。おすすめ価格はコストに利益を上乗せし、手数料も含むので、販売手数料を払った後も利益が残ります。", "lendo": "最後のスライスを読み取り中...", "sem_fatiamento": "最後のスライスを読み取れませんでした — グラム数と時間を手で入力してください。", "pecas_salvas": "保存した部品", "lbl_nome_peca": "部品名", "ph_nome_peca": "部品の名前", "btn_salvar_peca": "部品を保存", "dica_pecas": "計算全体を部品名で保存します。同じ名前で保存するとその部品が更新されます。", "sem_pecas": "保存した部品はまだありません。計算を用意して「部品を保存」を押してください。", "btn_carregar": "読み込む", "btn_excluir": "削除", "btn_confirmar": "削除を確認しますか？", "custo_curto": "コスト", "preco_curto": "価格", "aviso_salva": "部品を保存しました。", "aviso_atualizada": "部品を更新しました。", "aviso_excluida": "部品を削除しました。", "aviso_carregada": "部品を読み込みました — 計算はこの計算機タブにあります。", "aviso_limite": "保存できる部品は200個までです。別の部品を保存するには1つ削除してください。", "aviso_sem_nome": "保存する前に部品名を付けてください。", "aviso_idioma_reabrir": "言語を変更しました。タブ名にも反映するには、Orcaを閉じて開き直してください。", "btn_fechar": "閉じる", "aviso_peca_reconhecida": "保存した部品が見つかりました：{nome}。その計算を読み込みますか？", "btn_agora_nao": "今はしない", "lbl_tema": "テーマ", "tema_auto": "自動（Orcaに従う）", "tema_claro": "ライト", "tema_escuro": "ダーク", "grafico_titulo": "コストの内訳", "grafico_sem_dados": "まだ値がありません。", "grafico_rosca": "円", "grafico_colunas": "棒", "grafico_area": "面", "tip_idioma": "計算機の言語です。変えると通貨も変わります。", "tip_moeda": "金額の通貨です。記号だけが変わり、金額は換算されません。", "tip_tema": "タブのテーマ：自動はOrcaに従い、ライト／ダークを固定もできます。", "tip_impressora": "プリンターを選ぶと平均電力が入力されます。", "tip_potencia": "印刷中の平均消費電力（ワット）です。電気代の計算に入ります。", "tip_preco_kg": "フィラメント1キロの購入価格です。スライス時はOrcaのプロファイルから来ます。", "tip_gramas": "スライスした部品の重さ（グラム）です。スライスの読み取りから来ます。", "tip_tempo": "部品の印刷にかかる時間です。スライスの読み取りから来ます。", "tip_energia": "電気料金票の1 kWhの価格です。調べ方：料金票の合計から公共照明費を引き、その月のkWhで割ります。", "tip_desgaste": "機械代の回収とメンテナンスのための1時間あたりの積立です。簡単な計算：プリンター価格 ÷ 寿命時間。例：200,000円 ÷ 5,000時間 = 40円/時間。", "tip_preparo": "部品の準備と仕上げにかかる時間です。", "tip_mao_obra": "あなたの作業1時間の価値です。準備と仕上げだけを数え、プリンターが一人で動く時間は数えません。", "tip_embalagem": "梱包に必要なものすべて：小箱、プチプチ、袋、ラベル。合計してここに入れてください。 1個分ではなく、プレート／ロット全体の合計金額です。部品を増やしたら、新しい数量に合わせて調整してください。", "tip_materiais": "部品に付けるもの：リング、キーホルダーのチェーン、磁石、ねじ、塗料、接着剤、紙やすり。 1個分ではなく、プレート／ロット全体の合計金額です。例：ねじ1本付きの部品10個なら、ねじ10本分の金額です。", "tip_falhas": "失敗して作り直す印刷をカバーする割合です。", "tip_taxas": "販売にかかる手数料（プラットフォーム、カードなど）です。おすすめ価格に含まれています。", "tip_lucro": "コストに対する利益の割合です。標準は50％。市場に合わせて調整してください。", "tip_nome_peca": "この計算を「保存した部品」に残す名前です。プロジェクトのファイル名から来ます。なければプレート上のオブジェクト名から来ます。", "aba_calculadora": "計算機", "aba_ajustes": "設定", "lbl_valor_impressora": "プリンターの価格 ({s})", "dica_valor_impressora": "購入価格です。変えると1時間あたりの消耗が自動で調整されます。", "lbl_vida_util": "プリンターの寿命（時間）", "tip_valor_impressora": "プリンターの購入価格です。寿命と合わせて1時間あたりの消耗を計算します：価格 ÷ 時間。最初の目安：200,000。", "tip_vida_util": "プリンターが何時間の印刷に耐えるかです（標準：5,000時間）。価格と合わせて1時間あたりの消耗を計算します。その後、手で消耗を調整することもできます。", "g_filamento": "フィラメント", "g_energia": "電気", "g_desgaste": "消耗", "g_mao_obra": "人件費", "g_falhas": "失敗", "g_embalagem": "梱包", "g_materiais": "材料"};
TEXTOS["zh"] = {"sub": "零件的真实成本和售价。切片时会自动读取克数、时间和耗材价格。保存每个零件的计算，打开项目时会自动识别零件，并提示是否重新载入已保存的计算。", "publico_br": "为巴西用户打造——葡萄牙语、雷亚尔、当地电价。支持 23 种语言，人人可用。", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "读取上次切片", "resultado": "结果", "configuracoes": "设置", "da_conta": "计算", "r_filamento_lbl": "耗材", "r_energia_lbl": "电费", "r_desgaste_lbl": "打印机损耗", "r_mao_obra_lbl": "人工", "r_falhas_lbl": "失败余量", "r_embalagem_lbl": "包装", "r_materiais_lbl": "额外材料", "r_taxas_lbl": "价格中包含的费用", "custo_total": "零件总成本", "preco_sugerido": "建议售价", "lbl_idioma": "语言", "lbl_moeda": "货币", "dica_moeda": "切换语言时货币也会跟着切换。只换符号，不换算金额。", "lbl_impressora": "打印机", "outra": "其他（手动）", "dica_impressora": "打印 PLA 时的估计平均功率 — 可在旁边一栏调整。", "lbl_potencia": "打印机平均功率 (W)", "dica_potencia": "由所选打印机自动填入；仍可修改。", "lbl_preco_kg": "耗材价格 ({s}/kg)", "lbl_gramas": "零件重量 (g)", "lbl_tempo": "打印时间（小时和分钟）", "lbl_energia": "电价 ({s}/kWh)", "lbl_desgaste": "打印机损耗 ({s}/h)", "lbl_preparo": "准备和后处理（分钟）", "lbl_mao_obra": "人工 ({s}/h)", "lbl_embalagem": "包装 ({s})", "dica_embalagem": "盒子、袋子、标签 — 包装零件花的钱。", "lbl_materiais": "额外材料 ({s})", "dica_materiais": "额外材料：钥匙圈、磁铁、螺丝、油漆……", "dica_lote_mesa": "金额按整个打印平台计算：如果复制零件，请按新数量调整包装和额外材料。", "lbl_falhas": "失败余量 (%)", "lbl_taxas": "销售/支付费用 (%)", "lbl_lucro": "成本利润率 (%)", "nota": "计算方法：成本 = 耗材 + 电费 + 损耗 + 人工，再加失败余量、包装和额外材料。建议售价在成本上加利润并已包含费用，这样付完销售费用后利润还在。", "lendo": "正在读取上次切片……", "sem_fatiamento": "无法读取上次切片 — 请手动输入克数和时间。", "pecas_salvas": "已保存零件", "lbl_nome_peca": "零件名称", "ph_nome_peca": "你的零件名称", "btn_salvar_peca": "保存零件", "dica_pecas": "用零件名称保存完整计算。用已有的名称保存会更新那个零件。", "sem_pecas": "还没有保存的零件。准备好计算后点击“保存零件”。", "btn_carregar": "载入", "btn_excluir": "删除", "btn_confirmar": "确认删除？", "custo_curto": "成本", "preco_curto": "价格", "aviso_salva": "零件已保存。", "aviso_atualizada": "零件已更新。", "aviso_excluida": "零件已删除。", "aviso_carregada": "零件已载入 — 它的计算就在这个计算器标签页里。", "aviso_limite": "已达到 200 个已保存零件的上限。删除一个零件才能再保存。", "aviso_sem_nome": "保存前先给零件起个名字。", "aviso_idioma_reabrir": "语言已切换。关闭并重新打开 Orca，标签页名称才会跟着更新。", "btn_fechar": "关闭", "aviso_peca_reconhecida": "找到已保存零件：{nome}。要载入它的计算吗？", "btn_agora_nao": "现在不要", "lbl_tema": "主题", "tema_auto": "自动（跟随 Orca）", "tema_claro": "浅色", "tema_escuro": "深色", "grafico_titulo": "成本构成", "grafico_sem_dados": "还没有数值。", "grafico_rosca": "饼图", "grafico_colunas": "柱状图", "grafico_area": "面积图", "tip_idioma": "计算器语言。切换时货币也会跟着切换。", "tip_moeda": "金额的货币。只换符号，不换算金额。", "tip_tema": "标签页主题：自动跟随 Orca，或强制浅色/深色。", "tip_impressora": "选择打印机以填入它的平均功率。", "tip_potencia": "打印时的平均功耗（瓦）。它会进入电费计算。", "tip_preco_kg": "你买一公斤耗材花的钱。切片时来自 Orca 配置文件。", "tip_gramas": "切片后零件的重量（克）。来自切片读取。", "tip_tempo": "零件打印需要多久。来自切片读取。", "tip_energia": "电费单上 1 kWh 的价格。查找方法：用电费单总额减去公共照明费，再除以当月用电量（kWh）。", "tip_desgaste": "每小时预留的钱，用来收回机器成本和维护。简单算法：打印机价格 ÷ 使用寿命小时数。例如：2,000 ÷ 5,000 小时 = 0.40/小时。", "tip_preparo": "你准备和后处理零件花的时间。", "tip_mao_obra": "你一小时工作的价值。只算准备和后处理，不算打印机自己工作的时间。", "tip_embalagem": "包装零件需要的一切：小盒子、气泡膜、袋子、标签。加起来把金额填在这里。 这是整个打印平台/整批的总金额，不是每个零件的金额。如果复制零件，请按新数量调整。", "tip_materiais": "随零件一起的东西：钥匙圈、钥匙链、磁铁、螺丝、油漆、胶水、砂纸。 这是整个打印平台/整批的总金额，不是每个零件的金额。例如：10 个零件各用 1 颗螺丝，就填 10 颗螺丝的金额。", "tip_falhas": "用来覆盖打印失败需要重做的百分比。", "tip_taxas": "销售收取的费用（平台、刷卡等）。已包含在建议售价中。", "tip_lucro": "成本的利润百分比。默认 50%；按你的市场调整。", "tip_nome_peca": "把这个计算保存在“已保存零件”里的名称。来自项目文件名；如果没有，则来自打印板上的对象名称。", "aba_calculadora": "计算器", "aba_ajustes": "设置", "lbl_valor_impressora": "打印机价格 ({s})", "dica_valor_impressora": "你买它花的钱。修改后每小时损耗会自动调整。", "lbl_vida_util": "打印机使用寿命（小时）", "tip_valor_impressora": "你的打印机花了多少钱。结合使用寿命计算每小时损耗：价格 ÷ 小时。起始建议：2,000。", "tip_vida_util": "打印机应该能承受多少小时打印（默认：5,000 小时）。结合它的价格计算每小时损耗。之后你仍可手动调整损耗。", "g_filamento": "耗材", "g_energia": "电费", "g_desgaste": "损耗", "g_mao_obra": "人工", "g_falhas": "失败", "g_embalagem": "包装", "g_materiais": "材料"};
// Sueco, turco e vietnamita completos.
TEXTOS["sv"] = {"sub": "Verklig kostnad och försäljningspris för delen. Vid slicing läses gram, tid och filamentpris in automatiskt. Spara beräkningen för varje del och ladda tillbaka den när du vill — när du öppnar projektet känner den igen delen och erbjuder den sparade beräkningen igen.", "publico_br": "Gjord för brasilianska användare — på portugisiska, i real och med lokala elpriser. Fungerar för alla, på 23 språk.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Läs senaste slicing", "resultado": "Resultat", "configuracoes": "Inställningar", "da_conta": "för beräkningen", "r_filamento_lbl": "Filament", "r_energia_lbl": "El", "r_desgaste_lbl": "Skrivarslitage", "r_mao_obra_lbl": "Arbete", "r_falhas_lbl": "Marginal för misslyckanden", "r_embalagem_lbl": "Förpackning", "r_materiais_lbl": "Extramaterial", "r_taxas_lbl": "Avgifter som ingår i priset", "custo_total": "Delens totala kostnad", "preco_sugerido": "Rekommenderat försäljningspris", "lbl_idioma": "Språk", "lbl_moeda": "Valuta", "dica_moeda": "När du byter språk följer valutan med. Bara symbolen ändras, värdena räknas inte om.", "lbl_impressora": "Skrivare", "outra": "Annan (manuell)", "dica_impressora": "Uppskattad medeleffekt vid PLA-utskrift — kan justeras i fältet bredvid.", "lbl_potencia": "Skrivarens medeleffekt (W)", "dica_potencia": "Fylls i av den valda skrivaren; kan fortfarande ändras.", "lbl_preco_kg": "Filamentpris ({s}/kg)", "lbl_gramas": "Delens vikt (g)", "lbl_tempo": "Utskriftstid (timmar och minuter)", "lbl_energia": "Elpris ({s}/kWh)", "lbl_desgaste": "Skrivarslitage ({s}/h)", "lbl_preparo": "Förberedelse och efterbehandling (minuter)", "lbl_mao_obra": "Arbete ({s}/h)", "lbl_embalagem": "Förpackning ({s})", "dica_embalagem": "Kartong, påse, etikett — det du lägger på att förpacka delen.", "lbl_materiais": "Extramaterial ({s})", "dica_materiais": "Extramaterial: nyckelring, magnet, skruv, färg...", "dica_lote_mesa": "Värden för hela plattan: om du kopierar delarna, justera förpackning och extramaterial för det nya antalet.", "lbl_falhas": "Marginal för misslyckanden (%)", "lbl_taxas": "Försäljnings-/betalningsavgifter (%)", "lbl_lucro": "Vinst på kostnaden (%)", "nota": "Så räknas det: kostnad = filament + el + slitage + arbete, plus marginal för misslyckanden, förpackning och extramaterial. Det rekommenderade priset lägger vinst på kostnaden och innehåller redan avgifterna, så att vinsten blir kvar efter försäljningsavgiften.", "lendo": "Läser senaste slicing...", "sem_fatiamento": "Kunde inte läsa senaste slicing — skriv in gram och tid manuellt.", "pecas_salvas": "Sparade delar", "lbl_nome_peca": "Delens namn", "ph_nome_peca": "Namnet på din del", "btn_salvar_peca": "Spara del", "dica_pecas": "Sparar hela beräkningen under delens namn. Sparar du med ett namn som redan finns uppdateras den delen.", "sem_pecas": "Inga sparade delar än. Ställ in beräkningen och klicka på Spara del.", "btn_carregar": "Ladda", "btn_excluir": "Ta bort", "btn_confirmar": "Bekräfta borttagning?", "custo_curto": "Kostnad", "preco_curto": "Pris", "aviso_salva": "Delen sparades.", "aviso_atualizada": "Delen uppdaterades.", "aviso_excluida": "Delen togs bort.", "aviso_carregada": "Delen laddades — dess beräkning finns här på fliken Kalkylator.", "aviso_limite": "Gränsen på 200 sparade delar är nådd. Ta bort en del för att spara en annan.", "aviso_sem_nome": "Ge delen ett namn innan du sparar.", "aviso_idioma_reabrir": "Språket har ändrats. Stäng och öppna Orca igen så att fliknamnet följer med.", "btn_fechar": "Stäng", "aviso_peca_reconhecida": "Sparad del hittad: {nome}. Ladda dess beräkning?", "btn_agora_nao": "Inte nu", "lbl_tema": "Tema", "tema_auto": "Automatiskt (följer Orca)", "tema_claro": "Ljust", "tema_escuro": "Mörkt", "grafico_titulo": "Kostnadsfördelning", "grafico_sem_dados": "Inga värden än.", "grafico_rosca": "Paj", "grafico_colunas": "Staplar", "grafico_area": "Yta", "tip_idioma": "Kalkylatorns språk. När du byter följer valutan med.", "tip_moeda": "Valutan för värdena. Bara symbolen ändras, värdena räknas inte om.", "tip_tema": "Flikens tema: automatiskt följer Orca, eller tvinga ljust/mörkt.", "tip_impressora": "Välj skrivare för att fylla i dess medeleffekt.", "tip_potencia": "Genomsnittlig förbrukning under utskrift, i watt. Den ingår i elkostnaden.", "tip_preco_kg": "Vad du betalade per kilo filament. Vid slicing kommer det från Orca-profilen.", "tip_gramas": "Vikten på den slicade delen, i gram. Kommer från avläsningen av slicingen.", "tip_tempo": "Hur lång tid delen tar att skriva ut. Kommer från avläsningen av slicingen.", "tip_energia": "Priset för 1 kWh på din elräkning. Så hittar du det: ta räkningens totalsumma, dra bort gatubelysningsavgiften och dela med månadens kWh.", "tip_desgaste": "Reserv per timme så att maskinen betalar sig och underhållet täcks. Enkel räkning: skrivarens pris ÷ timmar den håller. Ex.: 5 000 kr ÷ 5 000 h = 1,00 kr/h.", "tip_preparo": "Tiden du lägger på att förbereda och efterbehandla delen.", "tip_mao_obra": "Vad din arbetstimme är värd. Räknar bara förberedelse och efterbehandling, inte tiden då skrivaren arbetar själv.", "tip_embalagem": "Allt som behövs för att förpacka delen: kartong, bubbelplast, påse, etikett. Lägg ihop det och skriv värdet här. Totalt värde för hela plattan/partiet, inte per del. Om du kopierar delarna, justera det för det nya antalet.", "tip_materiais": "Det som följer med delen: nyckelring, nyckelringskedja, magnet, skruv, färg, lim, sandpapper. Totalt värde för hela plattan/partiet, inte per del. T.ex. 10 delar med 1 skruv var = kostnaden för 10 skruvar.", "tip_falhas": "Procent för att täcka utskrifter som misslyckas och måste göras om.", "tip_taxas": "Avgift som tas ut vid försäljningen (plattform, kort osv.). Ingår redan i det rekommenderade priset.", "tip_lucro": "Vinstprocent på kostnaden. Standard är 50 %; anpassa efter din marknad.", "tip_nome_peca": "Namn för att spara den här beräkningen under Sparade delar. Det kommer från projektets filnamn; annars från objektet på plattan.", "aba_calculadora": "Kalkylator", "aba_ajustes": "Inställningar", "lbl_valor_impressora": "Skrivarens pris ({s})", "dica_valor_impressora": "Vad du betalade för den. Ändrar du det justeras slitaget per timme automatiskt.", "lbl_vida_util": "Skrivarens livslängd (timmar)", "tip_valor_impressora": "Vad din skrivare kostade. Tillsammans med livslängden räknar den ut slitaget per timme: pris ÷ timmar. Förslag att börja med: 5 000.", "tip_vida_util": "Hur många utskriftstimmar skrivaren bör hålla (standard: 5 000 h). Tillsammans med priset räknar den ut slitaget per timme. Sedan kan du fortfarande justera slitaget för hand.", "g_filamento": "Filament", "g_energia": "El", "g_desgaste": "Slitage", "g_mao_obra": "Arbete", "g_falhas": "Misslyckanden", "g_embalagem": "Förpackning", "g_materiais": "Material"};
TEXTOS["tr"] = {"sub": "Parçanın gerçek maliyeti ve satış fiyatı. Dilimleme yapıldığında gram, süre ve filament fiyatı otomatik okunur. Her parçanın hesabını kaydedin; projeyi açtığınızda parçayı tanır ve kayıtlı hesabı geri yüklemeyi önerir.", "publico_br": "Brezilyalı kullanıcılar için yapıldı — Portekizce, real cinsinden ve oradaki elektrik fiyatlarıyla. 23 dilde herkes için çalışır.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Son dilimlemeyi oku", "resultado": "Sonuç", "configuracoes": "Ayarlar", "da_conta": "hesaplama için", "r_filamento_lbl": "Filament", "r_energia_lbl": "Enerji", "r_desgaste_lbl": "Yazıcı yıpranması", "r_mao_obra_lbl": "İşçilik", "r_falhas_lbl": "Hata payı", "r_embalagem_lbl": "Ambalaj", "r_materiais_lbl": "Ek malzemeler", "r_taxas_lbl": "Fiyata dahil ücretler", "custo_total": "Parçanın toplam maliyeti", "preco_sugerido": "Önerilen satış fiyatı", "lbl_idioma": "Dil", "lbl_moeda": "Para birimi", "dica_moeda": "Dili değiştirince para birimi de değişir. Yalnızca simge değişir, değerler çevrilmez.", "lbl_impressora": "Yazıcı", "outra": "Diğer (manuel)", "dica_impressora": "PLA basarken tahmini ortalama güç — yanındaki alandan ayarlanabilir.", "lbl_potencia": "Yazıcının ortalama gücü (W)", "dica_potencia": "Seçilen yazıcıyla doldurulur; hâlâ değiştirilebilir.", "lbl_preco_kg": "Filament fiyatı ({s}/kg)", "lbl_gramas": "Parça ağırlığı (g)", "lbl_tempo": "Baskı süresi (saat ve dakika)", "lbl_energia": "Enerji fiyatı ({s}/kWh)", "lbl_desgaste": "Yazıcı yıpranması ({s}/h)", "lbl_preparo": "Hazırlık ve son işlem (dakika)", "lbl_mao_obra": "İşçilik ({s}/h)", "lbl_embalagem": "Ambalaj ({s})", "dica_embalagem": "Kutu, poşet, etiket — parçayı ambalajlamak için harcadığın şeyler.", "lbl_materiais": "Ek malzemeler ({s})", "dica_materiais": "Ek malzemeler: anahtar halkası, mıknatıs, vida, boya...", "dica_lote_mesa": "Değerler tüm tabla içindir: parçaları çoğaltırsanız ambalajı ve ek malzemeleri yeni miktara göre ayarlayın.", "lbl_falhas": "Hata payı (%)", "lbl_taxas": "Satış/ödeme ücretleri (%)", "lbl_lucro": "Maliyet üzerinden kâr (%)", "nota": "Hesap şöyle yapılır: maliyet = filament + enerji + yıpranma + işçilik, artı hata payı, ambalaj ve ek malzemeler. Önerilen fiyat, maliyetin üzerine kâr ekler ve ücretleri zaten içerir; böylece satış ücretini ödedikten sonra da kârın kalır.", "lendo": "Son dilimleme okunuyor...", "sem_fatiamento": "Son dilimleme okunamadı — gramı ve süreyi elle yaz.", "pecas_salvas": "Kayıtlı parçalar", "lbl_nome_peca": "Parça adı", "ph_nome_peca": "Parçanın adı", "btn_salvar_peca": "Parçayı kaydet", "dica_pecas": "Hesabın tamamını parça adıyla saklar. Var olan bir adla kaydetmek o parçayı günceller.", "sem_pecas": "Henüz kayıtlı parça yok. Hesabı hazırla ve Parçayı kaydet'e tıkla.", "btn_carregar": "Yükle", "btn_excluir": "Sil", "btn_confirmar": "Silme onaylansın mı?", "custo_curto": "Maliyet", "preco_curto": "Fiyat", "aviso_salva": "Parça kaydedildi.", "aviso_atualizada": "Parça güncellendi.", "aviso_excluida": "Parça silindi.", "aviso_carregada": "Parça yüklendi — hesabı burada, Hesaplayıcı sekmesinde.", "aviso_limite": "200 kayıtlı parça sınırına ulaşıldı. Başka bir parça kaydetmek için bir parçayı sil.", "aviso_sem_nome": "Kaydetmeden önce parçaya bir ad ver.", "aviso_idioma_reabrir": "Dil değiştirildi. Sekme adının da değişmesi için Orca'yı kapatıp yeniden aç.", "btn_fechar": "Kapat", "aviso_peca_reconhecida": "Kayıtlı parça bulundu: {nome}. Hesabını yükle?", "btn_agora_nao": "Şimdi değil", "lbl_tema": "Tema", "tema_auto": "Otomatik (Orca'yı izler)", "tema_claro": "Açık", "tema_escuro": "Koyu", "grafico_titulo": "Maliyet dağılımı", "grafico_sem_dados": "Henüz değer yok.", "grafico_rosca": "Pasta", "grafico_colunas": "Sütunlar", "grafico_area": "Alan", "tip_idioma": "Hesaplayıcının dili. Değiştirince para birimi de değişir.", "tip_moeda": "Değerlerin para birimi. Yalnızca simge değişir, değerler çevrilmez.", "tip_tema": "Sekmenin teması: otomatik Orca'yı izler, ya da açık/koyu zorla.", "tip_impressora": "Ortalama gücünü doldurmak için yazıcıyı seç.", "tip_potencia": "Baskı sırasındaki ortalama tüketim, watt cinsinden. Enerji maliyetine girer.", "tip_preco_kg": "Filamentin kilosuna ödediğin tutar. Dilimlemede Orca profilinden gelir.", "tip_gramas": "Dilimlenmiş parçanın ağırlığı, gram cinsinden. Dilimleme okumasından gelir.", "tip_tempo": "Parçanın basılmasının ne kadar sürdüğü. Dilimleme okumasından gelir.", "tip_energia": "Elektrik faturandaki 1 kWh fiyatı. Bulmak için: fatura toplamını al, sokak aydınlatması ücretini çıkar ve ayın kWh değerine böl.", "tip_desgaste": "Makinenin kendini ödemesi ve bakım için saatlik yedek. Basit hesap: yazıcı fiyatı ÷ dayanacağı saat. Örn.: ₺20.000 ÷ 5.000 sa = ₺4,00/sa.", "tip_preparo": "Parçayı hazırlamak ve son işlem yapmak için harcadığın süre.", "tip_mao_obra": "Çalışma saatinin değeri. Yalnızca hazırlık ve son işlemi sayar, yazıcının kendi başına çalıştığı süreyi saymaz.", "tip_embalagem": "Parçayı ambalajlamak için gereken her şey: kutu, balonlu naylon, poşet, etiket. Topla ve değeri buraya yaz. Parça başına değil, tüm tabla/parti için toplam değer. Parçaları çoğaltırsanız yeni miktara göre ayarlayın.", "tip_materiais": "Parçayla birlikte gidenler: anahtar halkası, anahtarlık zinciri, mıknatıs, vida, boya, yapıştırıcı, zımpara. Parça başına değil, tüm tabla/parti için toplam değer. Örn. her birinde 1 vida olan 10 parça = 10 vidanın maliyeti.", "tip_falhas": "Başarısız olup yeniden yapılması gereken baskıları karşılamak için yüzde.", "tip_taxas": "Satışta alınan ücret (platform, kart vb.). Önerilen fiyata zaten dahil.", "tip_lucro": "Maliyet üzerinden kâr yüzdesi. Varsayılan %50; pazarına göre ayarla.", "tip_nome_peca": "Bu hesabı Kayıtlı parçalar içinde saklamak için ad. Proje dosyasının adından gelir; yoksa tabladaki nesneden gelir.", "aba_calculadora": "Hesaplayıcı", "aba_ajustes": "Ayarlar", "lbl_valor_impressora": "Yazıcının fiyatı ({s})", "dica_valor_impressora": "Onun için ödediğin tutar. Değiştirince saatlik yıpranma kendiliğinden ayarlanır.", "lbl_vida_util": "Yazıcının ömrü (saat)", "tip_valor_impressora": "Yazıcının ne kadara mal olduğu. Ömrüyle birlikte saatlik yıpranmayı hesaplar: fiyat ÷ saat. Başlangıç önerisi: 20.000.", "tip_vida_util": "Yazıcının kaç baskı saatine dayanması gerektiği (varsayılan: 5.000 sa). Fiyatıyla birlikte saatlik yıpranmayı hesaplar. Sonra yıpranmayı hâlâ elle ayarlayabilirsin.", "g_filamento": "Filament", "g_energia": "Enerji", "g_desgaste": "Yıpranma", "g_mao_obra": "İşçilik", "g_falhas": "Hatalar", "g_embalagem": "Ambalaj", "g_materiais": "Malzemeler"};
TEXTOS["vi"] = {"sub": "Chi phí thật và giá bán của chi tiết. Khi cắt lớp (slice), số gam, thời gian và giá sợi nhựa được đọc tự động. Lưu phép tính của từng chi tiết; khi mở dự án, ứng dụng sẽ nhận ra chi tiết và đề nghị tải lại phép tính đã lưu.", "publico_br": "Làm cho người dùng Brazil — bằng tiếng Bồ Đào Nha, theo đồng real và giá điện ở đó. Dùng được cho mọi người, với 23 ngôn ngữ.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Đọc lần cắt lớp gần nhất", "resultado": "Kết quả", "configuracoes": "Cài đặt", "da_conta": "cho phép tính", "r_filamento_lbl": "Sợi nhựa", "r_energia_lbl": "Điện", "r_desgaste_lbl": "Hao mòn máy in", "r_mao_obra_lbl": "Nhân công", "r_falhas_lbl": "Dự phòng lỗi", "r_embalagem_lbl": "Đóng gói", "r_materiais_lbl": "Vật liệu thêm", "r_taxas_lbl": "Phí đã gồm trong giá", "custo_total": "Tổng chi phí chi tiết", "preco_sugerido": "Giá bán đề xuất", "lbl_idioma": "Ngôn ngữ", "lbl_moeda": "Tiền tệ", "dica_moeda": "Đổi ngôn ngữ thì tiền tệ cũng đổi theo. Chỉ đổi ký hiệu, không quy đổi giá trị.", "lbl_impressora": "Máy in", "outra": "Khác (thủ công)", "dica_impressora": "Công suất trung bình ước tính khi in PLA — chỉnh được ở ô bên cạnh.", "lbl_potencia": "Công suất trung bình của máy in (W)", "dica_potencia": "Được điền theo máy in đã chọn; vẫn sửa được.", "lbl_preco_kg": "Giá sợi nhựa ({s}/kg)", "lbl_gramas": "Khối lượng chi tiết (g)", "lbl_tempo": "Thời gian in (giờ và phút)", "lbl_energia": "Giá điện ({s}/kWh)", "lbl_desgaste": "Hao mòn máy in ({s}/h)", "lbl_preparo": "Chuẩn bị và hoàn thiện (phút)", "lbl_mao_obra": "Nhân công ({s}/h)", "lbl_embalagem": "Đóng gói ({s})", "dica_embalagem": "Hộp, túi, nhãn — những gì bạn tốn để đóng gói chi tiết.", "lbl_materiais": "Vật liệu thêm ({s})", "dica_materiais": "Vật liệu thêm: vòng chìa khóa, nam châm, ốc vít, sơn...", "dica_lote_mesa": "Giá trị tính cho cả bàn in: nếu nhân bản chi tiết, hãy điều chỉnh bao bì và vật liệu phụ theo số lượng mới.", "lbl_falhas": "Dự phòng lỗi (%)", "lbl_taxas": "Phí bán hàng/thanh toán (%)", "lbl_lucro": "Lợi nhuận trên chi phí (%)", "nota": "Cách tính: chi phí = sợi nhựa + điện + hao mòn + nhân công, cộng dự phòng lỗi, đóng gói và vật liệu thêm. Giá đề xuất cộng lợi nhuận vào chi phí và đã gồm các khoản phí, để bạn vẫn giữ được lợi nhuận sau khi trả phí bán hàng.", "lendo": "Đang đọc lần cắt lớp gần nhất...", "sem_fatiamento": "Không đọc được lần cắt lớp gần nhất — hãy nhập số gam và thời gian bằng tay.", "pecas_salvas": "Chi tiết đã lưu", "lbl_nome_peca": "Tên chi tiết", "ph_nome_peca": "Tên chi tiết của bạn", "btn_salvar_peca": "Lưu chi tiết", "dica_pecas": "Lưu toàn bộ phép tính theo tên chi tiết. Lưu với tên đã có sẽ cập nhật chi tiết đó.", "sem_pecas": "Chưa có chi tiết nào được lưu. Hãy chuẩn bị phép tính rồi bấm Lưu chi tiết.", "btn_carregar": "Tải", "btn_excluir": "Xóa", "btn_confirmar": "Xác nhận xóa?", "custo_curto": "Chi phí", "preco_curto": "Giá", "aviso_salva": "Đã lưu chi tiết.", "aviso_atualizada": "Đã cập nhật chi tiết.", "aviso_excluida": "Đã xóa chi tiết.", "aviso_carregada": "Đã tải chi tiết — phép tính của nó ở đây, trong tab Máy tính.", "aviso_limite": "Đã đạt giới hạn 200 chi tiết đã lưu. Hãy xóa một chi tiết để lưu chi tiết khác.", "aviso_sem_nome": "Hãy đặt tên cho chi tiết trước khi lưu.", "aviso_idioma_reabrir": "Đã đổi ngôn ngữ. Hãy đóng và mở lại Orca để tên tab đổi theo.", "btn_fechar": "Đóng", "aviso_peca_reconhecida": "Đã tìm thấy chi tiết đã lưu: {nome}. Tải phép tính của nó?", "btn_agora_nao": "Để sau", "lbl_tema": "Giao diện", "tema_auto": "Tự động (theo Orca)", "tema_claro": "Sáng", "tema_escuro": "Tối", "grafico_titulo": "Phân bổ chi phí", "grafico_sem_dados": "Chưa có giá trị.", "grafico_rosca": "Tròn", "grafico_colunas": "Cột", "grafico_area": "Miền", "tip_idioma": "Ngôn ngữ của máy tính. Đổi ngôn ngữ thì tiền tệ cũng đổi theo.", "tip_moeda": "Tiền tệ của các giá trị. Chỉ đổi ký hiệu, không quy đổi giá trị.", "tip_tema": "Giao diện của tab: tự động theo Orca, hoặc ép sáng/tối.", "tip_impressora": "Chọn máy in để điền công suất trung bình của nó.", "tip_potencia": "Điện năng tiêu thụ trung bình khi in, tính bằng watt. Nó đi vào chi phí điện.", "tip_preco_kg": "Số tiền bạn trả cho một ký sợi nhựa. Khi cắt lớp, nó đến từ hồ sơ Orca.", "tip_gramas": "Khối lượng của chi tiết đã cắt lớp, tính bằng gam. Đến từ việc đọc lần cắt lớp.", "tip_tempo": "Chi tiết in mất bao lâu. Đến từ việc đọc lần cắt lớp.", "tip_energia": "Giá 1 kWh trên hóa đơn điện của bạn. Cách tìm: lấy tổng hóa đơn, trừ phí chiếu sáng công cộng, rồi chia cho số kWh dùng trong tháng.", "tip_desgaste": "Khoản dự phòng mỗi giờ để máy tự hoàn vốn và bảo trì. Tính đơn giản: giá máy in ÷ số giờ máy chịu được. Ví dụ: 10.000.000₫ ÷ 5.000 giờ = 2.000₫/giờ.", "tip_preparo": "Thời gian bạn bỏ ra để chuẩn bị và hoàn thiện chi tiết.", "tip_mao_obra": "Một giờ làm việc của bạn đáng giá bao nhiêu. Chỉ tính chuẩn bị và hoàn thiện, không tính thời gian máy in tự chạy.", "tip_embalagem": "Mọi thứ cần để đóng gói chi tiết: hộp nhỏ, màng xốp hơi, túi, nhãn. Cộng lại rồi điền giá trị vào đây. Tổng giá trị cho cả bàn in/lô, không phải cho từng chi tiết. Nếu nhân bản chi tiết, hãy điều chỉnh theo số lượng mới.", "tip_materiais": "Những thứ đi kèm chi tiết: vòng chìa khóa, dây móc khóa, nam châm, ốc vít, sơn, keo, giấy nhám. Tổng giá trị cho cả bàn in/lô, không phải cho từng chi tiết. Ví dụ: 10 chi tiết, mỗi chi tiết 1 vít = tiền của 10 vít.", "tip_falhas": "Tỷ lệ phần trăm để bù cho những bản in lỗi phải làm lại.", "tip_taxas": "Phí thu khi bán hàng (nền tảng, thẻ, v.v.). Đã gồm trong giá đề xuất.", "tip_lucro": "Tỷ lệ lợi nhuận trên chi phí. Mặc định là 50%; hãy chỉnh theo thị trường của bạn.", "tip_nome_peca": "Tên để lưu phép tính này trong Chi tiết đã lưu. Nó đến từ tên tệp dự án; nếu không có, từ đối tượng trên bàn in.", "aba_calculadora": "Máy tính", "aba_ajustes": "Cài đặt", "lbl_valor_impressora": "Giá máy in ({s})", "dica_valor_impressora": "Số tiền bạn đã trả cho máy. Khi thay đổi, hao mòn mỗi giờ tự điều chỉnh.", "lbl_vida_util": "Tuổi thọ máy in (giờ)", "tip_valor_impressora": "Máy in của bạn tốn bao nhiêu. Cùng với tuổi thọ, nó tính hao mòn mỗi giờ: giá ÷ giờ. Gợi ý ban đầu: 10.000.000.", "tip_vida_util": "Máy in nên chịu được bao nhiêu giờ in (mặc định: 5.000 giờ). Cùng với giá của nó, tính hao mòn mỗi giờ. Sau đó bạn vẫn chỉnh hao mòn bằng tay được.", "g_filamento": "Sợi nhựa", "g_energia": "Điện", "g_desgaste": "Hao mòn", "g_mao_obra": "Nhân công", "g_falhas": "Lỗi", "g_embalagem": "Đóng gói", "g_materiais": "Vật liệu"};
// Catalão, tcheco, húngaro, coreano, lituano, holandês,
// polonês, russo, ucraniano, chinês tradicional e árabe
// (com RTL). São 23 idiomas no total.
TEXTOS["ca"] = {"sub": "Cost real i preu de venda de la peça. En laminar, els grams, el temps i el preu del filament es llegeixen automàticament. Desa el càlcul de cada peça i torna'l a carregar quan vulguis — en obrir el projecte, reconeix la peça i t'ofereix el càlcul desat.", "publico_br": "Feta per al públic brasiler — en portuguès, en reals i amb el preu de la llum d'allà. Funciona per a tothom, en 23 idiomes.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Llegeix l'última laminació", "resultado": "Resultat", "configuracoes": "Configuració", "da_conta": "del càlcul", "r_filamento_lbl": "Filament", "r_energia_lbl": "Energia", "r_desgaste_lbl": "Desgast de la impressora", "r_mao_obra_lbl": "Mà d'obra", "r_falhas_lbl": "Marge per a fallades", "r_embalagem_lbl": "Embalatge", "r_materiais_lbl": "Materials extres", "r_taxas_lbl": "Taxes incloses en el preu", "custo_total": "Cost total de la peça", "preco_sugerido": "Preu de venda suggerit", "lbl_idioma": "Idioma", "lbl_moeda": "Moneda", "dica_moeda": "En canviar l'idioma, la moneda l'acompanya. Només canvia el símbol, no converteix els valors.", "lbl_impressora": "Impressora", "outra": "Altra (manual)", "dica_impressora": "Potència mitjana estimada imprimint PLA — la pots ajustar al camp del costat.", "lbl_potencia": "Potència mitjana de la impressora (W)", "dica_potencia": "S'omple segons la impressora triada; continua sent editable.", "lbl_preco_kg": "Preu del filament ({s}/kg)", "lbl_gramas": "Grams de la peça (g)", "lbl_tempo": "Temps d'impressió (hores i minuts)", "lbl_energia": "Preu de l'energia ({s}/kWh)", "lbl_desgaste": "Desgast de la impressora ({s}/h)", "lbl_preparo": "Preparació i acabat (minuts)", "lbl_mao_obra": "Mà d'obra ({s}/h)", "lbl_embalagem": "Embalatge ({s})", "dica_embalagem": "Caixa, bosseta, etiqueta — el que gastes per embalar la peça.", "lbl_materiais": "Materials extres ({s})", "dica_materiais": "Materials a part: anella, imant, cargol, pintura...", "dica_lote_mesa": "Valors per a tota la safata: si multipliques les peces, ajusta l’embalatge i els extres per a la quantitat nova.", "lbl_falhas": "Marge per a fallades (%)", "lbl_taxas": "Taxes de venda/pagament (%)", "lbl_lucro": "Benefici sobre el cost (%)", "nota": "Com es fa el càlcul: cost = filament + energia + desgast + mà d'obra, més el marge de fallades, l'embalatge i els materials extres. El preu suggerit aplica el benefici sobre el cost i ja inclou les taxes, perquè conservis el benefici després de pagar la taxa de la venda.", "lendo": "Llegint l'última laminació...", "sem_fatiamento": "No he pogut llegir l'última laminació — escriu els grams i el temps manualment.", "pecas_salvas": "Peces desades", "lbl_nome_peca": "Nom de la peça", "ph_nome_peca": "Nom de la teva peça", "btn_salvar_peca": "Desa la peça", "dica_pecas": "Desa el càlcul complet amb el nom de la peça. Desar amb un nom que ja existeix actualitza aquella peça.", "sem_pecas": "Encara no hi ha cap peça desada. Prepara el càlcul i fes clic a Desa la peça.", "btn_carregar": "Carrega", "btn_excluir": "Suprimeix", "btn_confirmar": "Confirmes la supressió?", "custo_curto": "Cost", "preco_curto": "Preu", "aviso_salva": "Peça desada.", "aviso_atualizada": "Peça actualitzada.", "aviso_excluida": "Peça suprimida.", "aviso_carregada": "Peça carregada — el seu càlcul és aquí, a la pestanya Calculadora.", "aviso_limite": "S'ha arribat al límit de 200 peces desades. Suprimeix una peça per desar-ne una altra.", "aviso_sem_nome": "Posa un nom a la peça abans de desar-la.", "aviso_idioma_reabrir": "Idioma canviat. Tanca i torna a obrir l'Orca perquè el nom de la pestanya l'acompanyi.", "btn_fechar": "Tanca", "aviso_peca_reconhecida": "Peça desada trobada: {nome}. Carregar el seu càlcul?", "btn_agora_nao": "Ara no", "lbl_tema": "Tema", "tema_auto": "Automàtic (segueix l'Orca)", "tema_claro": "Clar", "tema_escuro": "Fosc", "grafico_titulo": "Distribució del cost", "grafico_sem_dados": "Encara no hi ha valors.", "grafico_rosca": "Circular", "grafico_colunas": "Columnes", "grafico_area": "Àrea", "tip_idioma": "Idioma de la calculadora. En canviar-lo, la moneda l'acompanya.", "tip_moeda": "Moneda dels valors. Només canvia el símbol, no converteix els valors.", "tip_tema": "Tema de la pestanya: l'automàtic segueix l'Orca, o força clar/fosc.", "tip_impressora": "Tria la impressora per omplir-ne la potència mitjana.", "tip_potencia": "Consum mitjà de la impressora mentre imprimeix, en watts. És el que entra en el càlcul de l'energia.", "tip_preco_kg": "El que vas pagar pel quilo de filament. En laminar, ve del perfil de l'Orca.", "tip_gramas": "Pes de la peça ja laminada, en grams. Ve de la lectura de la laminació.", "tip_tempo": "Quant triga la peça a imprimir-se. Ve de la lectura de la laminació.", "tip_energia": "Preu d'1 kWh a la teva factura de la llum. Per saber-lo: agafa l'import total de la factura, resta'n l'enllumenat públic i divideix-lo pels kWh consumits aquell mes.", "tip_desgaste": "Reserva per hora perquè la màquina es pagui i per al manteniment. Càlcul simple: preu de la impressora ÷ hores que aguanta. Ex.: 2.000 € ÷ 5.000 h = 0,40 €/h.", "tip_preparo": "Temps que dediques a preparar i donar l'acabat a la peça.", "tip_mao_obra": "Quant val la teva hora de feina. Només compta la preparació i l'acabat, no el temps que la impressora treballa sola.", "tip_embalagem": "Tot el que implica embalar la peça: caixeta, plàstic de bombolles, bosseta, etiqueta. Suma-ho i posa'n el valor aquí. Valor total per a tota la safata/lot, no per peça. Si multipliques les peces, ajusta’l per a la quantitat nova.", "tip_materiais": "El que va amb la peça: anella, cadeneta de clauer, imant, cargol, pintura, cola, paper de vidre. Valor total per a tota la safata/lot, no per peça. Ex.: 10 peces amb 1 cargol cadascuna = el valor de 10 cargols.", "tip_falhas": "Percentatge per cobrir impressions que surten malament i s'han de refer.", "tip_taxas": "Taxa que cobra la venda (plataforma, targeta, etc.). Ja està inclosa en el preu suggerit.", "tip_lucro": "Percentatge de benefici sobre el cost. Per defecte és el 50%; ajusta'l al teu mercat.", "tip_nome_peca": "Nom per desar aquest càlcul a Peces desades. Ve del nom del fitxer del projecte; si no n'hi ha, de l'objecte de la placa.", "aba_calculadora": "Calculadora", "aba_ajustes": "Configuració", "lbl_valor_impressora": "Valor de la impressora ({s})", "dica_valor_impressora": "El que vas pagar per ella. En canviar-lo, el desgast per hora s'ajusta sol.", "lbl_vida_util": "Vida útil de la impressora (hores)", "tip_valor_impressora": "El que et va costar la impressora. Juntament amb la vida útil, calcula el desgast per hora: valor ÷ hores. Suggeriment inicial: 2.000 €.", "tip_vida_util": "Quantes hores d'impressió hauria d'aguantar la impressora (per defecte: 5.000 h). Juntament amb el seu valor, calcula el desgast per hora. Després encara pots ajustar el desgast manualment.", "g_filamento": "Filament", "g_energia": "Energia", "g_desgaste": "Desgast", "g_mao_obra": "Mà d'obra", "g_falhas": "Fallades", "g_embalagem": "Embalatge", "g_materiais": "Materials"};
TEXTOS["cs"] = {"sub": "Skutečné náklady a prodejní cena dílu. Při krájení se gramy, čas a cena filamentu načtou automaticky. Ulož si výpočet každého dílu a kdykoli ho znovu načti — po otevření projektu díl pozná a nabídne uložený výpočet.", "publico_br": "Vytvořeno pro brazilské uživatele — v portugalštině, v realech a s místními cenami elektřiny. Funguje pro všechny, ve 23 jazycích.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Načíst poslední krájení", "resultado": "Výsledek", "configuracoes": "Nastavení", "da_conta": "výpočtu", "r_filamento_lbl": "Filament", "r_energia_lbl": "Energie", "r_desgaste_lbl": "Opotřebení tiskárny", "r_mao_obra_lbl": "Práce", "r_falhas_lbl": "Rezerva na neúspěšné tisky", "r_embalagem_lbl": "Balení", "r_materiais_lbl": "Materiál navíc", "r_taxas_lbl": "Poplatky zahrnuté v ceně", "custo_total": "Celkové náklady na díl", "preco_sugerido": "Doporučená prodejní cena", "lbl_idioma": "Jazyk", "lbl_moeda": "Měna", "dica_moeda": "Při změně jazyka se změní i měna. Mění se jen symbol, hodnoty se nepřepočítávají.", "lbl_impressora": "Tiskárna", "outra": "Jiná (ručně)", "dica_impressora": "Odhadovaný průměrný výkon při tisku PLA — lze upravit v poli vedle.", "lbl_potencia": "Průměrný výkon tiskárny (W)", "dica_potencia": "Vyplní se podle zvolené tiskárny; lze dál upravovat.", "lbl_preco_kg": "Cena filamentu ({s}/kg)", "lbl_gramas": "Hmotnost dílu (g)", "lbl_tempo": "Doba tisku (hodiny a minuty)", "lbl_energia": "Cena energie ({s}/kWh)", "lbl_desgaste": "Opotřebení tiskárny ({s}/h)", "lbl_preparo": "Příprava a dokončení (minuty)", "lbl_mao_obra": "Práce ({s}/h)", "lbl_embalagem": "Balení ({s})", "dica_embalagem": "Krabice, sáček, štítek — co utratíš za zabalení dílu.", "lbl_materiais": "Materiál navíc ({s})", "dica_materiais": "Materiál navíc: kroužek, magnet, šroub, barva...", "dica_lote_mesa": "Hodnoty pro celou podložku: když díly rozmnožíte, upravte balení a doplňky podle nového množství.", "lbl_falhas": "Rezerva na neúspěšné tisky (%)", "lbl_taxas": "Poplatky za prodej/platbu (%)", "lbl_lucro": "Zisk nad náklady (%)", "nota": "Jak se počítá: náklady = filament + energie + opotřebení + práce, plus rezerva na neúspěšné tisky, balení a materiál navíc. Doporučená cena přičítá zisk k nákladům a už zahrnuje poplatky, takže ti zisk zůstane i po zaplacení poplatku za prodej.", "lendo": "Načítám poslední krájení...", "sem_fatiamento": "Poslední krájení se nepodařilo načíst — zadej gramy a čas ručně.", "pecas_salvas": "Uložené díly", "lbl_nome_peca": "Název dílu", "ph_nome_peca": "Název tvého dílu", "btn_salvar_peca": "Uložit díl", "dica_pecas": "Uloží celý výpočet pod názvem dílu. Uložení pod existujícím názvem ten díl aktualizuje.", "sem_pecas": "Zatím žádné uložené díly. Připrav výpočet a klikni na Uložit díl.", "btn_carregar": "Načíst", "btn_excluir": "Smazat", "btn_confirmar": "Potvrdit smazání?", "custo_curto": "Náklady", "preco_curto": "Cena", "aviso_salva": "Díl uložen.", "aviso_atualizada": "Díl aktualizován.", "aviso_excluida": "Díl smazán.", "aviso_carregada": "Díl načten — jeho výpočet je tady na kartě Kalkulačka.", "aviso_limite": "Dosažen limit 200 uložených dílů. Pro uložení dalšího některý smaž.", "aviso_sem_nome": "Před uložením dej dílu název.", "aviso_idioma_reabrir": "Jazyk změněn. Zavři a znovu otevři Orca, aby se název karty přizpůsobil.", "btn_fechar": "Zavřít", "aviso_peca_reconhecida": "Uložený díl nalezen: {nome}. Načíst jeho výpočet?", "btn_agora_nao": "Teď ne", "lbl_tema": "Motiv", "tema_auto": "Automatický (podle Orca)", "tema_claro": "Světlý", "tema_escuro": "Tmavý", "grafico_titulo": "Rozdělení nákladů", "grafico_sem_dados": "Zatím žádné hodnoty.", "grafico_rosca": "Koláčový", "grafico_colunas": "Sloupcový", "grafico_area": "Plošný", "tip_idioma": "Jazyk kalkulačky. Při jeho změně se změní i měna.", "tip_moeda": "Měna hodnot. Mění se jen symbol, hodnoty se nepřepočítávají.", "tip_tema": "Motiv karty: automatický sleduje Orca, nebo vynut světlý/tmavý.", "tip_impressora": "Vyber tiskárnu, aby se vyplnil její průměrný výkon.", "tip_potencia": "Průměrná spotřeba tiskárny při tisku ve wattech. Vstupuje do nákladů na energii.", "tip_preco_kg": "Kolik tě stálo kilo filamentu. Při krájení pochází z profilu Orca.", "tip_gramas": "Hmotnost nakrájeného dílu v gramech. Pochází z načtení krájení.", "tip_tempo": "Jak dlouho trvá tisk dílu. Pochází z načtení krájení.", "tip_energia": "Cena 1 kWh na tvém účtu za elektřinu. Jak ji zjistit: vezmi celkovou částku faktury, odečti poplatky za veřejné osvětlení a vyděl počtem kWh spotřebovaných v daném měsíci.", "tip_desgaste": "Hodinová rezerva, aby si na sebe stroj vydělal a pokryl údržbu. Jednoduchý výpočet: cena tiskárny ÷ počet hodin, které vydrží. Např.: 50 000 Kč ÷ 5 000 h = 10 Kč/h.", "tip_preparo": "Čas, který strávíš přípravou a dokončením dílu.", "tip_mao_obra": "Kolik stojí tvoje pracovní hodina. Počítá se jen příprava a dokončení, ne čas, kdy tiskárna pracuje sama.", "tip_embalagem": "Vše, co souvisí se zabalením dílu: krabička, bublinková fólie, sáček, štítek. Sečti to a zadej hodnotu sem. Celková hodnota pro celou podložku/dávku, ne za jeden díl. Když díly rozmnožíte, upravte ji podle nového množství.", "tip_materiais": "Co patří k dílu: kroužek, řetízek na klíče, magnet, šroub, barva, lepidlo, brusný papír. Celková hodnota pro celou podložku/dávku, ne za jeden díl. Např. 10 dílů po 1 šroubu = cena 10 šroubů.", "tip_falhas": "Procento na pokrytí tisků, které se nepovedou a musí se dělat znovu.", "tip_taxas": "Poplatek účtovaný za prodej (platforma, karta atd.). Už je zahrnutý v doporučené ceně.", "tip_lucro": "Procento zisku z nákladů. Výchozí je 50 %; uprav podle svého trhu.", "tip_nome_peca": "Název pro uložení tohoto výpočtu do Uložených dílů. Pochází z názvu souboru projektu; pokud chybí, z objektu na podložce.", "aba_calculadora": "Kalkulačka", "aba_ajustes": "Nastavení", "lbl_valor_impressora": "Cena tiskárny ({s})", "dica_valor_impressora": "Kolik tě stála. Při změně se hodinové opotřebení upraví samo.", "lbl_vida_util": "Životnost tiskárny (hodiny)", "tip_valor_impressora": "Kolik tě tiskárna stála. Spolu s životností počítá hodinové opotřebení: cena ÷ hodiny. Počáteční doporučení: 50 000 Kč.", "tip_vida_util": "Kolik hodin tisku by tiskárna měla vydržet (výchozí: 5 000 h). Spolu s její cenou počítá hodinové opotřebení. Opotřebení pak můžeš ještě upravit ručně.", "g_filamento": "Filament", "g_energia": "Energie", "g_desgaste": "Opotřebení", "g_mao_obra": "Práce", "g_falhas": "Neúspěšné tisky", "g_embalagem": "Balení", "g_materiais": "Materiál"};
TEXTOS["hu"] = {"sub": "A darab valós költsége és eladási ára. Szeleteléskor a gramm, az idő és a filament ára automatikusan beolvasódik. Mentsd el minden darab számítását, és töltsd vissza, amikor szeretnéd — a projekt megnyitásakor felismeri a darabot, és felajánlja a mentett számítást.", "publico_br": "Brazil felhasználóknak készült — portugálul, realban, a helyi áramárakkal. Mindenkinek működik, 23 nyelven.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Utolsó szeletelés beolvasása", "resultado": "Eredmény", "configuracoes": "Beállítások", "da_conta": "a számításhoz", "r_filamento_lbl": "Filament", "r_energia_lbl": "Energia", "r_desgaste_lbl": "Nyomtatókopás", "r_mao_obra_lbl": "Munkadíj", "r_falhas_lbl": "Hibákra fenntartott tartalék", "r_embalagem_lbl": "Csomagolás", "r_materiais_lbl": "Extra anyagok", "r_taxas_lbl": "Az árba beépített díjak", "custo_total": "A darab teljes költsége", "preco_sugerido": "Javasolt eladási ár", "lbl_idioma": "Nyelv", "lbl_moeda": "Pénznem", "dica_moeda": "A nyelv váltásakor a pénznem is vele változik. Csak a szimbólum változik, az értékek nem számolódnak át.", "lbl_impressora": "Nyomtató", "outra": "Egyéb (kézi)", "dica_impressora": "Becsült átlagos teljesítmény PLA nyomtatásakor — a mellette lévő mezőben módosítható.", "lbl_potencia": "A nyomtató átlagos teljesítménye (W)", "dica_potencia": "A kiválasztott nyomtató tölti ki; továbbra is szerkeszthető.", "lbl_preco_kg": "Filament ára ({s}/kg)", "lbl_gramas": "A darab tömege (g)", "lbl_tempo": "Nyomtatási idő (óra és perc)", "lbl_energia": "Energia ára ({s}/kWh)", "lbl_desgaste": "Nyomtatókopás ({s}/h)", "lbl_preparo": "Előkészítés és utómunka (perc)", "lbl_mao_obra": "Munkadíj ({s}/h)", "lbl_embalagem": "Csomagolás ({s})", "dica_embalagem": "Doboz, zacskó, címke — amit a darab becsomagolására költesz.", "lbl_materiais": "Extra anyagok ({s})", "dica_materiais": "Extra anyagok: karika, mágnes, csavar, festék...", "dica_lote_mesa": "Az értékek az egész tálcára vonatkoznak: ha megsokszorozod a darabokat, igazítsd a csomagolást és az extrákat az új mennyiséghez.", "lbl_falhas": "Hibákra fenntartott tartalék (%)", "lbl_taxas": "Eladási/fizetési díjak (%)", "lbl_lucro": "Nyereség a költségen felül (%)", "nota": "Így számol: költség = filament + energia + kopás + munkadíj, plusz a hibákra fenntartott tartalék, a csomagolás és az extra anyagok. A javasolt ár a költségen felüli nyereséget alkalmazza, és már tartalmazza a díjakat, így az eladási díj kifizetése után is megmarad a nyereséged.", "lendo": "Az utolsó szeletelés beolvasása...", "sem_fatiamento": "Nem sikerült beolvasni az utolsó szeletelést — add meg kézzel a grammot és az időt.", "pecas_salvas": "Mentett darabok", "lbl_nome_peca": "A darab neve", "ph_nome_peca": "A darabod neve", "btn_salvar_peca": "Darab mentése", "dica_pecas": "A teljes számítást a darab nevével menti el. Ha meglévő néven mentesz, az a darab frissül.", "sem_pecas": "Még nincsenek mentett darabok. Állítsd össze a számítást, és kattints a Darab mentése gombra.", "btn_carregar": "Betöltés", "btn_excluir": "Törlés", "btn_confirmar": "Megerősíted a törlést?", "custo_curto": "Költség", "preco_curto": "Ár", "aviso_salva": "Darab elmentve.", "aviso_atualizada": "Darab frissítve.", "aviso_excluida": "Darab törölve.", "aviso_carregada": "Darab betöltve — a számítása itt van a Kalkulátor lapon.", "aviso_limite": "Elérted a 200 mentett darabos határt. Törölj egy darabot, hogy másikat menthess.", "aviso_sem_nome": "Adj nevet a darabnak mentés előtt.", "aviso_idioma_reabrir": "Nyelv módosítva. Zárd be és nyisd meg újra az Orcát, hogy a lap neve is kövesse.", "btn_fechar": "Bezárás", "aviso_peca_reconhecida": "Megtalált mentett darab: {nome}. Betöltöd a számítását?", "btn_agora_nao": "Most nem", "lbl_tema": "Téma", "tema_auto": "Automatikus (az Orcát követi)", "tema_claro": "Világos", "tema_escuro": "Sötét", "grafico_titulo": "Költségmegoszlás", "grafico_sem_dados": "Még nincsenek értékek.", "grafico_rosca": "Kör", "grafico_colunas": "Oszlop", "grafico_area": "Terület", "tip_idioma": "A kalkulátor nyelve. Váltásakor a pénznem is vele változik.", "tip_moeda": "Az értékek pénzneme. Csak a szimbólum változik, az értékek nem számolódnak át.", "tip_tema": "A lap témája: az automatikus az Orcát követi, vagy kényszeríts világosat/sötétet.", "tip_impressora": "Válaszd ki a nyomtatót az átlagos teljesítménye kitöltéséhez.", "tip_potencia": "A nyomtató átlagos fogyasztása nyomtatás közben, wattban. Ez kerül bele az energiaköltségbe.", "tip_preco_kg": "Amennyit a filament kilójáért fizettél. Szeleteléskor az Orca profiljából jön.", "tip_gramas": "A szeletelt darab tömege grammban. A szeletelés beolvasásából származik.", "tip_tempo": "Mennyi ideig tart a darab nyomtatása. A szeletelés beolvasásából származik.", "tip_energia": "1 kWh ára a villanyszámládon. Így derítheted ki: vedd a számla végösszegét, vond le a közvilágítási díjat, és oszd el az adott hónapban fogyasztott kWh-val.", "tip_desgaste": "Óránkénti tartalék, hogy a gép kitermelje magát és fedezze a karbantartást. Egyszerű számítás: a nyomtató ára ÷ ahány órát kibír. Pl.: 800 000 Ft ÷ 5 000 h = 160 Ft/h.", "tip_preparo": "Az az idő, amit a darab előkészítésével és utómunkájával töltesz.", "tip_mao_obra": "Mennyit ér a munkaórád. Csak az előkészítés és az utómunka számít, nem az az idő, amikor a nyomtató egyedül dolgozik.", "tip_embalagem": "Minden, ami a darab becsomagolásához tartozik: dobozka, buborékfólia, zacskó, címke. Add össze, és írd ide az értéket. Az egész tálca/tétel összértéke, nem darabonként. Ha megsokszorozod a darabokat, igazítsd az új mennyiséghez.", "tip_materiais": "Ami a darabhoz tartozik: karika, kulcstartólánc, mágnes, csavar, festék, ragasztó, csiszolópapír. Az egész tálca/tétel összértéke, nem darabonként. Pl. 10 darab, egyenként 1 csavarral = 10 csavar ára.", "tip_falhas": "Százalék a sikertelen, újra elkészítendő nyomtatások fedezésére.", "tip_taxas": "Az eladás után felszámított díj (platform, kártya stb.). Már benne van a javasolt árban.", "tip_lucro": "A költségen felüli nyereség százaléka. Alapértelmezés szerint 50%; igazítsd a piacodhoz.", "tip_nome_peca": "Név ehhez a számításhoz a Mentett darabok között. A projekt fájlnevéből származik; ha nincs, a tálcán lévő objektumból.", "aba_calculadora": "Kalkulátor", "aba_ajustes": "Beállítások", "lbl_valor_impressora": "A nyomtató ára ({s})", "dica_valor_impressora": "Amennyit fizettél érte. Módosításakor az óránkénti kopás magától igazodik.", "lbl_vida_util": "A nyomtató élettartama (óra)", "tip_valor_impressora": "Amennyibe a nyomtatód került. Az élettartammal együtt számítja az óránkénti kopást: ár ÷ óra. Kezdő javaslat: 800 000 Ft.", "tip_vida_util": "Hány nyomtatási órát kellene kibírnia a nyomtatónak (alapértelmezés: 5 000 h). Az árával együtt számítja az óránkénti kopást. Utána a kopást még kézzel is módosíthatod.", "g_filamento": "Filament", "g_energia": "Energia", "g_desgaste": "Kopás", "g_mao_obra": "Munkadíj", "g_falhas": "Hibák", "g_embalagem": "Csomagolás", "g_materiais": "Anyagok"};
TEXTOS["ko"] = {"sub": "부품의 실제 비용과 판매 가격을 계산합니다. 슬라이싱하면 무게, 시간, 필라멘트 가격이 자동으로 읽힙니다. 각 부품의 계산을 저장해 두고 언제든 다시 불러올 수 있습니다 — 프로젝트를 열면 부품을 인식해 저장된 계산을 다시 제안합니다.", "publico_br": "브라질 사용자를 위해 만들었습니다 — 포르투갈어, 헤알, 현지 전기 요금 기준입니다. 23개 언어로 누구에게나 사용할 수 있습니다.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "마지막 슬라이싱 읽기", "resultado": "결과", "configuracoes": "설정", "da_conta": "계산 내역", "r_filamento_lbl": "필라멘트", "r_energia_lbl": "전기", "r_desgaste_lbl": "프린터 마모", "r_mao_obra_lbl": "인건비", "r_falhas_lbl": "실패 여유분", "r_embalagem_lbl": "포장", "r_materiais_lbl": "추가 재료", "r_taxas_lbl": "가격에 포함된 수수료", "custo_total": "부품 총비용", "preco_sugerido": "권장 판매 가격", "lbl_idioma": "언어", "lbl_moeda": "통화", "dica_moeda": "언어를 바꾸면 통화도 함께 바뀝니다. 기호만 바뀌고 값은 변환되지 않습니다.", "lbl_impressora": "프린터", "outra": "기타 (수동)", "dica_impressora": "PLA 출력 시 추정 평균 소비 전력입니다 — 옆 칸에서 조정할 수 있습니다.", "lbl_potencia": "프린터 평균 소비 전력 (W)", "dica_potencia": "선택한 프린터에 따라 채워지며, 계속 수정할 수 있습니다.", "lbl_preco_kg": "필라멘트 가격 ({s}/kg)", "lbl_gramas": "부품 무게 (g)", "lbl_tempo": "출력 시간 (시간과 분)", "lbl_energia": "전기 요금 ({s}/kWh)", "lbl_desgaste": "프린터 마모 ({s}/h)", "lbl_preparo": "준비와 마감 (분)", "lbl_mao_obra": "인건비 ({s}/h)", "lbl_embalagem": "포장 ({s})", "dica_embalagem": "상자, 봉투, 라벨 등 부품을 포장하는 데 드는 비용입니다.", "lbl_materiais": "추가 재료 ({s})", "dica_materiais": "별도 재료: 열쇠고리, 자석, 나사, 페인트 등", "dica_lote_mesa": "전체 플레이트 기준 금액입니다. 부품을 복사해 늘리면 새 수량에 맞게 포장과 추가 재료를 조정하세요.", "lbl_falhas": "실패 여유분 (%)", "lbl_taxas": "판매/결제 수수료 (%)", "lbl_lucro": "비용 대비 이익 (%)", "nota": "계산 방법: 비용 = 필라멘트 + 전기 + 마모 + 인건비에 실패 여유분, 포장, 추가 재료를 더한 값입니다. 권장 가격은 비용에 이익을 적용하고 수수료까지 이미 포함하므로, 판매 수수료를 낸 뒤에도 이익이 남습니다.", "lendo": "마지막 슬라이싱을 읽는 중...", "sem_fatiamento": "마지막 슬라이싱을 읽지 못했습니다 — 무게와 시간을 직접 입력하세요.", "pecas_salvas": "저장된 부품", "lbl_nome_peca": "부품 이름", "ph_nome_peca": "부품 이름 입력", "btn_salvar_peca": "부품 저장", "dica_pecas": "전체 계산을 부품 이름으로 저장합니다. 이미 있는 이름으로 저장하면 해당 부품이 업데이트됩니다.", "sem_pecas": "아직 저장된 부품이 없습니다. 계산을 만들고 부품 저장을 클릭하세요.", "btn_carregar": "불러오기", "btn_excluir": "삭제", "btn_confirmar": "삭제하시겠습니까?", "custo_curto": "비용", "preco_curto": "가격", "aviso_salva": "부품이 저장되었습니다.", "aviso_atualizada": "부품이 업데이트되었습니다.", "aviso_excluida": "부품이 삭제되었습니다.", "aviso_carregada": "부품을 불러왔습니다 — 계산이 계산기 탭에 있습니다.", "aviso_limite": "저장된 부품 200개 제한에 도달했습니다. 다른 부품을 저장하려면 하나를 삭제하세요.", "aviso_sem_nome": "저장하기 전에 부품 이름을 입력하세요.", "aviso_idioma_reabrir": "언어가 변경되었습니다. 탭 이름이 바뀌도록 Orca를 닫았다가 다시 여세요.", "btn_fechar": "닫기", "aviso_peca_reconhecida": "저장된 부품을 찾았습니다: {nome}. 그 계산을 불러올까요?", "btn_agora_nao": "지금은 아니요", "lbl_tema": "테마", "tema_auto": "자동 (Orca 따르기)", "tema_claro": "밝게", "tema_escuro": "어둡게", "grafico_titulo": "비용 구성", "grafico_sem_dados": "아직 값이 없습니다.", "grafico_rosca": "원형", "grafico_colunas": "막대", "grafico_area": "영역", "tip_idioma": "계산기 언어입니다. 바꾸면 통화도 함께 바뀝니다.", "tip_moeda": "값의 통화입니다. 기호만 바뀌고 값은 변환되지 않습니다.", "tip_tema": "탭 테마: 자동은 Orca를 따르고, 밝게/어둡게를 강제할 수도 있습니다.", "tip_impressora": "프린터를 선택하면 평균 소비 전력이 채워집니다.", "tip_potencia": "출력 중 평균 소비 전력(와트)입니다. 전기 비용 계산에 들어갑니다.", "tip_preco_kg": "필라멘트 1kg에 지불한 금액입니다. 슬라이싱하면 Orca 프로필에서 가져옵니다.", "tip_gramas": "슬라이싱된 부품의 무게(그램)입니다. 슬라이싱을 읽어 가져옵니다.", "tip_tempo": "부품 출력에 걸리는 시간입니다. 슬라이싱을 읽어 가져옵니다.", "tip_energia": "전기 요금 청구서에서 1kWh의 가격입니다. 찾는 방법: 청구서 총액에서 공공 조명 요금 등을 빼고 그달 사용한 kWh로 나누세요.", "tip_desgaste": "기계값 회수와 유지보수를 위한 시간당 적립금입니다. 간단한 계산: 프린터 가격 ÷ 사용할 수 있는 시간. 예: ₩3,000,000 ÷ 5,000 h = ₩600/h.", "tip_preparo": "부품을 준비하고 마감하는 데 걸리는 시간입니다.", "tip_mao_obra": "작업 시간 1시간의 가치입니다. 준비와 마감만 계산하고, 프린터가 혼자 작동하는 시간은 포함하지 않습니다.", "tip_embalagem": "부품 포장에 드는 모든 것: 상자, 에어캡, 봉투, 라벨. 합산해 여기에 입력하세요. 부품 하나가 아니라 전체 플레이트/배치의 총액입니다. 부품을 늘리면 새 수량에 맞게 조정하세요.", "tip_materiais": "부품과 함께 들어가는 것: 열쇠고리, 열쇠고리 체인, 자석, 나사, 페인트, 접착제, 사포. 부품 하나가 아니라 전체 플레이트/배치의 총액입니다. 예: 나사 1개씩 들어가는 부품 10개 = 나사 10개의 금액.", "tip_falhas": "실패해 다시 출력해야 하는 경우를 대비한 비율입니다.", "tip_taxas": "판매 시 부과되는 수수료(플랫폼, 카드 등)입니다. 권장 가격에 이미 포함되어 있습니다.", "tip_lucro": "비용 대비 이익 비율입니다. 기본값은 50%이며, 시장에 맞게 조정하세요.", "tip_nome_peca": "이 계산을 저장된 부품에 보관할 이름입니다. 프로젝트 파일 이름에서 가져옵니다. 없으면 플레이트의 개체 이름을 가져옵니다.", "aba_calculadora": "계산기", "aba_ajustes": "설정", "lbl_valor_impressora": "프린터 가격 ({s})", "dica_valor_impressora": "프린터 구입 가격입니다. 바꾸면 시간당 마모가 자동으로 조정됩니다.", "lbl_vida_util": "프린터 수명 (시간)", "tip_valor_impressora": "프린터 구입 가격입니다. 수명과 함께 시간당 마모를 계산합니다: 가격 ÷ 시간. 시작 제안값: ₩3,000,000.", "tip_vida_util": "프린터가 견뎌야 할 출력 시간입니다(기본값: 5,000 h). 프린터 가격과 함께 시간당 마모를 계산합니다. 이후에도 마모를 직접 조정할 수 있습니다.", "g_filamento": "필라멘트", "g_energia": "전기", "g_desgaste": "마모", "g_mao_obra": "인건비", "g_falhas": "실패", "g_embalagem": "포장", "g_materiais": "재료"};
TEXTOS["lt"] = {"sub": "Tikra detalės savikaina ir pardavimo kaina. Pjaustant gramai, laikas ir filamento kaina nuskaitomi automatiškai. Išsaugokite kiekvienos detalės skaičiavimą ir bet kada įkelkite jį atgal — atidarius projektą, detalė atpažįstama ir pasiūloma įkelti išsaugotą skaičiavimą.", "publico_br": "Sukurta Brazilijos naudotojams — portugališkai, realais ir su vietinėmis elektros kainomis. Tinka visiems, 23 kalbomis.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Nuskaityti paskutinį pjaustymą", "resultado": "Rezultatas", "configuracoes": "Nustatymai", "da_conta": "skaičiavimo", "r_filamento_lbl": "Filamentas", "r_energia_lbl": "Elektra", "r_desgaste_lbl": "Spausdintuvo nusidėvėjimas", "r_mao_obra_lbl": "Darbas", "r_falhas_lbl": "Atsarga nesėkmėms", "r_embalagem_lbl": "Pakuotė", "r_materiais_lbl": "Papildomos medžiagos", "r_taxas_lbl": "Į kainą įtraukti mokesčiai", "custo_total": "Bendra detalės savikaina", "preco_sugerido": "Siūloma pardavimo kaina", "lbl_idioma": "Kalba", "lbl_moeda": "Valiuta", "dica_moeda": "Pakeitus kalbą, pasikeičia ir valiuta. Keičiasi tik simbolis, reikšmės neperskaičiuojamos.", "lbl_impressora": "Spausdintuvas", "outra": "Kitas (rankiniu būdu)", "dica_impressora": "Numatoma vidutinė galia spausdinant PLA — galima koreguoti gretimame lauke.", "lbl_potencia": "Vidutinė spausdintuvo galia (W)", "dica_potencia": "Užpildoma pagal pasirinktą spausdintuvą; galima redaguoti.", "lbl_preco_kg": "Filamento kaina ({s}/kg)", "lbl_gramas": "Detalės svoris (g)", "lbl_tempo": "Spausdinimo laikas (valandos ir minutės)", "lbl_energia": "Elektros kaina ({s}/kWh)", "lbl_desgaste": "Spausdintuvo nusidėvėjimas ({s}/h)", "lbl_preparo": "Paruošimas ir apdaila (minutės)", "lbl_mao_obra": "Darbas ({s}/h)", "lbl_embalagem": "Pakuotė ({s})", "dica_embalagem": "Dėžutė, maišelis, etiketė — kiek išleidžiate detalei supakuoti.", "lbl_materiais": "Papildomos medžiagos ({s})", "dica_materiais": "Papildomos medžiagos: žiedas, magnetas, varžtas, dažai...", "dica_lote_mesa": "Reikšmės visai plokštei: jei padauginsite detales, pakuotę ir priedus pritaikykite naujam kiekiui.", "lbl_falhas": "Atsarga nesėkmėms (%)", "lbl_taxas": "Pardavimo / mokėjimo mokesčiai (%)", "lbl_lucro": "Pelnas nuo savikainos (%)", "nota": "Kaip skaičiuojama: savikaina = filamentas + elektra + nusidėvėjimas + darbas, plius atsarga nesėkmėms, pakuotė ir papildomos medžiagos. Siūloma kaina prideda pelną prie savikainos ir jau apima mokesčius, kad sumokėję pardavimo mokestį pelną išsaugotumėte.", "lendo": "Nuskaitomas paskutinis pjaustymas...", "sem_fatiamento": "Nepavyko nuskaityti paskutinio pjaustymo — gramus ir laiką įveskite rankiniu būdu.", "pecas_salvas": "Išsaugotos detalės", "lbl_nome_peca": "Detalės pavadinimas", "ph_nome_peca": "Jūsų detalės pavadinimas", "btn_salvar_peca": "Išsaugoti detalę", "dica_pecas": "Išsaugo visą skaičiavimą detalės pavadinimu. Saugant tuo pačiu pavadinimu, ta detalė atnaujinama.", "sem_pecas": "Išsaugotų detalių dar nėra. Sudarykite skaičiavimą ir spustelėkite „Išsaugoti detalę“.", "btn_carregar": "Įkelti", "btn_excluir": "Ištrinti", "btn_confirmar": "Patvirtinti ištrynimą?", "custo_curto": "Savikaina", "preco_curto": "Kaina", "aviso_salva": "Detalė išsaugota.", "aviso_atualizada": "Detalė atnaujinta.", "aviso_excluida": "Detalė ištrinta.", "aviso_carregada": "Detalė įkelta — jos skaičiavimas yra skaičiuoklės skirtuke.", "aviso_limite": "Pasiektas 200 išsaugotų detalių limitas. Ištrinkite vieną detalę, kad galėtumėte išsaugoti kitą.", "aviso_sem_nome": "Prieš saugodami suteikite detalei pavadinimą.", "aviso_idioma_reabrir": "Kalba pakeista. Uždarykite ir vėl atidarykite „Orca“, kad skirtuko pavadinimas pasikeistų.", "btn_fechar": "Uždaryti", "aviso_peca_reconhecida": "Išsaugota detalė rasta: {nome}. Įkelti jos skaičiavimą?", "btn_agora_nao": "Ne dabar", "lbl_tema": "Tema", "tema_auto": "Automatinė (pagal „Orca“)", "tema_claro": "Šviesi", "tema_escuro": "Tamsi", "grafico_titulo": "Savikainos sudėtis", "grafico_sem_dados": "Reikšmių dar nėra.", "grafico_rosca": "Skritulinė", "grafico_colunas": "Stulpelinė", "grafico_area": "Plotinė", "tip_idioma": "Skaičiuoklės kalba. Ją pakeitus, pasikeičia ir valiuta.", "tip_moeda": "Reikšmių valiuta. Keičiasi tik simbolis, reikšmės neperskaičiuojamos.", "tip_tema": "Skirtuko tema: automatinė seka „Orca“, arba priverstinai šviesi / tamsi.", "tip_impressora": "Pasirinkite spausdintuvą, kad būtų užpildyta jo vidutinė galia.", "tip_potencia": "Vidutinės energijos sąnaudos spausdinant, vatais. Tai įtraukiama į elektros kainą.", "tip_preco_kg": "Kiek sumokėjote už kilogramą filamento. Pjaustant ši reikšmė imama iš „Orca“ profilio.", "tip_gramas": "Supjaustytos detalės svoris gramais. Gaunamas nuskaičius pjaustymą.", "tip_tempo": "Kiek laiko detalė spausdinama. Gaunamas nuskaičius pjaustymą.", "tip_energia": "1 kWh kaina jūsų elektros sąskaitoje. Kaip rasti: iš sąskaitos sumos atimkite viešojo apšvietimo mokesčius ir padalykite iš tą mėnesį suvartotų kWh.", "tip_desgaste": "Valandinis rezervas, kad įrenginys atsipirktų ir būtų padengta priežiūra. Paprasta formulė: spausdintuvo kaina ÷ tarnavimo valandos. Pvz.: 2 000 € ÷ 5 000 h = 0,40 €/h.", "tip_preparo": "Laikas, kurį praleidžiate ruošdami ir apdailindami detalę.", "tip_mao_obra": "Kiek verta jūsų darbo valanda. Skaičiuojamas tik paruošimas ir apdaila, ne laikas, kai spausdintuvas dirba vienas.", "tip_embalagem": "Viskas, ko reikia detalei supakuoti: dėžutė, burbulinė plėvelė, maišelis, etiketė. Susumuokite ir įveskite čia. Bendra vertė visai plokštei/partijai, o ne vienai detalei. Jei padauginsite detales, pritaikykite ją naujam kiekiui.", "tip_materiais": "Kas pridedama prie detalės: žiedas, raktų pakabuko grandinėlė, magnetas, varžtas, dažai, klijai, švitrinis popierius. Bendra vertė visai plokštei/partijai, o ne vienai detalei. Pvz., 10 detalių po 1 varžtą = 10 varžtų kaina.", "tip_falhas": "Procentas nesėkmingiems spaudiniams, kuriuos reikia perdaryti, padengti.", "tip_taxas": "Mokestis už pardavimą (platforma, kortelė ir pan.). Jau įtrauktas į siūlomą kainą.", "tip_lucro": "Pelno procentas nuo savikainos. Numatyta 50 %; pritaikykite savo rinkai.", "tip_nome_peca": "Pavadinimas šiam skaičiavimui išsaugoti išsaugotose detalėse. Jis imamas iš projekto failo pavadinimo; jei jo nėra – iš objekto ant plokštės.", "aba_calculadora": "Skaičiuoklė", "aba_ajustes": "Nustatymai", "lbl_valor_impressora": "Spausdintuvo kaina ({s})", "dica_valor_impressora": "Kiek už jį sumokėjote. Pakeitus, valandinis nusidėvėjimas perskaičiuojamas automatiškai.", "lbl_vida_util": "Spausdintuvo tarnavimo laikas (valandos)", "tip_valor_impressora": "Kiek kainavo jūsų spausdintuvas. Kartu su tarnavimo laiku apskaičiuoja valandinį nusidėvėjimą: kaina ÷ valandos. Pradinė siūloma reikšmė: 2 000 €.", "tip_vida_util": "Kiek spausdinimo valandų spausdintuvas turėtų ištverti (numatyta: 5 000 h). Kartu su jo kaina apskaičiuoja valandinį nusidėvėjimą. Vėliau nusidėvėjimą vis tiek galite koreguoti rankiniu būdu.", "g_filamento": "Filamentas", "g_energia": "Elektra", "g_desgaste": "Nusidėvėjimas", "g_mao_obra": "Darbas", "g_falhas": "Nesėkmės", "g_embalagem": "Pakuotė", "g_materiais": "Medžiagos"};
TEXTOS["nl"] = {"sub": "De echte kostprijs en verkoopprijs van het onderdeel. Bij het slicen worden grammen, tijd en filamentprijs automatisch ingelezen. Bewaar de berekening van elk onderdeel en laad die terug wanneer je wilt — open het project en het herkent het onderdeel en biedt de bewaarde berekening weer aan.", "publico_br": "Gemaakt voor Braziliaanse gebruikers — in het Portugees, in reais en met lokale stroomprijzen. Werkt voor iedereen, in 23 talen.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Laatste slice inlezen", "resultado": "Resultaat", "configuracoes": "Instellingen", "da_conta": "van de berekening", "r_filamento_lbl": "Filament", "r_energia_lbl": "Energie", "r_desgaste_lbl": "Slijtage printer", "r_mao_obra_lbl": "Arbeid", "r_falhas_lbl": "Marge voor mislukkingen", "r_embalagem_lbl": "Verpakking", "r_materiais_lbl": "Extra materialen", "r_taxas_lbl": "Kosten inbegrepen in de prijs", "custo_total": "Totale kostprijs van het onderdeel", "preco_sugerido": "Aanbevolen verkoopprijs", "lbl_idioma": "Taal", "lbl_moeda": "Valuta", "dica_moeda": "Als je de taal verandert, verandert de valuta mee. Alleen het symbool verandert, waarden worden niet omgerekend.", "lbl_impressora": "Printer", "outra": "Andere (handmatig)", "dica_impressora": "Geschat gemiddeld vermogen bij het printen van PLA — aan te passen in het veld ernaast.", "lbl_potencia": "Gemiddeld vermogen printer (W)", "dica_potencia": "Ingevuld op basis van de gekozen printer; blijft bewerkbaar.", "lbl_preco_kg": "Filamentprijs ({s}/kg)", "lbl_gramas": "Gewicht onderdeel (g)", "lbl_tempo": "Printtijd (uren en minuten)", "lbl_energia": "Energieprijs ({s}/kWh)", "lbl_desgaste": "Slijtage printer ({s}/h)", "lbl_preparo": "Voorbereiding en afwerking (minuten)", "lbl_mao_obra": "Arbeid ({s}/h)", "lbl_embalagem": "Verpakking ({s})", "dica_embalagem": "Doos, zakje, label — wat je uitgeeft om het onderdeel te verpakken.", "lbl_materiais": "Extra materialen ({s})", "dica_materiais": "Extra materialen: sleutelring, magneet, schroef, verf...", "dica_lote_mesa": "Waarden voor de hele plaat: als je de onderdelen vermenigvuldigt, pas verpakking en extra materialen aan voor het nieuwe aantal.", "lbl_falhas": "Marge voor mislukkingen (%)", "lbl_taxas": "Verkoop-/betaalkosten (%)", "lbl_lucro": "Winst op de kostprijs (%)", "nota": "Zo wordt het berekend: kostprijs = filament + energie + slijtage + arbeid, plus de marge voor mislukkingen, verpakking en extra materialen. De aanbevolen prijs past winst toe op de kostprijs en bevat de kosten al, zodat je de winst overhoudt na betaling van de verkoopkosten.", "lendo": "Laatste slice inlezen...", "sem_fatiamento": "Kon de laatste slice niet inlezen — vul grammen en tijd handmatig in.", "pecas_salvas": "Bewaarde onderdelen", "lbl_nome_peca": "Naam onderdeel", "ph_nome_peca": "Naam van je onderdeel", "btn_salvar_peca": "Onderdeel bewaren", "dica_pecas": "Bewaar de volledige berekening onder de naam van het onderdeel. Bewaren met een bestaande naam werkt dat onderdeel bij.", "sem_pecas": "Nog geen bewaarde onderdelen. Maak de berekening en klik op Onderdeel bewaren.", "btn_carregar": "Laden", "btn_excluir": "Verwijderen", "btn_confirmar": "Verwijderen bevestigen?", "custo_curto": "Kostprijs", "preco_curto": "Prijs", "aviso_salva": "Onderdeel bewaard.", "aviso_atualizada": "Onderdeel bijgewerkt.", "aviso_excluida": "Onderdeel verwijderd.", "aviso_carregada": "Onderdeel geladen — de berekening staat hier in het tabblad Calculator.", "aviso_limite": "Limiet van 200 bewaarde onderdelen bereikt. Verwijder een onderdeel om een ander te bewaren.", "aviso_sem_nome": "Geef het onderdeel een naam voordat je het bewaart.", "aviso_idioma_reabrir": "Taal gewijzigd. Sluit Orca en open het opnieuw zodat de tabbladnaam mee verandert.", "btn_fechar": "Sluiten", "aviso_peca_reconhecida": "Bewaard onderdeel gevonden: {nome}. De berekening ervan laden?", "btn_agora_nao": "Nu niet", "lbl_tema": "Thema", "tema_auto": "Automatisch (volgt Orca)", "tema_claro": "Licht", "tema_escuro": "Donker", "grafico_titulo": "Verdeling van de kostprijs", "grafico_sem_dados": "Nog geen waarden.", "grafico_rosca": "Taart", "grafico_colunas": "Kolommen", "grafico_area": "Vlak", "tip_idioma": "Taal van de calculator. Als je die verandert, verandert de valuta mee.", "tip_moeda": "Valuta van de waarden. Alleen het symbool verandert, waarden worden niet omgerekend.", "tip_tema": "Thema van het tabblad: automatisch volgt Orca, of forceer licht/donker.", "tip_impressora": "Kies de printer om het gemiddelde vermogen in te vullen.", "tip_potencia": "Gemiddeld verbruik tijdens het printen, in watt. Dit telt mee in de energiekosten.", "tip_preco_kg": "Wat je per kilo filament hebt betaald. Bij het slicen komt dit uit het Orca-profiel.", "tip_gramas": "Gewicht van het geslicede onderdeel, in grammen. Komt uit het inlezen van de slice.", "tip_tempo": "Hoe lang het onderdeel erover doet om te printen. Komt uit het inlezen van de slice.", "tip_energia": "Prijs van 1 kWh op je stroomrekening. Zo vind je die: neem het totaal van de rekening, trek openbare verlichting eraf en deel door de kWh van die maand.", "tip_desgaste": "Reserve per uur zodat de machine zichzelf terugverdient en onderhoud dekt. Eenvoudige som: printerprijs ÷ uren dat hij meegaat. Bijv.: € 2.000 ÷ 5.000 h = € 0,40/h.", "tip_preparo": "Tijd die je besteedt aan voorbereiding en afwerking van het onderdeel.", "tip_mao_obra": "Wat je werk uur waard is. Telt alleen voorbereiding en afwerking, niet de tijd dat de printer alleen werkt.", "tip_embalagem": "Alles om het onderdeel te verpakken: doosje, bubbeltjesplastic, zakje, label. Tel het op en zet de waarde hier. Totale waarde voor de hele plaat/batch, niet per onderdeel. Als je de onderdelen vermenigvuldigt, pas deze aan voor het nieuwe aantal.", "tip_materiais": "Wat er bij het onderdeel gaat: sleutelring, sleutelhangerketting, magneet, schroef, verf, lijm, schuurpapier. Totale waarde voor de hele plaat/batch, niet per onderdeel. Bijv. 10 onderdelen met elk 1 schroef = de kosten van 10 schroeven.", "tip_falhas": "Percentage om mislukte prints te dekken die opnieuw moeten.", "tip_taxas": "Kosten die op de verkoop worden ingehouden (platform, kaart, enz.). Al inbegrepen in de aanbevolen prijs.", "tip_lucro": "Winstpercentage op de kostprijs. Standaard 50%; pas aan aan je markt.", "tip_nome_peca": "Naam om deze berekening te bewaren bij Bewaarde onderdelen. Die komt uit de bestandsnaam van het project; anders uit de objectnaam op de plaat.", "aba_calculadora": "Calculator", "aba_ajustes": "Instellingen", "lbl_valor_impressora": "Prijs printer ({s})", "dica_valor_impressora": "Wat je ervoor hebt betaald. Als je dit verandert, past de slijtage per uur zich automatisch aan.", "lbl_vida_util": "Levensduur printer (uren)", "tip_valor_impressora": "Wat je printer heeft gekost. Samen met de levensduur berekent dit de slijtage per uur: prijs ÷ uren. Startsuggestie: € 2.000.", "tip_vida_util": "Hoeveel printuren de printer moet meegaan (standaard: 5.000 h). Samen met de prijs berekent dit de slijtage per uur. Daarna kun je de slijtage nog handmatig aanpassen.", "g_filamento": "Filament", "g_energia": "Energie", "g_desgaste": "Slijtage", "g_mao_obra": "Arbeid", "g_falhas": "Mislukkingen", "g_embalagem": "Verpakking", "g_materiais": "Materialen"};
TEXTOS["pl"] = {"sub": "Rzeczywisty koszt i cena sprzedaży elementu. Po pocięciu gramy, czas i cena filamentu są wczytywane automatycznie. Zapisz obliczenia każdego elementu i wczytaj je, kiedy chcesz — po otwarciu projektu kalkulator rozpozna element i zaproponuje zapisane obliczenia.", "publico_br": "Stworzony dla użytkowników z Brazylii — po portugalsku, w realach i z tamtejszymi cenami energii. Działa dla każdego, w 23 językach.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Wczytaj ostatnie cięcie", "resultado": "Wynik", "configuracoes": "Ustawienia", "da_conta": "w obliczeniach", "r_filamento_lbl": "Filament", "r_energia_lbl": "Energia", "r_desgaste_lbl": "Zużycie drukarki", "r_mao_obra_lbl": "Robocizna", "r_falhas_lbl": "Margines na nieudane wydruki", "r_embalagem_lbl": "Opakowanie", "r_materiais_lbl": "Dodatkowe materiały", "r_taxas_lbl": "Opłaty wliczone w cenę", "custo_total": "Całkowity koszt elementu", "preco_sugerido": "Sugerowana cena sprzedaży", "lbl_idioma": "Język", "lbl_moeda": "Waluta", "dica_moeda": "Zmiana języka zmienia też walutę. Zmienia się tylko symbol, wartości nie są przeliczane.", "lbl_impressora": "Drukarka", "outra": "Inna (ręcznie)", "dica_impressora": "Szacowana średnia moc podczas druku z PLA — można ją zmienić w polu obok.", "lbl_potencia": "Średnia moc drukarki (W)", "dica_potencia": "Wypełniana na podstawie wybranej drukarki; nadal można ją edytować.", "lbl_preco_kg": "Cena filamentu ({s}/kg)", "lbl_gramas": "Waga elementu (g)", "lbl_tempo": "Czas druku (godziny i minuty)", "lbl_energia": "Cena energii ({s}/kWh)", "lbl_desgaste": "Zużycie drukarki ({s}/h)", "lbl_preparo": "Przygotowanie i wykończenie (minuty)", "lbl_mao_obra": "Robocizna ({s}/h)", "lbl_embalagem": "Opakowanie ({s})", "dica_embalagem": "Pudełko, woreczek, etykieta — to, co wydajesz na zapakowanie elementu.", "lbl_materiais": "Dodatkowe materiały ({s})", "dica_materiais": "Dodatkowe materiały: kółko do kluczy, magnes, śruba, farba...", "dica_lote_mesa": "Wartości dla całego stołu: jeśli pomnożysz elementy, dostosuj opakowanie i dodatki do nowej ilości.", "lbl_falhas": "Margines na nieudane wydruki (%)", "lbl_taxas": "Opłaty za sprzedaż/płatność (%)", "lbl_lucro": "Zysk od kosztu (%)", "nota": "Jak liczone są koszty: koszt = filament + energia + zużycie + robocizna, plus margines na nieudane wydruki, opakowanie i dodatkowe materiały. Sugerowana cena dolicza zysk do kosztu i zawiera już opłaty, więc po opłaceniu opłaty za sprzedaż zachowujesz zysk.", "lendo": "Wczytywanie ostatniego cięcia...", "sem_fatiamento": "Nie udało się wczytać ostatniego cięcia — wpisz gramy i czas ręcznie.", "pecas_salvas": "Zapisane elementy", "lbl_nome_peca": "Nazwa elementu", "ph_nome_peca": "Nazwa Twojego elementu", "btn_salvar_peca": "Zapisz element", "dica_pecas": "Zapisuje całe obliczenia pod nazwą elementu. Zapisanie pod istniejącą nazwą aktualizuje ten element.", "sem_pecas": "Brak zapisanych elementów. Przygotuj obliczenia i kliknij Zapisz element.", "btn_carregar": "Wczytaj", "btn_excluir": "Usuń", "btn_confirmar": "Potwierdzić usunięcie?", "custo_curto": "Koszt", "preco_curto": "Cena", "aviso_salva": "Element zapisany.", "aviso_atualizada": "Element zaktualizowany.", "aviso_excluida": "Element usunięty.", "aviso_carregada": "Element wczytany — jego obliczenia są tutaj, w zakładce Kalkulator.", "aviso_limite": "Osiągnięto limit 200 zapisanych elementów. Usuń element, aby zapisać kolejny.", "aviso_sem_nome": "Nadaj elementowi nazwę przed zapisaniem.", "aviso_idioma_reabrir": "Zmieniono język. Zamknij i otwórz ponownie Orca, aby nazwa zakładki się zmieniła.", "btn_fechar": "Zamknij", "aviso_peca_reconhecida": "Zapisany element znaleziony: {nome}. Wczytać jego obliczenia?", "btn_agora_nao": "Nie teraz", "lbl_tema": "Motyw", "tema_auto": "Automatyczny (jak w Orca)", "tema_claro": "Jasny", "tema_escuro": "Ciemny", "grafico_titulo": "Podział kosztów", "grafico_sem_dados": "Brak wartości.", "grafico_rosca": "Kołowy", "grafico_colunas": "Kolumnowy", "grafico_area": "Obszarowy", "tip_idioma": "Język kalkulatora. Jego zmiana zmienia też walutę.", "tip_moeda": "Waluta wartości. Zmienia się tylko symbol, wartości nie są przeliczane.", "tip_tema": "Motyw zakładki: automatyczny działa jak w Orca, albo wymuś jasny/ciemny.", "tip_impressora": "Wybierz drukarkę, aby wypełnić jej średnią moc.", "tip_potencia": "Średni pobór mocy drukarki podczas druku, w watach. Wchodzi w koszt energii.", "tip_preco_kg": "Ile zapłaciłeś za kilogram filamentu. Po pocięciu pochodzi z profilu Orca.", "tip_gramas": "Waga pociętego elementu w gramach. Pochodzi z wczytania cięcia.", "tip_tempo": "Jak długo drukuje się element. Pochodzi z wczytania cięcia.", "tip_energia": "Cena 1 kWh na rachunku za prąd. Aby ją znaleźć: weź łączną kwotę rachunku, odejmij opłaty stałe i podziel przez kWh zużyte w danym miesiącu.", "tip_desgaste": "Rezerwa godzinowa, aby maszyna na siebie zarobiła i pokryła konserwację. Prosty rachunek: cena drukarki ÷ liczba godzin pracy. Np.: 8 000 zł ÷ 5 000 h = 1,60 zł/h.", "tip_preparo": "Czas spędzony na przygotowaniu i wykończeniu elementu.", "tip_mao_obra": "Ile warta jest godzina Twojej pracy. Liczy się tylko przygotowanie i wykończenie, nie czas, gdy drukarka pracuje sama.", "tip_embalagem": "Wszystko związane z pakowaniem elementu: pudełko, folia bąbelkowa, woreczek, etykieta. Zsumuj i wpisz wartość tutaj. Łączna wartość dla całego stołu/partii, nie za jeden element. Jeśli pomnożysz elementy, dostosuj ją do nowej ilości.", "tip_materiais": "To, co idzie z elementem: kółko do kluczy, łańcuszek, magnes, śruba, farba, klej, papier ścierny. Łączna wartość dla całego stołu/partii, nie za jeden element. Np. 10 elementów po 1 śrubie = koszt 10 śrub.", "tip_falhas": "Procent na pokrycie wydruków, które się nie udają i trzeba je powtórzyć.", "tip_taxas": "Opłata pobierana przy sprzedaży (platforma, karta itp.). Jest już wliczona w sugerowaną cenę.", "tip_lucro": "Procent zysku od kosztu. Domyślnie 50%; dostosuj do swojego rynku.", "tip_nome_peca": "Nazwa do zapisania tych obliczeń w Zapisanych elementach. Pochodzi z nazwy pliku projektu; jeśli jej nie ma, z obiektu na płycie.", "aba_calculadora": "Kalkulator", "aba_ajustes": "Ustawienia", "lbl_valor_impressora": "Cena drukarki ({s})", "dica_valor_impressora": "Ile za nią zapłaciłeś. Zmiana automatycznie dostosowuje zużycie na godzinę.", "lbl_vida_util": "Żywotność drukarki (godziny)", "tip_valor_impressora": "Ile kosztowała Twoja drukarka. Razem z żywotnością oblicza zużycie na godzinę: cena ÷ godziny. Początkowa sugestia: 8 000.", "tip_vida_util": "Ile godzin druku drukarka powinna wytrzymać (domyślnie: 5 000 h). Razem z jej ceną oblicza zużycie na godzinę. Potem nadal możesz ręcznie dostosować zużycie.", "g_filamento": "Filament", "g_energia": "Energia", "g_desgaste": "Zużycie", "g_mao_obra": "Robocizna", "g_falhas": "Nieudane wydruki", "g_embalagem": "Opakowanie", "g_materiais": "Materiały"};
TEXTOS["ru"] = {"sub": "Реальная себестоимость и цена продажи детали. При нарезке граммы, время и цена филамента считываются автоматически. Сохраняйте расчёт каждой детали и загружайте его, когда захотите, — при открытии проекта калькулятор распознает деталь и предложит сохранённый расчёт.", "publico_br": "Создан для пользователей из Бразилии — на португальском, в реалах и с местными ценами на электричество. Работает для всех, на 23 языках.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Считать последнюю нарезку", "resultado": "Результат", "configuracoes": "Настройки", "da_conta": "в расчёте", "r_filamento_lbl": "Филамент", "r_energia_lbl": "Энергия", "r_desgaste_lbl": "Износ принтера", "r_mao_obra_lbl": "Работа", "r_falhas_lbl": "Запас на брак", "r_embalagem_lbl": "Упаковка", "r_materiais_lbl": "Дополнительные материалы", "r_taxas_lbl": "Комиссии, включённые в цену", "custo_total": "Полная себестоимость детали", "preco_sugerido": "Рекомендуемая цена продажи", "lbl_idioma": "Язык", "lbl_moeda": "Валюта", "dica_moeda": "При смене языка меняется и валюта. Меняется только символ, значения не пересчитываются.", "lbl_impressora": "Принтер", "outra": "Другой (вручную)", "dica_impressora": "Оценочная средняя мощность при печати PLA — можно изменить в поле рядом.", "lbl_potencia": "Средняя мощность принтера (Вт)", "dica_potencia": "Заполняется по выбранному принтеру; всё равно можно редактировать.", "lbl_preco_kg": "Цена филамента ({s}/кг)", "lbl_gramas": "Вес детали (г)", "lbl_tempo": "Время печати (часы и минуты)", "lbl_energia": "Цена энергии ({s}/кВт·ч)", "lbl_desgaste": "Износ принтера ({s}/ч)", "lbl_preparo": "Подготовка и отделка (минуты)", "lbl_mao_obra": "Работа ({s}/ч)", "lbl_embalagem": "Упаковка ({s})", "dica_embalagem": "Коробка, пакет, этикетка — то, что вы тратите на упаковку детали.", "lbl_materiais": "Дополнительные материалы ({s})", "dica_materiais": "Дополнительные материалы: кольцо для ключей, магнит, винт, краска...", "dica_lote_mesa": "Значения для всего стола: если размножите детали, измените упаковку и дополнительные материалы под новое количество.", "lbl_falhas": "Запас на брак (%)", "lbl_taxas": "Комиссии за продажу/оплату (%)", "lbl_lucro": "Прибыль от себестоимости (%)", "nota": "Как считается: себестоимость = филамент + энергия + износ + работа, плюс запас на брак, упаковка и дополнительные материалы. Рекомендуемая цена добавляет прибыль к себестоимости и уже включает комиссии, чтобы после оплаты комиссии за продажу прибыль осталась у вас.", "lendo": "Считываю последнюю нарезку...", "sem_fatiamento": "Не удалось считать последнюю нарезку — введите граммы и время вручную.", "pecas_salvas": "Сохранённые детали", "lbl_nome_peca": "Название детали", "ph_nome_peca": "Название вашей детали", "btn_salvar_peca": "Сохранить деталь", "dica_pecas": "Сохраняет весь расчёт под названием детали. Сохранение с существующим названием обновляет эту деталь.", "sem_pecas": "Сохранённых деталей пока нет. Составьте расчёт и нажмите «Сохранить деталь».", "btn_carregar": "Загрузить", "btn_excluir": "Удалить", "btn_confirmar": "Подтвердить удаление?", "custo_curto": "Себестоимость", "preco_curto": "Цена", "aviso_salva": "Деталь сохранена.", "aviso_atualizada": "Деталь обновлена.", "aviso_excluida": "Деталь удалена.", "aviso_carregada": "Деталь загружена — её расчёт здесь, во вкладке «Калькулятор».", "aviso_limite": "Достигнут предел в 200 сохранённых деталей. Удалите деталь, чтобы сохранить другую.", "aviso_sem_nome": "Дайте детали название перед сохранением.", "aviso_idioma_reabrir": "Язык изменён. Закройте и снова откройте Orca, чтобы название вкладки обновилось.", "btn_fechar": "Закрыть", "aviso_peca_reconhecida": "Сохранённая деталь найдена: {nome}. Загрузить её расчёт?", "btn_agora_nao": "Не сейчас", "lbl_tema": "Тема", "tema_auto": "Автоматическая (как в Orca)", "tema_claro": "Светлая", "tema_escuro": "Тёмная", "grafico_titulo": "Структура себестоимости", "grafico_sem_dados": "Пока нет значений.", "grafico_rosca": "Круговая", "grafico_colunas": "Столбцы", "grafico_area": "Область", "tip_idioma": "Язык калькулятора. При его смене меняется и валюта.", "tip_moeda": "Валюта значений. Меняется только символ, значения не пересчитываются.", "tip_tema": "Тема вкладки: автоматическая следует за Orca, или принудительно светлая/тёмная.", "tip_impressora": "Выберите принтер, чтобы заполнить его среднюю мощность.", "tip_potencia": "Среднее потребление принтера при печати, в ваттах. Оно входит в стоимость энергии.", "tip_preco_kg": "Сколько вы заплатили за килограмм филамента. При нарезке берётся из профиля Orca.", "tip_gramas": "Вес нарезанной детали в граммах. Берётся из считывания нарезки.", "tip_tempo": "Сколько времени печатается деталь. Берётся из считывания нарезки.", "tip_energia": "Цена 1 кВт·ч в вашем счёте за электричество. Чтобы найти её: возьмите общую сумму счёта, вычтите постоянные платежи и разделите на кВт·ч, использованные за месяц.", "tip_desgaste": "Почасовой резерв, чтобы машина окупилась и покрывала обслуживание. Простой расчёт: цена принтера ÷ часы, которые он прослужит. Например: 200 000 ₽ ÷ 5 000 ч = 40 ₽/ч.", "tip_preparo": "Время, которое вы тратите на подготовку и отделку детали.", "tip_mao_obra": "Сколько стоит час вашей работы. Считается только подготовка и отделка, а не время, когда принтер работает сам.", "tip_embalagem": "Всё, что связано с упаковкой детали: коробочка, пузырчатая плёнка, пакетик, этикетка. Сложите и впишите сумму сюда. Общая сумма для всего стола/партии, а не за одну деталь. Если размножите детали, измените её под новое количество.", "tip_materiais": "То, что идёт вместе с деталью: кольцо для ключей, цепочка, магнит, винт, краска, клей, наждачная бумага. Общая сумма для всего стола/партии, а не за одну деталь. Например, 10 деталей по 1 винту = стоимость 10 винтов.", "tip_falhas": "Процент на покрытие неудачных печатей, которые нужно переделывать.", "tip_taxas": "Комиссия, взимаемая при продаже (площадка, карта и т. д.). Уже включена в рекомендуемую цену.", "tip_lucro": "Процент прибыли от себестоимости. По умолчанию 50%; настройте под свой рынок.", "tip_nome_peca": "Название для сохранения этого расчёта в «Сохранённых деталях». Берётся из имени файла проекта; если его нет — из названия объекта на пластине.", "aba_calculadora": "Калькулятор", "aba_ajustes": "Настройки", "lbl_valor_impressora": "Цена принтера ({s})", "dica_valor_impressora": "Сколько вы за него заплатили. При изменении почасовой износ настраивается сам.", "lbl_vida_util": "Срок службы принтера (часы)", "tip_valor_impressora": "Сколько стоил ваш принтер. Вместе со сроком службы рассчитывает почасовой износ: цена ÷ часы. Начальная подсказка: 200 000.", "tip_vida_util": "Сколько часов печати должен выдержать принтер (по умолчанию: 5 000 ч). Вместе с его ценой рассчитывает почасовой износ. Потом износ всё равно можно настроить вручную.", "g_filamento": "Филамент", "g_energia": "Энергия", "g_desgaste": "Износ", "g_mao_obra": "Работа", "g_falhas": "Брак", "g_embalagem": "Упаковка", "g_materiais": "Материалы"};
TEXTOS["uk"] = {"sub": "Реальна собівартість і ціна продажу деталі. Під час нарізання грами, час і ціна філаменту зчитуються автоматично. Зберігайте розрахунок кожної деталі та завантажуйте його, коли захочете, — під час відкриття проєкту калькулятор розпізнає деталь і запропонує збережений розрахунок.", "publico_br": "Створено для користувачів із Бразилії — португальською, у реалах і з місцевими цінами на електроенергію. Працює для всіх, 23 мовами.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "Зчитати останнє нарізання", "resultado": "Результат", "configuracoes": "Налаштування", "da_conta": "у розрахунку", "r_filamento_lbl": "Філамент", "r_energia_lbl": "Енергія", "r_desgaste_lbl": "Знос принтера", "r_mao_obra_lbl": "Робота", "r_falhas_lbl": "Запас на брак", "r_embalagem_lbl": "Пакування", "r_materiais_lbl": "Додаткові матеріали", "r_taxas_lbl": "Комісії, включені в ціну", "custo_total": "Повна собівартість деталі", "preco_sugerido": "Рекомендована ціна продажу", "lbl_idioma": "Мова", "lbl_moeda": "Валюта", "dica_moeda": "Зміна мови змінює й валюту. Змінюється лише символ, значення не перераховуються.", "lbl_impressora": "Принтер", "outra": "Інший (вручну)", "dica_impressora": "Орієнтовна середня потужність під час друку PLA — можна змінити в полі поруч.", "lbl_potencia": "Середня потужність принтера (Вт)", "dica_potencia": "Заповнюється за вибраним принтером; все одно можна редагувати.", "lbl_preco_kg": "Ціна філаменту ({s}/кг)", "lbl_gramas": "Вага деталі (г)", "lbl_tempo": "Час друку (години та хвилини)", "lbl_energia": "Ціна енергії ({s}/кВт·год)", "lbl_desgaste": "Знос принтера ({s}/год)", "lbl_preparo": "Підготовка та оздоблення (хвилини)", "lbl_mao_obra": "Робота ({s}/год)", "lbl_embalagem": "Пакування ({s})", "dica_embalagem": "Коробка, пакетик, етикетка — те, що ви витрачаєте на пакування деталі.", "lbl_materiais": "Додаткові матеріали ({s})", "dica_materiais": "Додаткові матеріали: кільце для ключів, магніт, гвинт, фарба...", "dica_lote_mesa": "Значення для всього столу: якщо розмножите деталі, змініть пакування та додаткові матеріали під нову кількість.", "lbl_falhas": "Запас на брак (%)", "lbl_taxas": "Комісії за продаж/оплату (%)", "lbl_lucro": "Прибуток від собівартості (%)", "nota": "Як рахується: собівартість = філамент + енергія + знос + робота, плюс запас на брак, пакування та додаткові матеріали. Рекомендована ціна додає прибуток до собівартості й уже включає комісії, щоб після сплати комісії за продаж прибуток залишився у вас.", "lendo": "Зчитую останнє нарізання...", "sem_fatiamento": "Не вдалося зчитати останнє нарізання — введіть грами й час вручну.", "pecas_salvas": "Збережені деталі", "lbl_nome_peca": "Назва деталі", "ph_nome_peca": "Назва вашої деталі", "btn_salvar_peca": "Зберегти деталь", "dica_pecas": "Зберігає весь розрахунок під назвою деталі. Збереження з наявною назвою оновлює цю деталь.", "sem_pecas": "Збережених деталей ще немає. Складіть розрахунок і натисніть «Зберегти деталь».", "btn_carregar": "Завантажити", "btn_excluir": "Видалити", "btn_confirmar": "Підтвердити видалення?", "custo_curto": "Собівартість", "preco_curto": "Ціна", "aviso_salva": "Деталь збережено.", "aviso_atualizada": "Деталь оновлено.", "aviso_excluida": "Деталь видалено.", "aviso_carregada": "Деталь завантажено — її розрахунок тут, у вкладці «Калькулятор».", "aviso_limite": "Досягнуто межі у 200 збережених деталей. Видаліть деталь, щоб зберегти іншу.", "aviso_sem_nome": "Дайте деталі назву перед збереженням.", "aviso_idioma_reabrir": "Мову змінено. Закрийте й знову відкрийте Orca, щоб назва вкладки оновилася.", "btn_fechar": "Закрити", "aviso_peca_reconhecida": "Збережену деталь знайдено: {nome}. Завантажити її розрахунок?", "btn_agora_nao": "Не зараз", "lbl_tema": "Тема", "tema_auto": "Автоматична (як в Orca)", "tema_claro": "Світла", "tema_escuro": "Темна", "grafico_titulo": "Структура собівартості", "grafico_sem_dados": "Значень ще немає.", "grafico_rosca": "Кругова", "grafico_colunas": "Стовпчики", "grafico_area": "Область", "tip_idioma": "Мова калькулятора. Зміна мови змінює й валюту.", "tip_moeda": "Валюта значень. Змінюється лише символ, значення не перераховуються.", "tip_tema": "Тема вкладки: автоматична слідує за Orca, або примусово світла/темна.", "tip_impressora": "Виберіть принтер, щоб заповнити його середню потужність.", "tip_potencia": "Середнє споживання принтера під час друку, у ватах. Воно входить у вартість енергії.", "tip_preco_kg": "Скільки ви заплатили за кілограм філаменту. Під час нарізання береться з профілю Orca.", "tip_gramas": "Вага нарізаної деталі в грамах. Береться зі зчитування нарізання.", "tip_tempo": "Скільки часу друкується деталь. Береться зі зчитування нарізання.", "tip_energia": "Ціна 1 кВт·год у вашому рахунку за електроенергію. Щоб знайти її: візьміть загальну суму рахунку, відніміть постійні платежі й поділіть на кВт·год, використані за місяць.", "tip_desgaste": "Погодинний резерв, щоб машина окупилася й покривала обслуговування. Простий розрахунок: ціна принтера ÷ години, які він прослужить. Наприклад: 80 000 ₴ ÷ 5 000 год = 16 ₴/год.", "tip_preparo": "Час, який ви витрачаєте на підготовку та оздоблення деталі.", "tip_mao_obra": "Скільки коштує година вашої роботи. Рахується лише підготовка та оздоблення, а не час, коли принтер працює сам.", "tip_embalagem": "Усе, що пов'язано з пакуванням деталі: коробочка, бульбашкова плівка, пакетик, етикетка. Додайте й впишіть суму сюди. Загальна сума для всього столу/партії, а не за одну деталь. Якщо розмножите деталі, змініть її під нову кількість.", "tip_materiais": "Те, що йде разом із деталлю: кільце для ключів, ланцюжок, магніт, гвинт, фарба, клей, наждачний папір. Загальна сума для всього столу/партії, а не за одну деталь. Наприклад, 10 деталей по 1 гвинту = вартість 10 гвинтів.", "tip_falhas": "Відсоток на покриття невдалих друків, які потрібно переробляти.", "tip_taxas": "Комісія, що стягується під час продажу (майданчик, картка тощо). Уже включена в рекомендовану ціну.", "tip_lucro": "Відсоток прибутку від собівартості. За замовчуванням 50%; налаштуйте під свій ринок.", "tip_nome_peca": "Назва для збереження цього розрахунку в «Збережених деталях». Береться з назви файлу проєкту; якщо її немає — з назви об'єкта на пластині.", "aba_calculadora": "Калькулятор", "aba_ajustes": "Налаштування", "lbl_valor_impressora": "Ціна принтера ({s})", "dica_valor_impressora": "Скільки ви за нього заплатили. Під час зміни погодинний знос налаштовується сам.", "lbl_vida_util": "Термін служби принтера (години)", "tip_valor_impressora": "Скільки коштував ваш принтер. Разом із терміном служби розраховує погодинний знос: ціна ÷ години. Початкова підказка: 80 000.", "tip_vida_util": "Скільки годин друку має витримати принтер (за замовчуванням: 5 000 год). Разом із його ціною розраховує погодинний знос. Потім знос усе одно можна налаштувати вручну.", "g_filamento": "Філамент", "g_energia": "Енергія", "g_desgaste": "Знос", "g_mao_obra": "Робота", "g_falhas": "Брак", "g_embalagem": "Пакування", "g_materiais": "Матеріали"};
TEXTOS["zh-TW"] = {"sub": "零件的實際成本與售價。切片時會自動讀取克數、時間和線材價格。儲存每個零件的計算，隨時可再載入——開啟專案時，它會辨認零件並提供已儲存的計算。", "publico_br": "為巴西使用者設計——使用葡萄牙語、巴西雷亞爾和當地電價。適用於所有人，提供 23 種語言。", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "讀取上次切片", "resultado": "結果", "configuracoes": "設定", "da_conta": "計算明細", "r_filamento_lbl": "線材", "r_energia_lbl": "電費", "r_desgaste_lbl": "印表機耗損", "r_mao_obra_lbl": "人工", "r_falhas_lbl": "失敗預留", "r_embalagem_lbl": "包裝", "r_materiais_lbl": "額外材料", "r_taxas_lbl": "售價中包含的費用", "custo_total": "零件總成本", "preco_sugerido": "建議售價", "lbl_idioma": "語言", "lbl_moeda": "貨幣", "dica_moeda": "切換語言時，貨幣也會跟著切換。只更換符號，不換算金額。", "lbl_impressora": "印表機", "outra": "其他（手動）", "dica_impressora": "列印 PLA 時的預估平均功率——可在旁邊欄位調整。", "lbl_potencia": "印表機平均功率 (W)", "dica_potencia": "依所選印表機自動填入；仍可編輯。", "lbl_preco_kg": "線材價格 ({s}/kg)", "lbl_gramas": "零件重量 (g)", "lbl_tempo": "列印時間（小時和分鐘）", "lbl_energia": "電價 ({s}/kWh)", "lbl_desgaste": "印表機耗損 ({s}/h)", "lbl_preparo": "準備與後處理（分鐘）", "lbl_mao_obra": "人工 ({s}/h)", "lbl_embalagem": "包裝 ({s})", "dica_embalagem": "盒子、袋子、標籤——包裝零件的花費。", "lbl_materiais": "額外材料 ({s})", "dica_materiais": "額外材料：鑰匙圈、磁鐵、螺絲、油漆……", "dica_lote_mesa": "金額以整個列印平台計算：如果複製零件，請依新數量調整包裝和額外材料。", "lbl_falhas": "失敗預留 (%)", "lbl_taxas": "銷售／付款費用 (%)", "lbl_lucro": "成本利潤率 (%)", "nota": "計算方式：成本 = 線材 + 電費 + 耗損 + 人工，再加上失敗預留、包裝和額外材料。建議售價會在成本上加上利潤，並已包含費用，讓你支付銷售費用後仍能保留利潤。", "lendo": "正在讀取上次切片……", "sem_fatiamento": "無法讀取上次切片——請手動輸入克數和時間。", "pecas_salvas": "已儲存零件", "lbl_nome_peca": "零件名稱", "ph_nome_peca": "你的零件名稱", "btn_salvar_peca": "儲存零件", "dica_pecas": "以零件名稱儲存完整計算。用已存在的名稱儲存會更新該零件。", "sem_pecas": "尚無已儲存零件。設定好計算後，點擊「儲存零件」。", "btn_carregar": "載入", "btn_excluir": "刪除", "btn_confirmar": "確認刪除？", "custo_curto": "成本", "preco_curto": "價格", "aviso_salva": "零件已儲存。", "aviso_atualizada": "零件已更新。", "aviso_excluida": "零件已刪除。", "aviso_carregada": "零件已載入——它的計算已在「計算器」分頁中。", "aviso_limite": "已達 200 個已儲存零件上限。請刪除一個零件才能再儲存。", "aviso_sem_nome": "儲存前請先為零件命名。", "aviso_idioma_reabrir": "語言已變更。請關閉並重新開啟 Orca，讓分頁名稱跟著更新。", "btn_fechar": "關閉", "aviso_peca_reconhecida": "找到已儲存零件：{nome}。要載入它的計算嗎？", "btn_agora_nao": "現在不要", "lbl_tema": "主題", "tema_auto": "自動（跟隨 Orca）", "tema_claro": "淺色", "tema_escuro": "深色", "grafico_titulo": "成本明細", "grafico_sem_dados": "尚無數值。", "grafico_rosca": "圓餅圖", "grafico_colunas": "長條圖", "grafico_area": "面積圖", "tip_idioma": "計算器語言。切換時貨幣也會跟著切換。", "tip_moeda": "金額的貨幣。只更換符號，不換算金額。", "tip_tema": "分頁主題：自動跟隨 Orca，或強制淺色／深色。", "tip_impressora": "選擇印表機以填入它的平均功率。", "tip_potencia": "列印時的平均耗電量（瓦特）。這會納入電費計算。", "tip_preco_kg": "你購買每公斤線材的價格。切片時會取自 Orca 設定檔。", "tip_gramas": "切片後零件的重量（克）。來自切片讀取結果。", "tip_tempo": "零件列印所需的時間。來自切片讀取結果。", "tip_energia": "電費帳單上 1 kWh 的價格。計算方法：用帳單總額扣除公共照明費，再除以當月用電 kWh 數。", "tip_desgaste": "每小時預留金額，讓機器回本並支付維護費用。簡單計算：印表機價格 ÷ 可用小時數。例如：NT$60,000 ÷ 5,000 小時 = NT$12/小時。", "tip_preparo": "你準備和後處理零件所花的時間。", "tip_mao_obra": "你每小時工作的價值。只計算準備與後處理，不含印表機自行運作的時間。", "tip_embalagem": "包裝零件的一切：盒子、氣泡紙、袋子、標籤。加總後填入此處。 這是整個列印平台／整批的總金額，不是每個零件的金額。如果複製零件，請依新數量調整。", "tip_materiais": "零件附帶的物品：鑰匙圈、鑰匙鏈、磁鐵、螺絲、油漆、膠水、砂紙。 這是整個列印平台／整批的總金額，不是每個零件的金額。例如：10 個零件各用 1 顆螺絲，就填 10 顆螺絲的金額。", "tip_falhas": "用來彌補列印失敗、需要重印的百分比。", "tip_taxas": "銷售時收取的費用（平台、刷卡等）。已包含在建議售價中。", "tip_lucro": "成本上的利潤百分比。預設為 50%；請依你的市場調整。", "tip_nome_peca": "在「已儲存零件」中保存此計算的名稱。取自專案檔案名稱；如果沒有，則取自列印板上的物件名稱。", "aba_calculadora": "計算器", "aba_ajustes": "設定", "lbl_valor_impressora": "印表機價格 ({s})", "dica_valor_impressora": "你購買它的價格。變更時，每小時耗損會自動調整。", "lbl_vida_util": "印表機使用壽命（小時）", "tip_valor_impressora": "你的印表機花了多少錢。配合使用壽命計算每小時耗損：價格 ÷ 小時數。起始建議：NT$60,000。", "tip_vida_util": "印表機預計能列印多少小時（預設：5,000 小時）。配合價格計算每小時耗損。之後仍可手動調整耗損。", "g_filamento": "線材", "g_energia": "電費", "g_desgaste": "耗損", "g_mao_obra": "人工", "g_falhas": "失敗", "g_embalagem": "包裝", "g_materiais": "材料"};
TEXTOS["ar"] = {"sub": "التكلفة الحقيقية وسعر بيع القطعة. عند التقطيع، تُقرأ الغرامات والوقت وسعر الخيط تلقائيًا. احفظ حساب كل قطعة وحمّله مجددًا متى أردت — عند فتح المشروع، يتعرّف على القطعة ويعرض الحساب المحفوظ.", "publico_br": "صُنعت للمستخدمين في البرازيل — بالبرتغالية وبالريال وبأسعار الكهرباء المحلية. تعمل للجميع، بـ 23 لغة.", "rodape_autor": "© {anos} Allan Johnny", "btn_ler": "قراءة آخر تقطيع", "resultado": "النتيجة", "configuracoes": "الإعدادات", "da_conta": "للحساب", "r_filamento_lbl": "الخيط", "r_energia_lbl": "الكهرباء", "r_desgaste_lbl": "استهلاك الطابعة", "r_mao_obra_lbl": "العمالة", "r_falhas_lbl": "هامش الفشل", "r_embalagem_lbl": "التغليف", "r_materiais_lbl": "مواد إضافية", "r_taxas_lbl": "الرسوم المشمولة في السعر", "custo_total": "التكلفة الإجمالية للقطعة", "preco_sugerido": "سعر البيع المقترح", "lbl_idioma": "اللغة", "lbl_moeda": "العملة", "dica_moeda": "عند تغيير اللغة تتغير العملة أيضًا. يتغير الرمز فقط، ولا تُحوَّل القيم.", "lbl_impressora": "الطابعة", "outra": "أخرى (يدوي)", "dica_impressora": "متوسط الطاقة التقديري عند طباعة PLA — يمكن تعديله في الحقل المجاور.", "lbl_potencia": "متوسط طاقة الطابعة (W)", "dica_potencia": "تُملأ حسب الطابعة المختارة؛ وتبقى قابلة للتعديل.", "lbl_preco_kg": "سعر الخيط ({s}/kg)", "lbl_gramas": "وزن القطعة (g)", "lbl_tempo": "وقت الطباعة (ساعات ودقائق)", "lbl_energia": "سعر الكهرباء ({s}/kWh)", "lbl_desgaste": "استهلاك الطابعة ({s}/h)", "lbl_preparo": "التحضير والتشطيب (دقائق)", "lbl_mao_obra": "العمالة ({s}/h)", "lbl_embalagem": "التغليف ({s})", "dica_embalagem": "علبة وكيس وملصق — ما تنفقه لتغليف القطعة.", "lbl_materiais": "مواد إضافية ({s})", "dica_materiais": "مواد إضافية: حلقة مفاتيح ومغناطيس وبرغي وطلاء...", "dica_lote_mesa": "القيم للوحة كاملة: إذا ضاعفت القطع، عدّل التغليف والمواد الإضافية حسب الكمية الجديدة.", "lbl_falhas": "هامش الفشل (%)", "lbl_taxas": "رسوم البيع/الدفع (%)", "lbl_lucro": "الربح على التكلفة (%)", "nota": "طريقة الحساب: التكلفة = الخيط + الكهرباء + الاستهلاك + العمالة، مضافًا إليها هامش الفشل والتغليف والمواد الإضافية. يضيف السعر المقترح الربح على التكلفة ويشمل الرسوم مسبقًا، لتحتفظ بالربح بعد دفع رسوم البيع.", "lendo": "جارٍ قراءة آخر تقطيع...", "sem_fatiamento": "تعذّرت قراءة آخر تقطيع — أدخل الغرامات والوقت يدويًا.", "pecas_salvas": "القطع المحفوظة", "lbl_nome_peca": "اسم القطعة", "ph_nome_peca": "اسم قطعتك", "btn_salvar_peca": "حفظ القطعة", "dica_pecas": "يحفظ الحساب الكامل باسم القطعة. الحفظ باسم موجود يحدّث تلك القطعة.", "sem_pecas": "لا توجد قطع محفوظة بعد. جهّز الحساب وانقر على حفظ القطعة.", "btn_carregar": "تحميل", "btn_excluir": "حذف", "btn_confirmar": "تأكيد الحذف؟", "custo_curto": "التكلفة", "preco_curto": "السعر", "aviso_salva": "حُفظت القطعة.", "aviso_atualizada": "حُدّثت القطعة.", "aviso_excluida": "حُذفت القطعة.", "aviso_carregada": "حُمّلت القطعة — حسابها موجود هنا في تبويب الحاسبة.", "aviso_limite": "تم بلوغ حد 200 قطعة محفوظة. احذف قطعة لحفظ أخرى.", "aviso_sem_nome": "أعطِ القطعة اسمًا قبل الحفظ.", "aviso_idioma_reabrir": "تغيّرت اللغة. أغلق Orca وأعد فتحه ليتغير اسم التبويب.", "btn_fechar": "إغلاق", "aviso_peca_reconhecida": "تم العثور على قطعة محفوظة: {nome}. تحميل حسابها؟", "btn_agora_nao": "ليس الآن", "lbl_tema": "السمة", "tema_auto": "تلقائي (يتبع Orca)", "tema_claro": "فاتح", "tema_escuro": "داكن", "grafico_titulo": "توزيع التكلفة", "grafico_sem_dados": "لا توجد قيم بعد.", "grafico_rosca": "دائري", "grafico_colunas": "أعمدة", "grafico_area": "مساحة", "tip_idioma": "لغة الحاسبة. عند تغييرها تتغير العملة أيضًا.", "tip_moeda": "عملة القيم. يتغير الرمز فقط، ولا تُحوَّل القيم.", "tip_tema": "سمة التبويب: التلقائي يتبع Orca، أو فرض الفاتح/الداكن.", "tip_impressora": "اختر الطابعة لملء متوسط طاقتها.", "tip_potencia": "متوسط استهلاك الطابعة للطاقة أثناء الطباعة بالواط. يدخل في تكلفة الكهرباء.", "tip_preco_kg": "ما دفعته مقابل كيلو الخيط. عند التقطيع يأتي من ملف Orca.", "tip_gramas": "وزن القطعة بعد التقطيع بالغرام. يأتي من قراءة التقطيع.", "tip_tempo": "المدة التي تستغرقها القطعة في الطباعة. تأتي من قراءة التقطيع.", "tip_energia": "سعر 1 kWh في فاتورة الكهرباء. لمعرفته: خذ إجمالي الفاتورة، واطرح رسوم الإضاءة العامة، واقسم على kWh المستهلكة في الشهر.", "tip_desgaste": "احتياطي كل ساعة لتعويض ثمن الجهاز وتغطية الصيانة. حساب بسيط: سعر الطابعة ÷ ساعات عمرها. مثال: 7,500 ر.س ÷ 5,000 ساعة = 1.50 ر.س/ساعة.", "tip_preparo": "الوقت الذي تقضيه في تحضير القطعة وتشطيبها.", "tip_mao_obra": "قيمة ساعة عملك. يُحسب التحضير والتشطيب فقط، لا وقت عمل الطابعة وحدها.", "tip_embalagem": "كل ما يلزم لتغليف القطعة: علبة وبلاستيك فقاعي وكيس وملصق. اجمعه وضع القيمة هنا. القيمة الإجمالية للوحة/الدفعة كاملة، وليست لكل قطعة. إذا ضاعفت القطع، عدّلها حسب الكمية الجديدة.", "tip_materiais": "ما يُرفق مع القطعة: حلقة مفاتيح وسلسلة مفاتيح ومغناطيس وبرغي وطلاء وغراء وورق صنفرة. القيمة الإجمالية للوحة/الدفعة كاملة، وليست لكل قطعة. مثال: 10 قطع، في كل واحدة برغي واحد = تكلفة 10 براغي.", "tip_falhas": "نسبة لتغطية الطبعات التي تفشل وتحتاج إلى إعادة.", "tip_taxas": "الرسوم المفروضة على البيع (منصة وبطاقة وغيرها). مشمولة مسبقًا في السعر المقترح.", "tip_lucro": "نسبة الربح على التكلفة. الافتراضي 50%؛ عدّلها حسب سوقك.", "tip_nome_peca": "اسم لحفظ هذا الحساب في القطع المحفوظة. يأتي من اسم ملف المشروع؛ وإن لم يوجد، فمن اسم العنصر على اللوحة.", "aba_calculadora": "الحاسبة", "aba_ajustes": "الإعدادات", "lbl_valor_impressora": "سعر الطابعة ({s})", "dica_valor_impressora": "ما دفعته مقابلها. عند تغييره يتعدل الاستهلاك بالساعة تلقائيًا.", "lbl_vida_util": "العمر الافتراضي للطابعة (ساعات)", "tip_valor_impressora": "كم كلّفتك الطابعة. مع عمرها الافتراضي يحسب الاستهلاك بالساعة: السعر ÷ الساعات. الاقتراح الأولي: 7,500 ر.س.", "tip_vida_util": "عدد ساعات الطباعة التي يُفترض أن تتحملها الطابعة (الافتراضي: 5,000 ساعة). مع سعرها يحسب الاستهلاك بالساعة. يمكنك بعد ذلك تعديل الاستهلاك يدويًا.", "g_filamento": "الخيط", "g_energia": "الكهرباء", "g_desgaste": "الاستهلاك", "g_mao_obra": "العمالة", "g_falhas": "الفشل", "g_embalagem": "التغليف", "g_materiais": "المواد"};
// Backup das peças salvas (exportar/importar JSON).
Object.assign(TEXTOS["pt"], {"btn_exportar_pecas": "Exportar peças", "btn_importar_pecas": "Importar peças", "dica_backup": "Backup das peças salvas e das configurações em um arquivo JSON, para guardar ou levar para outra instalação. Importar mescla sem apagar: nome repetido atualiza a peça.", "aviso_exportada": "Backup exportado.", "aviso_importadas": "Peças importadas — novas: {novas} · atualizadas: {atualizadas}.", "aviso_importacao_invalida": "Arquivo de backup inválido. Nada foi alterado."});
Object.assign(TEXTOS["en"], {"btn_exportar_pecas": "Export parts", "btn_importar_pecas": "Import parts", "dica_backup": "Backup of your saved parts and settings in a JSON file, to keep or move to another install. Importing merges without deleting: a repeated name updates that part.", "aviso_exportada": "Backup exported.", "aviso_importadas": "Parts imported — new: {novas} · updated: {atualizadas}.", "aviso_importacao_invalida": "Invalid backup file. Nothing was changed."});
Object.assign(TEXTOS["es"], {"btn_exportar_pecas": "Exportar piezas", "btn_importar_pecas": "Importar piezas", "dica_backup": "Copia de seguridad de las piezas guardadas y los ajustes en un archivo JSON, para guardarla o llevarla a otra instalación. Importar combina sin borrar: un nombre repetido actualiza esa pieza.", "aviso_exportada": "Copia exportada.", "aviso_importadas": "Piezas importadas — nuevas: {novas} · actualizadas: {atualizadas}.", "aviso_importacao_invalida": "Archivo de copia no válido. No se cambió nada."});
Object.assign(TEXTOS["pt-PT"], {"btn_exportar_pecas": "Exportar peças", "btn_importar_pecas": "Importar peças", "dica_backup": "Cópia de segurança das peças guardadas e das definições num ficheiro JSON, para guardar ou levar para outra instalação. Importar junta sem apagar: nome repetido atualiza a peça.", "aviso_exportada": "Cópia exportada.", "aviso_importadas": "Peças importadas — novas: {novas} · atualizadas: {atualizadas}.", "aviso_importacao_invalida": "Ficheiro de cópia inválido. Nada foi alterado."});
Object.assign(TEXTOS["fr"], {"btn_exportar_pecas": "Exporter les pièces", "btn_importar_pecas": "Importer les pièces", "dica_backup": "Sauvegarde des pièces enregistrées et des réglages dans un fichier JSON, à conserver ou à transférer vers une autre installation. L'import fusionne sans rien effacer : un nom répété met à jour la pièce.", "aviso_exportada": "Sauvegarde exportée.", "aviso_importadas": "Pièces importées — nouvelles : {novas} · mises à jour : {atualizadas}.", "aviso_importacao_invalida": "Fichier de sauvegarde invalide. Rien n'a été modifié."});
Object.assign(TEXTOS["de"], {"btn_exportar_pecas": "Teile exportieren", "btn_importar_pecas": "Teile importieren", "dica_backup": "Sicherung der gespeicherten Teile und Einstellungen als JSON-Datei, zum Aufbewahren oder für eine andere Installation. Der Import führt zusammen, ohne zu löschen: ein wiederholter Name aktualisiert das Teil.", "aviso_exportada": "Sicherung exportiert.", "aviso_importadas": "Teile importiert — neu: {novas} · aktualisiert: {atualizadas}.", "aviso_importacao_invalida": "Ungültige Sicherungsdatei. Es wurde nichts geändert."});
Object.assign(TEXTOS["it"], {"btn_exportar_pecas": "Esporta pezzi", "btn_importar_pecas": "Importa pezzi", "dica_backup": "Backup dei pezzi salvati e delle impostazioni in un file JSON, da conservare o portare in un'altra installazione. L'importazione unisce senza cancellare: un nome ripetuto aggiorna quel pezzo.", "aviso_exportada": "Backup esportato.", "aviso_importadas": "Pezzi importati — nuovi: {novas} · aggiornati: {atualizadas}.", "aviso_importacao_invalida": "File di backup non valido. Non è stato modificato nulla."});
Object.assign(TEXTOS["ja"], {"btn_exportar_pecas": "部品を書き出す", "btn_importar_pecas": "部品を読み込む", "dica_backup": "保存した部品と設定をJSONファイルにバックアップします。保管や別の環境への移行に使えます。読み込みは削除せずに統合し、同じ名前の部品は更新されます。", "aviso_exportada": "バックアップを書き出しました。", "aviso_importadas": "部品を読み込みました — 新規: {novas} · 更新: {atualizadas}。", "aviso_importacao_invalida": "バックアップファイルが無効です。何も変更されていません。"});
Object.assign(TEXTOS["zh"], {"btn_exportar_pecas": "导出零件", "btn_importar_pecas": "导入零件", "dica_backup": "将已保存的零件和设置备份为 JSON 文件，可保存或迁移到其他安装。导入会合并而不删除：重名零件会被更新。", "aviso_exportada": "备份已导出。", "aviso_importadas": "零件已导入 — 新增：{novas} · 更新：{atualizadas}。", "aviso_importacao_invalida": "备份文件无效，未做任何更改。"});
Object.assign(TEXTOS["sv"], {"btn_exportar_pecas": "Exportera delar", "btn_importar_pecas": "Importera delar", "dica_backup": "Säkerhetskopia av sparade delar och inställningar i en JSON-fil, att spara eller flytta till en annan installation. Import slår ihop utan att radera: ett upprepat namn uppdaterar delen.", "aviso_exportada": "Säkerhetskopian exporterades.", "aviso_importadas": "Delar importerade — nya: {novas} · uppdaterade: {atualizadas}.", "aviso_importacao_invalida": "Ogiltig säkerhetskopia. Inget ändrades."});
Object.assign(TEXTOS["tr"], {"btn_exportar_pecas": "Parçaları dışa aktar", "btn_importar_pecas": "Parçaları içe aktar", "dica_backup": "Kaydedilen parçaların ve ayarların JSON dosyası olarak yedeği; saklamak veya başka bir kuruluma taşımak için. İçe aktarma silmeden birleştirir: yinelenen ad o parçayı günceller.", "aviso_exportada": "Yedek dışa aktarıldı.", "aviso_importadas": "Parçalar içe aktarıldı — yeni: {novas} · güncellenen: {atualizadas}.", "aviso_importacao_invalida": "Geçersiz yedek dosyası. Hiçbir şey değişmedi."});
Object.assign(TEXTOS["vi"], {"btn_exportar_pecas": "Xuất chi tiết", "btn_importar_pecas": "Nhập chi tiết", "dica_backup": "Sao lưu các chi tiết đã lưu và cài đặt vào tệp JSON để giữ hoặc chuyển sang bản cài khác. Nhập sẽ hợp nhất mà không xóa: tên trùng sẽ cập nhật chi tiết đó.", "aviso_exportada": "Đã xuất bản sao lưu.", "aviso_importadas": "Đã nhập chi tiết — mới: {novas} · đã cập nhật: {atualizadas}.", "aviso_importacao_invalida": "Tệp sao lưu không hợp lệ. Không có gì thay đổi."});
Object.assign(TEXTOS["ca"], {"btn_exportar_pecas": "Exporta peces", "btn_importar_pecas": "Importa peces", "dica_backup": "Còpia de seguretat de les peces desades i els ajustos en un fitxer JSON, per guardar-la o portar-la a una altra instal·lació. Importar fusiona sense esborrar: un nom repetit actualitza la peça.", "aviso_exportada": "Còpia exportada.", "aviso_importadas": "Peces importades — noves: {novas} · actualitzades: {atualizadas}.", "aviso_importacao_invalida": "Fitxer de còpia no vàlid. No s'ha canviat res."});
Object.assign(TEXTOS["cs"], {"btn_exportar_pecas": "Exportovat díly", "btn_importar_pecas": "Importovat díly", "dica_backup": "Záloha uložených dílů a nastavení do souboru JSON k uchování nebo přenosu do jiné instalace. Import slučuje bez mazání: opakovaný název díl aktualizuje.", "aviso_exportada": "Záloha exportována.", "aviso_importadas": "Díly importovány — nové: {novas} · aktualizované: {atualizadas}.", "aviso_importacao_invalida": "Neplatný soubor zálohy. Nic se nezměnilo."});
Object.assign(TEXTOS["hu"], {"btn_exportar_pecas": "Alkatrészek exportálása", "btn_importar_pecas": "Alkatrészek importálása", "dica_backup": "A mentett alkatrészek és beállítások biztonsági mentése JSON-fájlba, megőrzéshez vagy másik telepítésre. Az importálás törlés nélkül egyesít: az ismétlődő név frissíti az alkatrészt.", "aviso_exportada": "Biztonsági mentés exportálva.", "aviso_importadas": "Alkatrészek importálva — új: {novas} · frissített: {atualizadas}.", "aviso_importacao_invalida": "Érvénytelen biztonsági mentés. Semmi sem változott."});
Object.assign(TEXTOS["ko"], {"btn_exportar_pecas": "부품 내보내기", "btn_importar_pecas": "부품 가져오기", "dica_backup": "저장한 부품과 설정을 JSON 파일로 백업합니다. 보관하거나 다른 설치로 옮길 수 있습니다. 가져오기는 삭제 없이 병합하며, 이름이 같으면 그 부품을 업데이트합니다.", "aviso_exportada": "백업을 내보냈습니다.", "aviso_importadas": "부품을 가져왔습니다 — 새 부품: {novas} · 업데이트: {atualizadas}.", "aviso_importacao_invalida": "잘못된 백업 파일입니다. 아무것도 변경되지 않았습니다."});
Object.assign(TEXTOS["lt"], {"btn_exportar_pecas": "Eksportuoti dalis", "btn_importar_pecas": "Importuoti dalis", "dica_backup": "Išsaugotų dalių ir nustatymų atsarginė kopija JSON faile, saugoti arba perkelti į kitą diegimą. Importavimas sujungia netrindamas: pasikartojantis pavadinimas atnaujina dalį.", "aviso_exportada": "Atsarginė kopija eksportuota.", "aviso_importadas": "Dalys importuotos — naujos: {novas} · atnaujintos: {atualizadas}.", "aviso_importacao_invalida": "Netinkamas atsarginės kopijos failas. Nieko nepakeista."});
Object.assign(TEXTOS["nl"], {"btn_exportar_pecas": "Onderdelen exporteren", "btn_importar_pecas": "Onderdelen importeren", "dica_backup": "Back-up van opgeslagen onderdelen en instellingen in een JSON-bestand, om te bewaren of naar een andere installatie te verplaatsen. Importeren voegt samen zonder te verwijderen: een herhaalde naam werkt dat onderdeel bij.", "aviso_exportada": "Back-up geëxporteerd.", "aviso_importadas": "Onderdelen geïmporteerd — nieuw: {novas} · bijgewerkt: {atualizadas}.", "aviso_importacao_invalida": "Ongeldig back-upbestand. Er is niets gewijzigd."});
Object.assign(TEXTOS["pl"], {"btn_exportar_pecas": "Eksportuj elementy", "btn_importar_pecas": "Importuj elementy", "dica_backup": "Kopia zapasowa zapisanych elementów i ustawień w pliku JSON, do przechowania lub przeniesienia do innej instalacji. Import łączy bez usuwania: powtórzona nazwa aktualizuje element.", "aviso_exportada": "Kopia wyeksportowana.", "aviso_importadas": "Elementy zaimportowane — nowe: {novas} · zaktualizowane: {atualizadas}.", "aviso_importacao_invalida": "Nieprawidłowy plik kopii. Nic nie zmieniono."});
Object.assign(TEXTOS["ru"], {"btn_exportar_pecas": "Экспорт деталей", "btn_importar_pecas": "Импорт деталей", "dica_backup": "Резервная копия сохранённых деталей и настроек в файле JSON — хранить или перенести в другую установку. Импорт объединяет без удаления: повторяющееся имя обновляет деталь.", "aviso_exportada": "Резервная копия экспортирована.", "aviso_importadas": "Детали импортированы — новые: {novas} · обновлённые: {atualizadas}.", "aviso_importacao_invalida": "Недопустимый файл резервной копии. Ничего не изменено."});
Object.assign(TEXTOS["uk"], {"btn_exportar_pecas": "Експорт деталей", "btn_importar_pecas": "Імпорт деталей", "dica_backup": "Резервна копія збережених деталей і налаштувань у файлі JSON — зберігати або перенести в іншу установку. Імпорт об'єднує без видалення: повторна назва оновлює деталь.", "aviso_exportada": "Резервну копію експортовано.", "aviso_importadas": "Деталі імпортовано — нові: {novas} · оновлені: {atualizadas}.", "aviso_importacao_invalida": "Недійсний файл резервної копії. Нічого не змінено."});
Object.assign(TEXTOS["zh-TW"], {"btn_exportar_pecas": "匯出零件", "btn_importar_pecas": "匯入零件", "dica_backup": "將已儲存的零件和設定備份為 JSON 檔案，可保存或移至其他安裝。匯入會合併而不刪除：重名零件會被更新。", "aviso_exportada": "備份已匯出。", "aviso_importadas": "零件已匯入 — 新增：{novas} · 更新：{atualizadas}。", "aviso_importacao_invalida": "備份檔案無效，未做任何變更。"});
Object.assign(TEXTOS["ar"], {"btn_exportar_pecas": "تصدير القطع", "btn_importar_pecas": "استيراد القطع", "dica_backup": "نسخة احتياطية من القطع المحفوظة والإعدادات في ملف JSON، للحفظ أو النقل إلى تثبيت آخر. الاستيراد يدمج دون حذف: الاسم المكرر يحدّث تلك القطعة.", "aviso_exportada": "تم تصدير النسخة الاحتياطية.", "aviso_importadas": "تم استيراد القطع — جديدة: {novas} · محدّثة: {atualizadas}.", "aviso_importacao_invalida": "ملف نسخة احتياطية غير صالح. لم يتغير شيء."});
// Notinha de várias mesas somadas ("fatiar tudo").
Object.assign(TEXTOS["pt"], {"mesas_somadas": "{n} mesas somadas"});
Object.assign(TEXTOS["en"], {"mesas_somadas": "{n} plates added together"});
Object.assign(TEXTOS["es"], {"mesas_somadas": "{n} placas sumadas"});
Object.assign(TEXTOS["pt-PT"], {"mesas_somadas": "{n} mesas somadas"});
Object.assign(TEXTOS["fr"], {"mesas_somadas": "{n} plateaux additionnés"});
Object.assign(TEXTOS["de"], {"mesas_somadas": "{n} Druckplatten addiert"});
Object.assign(TEXTOS["it"], {"mesas_somadas": "{n} piatti sommati"});
Object.assign(TEXTOS["ja"], {"mesas_somadas": "{n}枚のプレートの合計"});
Object.assign(TEXTOS["zh"], {"mesas_somadas": "{n} 个平台已相加"});
Object.assign(TEXTOS["sv"], {"mesas_somadas": "{n} plattor summerade"});
Object.assign(TEXTOS["tr"], {"mesas_somadas": "{n} tabla toplandı"});
Object.assign(TEXTOS["vi"], {"mesas_somadas": "Đã cộng {n} bàn in"});
Object.assign(TEXTOS["ca"], {"mesas_somadas": "{n} plaques sumades"});
Object.assign(TEXTOS["cs"], {"mesas_somadas": "{n} desek sečteno"});
Object.assign(TEXTOS["hu"], {"mesas_somadas": "{n} tálca összeadva"});
Object.assign(TEXTOS["ko"], {"mesas_somadas": "플레이트 {n}개 합산됨"});
Object.assign(TEXTOS["lt"], {"mesas_somadas": "Susumuotos {n} plokštės"});
Object.assign(TEXTOS["nl"], {"mesas_somadas": "{n} platen opgeteld"});
Object.assign(TEXTOS["pl"], {"mesas_somadas": "Zsumowano {n} płyt"});
Object.assign(TEXTOS["ru"], {"mesas_somadas": "Суммировано пластин: {n}"});
Object.assign(TEXTOS["uk"], {"mesas_somadas": "Підсумовано пластин: {n}"});
Object.assign(TEXTOS["zh-TW"], {"mesas_somadas": "{n} 個平台已相加"});
Object.assign(TEXTOS["ar"], {"mesas_somadas": "تم جمع {n} من اللوحات"});
Object.assign(TEXTOS["pt"], {"r_placas_lbl": "Quantidade de placas"});
Object.assign(TEXTOS["en"], {"r_placas_lbl": "Number of plates"});
Object.assign(TEXTOS["es"], {"r_placas_lbl": "Cantidad de placas"});
Object.assign(TEXTOS["pt-PT"], {"r_placas_lbl": "Quantidade de placas"});
Object.assign(TEXTOS["fr"], {"r_placas_lbl": "Nombre de plateaux"});
Object.assign(TEXTOS["de"], {"r_placas_lbl": "Anzahl der Druckplatten"});
Object.assign(TEXTOS["it"], {"r_placas_lbl": "Numero di piatti"});
Object.assign(TEXTOS["ja"], {"r_placas_lbl": "プレートの枚数"});
Object.assign(TEXTOS["zh"], {"r_placas_lbl": "平台数量"});
Object.assign(TEXTOS["sv"], {"r_placas_lbl": "Antal plattor"});
Object.assign(TEXTOS["tr"], {"r_placas_lbl": "Tabla sayısı"});
Object.assign(TEXTOS["vi"], {"r_placas_lbl": "Số bàn in"});
Object.assign(TEXTOS["ca"], {"r_placas_lbl": "Quantitat de plaques"});
Object.assign(TEXTOS["cs"], {"r_placas_lbl": "Počet desek"});
Object.assign(TEXTOS["hu"], {"r_placas_lbl": "Tálcák száma"});
Object.assign(TEXTOS["ko"], {"r_placas_lbl": "플레이트 개수"});
Object.assign(TEXTOS["lt"], {"r_placas_lbl": "Plokščių skaičius"});
Object.assign(TEXTOS["nl"], {"r_placas_lbl": "Aantal platen"});
Object.assign(TEXTOS["pl"], {"r_placas_lbl": "Liczba płyt"});
Object.assign(TEXTOS["ru"], {"r_placas_lbl": "Количество пластин"});
Object.assign(TEXTOS["uk"], {"r_placas_lbl": "Кількість пластин"});
Object.assign(TEXTOS["zh-TW"], {"r_placas_lbl": "平台數量"});
Object.assign(TEXTOS["ar"], {"r_placas_lbl": "عدد اللوحات"});
// Dropdown de placas: "Placa {n}" (ou "Placa {nome}" com o
// nome da placa no Orca), setinha e a notinha do rateio.
Object.assign(TEXTOS["pt"], {"r_placa_lbl": "Placa {n}", "r_placa_nome_lbl": "Placa {nome}", "r_placas_abrir": "Ver cada placa", "r_placas_fechar": "Fechar a lista de placas", "r_placas_dica": "Valor de cada placa: filamento, energia e desgaste dela, com mão de obra, embalagem e extras rateados igualmente entre as placas."});
Object.assign(TEXTOS["en"], {"r_placa_lbl": "Plate {n}", "r_placa_nome_lbl": "Plate {nome}", "r_placas_abrir": "See each plate", "r_placas_fechar": "Close the plate list", "r_placas_dica": "Value of each plate: its filament, energy and wear, with labor, packaging and extras split equally among the plates."});
Object.assign(TEXTOS["es"], {"r_placa_lbl": "Placa {n}", "r_placa_nome_lbl": "Placa {nome}", "r_placas_abrir": "Ver cada placa", "r_placas_fechar": "Cerrar la lista de placas", "r_placas_dica": "Valor de cada placa: su filamento, energía y desgaste, con mano de obra, embalaje y extras repartidos por igual entre las placas."});
Object.assign(TEXTOS["pt-PT"], {"r_placa_lbl": "Mesa {n}", "r_placa_nome_lbl": "Mesa {nome}", "r_placas_abrir": "Ver cada mesa", "r_placas_fechar": "Fechar a lista de mesas", "r_placas_dica": "Valor de cada mesa: filamento, energia e desgaste dela, com mão de obra, embalagem e extras rateados igualmente entre as mesas."});
Object.assign(TEXTOS["fr"], {"r_placa_lbl": "Plateau {n}", "r_placa_nome_lbl": "Plateau {nome}", "r_placas_abrir": "Voir chaque plateau", "r_placas_fechar": "Fermer la liste des plateaux", "r_placas_dica": "Valeur de chaque plateau : son filament, son énergie et son usure, main-d'œuvre, emballage et extras répartis à parts égales entre les plateaux."});
Object.assign(TEXTOS["de"], {"r_placa_lbl": "Druckplatte {n}", "r_placa_nome_lbl": "Druckplatte {nome}", "r_placas_abrir": "Jede Druckplatte ansehen", "r_placas_fechar": "Liste der Druckplatten schließen", "r_placas_dica": "Wert jeder Druckplatte: ihr Filament, ihre Energie und ihr Verschleiß, Arbeitszeit, Verpackung und Extras gleichmäßig auf die Platten verteilt."});
Object.assign(TEXTOS["it"], {"r_placa_lbl": "Piatto {n}", "r_placa_nome_lbl": "Piatto {nome}", "r_placas_abrir": "Vedi ogni piatto", "r_placas_fechar": "Chiudi l'elenco dei piatti", "r_placas_dica": "Valore di ogni piatto: il suo filamento, energia e usura, con manodopera, imballaggio ed extra divisi in parti uguali tra i piatti."});
Object.assign(TEXTOS["ja"], {"r_placa_lbl": "プレート {n}", "r_placa_nome_lbl": "プレート {nome}", "r_placas_abrir": "各プレートを見る", "r_placas_fechar": "プレート一覧を閉じる", "r_placas_dica": "各プレートの金額：そのフィラメント・電気・消耗に、作業費・梱包・追加費用をプレート数で均等に分けた分を加えたものです。"});
Object.assign(TEXTOS["zh"], {"r_placa_lbl": "平台 {n}", "r_placa_nome_lbl": "平台 {nome}", "r_placas_abrir": "查看每个平台", "r_placas_fechar": "关闭平台列表", "r_placas_dica": "每个平台的金额：该平台的耗材、电费和损耗，加上人工、包装和额外费用在各平台间平均分摊的部分。"});
Object.assign(TEXTOS["sv"], {"r_placa_lbl": "Platta {n}", "r_placa_nome_lbl": "Platta {nome}", "r_placas_abrir": "Se varje platta", "r_placas_fechar": "Stäng listan över plattor", "r_placas_dica": "Värde per platta: dess filament, energi och slitage, med arbete, förpackning och extra fördelade lika mellan plattorna."});
Object.assign(TEXTOS["tr"], {"r_placa_lbl": "Tabla {n}", "r_placa_nome_lbl": "Tabla {nome}", "r_placas_abrir": "Her tablayı gör", "r_placas_fechar": "Tabla listesini kapat", "r_placas_dica": "Her tablanın değeri: kendi filament, enerji ve yıpranması; işçilik, ambalaj ve ekstralar tablalar arasında eşit bölünür."});
Object.assign(TEXTOS["vi"], {"r_placa_lbl": "Bàn in {n}", "r_placa_nome_lbl": "Bàn in {nome}", "r_placas_abrir": "Xem từng bàn in", "r_placas_fechar": "Đóng danh sách bàn in", "r_placas_dica": "Giá trị của mỗi bàn in: nhựa, điện và hao mòn của nó, với nhân công, bao bì và phụ phí chia đều cho các bàn in."});
Object.assign(TEXTOS["ca"], {"r_placa_lbl": "Placa {n}", "r_placa_nome_lbl": "Placa {nome}", "r_placas_abrir": "Veure cada placa", "r_placas_fechar": "Tancar la llista de plaques", "r_placas_dica": "Valor de cada placa: el seu filament, energia i desgast, amb mà d'obra, embalatge i extres repartits a parts iguals entre les plaques."});
Object.assign(TEXTOS["cs"], {"r_placa_lbl": "Deska {n}", "r_placa_nome_lbl": "Deska {nome}", "r_placas_abrir": "Zobrazit každou desku", "r_placas_fechar": "Zavřít seznam desek", "r_placas_dica": "Hodnota každé desky: její filament, energie a opotřebení, práce, balení a příplatky rozdělené rovným dílem mezi desky."});
Object.assign(TEXTOS["hu"], {"r_placa_lbl": "Tálca {n}", "r_placa_nome_lbl": "Tálca {nome}", "r_placas_abrir": "Minden tálca megtekintése", "r_placas_fechar": "Tálcalista bezárása", "r_placas_dica": "Minden tálca értéke: a saját filamentje, energiája és kopása, a munkadíj, csomagolás és extrák egyenlően elosztva a tálcák között."});
Object.assign(TEXTOS["ko"], {"r_placa_lbl": "플레이트 {n}", "r_placa_nome_lbl": "플레이트 {nome}", "r_placas_abrir": "각 플레이트 보기", "r_placas_fechar": "플레이트 목록 닫기", "r_placas_dica": "각 플레이트 금액: 해당 플레이트의 필라멘트·전기·마모 비용에 인건비, 포장, 추가 비용을 플레이트 수로 균등하게 나눈 금액을 더한 값입니다."});
Object.assign(TEXTOS["lt"], {"r_placa_lbl": "Plokštė {n}", "r_placa_nome_lbl": "Plokštė {nome}", "r_placas_abrir": "Peržiūrėti kiekvieną plokštę", "r_placas_fechar": "Uždaryti plokščių sąrašą", "r_placas_dica": "Kiekvienos plokštės vertė: jos siūlas, energija ir nusidėvėjimas, darbas, pakuotė ir priedai padalyti po lygiai tarp plokščių."});
Object.assign(TEXTOS["nl"], {"r_placa_lbl": "Plaat {n}", "r_placa_nome_lbl": "Plaat {nome}", "r_placas_abrir": "Bekijk elke plaat", "r_placas_fechar": "Lijst met platen sluiten", "r_placas_dica": "Waarde van elke plaat: het eigen filament, de energie en slijtage, met arbeid, verpakking en extra's gelijk verdeeld over de platen."});
Object.assign(TEXTOS["pl"], {"r_placa_lbl": "Płyta {n}", "r_placa_nome_lbl": "Płyta {nome}", "r_placas_abrir": "Zobacz każdą płytę", "r_placas_fechar": "Zamknij listę płyt", "r_placas_dica": "Wartość każdej płyty: jej filament, energia i zużycie, a robocizna, opakowanie i dodatki podzielone po równo między płyty."});
Object.assign(TEXTOS["ru"], {"r_placa_lbl": "Пластина {n}", "r_placa_nome_lbl": "Пластина {nome}", "r_placas_abrir": "Посмотреть каждую пластину", "r_placas_fechar": "Закрыть список пластин", "r_placas_dica": "Стоимость каждой пластины: её филамент, энергия и износ, а работа, упаковка и дополнения делятся поровну между пластинами."});
Object.assign(TEXTOS["uk"], {"r_placa_lbl": "Пластина {n}", "r_placa_nome_lbl": "Пластина {nome}", "r_placas_abrir": "Переглянути кожну пластину", "r_placas_fechar": "Закрити список пластин", "r_placas_dica": "Вартість кожної пластини: її філамент, енергія та знос, а робота, пакування й додатки діляться порівну між пластинами."});
Object.assign(TEXTOS["zh-TW"], {"r_placa_lbl": "平台 {n}", "r_placa_nome_lbl": "平台 {nome}", "r_placas_abrir": "查看每個平台", "r_placas_fechar": "關閉平台列表", "r_placas_dica": "每個平台的金額：該平台的耗材、電費和損耗，加上人工、包裝和額外費用在各平台間平均分攤的部分。"});
Object.assign(TEXTOS["ar"], {"r_placa_lbl": "اللوحة {n}", "r_placa_nome_lbl": "اللوحة {nome}", "r_placas_abrir": "عرض كل لوحة", "r_placas_fechar": "إغلاق قائمة اللوحات", "r_placas_dica": "قيمة كل لوحة: خيطها وطاقتها وتآكلها، مع تقسيم العمل والتغليف والإضافات بالتساوي بين اللوحات."});
function T(chave) {
  const t = (TEXTOS[idiomaAtual] && TEXTOS[idiomaAtual][chave]) || TEXTOS.pt[chave] || chave;
  return t.replace("{s}", SIMBOLOS[moedaAtual].trim());
}
let ultimoStatus = null;  // função que redesenha o aviso de leitura no idioma atual
// Mensagens transitórias de status expiram sozinhas em
// 6 segundos, igual ao avisinho de idioma.
// Vale para #status_texto (leitura do fatiamento) e
// #pecas_aviso (peças salvas). O avisinho de peça reconhecida
// (Carregar/Agora não) NÃO expira: espera a pessoa agir.
const TEMPO_MENSAGEM_MS = 6000;
const TEMPO_FADE_MS = 350;
let timerStatus = null, geracaoStatus = 0;
let timerAvisoPecas = null, geracaoAvisoPecas = 0;
// Verdadeiro só enquanto aplicarTextos redesenha a tela (troca
// de idioma/moeda): redesenhar não reinicia o relógio da
// mensagem que já está na tela.
let redesenhandoTextos = false;
function montarOpcoesMoeda() {
  // Reconstrói o seletor na ordem e no idioma atuais, mantendo a
  // moeda escolhida selecionada.
  const sel = document.getElementById("moeda");
  const nomes = NOMES_MOEDA[idiomaAtual] || NOMES_MOEDA.pt;
  sel.innerHTML = "";
  (ORDEM_MOEDAS[idiomaAtual] || ORDEM_MOEDAS.pt).forEach(codigo => {
    const op = document.createElement("option");
    op.value = codigo;
    op.textContent = nomes[codigo] + " (" + codigo + ") " + SIMBOLOS[codigo].trim();
    sel.appendChild(op);
  });
  sel.value = moedaAtual;
}
function aplicarTextos() {
  document.documentElement.lang = LOCAIS[idiomaAtual] || "pt-BR";
  // Árabe espelha a tela inteira; os demais voltam ao normal.
  document.documentElement.dir = idiomaAtual === "ar" ? "rtl" : "ltr";
  // Título principal no idioma atual, com a bandeirinha do
  // Brasil inclinada na frente (ela fica fora deste span).
  // A última palavra vai em verde, como no "Preços" original;
  // japonês/chinês (sem espaços) vão inteiros em verde.
  const titulo = TITULOS[idiomaAtual] || TITULOS.pt;
  const elTitulo = document.getElementById("titulo_principal");
  if (elTitulo) {
    const corte = titulo.lastIndexOf(" ");
    elTitulo.textContent = "";
    if (corte > 0) elTitulo.appendChild(
      document.createTextNode(titulo.slice(0, corte + 1)));
    const verde = document.createElement("span");
    verde.className = "verde";
    verde.textContent = corte > 0 ? titulo.slice(corte + 1) : titulo;
    elTitulo.appendChild(verde);
  }
  // Rodapé das Configurações: nome no idioma atual + versão +
  // copyright do autor (chave rodape_autor, modelo com {anos}).
  // O intervalo vai do ano de criação (2026) até o ano atual do
  // computador, sempre visível: em 2026 (ou relógio antes disso)
  // mostra "2026–2026"; de 2027 em diante, "2026–ano atual".
  const anoAtual = new Date().getFullYear();
  const anosCopyright = "2026–" + Math.max(2026, anoAtual);
  const elRodape = document.getElementById("rodape_versao");
  if (elRodape) elRodape.textContent =
    titulo + " v" + VERSAO_PLUGIN + " · " +
    T("rodape_autor").replace("{anos}", anosCopyright);
  atualizarSeletorIdioma();
  montarOpcoesMoeda();
  // Reexibe os valores monetários no formato do idioma atual
  // (vírgula/ponto decimal), sem mudar os números.
  CAMPOS_DINHEIRO.forEach(id => definirCampo(id, num(id)));
  document.querySelectorAll("[data-i18n]").forEach(el => {
    el.textContent = T(el.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-ph]").forEach(el => {
    el.placeholder = T(el.dataset.i18nPh);
  });
  redesenhandoTextos = true;
  if (ultimoStatus) ultimoStatus();
  redesenhandoTextos = false;
  atualizarTextoToastPeca();
  atualizarNomeResultado();
  renderizarPecas();
  mostrarAvisoPecas();
  atualizarNotaMesas();
  calcular();
}

function aplicarTema() {
  let resolvido = temaAtual;
  if (resolvido !== "claro" && resolvido !== "escuro") {
    // Automático: o Orca marca o tema dele na página
    // (data-orca-theme="light|dark"); sem isso, segue o sistema;
    // sem nenhum dos dois, escuro.
    const doOrca = document.documentElement.dataset.orcaTheme;
    if (doOrca === "light") resolvido = "claro";
    else if (doOrca === "dark") resolvido = "escuro";
    else if (window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches) resolvido = "claro";
    else resolvido = "escuro";
  }
  document.documentElement.dataset.tema = resolvido;
  // Reforço inline com !important: garante o fundo da página inteira
  // no tema resolvido, mesmo se o Orca injetar o fundo do tema dele.
  const fundo = resolvido === "claro" ? "#f4f5f7" : "#17191d";
  document.documentElement.style.setProperty("background", fundo, "important");
  if (document.body) document.body.style.setProperty("background", fundo, "important");
}
// Se o tema do Orca mudar com a aba aberta, o Automático acompanha.
new MutationObserver(() => { if (temaAtual === "auto") aplicarTema(); })
  .observe(document.documentElement, {attributes: true, attributeFilter: ["data-orca-theme"]});
if (window.matchMedia) {
  matchMedia("(prefers-color-scheme: light)").addEventListener?.("change", () => {
    if (temaAtual === "auto") aplicarTema();
  });
}

function num(id) {
  const bruto = String(document.getElementById(id).value);
  if (CAMPOS_DINHEIRO.includes(id)) {
    // Máscara de dinheiro: só os dígitos contam, os dois últimos
    // são os centavos. "0,10" -> dígitos 010 -> 0,10 (era o bug:
    // virava R$ 10). Vale igual colando valor formatado.
    const digitos = bruto.replace(/\D/g, "");
    return digitos ? parseInt(digitos, 10) / 100 : 0;
  }
  // Demais campos: aceita vírgula ou ponto como decimal, com ou
  // sem separador de milhar (1.234,5 e 1,234.5 viram 1234.5).
  let texto = bruto.trim().replace(/\s/g, "");
  if (texto.includes(",") && texto.includes(".")) {
    texto = texto.lastIndexOf(",") > texto.lastIndexOf(".")
      ? texto.replace(/\./g, "").replace(",", ".")
      : texto.replace(/,/g, "");
  } else {
    texto = texto.replace(",", ".");
  }
  const v = parseFloat(texto);
  return isNaN(v) || v < 0 ? 0 : v;
}
function formatarDinheiro(v) {
  return (v || 0).toLocaleString(LOCAIS[idiomaAtual],
    {minimumFractionDigits: 2, maximumFractionDigits: 2});
}
function definirCampo(id, v) {
  // Único caminho para preencher campo por código (config,
  // leitura do fatiamento, peça carregada): dinheiro sempre
  // formatado com 2 casas, para a máscara ler de volta certo
  // (100 vira "100,00", não "1,00").
  const el = document.getElementById(id);
  if (!el) return;
  el.value = CAMPOS_DINHEIRO.includes(id) ? formatarDinheiro(v) : v;
}
function aplicarMascaraDinheiro(el) {
  // Tipo banco: digitar 1 -> 0,01; 0 -> 0,10; 0 -> 1,00...
  // Apagar volta do mesmo jeito. Cursor sempre no fim, como
  // nos aplicativos de banco.
  const digitos = el.value.replace(/\D/g, "").slice(0, 12);
  el.value = formatarDinheiro(digitos ? parseInt(digitos, 10) / 100 : 0);
  try { el.setSelectionRange(el.value.length, el.value.length); } catch (e) {}
}
function atualizarDesgasteAutomatico() {
  // Valor da impressora ÷ vida útil = desgaste por hora. Só
  // recalcula quando valor ou horas mudam; editar o desgaste
  // na mão depois não é sobrescrito.
  const horas = num("vida_util_h");
  if (horas > 0) definirCampo("desgaste_h", num("valor_impressora") / horas);
}
function mapearIdioma(codigo) {
  const texto = String(codigo || "").trim().toLowerCase().replace(/-/g, "_");
  if (!texto) return null;
  if (texto === "pt_pt") return "pt-PT";
  if (/^zh_(tw|hant|hk|mo)/.test(texto)) return "zh-TW";
  const prefixo = texto.split("_")[0];
  if (prefixo === "pt") return "pt";
  return ["en", "es", "fr", "de", "it", "ja", "zh", "sv", "tr", "vi",
          "ca", "cs", "hu", "ko", "lt", "nl", "pl", "ru", "uk", "ar"]
    .includes(prefixo) ? prefixo : null;
}
function detectarIdiomaInicial() {
  // Primeira abertura, sem escolha manual: o Python já manda
  // o idioma detectado (Orca/sistema); aqui é só a reserva
  // pelo navegador da aba. Fora da lista -> português do
  // Brasil (público principal do plugin).
  const candidatos = [];
  const raiz = document.documentElement;
  if (raiz && raiz.dataset) {
    candidatos.push(raiz.dataset.orcaLanguage, raiz.dataset.orcaLang,
                    raiz.dataset.language);
  }
  if (navigator.languages) candidatos.push.apply(candidatos, navigator.languages);
  candidatos.push(navigator.language);
  for (const c of candidatos) {
    const achado = mapearIdioma(c);
    if (achado) return achado;
  }
  return "pt";
}
function reais(v) { return SIMBOLOS[moedaAtual] + v.toLocaleString(LOCAIS[idiomaAtual], {minimumFractionDigits:2, maximumFractionDigits:2}); }

// Cor fixa de cada componente do custo, legível nos temas claro e escuro.
const CORES_CUSTO = {filamento:"#2fb3a3", energia:"#e8a812", desgaste:"#8b7cf0",
                     mao_obra:"#4a86e8", falhas:"#e5534b", embalagem:"#ef8438",
                     materiais_extras:"#dd5fa2"};

function pctTexto(valor, custo) {
  return (valor / custo * 100).toLocaleString(LOCAIS[idiomaAtual],
    {minimumFractionDigits: 1, maximumFractionDigits: 1}) + "%";
}
function atualizarBotoesGrafico() {
  [["rosca", "grafico_btn_rosca"], ["colunas", "grafico_btn_colunas"],
   ["area", "grafico_btn_area"]].forEach(par => {
    const b = document.getElementById(par[1]);
    if (!b) return;
    const ativa = graficoAtual === par[0];
    b.classList.toggle("ativa", ativa);
    b.setAttribute("aria-pressed", ativa ? "true" : "false");
  });
}
function montarLegendaGrafico(ativos, custo) {
  const legenda = document.getElementById("grafico_legenda");
  ativos.forEach(i => {
    const linha = document.createElement("div");
    linha.className = "legenda-item";
    const cor = document.createElement("span");
    cor.className = "legenda-cor";
    cor.style.background = i[2];
    const nome = document.createElement("span");
    nome.className = "legenda-nome";
    nome.textContent = T(i[0]);
    if (i[3]) nome.title = T(i[3]);
    const valor = document.createElement("span");
    valor.className = "legenda-valor";
    valor.textContent = reais(i[1]);
    const pct = document.createElement("span");
    pct.className = "legenda-pct";
    pct.textContent = pctTexto(i[1], custo);
    linha.appendChild(cor);
    linha.appendChild(nome);
    linha.appendChild(valor);
    linha.appendChild(pct);
    legenda.appendChild(linha);
  });
}
function atualizarGrafico(itens, custo) {
  // itens: [[chaveI18n, valor, cor], ...] - só entram os maiores que zero.
  // Mesmo dado e mesmas cores nos três tipos: pizza, colunas ou área.
  const ativos = itens.filter(i => i[1] > 0);
  const caixa = document.getElementById("grafico_rosca");
  const legenda = document.getElementById("grafico_legenda");
  caixa.textContent = "";
  legenda.textContent = "";
  if (!ativos.length || custo <= 0) {
    const vazio = document.createElement("div");
    vazio.className = "legenda-vazia";
    vazio.textContent = T("grafico_sem_dados");
    caixa.appendChild(vazio);
    return;
  }
  if (graficoAtual === "colunas") {
    // Colunas em pé: coluninha vertical por custo, altura
    // proporcional ao maior custo (para comparar de cara), com
    // valor e porcentagem em cima e o nome embaixo. A legenda
    // some porque a própria coluna já diz tudo.
    const maior = Math.max.apply(null, ativos.map(i => i[1]));
    const colunas = document.createElement("div");
    colunas.className = "colunas";
    ativos.forEach(i => {
      const coluna = document.createElement("div");
      coluna.className = "coluna";
      coluna.title = T(i[3] || i[0]) + ": " + reais(i[1]) + " (" + pctTexto(i[1], custo) + ")";
      const valor = document.createElement("div");
      valor.className = "coluna-valor";
      valor.textContent = reais(i[1]);
      const pct = document.createElement("div");
      pct.className = "coluna-pct";
      pct.textContent = pctTexto(i[1], custo);
      const trilho = document.createElement("div");
      trilho.className = "coluna-trilho";
      const preenchida = document.createElement("div");
      preenchida.className = "coluna-preenchida";
      preenchida.style.height = Math.max(i[1] / maior * 100, 2) + "%";
      preenchida.style.background = i[2];
      trilho.appendChild(preenchida);
      const nome = document.createElement("div");
      nome.className = "coluna-nome";
      nome.textContent = T(i[0]);
      nome.title = T(i[3] || i[0]);
      coluna.appendChild(valor);
      coluna.appendChild(pct);
      coluna.appendChild(trilho);
      coluna.appendChild(nome);
      colunas.appendChild(coluna);
    });
    caixa.appendChild(colunas);
    return;
  }
  if (graficoAtual === "area") {
    // Área preenchida no verde do Orca sob a linha que liga os
    // custos (altura proporcional ao maior custo), ponto na cor
    // de cada custo com a % em cima e legenda embaixo com nome,
    // valor e % - sem rótulo comprido sobreposto no desenho.
    const maior = Math.max.apply(null, ativos.map(i => i[1]));
    const L = 320, A = 200, esq = 14, dir = 14, topo = 26, base = 178;
    const passo = ativos.length > 1 ? (L - esq - dir) / (ativos.length - 1) : 0;
    const pontos = ativos.map((i, idx) => [
      ativos.length > 1 ? esq + passo * idx : L / 2,
      base - (i[1] / maior) * (base - topo), i]);
    const linha = pontos.map(pt => pt[0].toFixed(1) + "," + pt[1].toFixed(1)).join(" ");
    let desenho = '<svg class="grafico-area" viewBox="0 0 ' + L + " " + A + '" role="img">';
    desenho += '<line x1="' + esq + '" y1="' + base + '" x2="' + (L - dir) +
               '" y2="' + base + '" stroke="var(--borda)" stroke-width="2"/>';
    if (pontos.length > 1) {
      desenho += '<polygon points="' + esq + "," + base + " " + linha + " " +
                 (L - dir) + "," + base + '" fill="#009688" fill-opacity="0.20"/>' +
                 '<polyline points="' + linha + '" fill="none" stroke="#009688" ' +
                 'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>';
    }
    pontos.forEach(pt => {
      const i = pt[2];
      desenho += '<circle cx="' + pt[0].toFixed(1) + '" cy="' + pt[1].toFixed(1) +
                 '" r="5.5" fill="' + i[2] + '" stroke="var(--cartao)" stroke-width="2">' +
                 "<title>" + T(i[3] || i[0]) + ": " + reais(i[1]) + " (" +
                 pctTexto(i[1], custo) + ")</title></circle>" +
                 '<text class="area-pct" x="' + Math.min(Math.max(pt[0], 24), L - 24).toFixed(1) +
                 '" y="' + Math.max(pt[1] - 11, 12).toFixed(1) +
                 '" text-anchor="middle">' + pctTexto(i[1], custo) + "</text>";
    });
    desenho += "</svg>";
    caixa.innerHTML = desenho;
    montarLegendaGrafico(ativos, custo);
    return;
  }
  const raio = 48, circ = 2 * Math.PI * raio;
  let acumulado = 0, fatias = "";
  ativos.forEach(i => {
    const fracao = i[1] / custo;
    const comp = Math.max(fracao * circ - 1.5, 0.5);
    fatias += '<circle cx="60" cy="60" r="' + raio + '" fill="none" stroke="' + i[2] +
              '" stroke-width="20" stroke-dasharray="' + comp.toFixed(2) + " " +
              (circ - comp).toFixed(2) + '" stroke-dashoffset="' +
              (-acumulado * circ).toFixed(2) + '"/>';
    acumulado += fracao;
  });
  caixa.innerHTML =
    '<svg viewBox="0 0 120 120" role="img"><g transform="rotate(-90 60 60)">' + fatias +
    '</g><text class="centro" x="60" y="65" text-anchor="middle">' +
    reais(custo) + "</text></svg>";
  montarLegendaGrafico(ativos, custo);
}

function calcular() {
  const tempo_h = num("horas") + num("minutos") / 60;
  const filamento = num("gramas") / 1000 * num("preco_kg");
  const energia = num("potencia_w") / 1000 * tempo_h * num("preco_kwh");
  const desgaste = tempo_h * num("desgaste_h");
  const mao_obra = num("preparo_min") / 60 * num("mao_obra_h");
  const base = filamento + energia + desgaste + mao_obra;
  const falhas = base * num("falhas_pct") / 100;
  const embalagem = num("embalagem");
  const materiais_extras = num("materiais_extras");
  const custo = base + falhas + embalagem + materiais_extras;
  const taxas = Math.min(num("taxas_pct"), 99) / 100;
  const preco = custo * (1 + num("lucro_pct") / 100) / (1 - taxas);
  document.getElementById("r_filamento").textContent = reais(filamento);
  document.getElementById("r_energia").textContent = reais(energia);
  document.getElementById("r_desgaste").textContent = reais(desgaste);
  document.getElementById("r_mao_obra").textContent = reais(mao_obra);
  document.getElementById("r_falhas").textContent = reais(falhas);
  document.getElementById("r_embalagem").textContent = reais(embalagem);
  document.getElementById("r_materiais_extras").textContent = reais(materiais_extras);
  document.getElementById("r_custo").textContent = reais(custo);
  document.getElementById("r_taxas").textContent = reais(preco * taxas);
  document.getElementById("r_preco").textContent = reais(preco);
  // Rótulo curto no gráfico (sem complemento comprido entre
  // parênteses, que quebrava a linha e desalinhava a base);
  // o nome completo fica no tooltip da coluna/ponto/legenda.
  atualizarGrafico([
    ["g_filamento", filamento, CORES_CUSTO.filamento, "r_filamento_lbl"],
    ["g_energia", energia, CORES_CUSTO.energia, "r_energia_lbl"],
    ["g_desgaste", desgaste, CORES_CUSTO.desgaste, "r_desgaste_lbl"],
    ["g_mao_obra", mao_obra, CORES_CUSTO.mao_obra, "r_mao_obra_lbl"],
    ["g_falhas", falhas, CORES_CUSTO.falhas, "r_falhas_lbl"],
    ["g_embalagem", embalagem, CORES_CUSTO.embalagem, "r_embalagem_lbl"],
    ["g_materiais", materiais_extras, CORES_CUSTO.materiais_extras, "r_materiais_lbl"],
  ], custo);
  ultimoResultado = {custo: custo, preco: preco};
  // Linha das placas acompanha a conta: quantidade + custo
  // total das placas juntas, no mesmo amarelo da linha.
  if (mesasSomadas > 1) {
    document.getElementById("r_placas_qtd").textContent =
      "(" + mesasSomadas + ")";
    document.getElementById("r_placas").textContent = reais(custo);
  }
  renderizarPlacasDetalhe({
    mao_obra: mao_obra, embalagem: embalagem,
    materiais_extras: materiais_extras,
  });
}

let timer = null;
function salvar() {
  clearTimeout(timer);
  timer = setTimeout(() => {
    const valores = {};
    CAMPOS.forEach(id => valores[id] = num(id));
    valores.impressora = document.getElementById("impressora").value;
    valores.idioma = idiomaAtual;
    valores.moeda = moedaAtual;
    valores.idioma_manual = idiomaManual;
    valores.moeda_manual = moedaManual;
    valores.tema = temaAtual;
    valores.grafico_tipo = graficoAtual;
    orca.postMessage({type: "salvar", valores: valores});
  }, 600);
}
function aoMudar() { calcular(); salvar(); }

function preencher(valores) {
  CAMPOS.forEach(id => {
    const v = (valores && valores[id] !== undefined) ? valores[id] : PADRAO[id];
    definirCampo(id, v);
  });
  const sel = document.getElementById("impressora");
  const imp = (valores && valores.impressora) ? valores.impressora : PADRAO.impressora;
  if ([...sel.options].some(o => o.value === imp)) sel.value = imp;
  // O Python já resolve o idioma (escolha manual > Orca >
  // sistema > português do Brasil); aqui só a reserva se a
  // config vier sem idioma válido. Moeda salva manda; sem
  // salva, acompanha o idioma.
  idiomaAtual = (valores && TEXTOS[valores.idioma]) ? valores.idioma
              : detectarIdiomaInicial();
  idiomaManual = !!(valores && valores.idioma_manual);
  moedaManual = !!(valores && valores.moeda_manual);
  moedaAtual = (valores && SIMBOLOS[valores.moeda]) ? valores.moeda
             : (MOEDA_DO_IDIOMA[idiomaAtual] || "BRL");
  atualizarSeletorIdioma();
  document.getElementById("moeda").value = moedaAtual;
  temaAtual = ["auto", "claro", "escuro"].includes(valores && valores.tema) ? valores.tema : "auto";
  document.getElementById("tema").value = temaAtual;
  const tipoSalvo = valores && valores.grafico_tipo;
  graficoAtual = (tipoSalvo === "colunas" || tipoSalvo === "barras" ||
                  tipoSalvo === "barrinhas") ? "colunas"
               : (tipoSalvo === "area" ? "area" : "rosca");
  atualizarBotoesGrafico();
  aplicarTema();
  aplicarTextos();
}

function mostrarStatus(texto, estado) {
  // Sem tarja permanente: sucesso não mostra nada (os valores já
  // estão na tela); "info" é o lendo...; "erro" aparece amarelinho
  // e discreto ao lado do botão nas Configurações. Mensagem nova
  // substitui a anterior e reinicia o relógio de 6 s;
  // redesenho por troca de idioma só troca o texto, sem mexer
  // no relógio - e mensagem expirada não volta (ultimoStatus
  // vira null ao expirar).
  const el = document.getElementById("status_texto");
  if (!el) return;
  if (estado === "ok" || !texto) {
    clearTimeout(timerStatus);
    timerStatus = null;
    geracaoStatus++;
    el.hidden = true;
    el.textContent = "";
    el.className = "";
    return;
  }
  const sumindo = redesenhandoTextos && el.classList.contains("sumindo");
  el.hidden = false;
  el.className = (estado === "erro" ? "aviso" : "") + (sumindo ? " sumindo" : "");
  el.textContent = texto;
  if (redesenhandoTextos) return;
  clearTimeout(timerStatus);
  const geracao = ++geracaoStatus;
  timerStatus = setTimeout(() => {
    if (geracao !== geracaoStatus) return;
    el.classList.add("sumindo");
    timerStatus = setTimeout(() => {
      if (geracao !== geracaoStatus) return;
      timerStatus = null;
      ultimoStatus = null;
      el.hidden = true;
      el.textContent = "";
      el.className = "";
    }, TEMPO_FADE_MS);
  }, TEMPO_MENSAGEM_MS);
}

function atualizarNomeResultado() {
  // "Resultado - nome da peça": espelha ao vivo o
  // campo Nome da peça (sugestão, digitação, peça carregada,
  // troca de projeto). Sem nome, some o span inteiro - sem
  // traço sobrando. O nome é texto da pessoa, não traduz;
  // "Resultado" continua traduzido pelo data-i18n ao lado.
  const el = document.getElementById("resultado_nome_peca");
  const campo = document.getElementById("nome_peca");
  if (!el || !campo) return;
  const nome = campo.value.trim();
  el.textContent = nome;
  el.title = nome;
  el.hidden = !nome;
}
function zerarLeituraProjetoNovo() {
  // Ideia do Allan: abrir projeto novo zera as gramas e o
  // tempo exibidos (eram da peça anterior) até fatiar de
  // novo. Não apaga peças salvas nem configurações - só a
  // leitura. O avisinho de peça salva continua: carregar a
  // conta dela preenche os valores de volta.
  leituraZeradaProjetoNovo = true;
  document.getElementById("gramas").value = 0;
  document.getElementById("horas").value = 0;
  document.getElementById("minutos").value = 0;
  mesasSomadas = 0;
  placasDetalhe = [];
  placasAberto = false;
  atualizarNotaMesas();
  calcular();
  salvar();
}
function aplicarNomeSugerido(nome, projetoNovo) {
  // Regra do nome (previsível):
  // - Nome vindo de peça salva carregada ou de sugestão
  //   anterior NÃO trava: ao abrir/fatiar outro projeto, o
  //   campo acompanha o projeto novo (ou limpa, se não houver
  //   nome aproveitável).
  // - Só o nome realmente digitado à mão nesta sessão fica
  //   protegido de sugestões do mesmo contexto (ex.: digitou
  //   um apelido e fatiou: a sugestão não apaga o apelido).
  // - Abrir outro projeto (ou projeto novo/fechar) encerra a
  //   proteção: o nome passa a ser o do projeto novo.
  const campo = document.getElementById("nome_peca");
  if (projetoNovo) {
    zerarLeituraProjetoNovo();
    nomeManual = false;
    if (pecaAtualNome) {
      // A conta atual era de outro projeto: se ele reabrir
      // depois, o reconhecimento pode oferecer de novo.
      pecasIgnoradasSessao.delete(pecaAtualNome);
      pecaAtualNome = "";
    }
  }
  // O avisinho de peça reconhecida acompanha o nome final:
  // se a sugestão mudou (troca de projeto), o aviso da peça
  // antiga sai da tela/fila.
  const chaveNova = normalizarNomePeca(nome || "");
  if (pecaToastPendente &&
      normalizarNomePeca(pecaToastPendente.nome) !== chaveNova) {
    pecaToastPendente = null;
  }
  if (pecaToastAtual &&
      normalizarNomePeca(pecaToastAtual.nome) !== chaveNova) {
    esconderToastPeca();
  }
  if (!nome) {
    if (!nomeManual) campo.value = "";
    ultimaSugestaoNome = "";
    atualizarNomeResultado();
    return;
  }
  if (!nomeManual || !campo.value.trim() ||
      campo.value.trim() === ultimaSugestaoNome) {
    campo.value = nome;
    nomeManual = false;
  }
  ultimaSugestaoNome = nome;
  // Se o nome do projeto/objeto bate com uma peça salva,
  // oferece carregar a conta dela (com aviso, sem carregar
  // direto).
  reconhecerPecaSalva(nome);
  atualizarNomeResultado();
}
function formatarTempoPlaca(segundos) {
  const s = Math.round(segundos || 0);
  if (s >= 3600) {
    return Math.floor(s / 3600) + "h" +
      String(Math.round((s % 3600) / 60)).padStart(2, "0");
  }
  if (s >= 60) return Math.round(s / 60) + " min";
  return s + " s";
}
function renderizarPlacasDetalhe(partes) {
  // Lista do dropdown: cada placa com gramas, tempo e valor.
  // Valor da placa = filamento/energia/desgaste dela + a
  // parte dela das falhas; mão de obra, embalagem e extras
  // (da mesa inteira) são rateados igualmente entre as
  // placas - somando as placas, fecha o custo total.
  const linha = document.getElementById("linha_placas_detalhe");
  const lista = document.getElementById("placas_lista");
  const btn = document.getElementById("btn_placas");
  if (!linha || !lista || !btn) return;
  const mostrar = mesasSomadas > 1 && placasDetalhe.length > 1;
  btn.hidden = !mostrar;
  btn.setAttribute("aria-expanded", placasAberto && mostrar ? "true" : "false");
  btn.title = T(placasAberto ? "r_placas_fechar" : "r_placas_abrir");
  linha.hidden = !(mostrar && placasAberto);
  if (!mostrar) { lista.innerHTML = ""; return; }
  const n = placasDetalhe.length;
  const rateio = partes
    ? (partes.mao_obra + partes.embalagem + partes.materiais_extras) / n
    : 0;
  lista.innerHTML = "";
  placasDetalhe.forEach(pl => {
    const tempo_h = (pl.segundos || 0) / 3600;
    const precoKg = pl.preco_kg || num("preco_kg");
    const basePlaca = (pl.gramas || 0) / 1000 * precoKg
      + num("potencia_w") / 1000 * tempo_h * num("preco_kwh")
      + tempo_h * num("desgaste_h") + rateio;
    const valor = basePlaca * (1 + num("falhas_pct") / 100);
    const item = document.createElement("div");
    item.className = "placa-item";
    const rotulo = document.createElement("span");
    rotulo.textContent = pl.nome
      ? T("r_placa_nome_lbl").replace("{nome}", pl.nome)
      : T("r_placa_lbl").replace("{n}", pl.numero);
    const info = document.createElement("span");
    info.className = "placa-info";
    info.textContent = (pl.gramas || 0).toLocaleString(
        LOCAIS[idiomaAtual],
        {minimumFractionDigits: 2, maximumFractionDigits: 2})
      + " g \u00b7 " + formatarTempoPlaca(pl.segundos);
    const valorEl = document.createElement("span");
    valorEl.className = "placa-valor";
    valorEl.textContent = reais(valor);
    const esquerda = document.createElement("span");
    esquerda.appendChild(rotulo);
    esquerda.appendChild(document.createTextNode(" \u00b7 "));
    esquerda.appendChild(info);
    item.appendChild(esquerda);
    item.appendChild(valorEl);
    lista.appendChild(item);
  });
}
function atualizarNotaMesas() {
  // Nas Configurações (sob o tempo) e na aba Calculadora (sob
  // o resultado): é na tela principal que a pessoa confere a
  // conta, então a notinha precisa estar lá também.
  for (const id of ["mesas_somadas", "mesas_somadas_resultado"]) {
    const el = document.getElementById(id);
    if (!el) continue;
    if (mesasSomadas > 1) {
      el.textContent = T("mesas_somadas").replace("{n}", mesasSomadas);
      el.hidden = false;
    } else {
      el.textContent = "";
      el.hidden = true;
    }
  }
  // Linha informativa na lista de custos (não entra no
  // gráfico nem altera custo/preço): quantidade de placas
  // e o custo total delas juntas. O valor é refeito a cada
  // calcular(); aqui vale o último resultado conhecido.
  const linha = document.getElementById("linha_placas");
  if (linha) {
    linha.hidden = !(mesasSomadas > 1);
    if (!(mesasSomadas > 1)) placasAberto = false;
    renderizarPlacasDetalhe(null);
    document.getElementById("r_placas_qtd").textContent =
      "(" + mesasSomadas + ")";
    document.getElementById("r_placas").textContent =
      mesasSomadas > 1 ? reais(ultimoResultado.custo) : "-";
  }
}
function aplicarFatiamento(d) {
  leituraZeradaProjetoNovo = false;
  if (d.gramas !== undefined) {
    document.getElementById("gramas").value = d.gramas;
  }
  if (d.segundos !== undefined) {
    document.getElementById("horas").value = Math.floor(d.segundos / 3600);
    document.getElementById("minutos").value = Math.round((d.segundos % 3600) / 60);
  }
  if (d.preco_kg !== undefined) {
    definirCampo("preco_kg", d.preco_kg);
  }
  // "Fatiar tudo": gramas/tempo já vêm somados do lote e a
  // notinha diz quantas mesas entraram na conta.
  mesasSomadas = d.mesas || 1;
  placasDetalhe = Array.isArray(d.placas_detalhe) ? d.placas_detalhe : [];
  atualizarNotaMesas();
  // Leitura deu certo: nenhum aviso.
  ultimoStatus = null;
  mostrarStatus("", "ok");
  // Sem nome_sugerido, aplicarNomeSugerido limpa a sugestão
  // velha e o placeholder aparece.
  aplicarNomeSugerido(d.nome_sugerido);
  calcular();
  salvar();
}

function mostrarAvisoPecas() {
  // Só desenha (inclusive no redesenho de troca de idioma, sem
  // reiniciar o relógio); quem agenda a expiração é avisarPecas.
  const el = document.getElementById("pecas_aviso");
  if (!ultimoAviso) { el.textContent = ""; el.className = ""; return; }
  const sumindo = el.classList.contains("sumindo");
  let texto = T(ultimoAviso.chave);
  if (ultimoAviso.params) {
    for (const k in ultimoAviso.params) {
      texto = texto.replace("{" + k + "}", ultimoAviso.params[k]);
    }
  }
  el.textContent = texto;
  el.className = (ultimoAviso.erro ? "erro" : "") + (sumindo ? " sumindo" : "");
}
function avisarPecas(chave, erro, params) {
  // Mensagem nova substitui a anterior e reinicia o relógio de
  // 6 s; ao expirar, ultimoAviso vira null para o
  // redesenho de idioma não ressuscitar a mensagem.
  ultimoAviso = {chave: chave, erro: !!erro, params: params || null};
  const el = document.getElementById("pecas_aviso");
  el.classList.remove("sumindo");
  mostrarAvisoPecas();
  clearTimeout(timerAvisoPecas);
  const geracao = ++geracaoAvisoPecas;
  timerAvisoPecas = setTimeout(() => {
    if (geracao !== geracaoAvisoPecas) return;
    el.classList.add("sumindo");
    timerAvisoPecas = setTimeout(() => {
      if (geracao !== geracaoAvisoPecas) return;
      timerAvisoPecas = null;
      ultimoAviso = null;
      el.textContent = "";
      el.className = "";
    }, TEMPO_FADE_MS);
  }, TEMPO_MENSAGEM_MS);
}

function formatarData(iso) {
  const d = new Date(iso);
  if (isNaN(d)) return "";
  return d.toLocaleDateString(LOCAIS[idiomaAtual]) + " " +
         d.toLocaleTimeString(LOCAIS[idiomaAtual], {hour: "2-digit", minute: "2-digit"});
}

const ICO_CARREGAR = '<svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15V4"/><path d="M7 8l5-5 5 5"/><path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/></svg>';
const ICO_EXCLUIR = '<svg class="icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/></svg>';
function rotuloBotao(btn, icone, chave) {
  btn.innerHTML = icone;
  btn.appendChild(document.createTextNode(T(chave)));
}

function renderizarPecas() {
  const lista = document.getElementById("lista_pecas");
  lista.textContent = "";
  if (!pecasSalvas.length) {
    const vazio = document.createElement("div");
    vazio.className = "sem-pecas";
    vazio.textContent = T("sem_pecas");
    lista.appendChild(vazio);
    return;
  }
  pecasSalvas.forEach(peca => {
    const linha = document.createElement("div");
    linha.className = "peca";
    const info = document.createElement("div");
    info.className = "peca-info";
    const nome = document.createElement("div");
    nome.className = "peca-nome";
    nome.textContent = peca.nome;
    const detalhe = document.createElement("div");
    detalhe.className = "peca-detalhe";
    detalhe.textContent = T("custo_curto") + " " + reais(peca.custo || 0) + " · " +
                          T("preco_curto") + " " + reais(peca.preco || 0) +
                          (peca.data ? " · " + formatarData(peca.data) : "");
    info.appendChild(nome);
    info.appendChild(detalhe);
    const btnCarregar = document.createElement("button");
    btnCarregar.type = "button";
    btnCarregar.className = "btn-peca";
    rotuloBotao(btnCarregar, ICO_CARREGAR, "btn_carregar");
    btnCarregar.addEventListener("click", () => carregarPeca(peca));
    const btnExcluir = document.createElement("button");
    btnExcluir.type = "button";
    btnExcluir.className = "btn-peca excluir";
    rotuloBotao(btnExcluir, ICO_EXCLUIR, "btn_excluir");
    btnExcluir.addEventListener("click", () => {
      if (btnExcluir.dataset.confirmando) {
        orca.postMessage({type: "excluir_peca", nome: peca.nome});
      } else {
        btnExcluir.dataset.confirmando = "1";
        rotuloBotao(btnExcluir, ICO_EXCLUIR, "btn_confirmar");
        setTimeout(() => {
          delete btnExcluir.dataset.confirmando;
          rotuloBotao(btnExcluir, ICO_EXCLUIR, "btn_excluir");
        }, 4000);
      }
    });
    linha.appendChild(info);
    linha.appendChild(btnCarregar);
    linha.appendChild(btnExcluir);
    lista.appendChild(linha);
  });
}

function carregarPeca(peca) {
  leituraZeradaProjetoNovo = false;
  const v = peca.valores || {};
  CAMPOS.forEach(id => {
    definirCampo(id, (v[id] !== undefined) ? v[id] : PADRAO[id]);
  });
  const sel = document.getElementById("impressora");
  if (v.impressora && [...sel.options].some(o => o.value === v.impressora)) {
    sel.value = v.impressora;
  }
  document.getElementById("nome_peca").value = peca.nome;
  // Nome de peça carregada não é nome digitado: fica como
  // sugestão atual, para o próximo projeto/fatiamento trocar
  // o campo sem travar no nome desta peça.
  ultimaSugestaoNome = peca.nome;
  nomeManual = false;
  mesasSomadas = 0;
  placasDetalhe = [];
  placasAberto = false;
  atualizarNotaMesas();
  atualizarNomeResultado();
  // Conta atual é esta peça: não oferece ela de novo nesta
  // sessão (nem pelo reconhecimento, nem se o projeto reabrir).
  pecaAtualNome = normalizarNomePeca(peca.nome);
  pecasIgnoradasSessao.add(pecaAtualNome);
  pecaToastPendente = null;
  if (pecaToastAtual) esconderToastPeca();
  calcular();
  salvar();
  mostrarAba("calculadora");
  avisarPecas("aviso_carregada");
  window.scrollTo({top: 0, behavior: "smooth"});
}

document.getElementById("btn_salvar_peca").addEventListener("click", () => {
  const nome = document.getElementById("nome_peca").value.trim();
  if (!nome) {
    avisarPecas("aviso_sem_nome", true);
    document.getElementById("nome_peca").focus();
    return;
  }
  calcular();
  const valores = {};
  CAMPOS.forEach(id => valores[id] = num(id));
  valores.impressora = document.getElementById("impressora").value;
  nomeSalvandoPendente = nome;
  orca.postMessage({type: "salvar_peca", nome: nome, valores: valores,
                    custo: ultimoResultado.custo, preco: ultimoResultado.preco});
});
// Backup/resgate: exporta peças salvas + configurações num
// JSON baixado pelo navegador da aba; importar lê o arquivo e
// manda para o Python mesclar (nome repetido atualiza, nada é
// apagado). Arquivo inválido só mostra aviso.
function exportarBackup() {
  const configuracoes = {};
  CAMPOS.forEach(id => configuracoes[id] = num(id));
  configuracoes.impressora = document.getElementById("impressora").value;
  configuracoes.idioma = idiomaAtual;
  configuracoes.moeda = moedaAtual;
  configuracoes.tema = temaAtual;
  configuracoes.grafico_tipo = graficoAtual;
  configuracoes.idioma_manual = idiomaManual;
  configuracoes.moeda_manual = moedaManual;
  const backup = {
    formato: "calculadora-de-precos",
    versao_formato: 1,
    versao_plugin: "__VERSAO_PLUGIN__",
    exportado_em: new Date().toISOString(),
    pecas_salvas: pecasSalvas,
    configuracoes: configuracoes
  };
  const blob = new Blob([JSON.stringify(backup, null, 2)],
                        {type: "application/json"});
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  const hoje = new Date().toISOString().slice(0, 10);
  a.href = url;
  a.download = "calculadora-de-precos-backup-" + hoje + ".json";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
  avisarPecas("aviso_exportada");
}
document.getElementById("btn_exportar_pecas")
  .addEventListener("click", exportarBackup);
document.getElementById("btn_importar_pecas")
  .addEventListener("click", () =>
    document.getElementById("arquivo_backup").click());
document.getElementById("arquivo_backup")
  .addEventListener("change", e => {
    const arquivo = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!arquivo) return;
    const leitor = new FileReader();
    leitor.onload = () => {
      let backup = null;
      try { backup = JSON.parse(String(leitor.result || "")); }
      catch (erro) { backup = null; }
      if (!backup || !Array.isArray(backup.pecas_salvas)) {
        avisarPecas("aviso_importacao_invalida", true);
        return;
      }
      orca.postMessage({type: "importar_backup", backup: backup});
    };
    leitor.onerror = () => avisarPecas("aviso_importacao_invalida", true);
    leitor.readAsText(arquivo);
  });
document.getElementById("nome_peca").addEventListener("input", e => {
  // Só digitar de verdade protege o nome (até abrir outro
  // projeto). Voltar ao texto da sugestão ou limpar desfaz.
  const valor = e.target.value.trim();
  nomeManual = !!valor && valor !== ultimaSugestaoNome;
  atualizarNomeResultado();
});
document.getElementById("nome_peca").addEventListener("keydown", e => {
  if (e.key === "Enter") document.getElementById("btn_salvar_peca").click();
});

function mostrarAba(nome) {
  const calc = nome !== "ajustes";
  document.getElementById("painel_calculadora").hidden = !calc;
  document.getElementById("painel_ajustes").hidden = calc;
  const btnCalc = document.getElementById("aba_btn_calculadora");
  const btnAjustes = document.getElementById("aba_btn_ajustes");
  btnCalc.classList.toggle("ativa", calc);
  btnAjustes.classList.toggle("ativa", !calc);
  btnCalc.setAttribute("aria-selected", calc ? "true" : "false");
  btnAjustes.setAttribute("aria-selected", calc ? "false" : "true");
}
document.getElementById("aba_btn_calculadora").addEventListener("click", () => mostrarAba("calculadora"));
document.getElementById("aba_btn_ajustes").addEventListener("click", () => mostrarAba("ajustes"));

CAMPOS.forEach(id => document.getElementById(id).addEventListener("input", e => {
  if (id === "gramas" || id === "horas" || id === "minutos") {
    // Editou gramas/tempo à mão: vale o que a pessoa digitou
    // (a abertura zerada não apaga) e a notinha de mesas
    // somadas não descreve mais os valores da tela.
    leituraZeradaProjetoNovo = false;
    mesasSomadas = 0;
    placasDetalhe = [];
    placasAberto = false;
    atualizarNotaMesas();
  }
  if (CAMPOS_DINHEIRO.includes(id)) aplicarMascaraDinheiro(e.target);
  if (id === "valor_impressora" || id === "vida_util_h") {
    atualizarDesgasteAutomatico();
  }
  aoMudar();
}));
document.getElementById("impressora").addEventListener("change", e => {
  const w = e.target.selectedOptions[0].dataset.w;
  if (w) document.getElementById("potencia_w").value = w;
  aoMudar();
});
document.getElementById("btn_placas").addEventListener("click", () => {
  placasAberto = !placasAberto;
  calcular();  // redesenha a lista com os valores atuais
});
document.getElementById("btn_atualizar").addEventListener("click", () => {
  ultimoStatus = () => mostrarStatus(T("lendo"), "info");
  ultimoStatus();
  orca.postMessage({type: "atualizar"});
});
// Seletor de idioma próprio: abre/fecha no botão, fecha ao
// clicar fora ou apertar Esc, setas/Home/End navegam na lista.
document.getElementById("idioma").addEventListener("click", () => {
  if (listaIdiomasAberta()) fecharListaIdiomas(false);
  else abrirListaIdiomas();
});
document.getElementById("idioma").addEventListener("keydown", e => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    if (!listaIdiomasAberta()) abrirListaIdiomas();
  }
});
document.getElementById("idioma_lista").addEventListener("keydown", e => {
  const opcoes = [...document.querySelectorAll("#idioma_lista .idioma-opcao")];
  const atual = opcoes.indexOf(document.activeElement);
  let destino = null;
  if (e.key === "ArrowDown") destino = opcoes[Math.min(atual + 1, opcoes.length - 1)];
  else if (e.key === "ArrowUp") destino = opcoes[Math.max(atual - 1, 0)];
  else if (e.key === "Home") destino = opcoes[0];
  else if (e.key === "End") destino = opcoes[opcoes.length - 1];
  else if (e.key === "Escape") { e.preventDefault(); fecharListaIdiomas(true); return; }
  else if (e.key === "Tab") { fecharListaIdiomas(false); return; }
  if (destino) { e.preventDefault(); destino.focus(); }
});
document.addEventListener("click", e => {
  if (listaIdiomasAberta() &&
      !document.getElementById("seletor_idioma").contains(e.target)) {
    fecharListaIdiomas(false);
  }
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && listaIdiomasAberta()) fecharListaIdiomas(true);
});
document.getElementById("toast_idioma_fechar")
  .addEventListener("click", esconderToastIdioma);
// Avisinho de peça reconhecida: Carregar faz o mesmo que o
// botão da listinha; Agora não/x ignora sem mudar nada e não
// repete o aviso para a mesma peça nesta sessão.
document.getElementById("toast_peca_carregar")
  .addEventListener("click", () => {
    const peca = pecaToastAtual;
    if (!peca) return;
    pecasIgnoradasSessao.add(normalizarNomePeca(peca.nome));
    esconderToastPeca();
    carregarPeca(peca);
  });
function ignorarToastPeca() {
  if (pecaToastAtual) {
    pecasIgnoradasSessao.add(normalizarNomePeca(pecaToastAtual.nome));
  }
  esconderToastPeca();
}
document.getElementById("toast_peca_agora_nao")
  .addEventListener("click", ignorarToastPeca);
document.getElementById("toast_peca_fechar")
  .addEventListener("click", ignorarToastPeca);
document.getElementById("moeda").addEventListener("change", e => {
  moedaAtual = e.target.value; moedaManual = true;
  aplicarTextos(); salvar();
});
document.getElementById("tema").addEventListener("change", e => {
  temaAtual = e.target.value; aplicarTema(); salvar();
});
document.getElementById("grafico_btn_rosca").addEventListener("click", () => {
  graficoAtual = "rosca"; atualizarBotoesGrafico(); calcular(); salvar();
});
document.getElementById("grafico_btn_colunas").addEventListener("click", () => {
  graficoAtual = "colunas"; atualizarBotoesGrafico(); calcular(); salvar();
});
document.getElementById("grafico_btn_area").addEventListener("click", () => {
  graficoAtual = "area"; atualizarBotoesGrafico(); calcular(); salvar();
});
// Caixinha de explicação ao parar o mouse (ou focar) nos campos,
// estilo parâmetros do Orca. O texto vem dos TEXTOS (tip_*).
const CAMPO_TIP = {idioma:"tip_idioma", moeda:"tip_moeda", tema:"tip_tema",
  impressora:"tip_impressora", potencia_w:"tip_potencia", preco_kg:"tip_preco_kg",
  gramas:"tip_gramas", horas:"tip_tempo", preco_kwh:"tip_energia",
  valor_impressora:"tip_valor_impressora", vida_util_h:"tip_vida_util",
  desgaste_h:"tip_desgaste", preparo_min:"tip_preparo", mao_obra_h:"tip_mao_obra",
  embalagem:"tip_embalagem", materiais_extras:"tip_materiais",
  falhas_pct:"tip_falhas", taxas_pct:"tip_taxas", lucro_pct:"tip_lucro",
  nome_peca:"tip_nome_peca"};
Object.keys(CAMPO_TIP).forEach(id => {
  const el = document.getElementById(id);
  if (!el) return;
  const alvo = el.closest(".grade > div") || el.closest(".campo-nome") || el.parentElement;
  if (alvo) alvo.dataset.tip = CAMPO_TIP[id];
});
const tooltip = document.getElementById("tooltip");
let tipAtual = null, tipTimer = null;
function esconderTip() {
  clearTimeout(tipTimer);
  tipAtual = null;
  tooltip.classList.remove("visivel");
  tooltip.hidden = true;
}
function mostrarTip(alvo) {
  if (listaIdiomasAberta()) return;
  const texto = T(alvo.dataset.tip);
  if (!texto || texto === alvo.dataset.tip) return;
  tooltip.textContent = texto;
  tooltip.hidden = false;
  const r = alvo.getBoundingClientRect();
  const largura = tooltip.offsetWidth, altura = tooltip.offsetHeight;
  let x = Math.min(Math.max(8, r.left), window.innerWidth - largura - 8);
  let y = r.bottom + 8;
  if (y + altura > window.innerHeight - 8) y = r.top - altura - 8;
  tooltip.style.left = x + "px";
  tooltip.style.top = Math.max(8, y) + "px";
  tooltip.classList.add("visivel");
}
document.addEventListener("mouseover", e => {
  const alvo = e.target.closest ? e.target.closest("[data-tip]") : null;
  if (alvo === tipAtual) return;
  esconderTip();
  if (!alvo) return;
  tipAtual = alvo;
  tipTimer = setTimeout(() => { if (tipAtual === alvo) mostrarTip(alvo); }, 450);
});
document.addEventListener("mouseout", e => {
  if (tipAtual && !tipAtual.contains(e.relatedTarget)) esconderTip();
});
document.addEventListener("focusin", e => {
  const alvo = e.target.closest ? e.target.closest("[data-tip]") : null;
  if (alvo) { tipAtual = alvo; mostrarTip(alvo); }
});
document.addEventListener("focusout", esconderTip);
window.addEventListener("scroll", esconderTip, true);
montarListaIdiomas();
preencher(PADRAO);

orca.onMessage(d => {
  if (!d) return;
  if (d.type === "config") {
    pecasSalvas = Array.isArray(d.pecas) ? d.pecas : [];
    preencher(d.valores);
    // Importar backup aplica as configurações do arquivo
    // como estão; a abertura normal zera gramas/tempo.
    if (d.manter_leitura) leituraZeradaProjetoNovo = false;
    if (leituraZeradaProjetoNovo) zerarLeituraProjetoNovo();
    // Se o nome do projeto chegou antes da lista de peças,
    // reconhece agora que a lista existe.
    if (ultimaSugestaoNome) reconhecerPecaSalva(ultimaSugestaoNome);
  }
  else if (d.type === "pecas") {
    pecasSalvas = Array.isArray(d.pecas) ? d.pecas : [];
    renderizarPecas();
    if (d.aviso === "aviso_salva" || d.aviso === "aviso_atualizada") {
      // Acabou de salvar: a conta atual já é esta peça, então
      // nada de oferecer ela de volta nesta sessão.
      if (nomeSalvandoPendente) {
        pecaAtualNome = normalizarNomePeca(nomeSalvandoPendente);
        pecasIgnoradasSessao.add(pecaAtualNome);
        if (pecaToastAtual &&
            normalizarNomePeca(pecaToastAtual.nome) === pecaAtualNome) {
          esconderToastPeca();
        }
        if (pecaToastPendente &&
            normalizarNomePeca(pecaToastPendente.nome) === pecaAtualNome) {
          pecaToastPendente = null;
        }
      }
      nomeSalvandoPendente = "";
    } else if (d.aviso === "aviso_limite" || d.aviso === "aviso_sem_nome") {
      nomeSalvandoPendente = "";
    } else if (d.aviso === "aviso_excluida") {
      // Peça oferecida foi excluída: o avisinho perde o sentido.
      if (pecaToastPendente &&
          !pecasSalvas.some(p => normalizarNomePeca(p.nome) ===
            normalizarNomePeca(pecaToastPendente.nome))) {
        pecaToastPendente = null;
      }
      if (pecaToastAtual &&
          !pecasSalvas.some(p => normalizarNomePeca(p.nome) ===
            normalizarNomePeca(pecaToastAtual.nome))) {
        esconderToastPeca();
      }
    }
    if (d.aviso) avisarPecas(d.aviso,
      d.aviso === "aviso_limite" || d.aviso === "aviso_sem_nome" ||
      d.aviso === "aviso_importacao_invalida", d.aviso_params);
  }
  else if (d.type === "fatiamento" && d.dados) aplicarFatiamento(d.dados);
  else if (d.type === "agendar_releitura") {
    // Consolidação tardia do lote: espera o "fatiar tudo"
    // terminar de exportar e pede a releitura do disco.
    // Debounce pelo token: só a última conclusão agenda.
    clearTimeout(window._releituraTimer);
    const token = d.token;
    window._releituraTimer = setTimeout(() => {
      orca.postMessage({type: "releitura_agendada", token: token});
    }, d.espera_ms || 3500);
  }
  else if (d.type === "nome_projeto")
    aplicarNomeSugerido(d.nome, d.projeto_novo);
  else if (d.type === "sem_fatiamento") {
    ultimoStatus = () => mostrarStatus(T("sem_fatiamento"), "erro");
    ultimoStatus();
  }
});
orca.postMessage({type: "pronto"});
</script>
</body>
</html>
""".replace("__VERSAO_PLUGIN__", VERSAO_PLUGIN)


class CalculadoraPage(orca.pages.PagesPluginCapabilityBase):
    """Aba da calculadora na janela principal do OrcaSlicer."""

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self._caminhos_guardados = []   # G-codes exportados aguardando conclusão
        self._lote_mesas = {}           # mesas da conta atual
        # Mesas já fatiadas neste projeto/sessão, por número de
        # placa: {numero: (dados, mtime)}. No "fatiar tudo" o
        # Orca pula placa já fatiada e sem mudança (sem evento,
        # sem arquivo novo); ela entra na soma por esta memória.
        # Limpa ao abrir/fechar/trocar de projeto e ao excluir
        # uma placa (a numeração muda).
        self._mesas_conhecidas = {}
        self._nomes_placas = {}  # indice -> nome da placa (evento)
        # Corte p/ arquivo de outro projeto: só vale depois de
        # abrir/fechar projeto nesta instância. Na carga do
        # plugin (ex.: reinstalou por cima com o projeto já
        # aberto e placas já fatiadas), sem corte - janela e
        # contiguidade da varredura protegem, e placa fatiada
        # antes da instalação ainda entra pelo disco.
        self._sessao_inicio = 0.0
        self._lote_ultimo_fim = 0.0     # quando a última mesa concluiu
        self._fatiamentos_ativos = 0    # SliceStarted sem conclusão
        self._ultimo_unico = False      # última leitura foi de 1 mesa só
        # Discriminador de rajada: modo da conta atual (lote
        # do "fatiar tudo" ou placa única), quando a última
        # conclusão chegou, quais mesas ela exportou e se o
        # job atual começou emendado na conclusão anterior
        # (rajada da máquina, sem clique no meio).
        self._modo_lote = False
        self._ultima_conclusao_em = 0.0   # relógio monotônico
        self._ultima_conclusao_mesas = set()
        self._proxima_rajada = False
        self._releitura_token = 0       # debounce da releitura agendada
        self._ultimo_fatiamento = None  # dados já lidos do último slice
        self._ultimo_fatiamento_em = 0.0  # relógio de parede da leitura
        self._nome_projeto = None       # nome do arquivo/projeto aberto
        self._projeto_modificado = False  # asterisco: mexido, não salvo
        self._nome_objeto = None        # nome do objeto na placa (evento)
        self._nome_aba = None           # nome da aba, definido 1x por carga

    def get_name(self):
        """Nome da aba do Orca, no idioma efetivo da calculadora.

        Pela documentação de Pages, get_name() é o rótulo da aba
        (o metadado "# name =" do topo do arquivo é só o nome de
        exibição na janela de Plugins, por isso ele continua
        "Calculadora de Preços"). Ordem do idioma: o salvo na
        config do plugin SE foi escolha manual da pessoa
        (idioma_manual; config antiga sem o marcador e idioma
        diferente do antigo fallback em inglês também conta
        como escolha), senão o idioma detectado (Orca via
        orca.host.app_language(), depois o sistema), senão
        português do Brasil. Falha total cai para o nome em
        português - nunca quebra o carregamento.

        O resultado fica em cache na instância: o Orca lê
        get_name() ao carregar a capability e a documentação diz
        que a config é chaveada por (plugin, tipo, nome da
        capability), então o nome precisa ficar estável durante
        todo o carregamento. Trocar o idioma nas Configurações
        reflete no nome da aba ao reabrir o Orca ou reativar o
        plugin, não ao vivo (não há API documentada para
        renomear a aba já aberta).
        """
        if getattr(self, "_nome_aba", None):
            return self._nome_aba
        nome = _NOMES_ABA["pt"]
        try:
            idioma = None
            try:
                bruto = self.get_config()
                salvo = bruto if isinstance(bruto, dict) else json.loads(
                    bruto or "{}"
                )
                if isinstance(salvo, dict):
                    guardado = salvo.get("idioma")
                    if guardado in _IDIOMAS and (
                        salvo.get("idioma_manual") is True
                        or (
                            "idioma_manual" not in salvo
                            and guardado != "en"
                        )
                    ):
                        idioma = guardado
            except Exception:
                idioma = None
            if idioma is None:
                idioma = _idioma_detectado() or _IDIOMA_FALLBACK
            nome = _NOMES_ABA.get(idioma, nome)
        except Exception:
            nome = _NOMES_ABA["pt"]
        self._nome_aba = nome
        return nome

    def get_icon(self):
        """Calculadorinha verde na aba do Orca (mesmo desenho da
        abinha interna Calculadora). Se não der para gravar o SVG
        temporário, cai para um ícone embutido do próprio Orca.

        Este é o ícone da ABA. O ícone da lista/informação do
        plugin é a miniatura
        enviada na publicação do Orca Cloud ("Upload icon" ao
        criar a listagem); a documentação dos metadados locais
        ([tool.orcaslicer.plugin]: name, description, author,
        version) não tem campo de ícone, então no arquivo local
        não há onde declarar - entra ao publicar na comunidade.
        """
        try:
            try:
                with open(_ICONE_CAMINHO, encoding="utf-8") as arq:
                    atual = arq.read()
            except OSError:
                atual = None
            if atual != _ICONE_SVG:
                with open(_ICONE_CAMINHO, "w", encoding="utf-8") as arq:
                    arq.write(_ICONE_SVG)
            return _ICONE_CAMINHO
        except Exception:
            return "printer_host_browser"

    def get_ui(self):
        return PAGINA

    def get_default_config(self):
        padrao = dict(PADRAO)
        # Primeira abertura: idioma detectado (Orca, depois o
        # sistema); sem detecção, português do Brasil. Moeda
        # acompanha o idioma. idioma_manual/moeda_manual
        # nascem False: o automático não vira "escolha salva"
        # e a detecção roda de novo ao abrir a aba (o host pode
        # não estar pronto nesta chamada).
        padrao["idioma"] = _idioma_detectado() or _IDIOMA_FALLBACK
        padrao["moeda"] = _MOEDA_DO_IDIOMA.get(padrao["idioma"], "BRL")
        padrao["idioma_manual"] = False
        padrao["moeda_manual"] = False
        padrao["pecas_salvas"] = []
        padrao["padroes_versao"] = _VERSAO_PADROES
        return padrao

    def _ler_config(self):
        """Config completa: ajustes da conta + peças salvas."""
        dados = dict(PADRAO)
        dados["pecas_salvas"] = []
        dados["padroes_versao"] = _VERSAO_PADROES
        dados["idioma_manual"] = False
        dados["moeda_manual"] = False
        try:
            salvo = json.loads(self.get_config() or "{}")
        except Exception:
            salvo = None
        if isinstance(salvo, dict):
            for chave in PADRAO:
                if chave in salvo:
                    dados[chave] = salvo[chave]
            # Escolha manual de idioma manda, sempre. Sem
            # escolha manual (primeira abertura, config nova
            # de plugin renomeado/reinstalado, ou o inglês que
            # era só o fallback antigo gravado), detecta de
            # novo agora que a aba abriu e o host já responde:
            # idioma do Orca, depois o do sistema, senão
            # português do Brasil. Config antiga (sem o
            # marcador) com idioma diferente de inglês conta
            # como escolha da pessoa e não muda. A moeda
            # acompanha quando o idioma automático muda e ela
            # também não foi escolha manual.
            guardado = salvo.get("idioma")
            manual = salvo.get("idioma_manual")
            if guardado in _IDIOMAS and (
                manual is True
                or (manual is None and guardado != "en")
            ):
                dados["idioma_manual"] = True
                dados["moeda_manual"] = salvo.get(
                    "moeda_manual", True
                ) is True
            else:
                detectado = _idioma_detectado() or _IDIOMA_FALLBACK
                dados["idioma"] = detectado
                dados["moeda_manual"] = (
                    salvo.get("moeda_manual") is True
                )
                if not dados["moeda_manual"] and (
                    "moeda" not in salvo or detectado != guardado
                ):
                    dados["moeda"] = _MOEDA_DO_IDIOMA.get(
                        detectado, "BRL"
                    )
            dados["pecas_salvas"] = _limpar_pecas(salvo.get("pecas_salvas"))
            try:
                versao_salva = int(salvo.get("padroes_versao", 0))
            except (TypeError, ValueError):
                versao_salva = 0
            if versao_salva < _VERSAO_PADROES:
                # Migrações únicas de padrão: só troca quem ainda
                # está no padrão antigo exato; valor ajustado pela
                # pessoa fica como está. Cada migração roda só para
                # quem ainda não passou por ela (quem pular de uma
                # versão antiga direto recebe todas as pendentes).
                if versao_salva < 1:
                    try:
                        if float(dados["preco_kwh"]) == _ENERGIA_PADRAO_ANTIGO:
                            dados["preco_kwh"] = PADRAO["preco_kwh"]
                    except (TypeError, ValueError):
                        pass
                if versao_salva < 2:
                    try:
                        if float(dados["preco_kg"]) == _FILAMENTO_PADRAO_ANTIGO:
                            dados["preco_kg"] = PADRAO["preco_kg"]
                    except (TypeError, ValueError):
                        pass
                if versao_salva < 3:
                    for chave, antigo in _PADROES_ANTIGOS_V3.items():
                        try:
                            if float(dados[chave]) == antigo:
                                dados[chave] = PADRAO[chave]
                        except (TypeError, ValueError):
                            pass
                if versao_salva < 4:
                    # Só as horas: o desgaste por hora fica como
                    # está e só recalcula quando a pessoa mexer
                    # no valor da impressora ou nas horas.
                    try:
                        if float(dados["vida_util_h"]) == _VIDA_UTIL_PADRAO_ANTIGO:
                            dados["vida_util_h"] = PADRAO["vida_util_h"]
                    except (TypeError, ValueError):
                        pass
                dados["padroes_versao"] = _VERSAO_PADROES
                self._gravar_config(dados)
        return dados

    def _gravar_config(self, dados):
        try:
            self.save_config(json.dumps(dados))
        except Exception:
            pass

    def _enviar_pecas(self, dados, aviso=None, aviso_params=None):
        mensagem = {"type": "pecas", "pecas": dados["pecas_salvas"]}
        if aviso:
            mensagem["aviso"] = aviso
        if aviso_params:
            mensagem["aviso_params"] = aviso_params
        self.post_message(mensagem)

    def _zerar_rajada(self):
        """Troca de projeto/placa excluída: rajada não atravessa."""
        self._modo_lote = False
        self._ultima_conclusao_em = 0.0
        self._ultima_conclusao_mesas = set()
        self._proxima_rajada = False

    # -- eventos do Orca: guardar o G-code exportado e ler ao concluir ----
    def on_lifecycle_event(self, event, ctx):
        try:
            nome = getattr(event, "name", None) or str(event)
            nome = nome.split(".")[-1]
            if nome in ("ProjectOpened", "ProjectBeforeSave", "ProjectAfterSave"):
                # Documentação de Lifecycle Events (Orca 2.5): nesses
                # eventos ctx.name = arquivo/nome do projeto. É a
                # prioridade 1 da sugestão: o nome do arquivo
                # manda, mesmo com objeto "result" e projeto
                # aberto a partir do 3MF. Nome
                # genérico/vazio limpa o guardado e a página volta
                # para o objeto conhecido ou para o campo vazio.
                # ProjectOpened é troca de projeto: a página
                # encerra a proteção do nome digitado e o campo
                # acompanha o projeto novo (salvar, não).
                bruto = str(getattr(ctx, "name", "") or "")
                candidato = _limpar_nome_peca(bruto)
                self._nome_projeto = candidato
                if bruto.strip().startswith("*"):
                    self._projeto_modificado = True
                if nome in ("ProjectOpened", "ProjectAfterSave") \
                        and not bruto.strip().startswith("*"):
                    # Recém-aberto ou recém-salvo: sem asterisco,
                    # o nome do projeto volta a mandar.
                    self._projeto_modificado = False
                if nome == "ProjectOpened":
                    # Objeto de evento do projeto anterior não vale
                    # para este; o do modelo é consultado na leitura.
                    # Lote e leitura em cache também são do projeto
                    # anterior: sem limpar, a aba reaberta mostraria
                    # gramas/tempo/nome da peça velha neste projeto.
                    self._nome_objeto = None
                    self._lote_mesas = {}
                    self._mesas_conhecidas = {}
                    self._nomes_placas = {}
                    self._sessao_inicio = time.time()
                    self._caminhos_guardados = []
                    self._fatiamentos_ativos = 0
                    self._ultimo_unico = False
                    self._zerar_rajada()
                    self._ultimo_fatiamento = None
                    self._ultimo_fatiamento_em = 0.0
                if nome != "ProjectBeforeSave":
                    # Antes de salvar o projeto ainda está
                    # modificado; quem avisa o nome é o
                    # ProjectAfterSave, já sem asterisco.
                    self.post_message(
                        {
                            "type": "nome_projeto",
                            "nome": self._nome_sugerido_atual(),
                            "projeto_novo": nome == "ProjectOpened",
                        }
                    )
            elif nome == "ProjectDirtyChanged":
                # Documentado (Lifecycle Events): ctx.dirty é o
                # estado agregado de modificado - o asterisco
                # na frente do nome do projeto. Com asterisco o
                # nome do projeto NÃO manda (os objetos podem
                # já ser de outra peça): a sugestão passa a ser
                # o objeto na placa, ou vazia. Ao salvar (ou
                # desfazer até limpar), o nome do projeto volta.
                self._projeto_modificado = bool(
                    getattr(ctx, "dirty", False)
                )
                self.post_message(
                    {
                        "type": "nome_projeto",
                        "nome": self._nome_sugerido_atual(),
                    }
                )
            elif nome in ("NewProject", "ProjectClosed"):
                # Troca de projeto: limpa arquivo e objeto guardados
                # e avisa a página para tirar a sugestão velha.
                self._nome_projeto = None
                self._nome_objeto = None
                self._projeto_modificado = False
                self._lote_mesas = {}
                self._mesas_conhecidas = {}
                self._nomes_placas = {}
                self._sessao_inicio = time.time()
                self._caminhos_guardados = []
                self._fatiamentos_ativos = 0
                self._ultimo_unico = False
                self._zerar_rajada()
                self._ultimo_fatiamento = None
                self._ultimo_fatiamento_em = 0.0
                self.post_message(
                    {"type": "nome_projeto", "nome": "",
                     "projeto_novo": True}
                )
            elif nome in ("ObjectAdded", "ObjectRenamed"):
                # Prioridade 2: objeto na placa, se for nome de
                # verdade (não "result"). Nunca atropela nome de
                # arquivo já conhecido - só guarda para quando o
                # projeto não tiver nome.
                candidato = _limpar_nome_peca(getattr(ctx, "name", None))
                if candidato or nome == "ObjectRenamed":
                    self._nome_objeto = candidato
                if (not self._nome_projeto
                        or self._projeto_esta_modificado()) and (
                    candidato or nome == "ObjectRenamed"
                ):
                    self.post_message(
                        {"type": "nome_projeto", "nome": candidato or ""}
                    )
            elif nome == "PlateDeleted":
                # Excluir placa renumera as seguintes: memória e
                # lote por número deixam de valer. O próximo
                # fatiamento reconstrói pelos eventos/disco.
                self._mesas_conhecidas = {}
                self._lote_mesas = {}
                self._nomes_placas = {}
                self._zerar_rajada()
            elif nome in ("PlateCreated", "PlateSelected",
                          "PlateRenamed"):
                # Nome da placa (se o evento o trouxer) para a
                # lista do dropdown; seleção em si não decide
                # nada (ver abaixo).
                indice = getattr(ctx, "index", -1)
                nome_placa = _limpar_nome_placa(
                    getattr(ctx, "name", None)
                )
                if nome_placa and isinstance(indice, int) \
                        and indice >= 0:
                    self._nomes_placas[indice] = nome_placa
                # Seleção/criação de placa NÃO decide mais nada:
                # no Orca real (2.5.5) a seleção interna entre
                # placas do "fatiar tudo" é indistinguível de
                # clique manual pelos eventos documentados, e
                # usar o clique como "fatiar a placa" fez o
                # lote inteiro virar uma placa só (0,25 g).
                # Quem decide lote x placa única é a rajada
                # (tempo entre conclusões/inícios), não o clique.
                pass
            elif nome == "SliceStarted":
                # Rajada: job começando em paralelo ou logo
                # depois da conclusão anterior é a máquina
                # emendando as placas do "fatiar tudo" (sem
                # clique no meio). Com pausa de clique antes,
                # é fatiamento individual - conclusão isolada
                # mostra só aquela placa.
                agora = time.monotonic()
                self._proxima_rajada = (
                    self._fatiamentos_ativos > 0
                    or (
                        self._ultima_conclusao_em
                        and agora - self._ultima_conclusao_em
                        <= _JANELA_INICIO_RAJADA_S
                    )
                )
                self._fatiamentos_ativos += 1
                # ctx.name = nome do modelo no início do fatiamento:
                # é nome de objeto (prioridade 2), não de arquivo.
                # Com várias mesas, cada início pode trazer o objeto
                # daquela mesa: só guarda o primeiro nome válido do
                # lote, para o nome não trocar de mesa em mesa.
                candidato = _limpar_nome_peca(getattr(ctx, "name", None))
                if self._modo_lote and self._lote_mesas:
                    candidato = None
                if candidato:
                    self._nome_objeto = candidato
                    if not self._nome_projeto or \
                            self._projeto_esta_modificado():
                        self.post_message(
                            {"type": "nome_projeto", "nome": candidato}
                        )
            elif nome == "GCodeExportFinished":
                caminho = (getattr(ctx, "msg", "") or "").splitlines()
                caminho = caminho[0].strip() if caminho else ""
                # Só lê o G-code temporário do fatiamento, nunca um
                # arquivo exportado manualmente pelo usuário.
                if caminho and os.path.abspath(caminho).startswith(
                    os.path.abspath(_RAIZ_TEMP)
                ):
                    indice = getattr(ctx, "index", -1)
                    self._caminhos_guardados.append(
                        (caminho, indice if isinstance(indice, int) else -1)
                    )
            elif nome == "SlicingJobComplete":
                self._fatiamentos_ativos = max(
                    0, self._fatiamentos_ativos - 1
                )
                codigo = getattr(ctx, "code", None)
                codigo = getattr(codigo, "name", None) or str(codigo)
                if codigo.split(".")[-1] == "Ok" and \
                        self._caminhos_guardados:
                    # Lê as mesas exportadas desde a última
                    # conclusão. Refatiar a mesma mesa substitui
                    # os valores dela, sem somar de novo; a
                    # pasta temporária não entra na identidade
                    # (muda entre jobs).
                    caminhos, self._caminhos_guardados = \
                        self._caminhos_guardados, []
                    exportadas = {}
                    for caminho, indice in caminhos:
                        try:
                            dados_mesa = ler_arquivo_gcode(caminho)
                            mtime = os.path.getmtime(caminho)
                        except OSError:
                            continue
                        if not dados_mesa:
                            continue
                        exportadas[_chave_mesa(caminho, indice)] = \
                            dados_mesa
                        numero = _numero_placa(caminho)
                        if numero is not None:
                            self._mesas_conhecidas[numero] = (
                                dados_mesa, mtime
                            )
                    # Rajada ou isolada? Rajada ("fatiar
                    # tudo"): várias mesas na mesma conclusão,
                    # job começado emendado na conclusão
                    # anterior, ou conclusão de placa distinta
                    # logo depois da anterior. Isolada: uma
                    # placa com pausa de clique antes - mostra
                    # só ela, substituindo a leitura (fatiar
                    # individual toda hora não soma as
                    # anteriores). Refatiar a MESMA placa em
                    # sequência rápida continua isolada: a
                    # mesa substitui os valores dela.
                    agora = time.monotonic()
                    chaves = set(exportadas)
                    desde_ultima = (
                        agora - self._ultima_conclusao_em
                        if self._ultima_conclusao_em else None
                    )
                    rajada = bool(
                        len(exportadas) >= 2
                        or self._proxima_rajada
                        or (
                            desde_ultima is not None
                            and desde_ultima <= _JANELA_RAJADA_S
                            and self._ultima_conclusao_mesas
                            and not chaves.issubset(
                                self._ultima_conclusao_mesas
                            )
                        )
                    )
                    self._proxima_rajada = False
                    self._ultima_conclusao_em = agora
                    self._ultima_conclusao_mesas = chaves
                    self._modo_lote = rajada
                    if rajada:
                        # Lote: mesas conhecidas da sessão +
                        # exportadas agora + plate_N recentes
                        # do disco. Placa pulada pelo Orca
                        # entra pela memória; evento perdido
                        # entra pela varredura, com corte no
                        # início da sessão/projeto.
                        lote = {
                            ("placa", numero): dados_mesa
                            for numero, (dados_mesa, _mt)
                            in self._mesas_conhecidas.items()
                        }
                        desde = self._sessao_inicio - 120.0
                        for caminho, _indice in caminhos:
                            for chave, dados_mesa in \
                                    _irmaos_recentes(
                                        caminho, desde=desde
                                    ).items():
                                lote.setdefault(chave, dados_mesa)
                                if chave[0] == "placa" and \
                                        chave[1] not in \
                                        self._mesas_conhecidas:
                                    self._mesas_conhecidas[chave[1]] = (
                                        dados_mesa, time.time()
                                    )
                        lote.update(exportadas)
                    else:
                        lote = dict(exportadas)
                    self._lote_mesas = lote
                    self._ultimo_unico = len(self._lote_mesas) <= 1
                    # Ordem das mesas para o nome vir da primeira.
                    ordenadas = [
                        self._lote_mesas[chave]
                        for chave in sorted(
                            self._lote_mesas, key=_ordem_mesa
                        )
                    ]
                    dados = _com_detalhe_placas(
                        self._completar_nome(
                            somar_fatiamentos(ordenadas)
                        ),
                        self._lote_mesas, self._nomes_placas,
                    )
                    if dados:
                        self._ultimo_fatiamento = dados
                        self._ultimo_fatiamento_em = time.time()
                        self.post_message(
                            {"type": "fatiamento", "dados": dados}
                        )
                    self._lote_ultimo_fim = time.monotonic()
                    self._agendar_releitura()
                else:
                    self._caminhos_guardados = []
                    # Conclusão sem exportação: placa pulada
                    # pelo Orca (já fatiada, sem mudança). Em
                    # rajada (emendada ou logo após a anterior)
                    # é o "fatiar tudo" passando pelas placas
                    # puladas: a conta é a soma das conhecidas.
                    # Isolada, não mexe na leitura atual - uma
                    # placa pulada sozinha não vira lote.
                    agora = time.monotonic()
                    rajada_vazia = bool(
                        codigo.split(".")[-1] == "Ok"
                        and (
                            self._proxima_rajada
                            or (
                                self._ultima_conclusao_em
                                and agora
                                - self._ultima_conclusao_em
                                <= _JANELA_RAJADA_S
                            )
                        )
                    )
                    self._proxima_rajada = False
                    if codigo.split(".")[-1] == "Ok":
                        self._ultima_conclusao_em = agora
                        self._ultima_conclusao_mesas = set()
                    if rajada_vazia and self._mesas_conhecidas:
                        self._modo_lote = True
                        self._lote_mesas = {
                            ("placa", numero): dados_mesa
                            for numero, (dados_mesa, _mt)
                            in self._mesas_conhecidas.items()
                        }
                        dados = _com_detalhe_placas(
                            self._completar_nome(
                                somar_fatiamentos([
                                    self._lote_mesas[chave]
                                    for chave in sorted(
                                        self._lote_mesas,
                                        key=_ordem_mesa,
                                    )
                                ])
                            ),
                            self._lote_mesas, self._nomes_placas,
                        )
                        if dados:
                            self._ultimo_fatiamento = dados
                            self._ultimo_fatiamento_em = time.time()
                            self._ultimo_unico = \
                                len(self._lote_mesas) <= 1
                            self.post_message(
                                {"type": "fatiamento", "dados": dados}
                            )
                    self._lote_ultimo_fim = time.monotonic()
                    if codigo.split(".")[-1] == "Ok":
                        self._agendar_releitura()
        except Exception:
            pass  # nunca travar o Orca por erro de leitura

    def _agendar_releitura(self):
        """Agenda a consolidação tardia do lote na página.

        A página espera alguns segundos (debounce pelo token:
        só a última conclusão vale) e pede a releitura; se o
        "fatiar tudo" ainda estava exportando mesas quando a
        conclusão chegou, a soma se corrige sozinha.
        """
        self._releitura_token += 1
        self.post_message({
            "type": "agendar_releitura",
            "token": self._releitura_token,
            "espera_ms": _RELEITURA_AGENDADA_MS,
        })

    def _consolidar_disco(self, somente_se_mudar=False,
                          pelo_botao=False):
        """Relê o disco respeitando rajada x placa única.

        Lote ("fatiar tudo"): plate_N recentes de toda a raiz
        temporária unidos às mesas conhecidas, arquivo mais
        novo manda nos valores de cada placa. Placa única:
        só a mesa do arquivo mais novo - arquivo velho de
        outra placa não entra. Quem decide: pelo botão "Ler
        último fatiamento", o agrupamento por horário dos
        arquivos recentes (rajada de 2+ mesas = lote, arquivo
        isolado = placa única); na releitura agendada, o modo
        da última conclusão, subindo para lote só se o disco
        mostrar rajada exportada depois dela (evento perdido).
        Com somente_se_mudar, só avisa a página se
        mesas/gramas/tempo/preço mudarem - a releitura
        agendada não atropela edição manual feita nos
        segundos de espera. Devolve True se enviou.
        """
        try:
            detalhe = ler_lote_recente_detalhado(
                desde=self._sessao_inicio - 120.0
            )
        except Exception:
            detalhe = {"dados": {}, "mtime": 0.0,
                       "mesas": {}, "mtimes": {}}
        disco = dict(detalhe["mesas"])
        mtimes_disco = dict(detalhe["mtimes"])
        if not disco and not self._mesas_conhecidas:
            return False
        cluster = _cluster_rajada(mtimes_disco)
        if pelo_botao:
            lote_modo = len(cluster) >= 2
        elif self._modo_lote:
            lote_modo = True
        else:
            # Isolada não vira lote por arquivo velho: só se
            # uma rajada de arquivos foi exportada depois da
            # conclusão mostrada (mesa do lote chegou atrasada
            # ou o evento dela se perdeu).
            lote_modo = bool(
                len(cluster) >= 2
                and mtimes_disco
                and max(mtimes_disco.values())
                > self._ultimo_fatiamento_em - 2.0
                and any(
                    mtimes_disco.get(chave, 0.0)
                    > self._ultimo_fatiamento_em - 2.0
                    for chave in cluster
                    if chave not in self._lote_mesas
                )
            )
        if lote_modo:
            mesas = dict(disco)
            mtimes = dict(mtimes_disco)
            for numero, (dados_mesa, mt) in \
                    self._mesas_conhecidas.items():
                chave = ("placa", numero)
                if mtimes.get(chave, 0.0) < mt:
                    mesas[chave] = dados_mesa
                    mtimes[chave] = mt
        elif disco:
            chave = max(mtimes_disco, key=mtimes_disco.get)
            mesas = {chave: disco[chave]}
            mtimes = {chave: mtimes_disco[chave]}
        else:
            return False
        if not mesas:
            return False
        for chave, dados_mesa in mesas.items():
            if chave[0] == "placa":
                atual = self._mesas_conhecidas.get(chave[1])
                if atual is None or \
                        mtimes.get(chave, 0.0) >= atual[1]:
                    self._mesas_conhecidas[chave[1]] = (
                        dados_mesa, mtimes.get(chave, time.time())
                    )
        dados = _com_detalhe_placas(
            self._completar_nome(somar_fatiamentos([
                mesas[chave]
                for chave in sorted(mesas, key=_ordem_mesa)
            ])),
            mesas, self._nomes_placas,
        )
        if not dados:
            return False
        anterior = self._ultimo_fatiamento or {}
        mudou = any(
            dados.get(k) != anterior.get(k)
            for k in ("mesas", "gramas", "segundos", "preco_kg")
        )
        self._modo_lote = lote_modo
        self._lote_mesas = dict(mesas)
        self._ultimo_unico = len(mesas) <= 1
        if somente_se_mudar and not mudou:
            return False
        self._ultimo_fatiamento = dados
        self._ultimo_fatiamento_em = max(
            [time.time()] + list(mtimes.values())
        )
        self.post_message({"type": "fatiamento", "dados": dados})
        return True

    def _projeto_esta_modificado(self):
        """Projeto mexido e não salvo (o asterisco do título)?

        Documentado no Host (Orca 2.5): plater() expõe
        is_project_dirty(). Consulta ao vivo primeiro; se o
        host não responder (cedo demais), vale o estado
        acompanhado pelos eventos ProjectDirtyChanged/
        ProjectOpened/ProjectAfterSave.
        """
        try:
            sujo = orca.host.plater().is_project_dirty()
            if isinstance(sujo, bool):
                self._projeto_modificado = sujo
                return sujo
        except Exception:
            pass
        return bool(getattr(self, "_projeto_modificado", False))

    def _nome_sugerido_atual(self):
        """Sugestão de nome agora, na prioridade definida.

        Projeto salvo manda; com asterisco (modificado e não
        salvo) o nome do projeto é ignorado e vale o objeto
        na placa; sem objeto válido, vazio (placeholder).
        """
        return (
            self._nome_do_projeto_host()
            or self._nome_objeto
            or self._nome_do_modelo()
            or ""
        )

    def _nome_do_projeto_host(self):
        """Nome do projeto/arquivo aberto, tentando o host.

        A documentação do Host (Orca 2.5) só promete no Plater
        model()/is_project_dirty()/is_presets_dirty()/
        inside_snapshot_capture() - nome do projeto NÃO está na
        lista. Por isso aqui é só tentativa defensiva: se alguma
        versão expuser get_project_name/project_name/caminho do
        3MF (nomes que existem no C++ do Plater), aproveita;
        qualquer erro ou ausência vira None. A rota documentada
        mesmo é o evento ProjectOpened (ctx.name), guardado em
        _nome_projeto.
        """
        if self._projeto_esta_modificado():
            # Asterisco: o projeto foi mexido e não salvo, os
            # objetos podem já ser de outra peça - o nome do
            # projeto não manda até salvar de novo. O nome
            # guardado fica, para voltar ao salvar.
            return None
        if self._nome_projeto:
            return self._nome_projeto
        metodos = (
            "get_project_name", "project_name", "get_project_filename",
            "project_filename", "get_project_path", "project_path",
            "get_filename", "filename", "get_title", "title", "name",
        )
        try:
            fontes = []
            try:
                fontes.append(orca.host.plater())
            except Exception:
                pass
            try:
                fontes.append(orca.host.model())
            except Exception:
                pass
            for fonte in fontes:
                for metodo in metodos:
                    try:
                        valor = getattr(fonte, metodo, None)
                        if callable(valor):
                            valor = valor()
                        candidato = _limpar_nome_peca(valor)
                        if candidato:
                            self._nome_projeto = candidato
                            return candidato
                    except Exception:
                        continue
        except Exception:
            pass
        return None

    def _nome_do_modelo(self):
        """Reserva: nome do objeto aberto no Orca, via API do host.

        Documentado: Model.objects() -> ModelObject com volumes()
        -> ModelVolume.name (exemplo oficial usa vol.name). Tudo
        defensivo: qualquer erro vira None e a sugestão não aparece.
        """
        try:
            modelo = orca.host.model()
            objetos = getattr(modelo, "objects", None)
            if callable(objetos):
                objetos = objetos()
            if objetos is None:
                objetos = modelo
            for obj in objetos:
                nome = _limpar_nome_peca(getattr(obj, "name", None))
                if nome:
                    return nome
                volumes = getattr(obj, "volumes", None)
                if callable(volumes):
                    volumes = volumes()
                for vol in volumes or []:
                    nome = _limpar_nome_peca(getattr(vol, "name", None))
                    if nome:
                        return nome
        except Exception:
            pass
        return None

    def _completar_nome(self, dados):
        # Prioridade da sugestão de nome:
        # 1) nome do arquivo/projeto aberto, SE salvo (com
        #    asterisco de modificado ele é ignorado);
        # 2) nome do objeto na placa (G-code, objeto de evento,
        #    objeto/volume do modelo);
        # 3) nada: sem nome_sugerido, campo vazio com o
        #    placeholder - nenhum nome inventado.
        # Tudo passa pelo filtro de nome genérico. Recalcula a
        # cada envio, para acompanhar troca de projeto mesmo com
        # o fatiamento em cache.
        if not dados:
            return dados
        nome = (
            self._nome_do_projeto_host()
            or dados.get("nome_objeto")
            or self._nome_objeto
            or self._nome_do_modelo()
        )
        if nome:
            dados["nome_sugerido"] = nome
        else:
            dados.pop("nome_sugerido", None)
        return dados

    def _enviar_ultimo(self):
        # "Ler último fatiamento": relê os arquivos e decide
        # pelo agrupamento por horário - rajada recente soma
        # disco + memória (vence leitura presa, ex.: lote que
        # só somou parte das placas); arquivo isolado mostra
        # só aquela placa. Sem nada no disco/memória, vale a
        # leitura em cache; sem cache, avisa que não há
        # fatiamento.
        if self._consolidar_disco(pelo_botao=True):
            return
        if self._ultimo_fatiamento:
            self.post_message({
                "type": "fatiamento",
                "dados": self._completar_nome(
                    self._ultimo_fatiamento
                ),
            })
        else:
            self.post_message({"type": "sem_fatiamento"})

    def on_message(self, data):
        if not isinstance(data, dict):
            return
        tipo = data.get("type")
        if tipo == "pronto":
            dados = self._ler_config()
            valores = {chave: dados[chave] for chave in PADRAO}
            valores["idioma_manual"] = dados.get("idioma_manual", False)
            valores["moeda_manual"] = dados.get("moeda_manual", False)
            self.post_message(
                {"type": "config", "valores": valores, "pecas": dados["pecas_salvas"]}
            )
            if self._ultimo_fatiamento:
                self.post_message(
                    {
                        "type": "fatiamento",
                        "dados": self._completar_nome(
                            self._ultimo_fatiamento
                        ),
                    }
                )
            else:
                # Abrir a aba já sugere o nome na prioridade
                # definida (arquivo > objeto), mesmo antes de fatiar;
                # sem nenhum, avisa vazio para limpar sugestão
                # velha e mostrar o placeholder.
                nome = (
                    self._nome_do_projeto_host()
                    or self._nome_objeto
                    or self._nome_do_modelo()
                )
                self.post_message(
                    {"type": "nome_projeto", "nome": nome or ""}
                )
        elif tipo == "atualizar":
            self._enviar_ultimo()
        elif tipo == "releitura_agendada":
            # Consolidação tardia pedida pela página após uma
            # conclusão. Token velho (conclusão mais nova já
            # agendou outra) é ignorado; com fatiamento ainda
            # ativo, reagenda em vez de consolidar no meio.
            if data.get("token") == self._releitura_token:
                if self._fatiamentos_ativos > 0:
                    self._agendar_releitura()
                else:
                    self._consolidar_disco(somente_se_mudar=True)
        elif tipo == "salvar":
            valores = data.get("valores")
            if isinstance(valores, dict):
                dados = self._ler_config()  # preserva as peças salvas
                for chave in PADRAO:
                    if chave in _CAMPOS_TEXTO:
                        dados[chave] = str(valores.get(chave, PADRAO[chave]))
                        continue
                    try:
                        dados[chave] = float(valores.get(chave, PADRAO[chave]))
                    except (TypeError, ValueError):
                        dados[chave] = PADRAO[chave]
                dados["idioma_manual"] = (
                    valores.get("idioma_manual") is True
                )
                dados["moeda_manual"] = (
                    valores.get("moeda_manual") is True
                )
                self._gravar_config(dados)
        elif tipo == "salvar_peca":
            dados = self._ler_config()
            nome = str(data.get("nome", "")).strip()[:80]
            if not nome:
                self._enviar_pecas(dados, "aviso_sem_nome")
                return
            try:
                custo = float(data.get("custo", 0))
                preco = float(data.get("preco", 0))
            except (TypeError, ValueError):
                custo = preco = 0.0
            peca = {
                "nome": nome,
                "valores": _limpar_valores(data.get("valores")),
                "custo": custo,
                "preco": preco,
                "data": datetime.datetime.now().isoformat(timespec="seconds"),
            }
            pecas = dados["pecas_salvas"]
            for i, existente in enumerate(pecas):
                if existente["nome"].casefold() == nome.casefold():
                    pecas[i] = peca
                    self._gravar_config(dados)
                    self._enviar_pecas(dados, "aviso_atualizada")
                    return
            if len(pecas) >= MAX_PECAS:
                self._enviar_pecas(dados, "aviso_limite")
                return
            pecas.append(peca)
            self._gravar_config(dados)
            self._enviar_pecas(dados, "aviso_salva")
        elif tipo == "importar_backup":
            # Backup exportado pela própria calculadora (peças
            # salvas + configurações). Mescla sem apagar nada:
            # nome repetido atualiza aquela peça (igual ao
            # Salvar peça), nome novo entra até o limite de
            # 200, e as configurações do arquivo são aplicadas
            # (validadas campo a campo). Arquivo inválido não
            # muda nem apaga nada.
            backup = data.get("backup")
            if (
                not isinstance(backup, dict)
                or not isinstance(backup.get("pecas_salvas"), list)
            ):
                dados = self._ler_config()
                self._enviar_pecas(
                    dados, "aviso_importacao_invalida"
                )
                return
            dados = self._ler_config()
            importadas = _limpar_pecas(backup.get("pecas_salvas"))
            novas = atualizadas = ignoradas = 0
            pecas = dados["pecas_salvas"]
            for peca in importadas:
                for i, existente in enumerate(pecas):
                    if existente["nome"].casefold() == \
                            peca["nome"].casefold():
                        pecas[i] = peca
                        atualizadas += 1
                        break
                else:
                    if len(pecas) >= MAX_PECAS:
                        ignoradas += 1
                    else:
                        pecas.append(peca)
                        novas += 1
            config = backup.get("configuracoes")
            if isinstance(config, dict):
                for chave in PADRAO:
                    if chave not in config:
                        continue
                    if chave in _CAMPOS_TEXTO:
                        valor = str(config[chave])
                        if chave == "idioma" and valor not in _IDIOMAS:
                            continue
                        dados[chave] = valor
                    else:
                        try:
                            dados[chave] = float(config[chave])
                        except (TypeError, ValueError):
                            pass
                if isinstance(config.get("idioma_manual"), bool):
                    dados["idioma_manual"] = config["idioma_manual"]
                if isinstance(config.get("moeda_manual"), bool):
                    dados["moeda_manual"] = config["moeda_manual"]
            self._gravar_config(dados)
            valores = {chave: dados[chave] for chave in PADRAO}
            valores["idioma_manual"] = dados.get("idioma_manual", False)
            valores["moeda_manual"] = dados.get("moeda_manual", False)
            self.post_message(
                {"type": "config", "valores": valores,
                 "pecas": dados["pecas_salvas"],
                 "manter_leitura": True}
            )
            self._enviar_pecas(
                dados, "aviso_importadas",
                {"novas": novas, "atualizadas": atualizadas},
            )
        elif tipo == "excluir_peca":
            dados = self._ler_config()
            nome = str(data.get("nome", "")).strip().casefold()
            dados["pecas_salvas"] = [
                p for p in dados["pecas_salvas"] if p["nome"].casefold() != nome
            ]
            self._gravar_config(dados)
            self._enviar_pecas(dados, "aviso_excluida")


@orca.plugin
class CalculadoraPrecosPlugin(orca.base):
    def register_capabilities(self):
        # Permissões mínimas: ler a pasta temporária de fatiamento do
        # Orca (onde fica o G-code gerado ao fatiar) e escrever um
        # único arquivo SVG temporário, o ícone da aba. Sem rede.
        try:
            orca.request_permissions(
                fs_read=[_PADRAO_LEITURA], fs_write=[_ICONE_CAMINHO]
            )
        except Exception:
            try:
                orca.request_permissions(fs_read=[_PADRAO_LEITURA])
            except Exception:
                pass
        orca.register_capability(CalculadoraPage)
