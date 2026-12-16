import os
import secrets
import hashlib
import hmac
import re
import ssl
import truststore
import httpx

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urljoin


# ==========================================
# CONFIGURAÇÕES DO PROTEGEBOLETOS
# ==========================================

# Chave interna da demonstração. É recriada a cada inicialização do servidor.
CHAVE_DEMO = secrets.token_bytes(32)

# Armazenamento temporário dos boletos
boletos_por_token = {}

# Controle de tentativas
MAX_TENTATIVAS = 3
TEMPO_BLOQUEIO = timedelta(minutes=15)

# Limite máximo do PDF: 15 MB
TAMANHO_MAXIMO_PDF = 15 * 1024 * 1024

# Lista restrita usada somente pela função de obtenção direta de PDF da Origo.
# O fluxo de demonstração com redirecionamento do navegador não usa essa lista.
DOMINIOS_PERMITIDOS = {
    d.strip().lower()
    for d in os.getenv("BOLETO_ALLOWED_DOMAINS", "boletos.exemplo.com.br").split(",")
    if d.strip()
}

DOMINIOS_REDIRECIONAMENTO_PERMITIDOS = {
    d.strip().lower()
    for d in os.getenv("BOLETO_ALLOWED_REDIRECT_DOMAINS", "boletos.exemplo.com.br").split(",")
    if d.strip()
}


# ==========================================
# VALIDAÇÃO DOS ENDEREÇOS
# ==========================================

def validar_endereco_https(url, dominios_autorizados):
    """Valida HTTPS e exige que o domínio esteja numa lista explícita."""
    try:
        partes = urlsplit(str(url).strip())
        porta = partes.port
    except ValueError as erro:
        raise ValueError("Endereço de boleto inválido.") from erro

    dominio = (partes.hostname or "").lower().rstrip(".")

    if partes.scheme.lower() != "https":
        raise ValueError("O endereço precisa utilizar HTTPS.")

    if not dominio or dominio not in dominios_autorizados:
        raise ValueError(
            f"Domínio ainda não autorizado: {dominio or 'desconhecido'}"
        )

    if porta not in (None, 443):
        raise ValueError("Porta não autorizada.")

    if partes.username or partes.password:
        raise ValueError("Credenciais no endereço não são permitidas.")

    return dominio


def validar_link_original(url):
    """Valida links HTTPS recebidos de planilhas de instituições confiáveis.

    Para a demonstração, aceita domínios HTTPS diversos, sem credenciais
    embutidas e sem portas alternativas. Em produção, a empresa deve aplicar
    uma lista de domínios autorizados por instituição.
    """
    try:
        partes = urlsplit(str(url).strip())
        porta = partes.port
    except ValueError as erro:
        raise ValueError("Endereço original inválido.") from erro

    dominio = (partes.hostname or "").lower().rstrip(".")

    if partes.scheme.lower() != "https":
        raise ValueError("O link original precisa utilizar HTTPS.")

    if not dominio:
        raise ValueError("O link original não possui um domínio válido.")

    if partes.username or partes.password:
        raise ValueError(
            "O link original não pode conter credenciais embutidas."
        )

    if porta not in (None, 443):
        raise ValueError("O link original utiliza uma porta não permitida.")

    # Não aceitar nomes locais nem endereços IP como links de boleto.
    if dominio == "localhost" or dominio.endswith((".localhost", ".local", ".internal")):
        raise ValueError("O link original não pode apontar para um endereço local.")

    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", dominio):
        raise ValueError("O link original deve utilizar um nome de domínio HTTPS.")

    return dominio


# ==========================================
# GERAÇÃO E VALIDAÇÃO DOS TOKENS
# ==========================================

def gerar_token():
    return secrets.token_urlsafe(32)


def normalizar_codigo(codigo):
    codigo = re.sub(r"[^A-Z0-9]", "", str(codigo).upper())

    if len(codigo) != 4:
        raise ValueError("O código deve possuir quatro caracteres.")

    return codigo


def gerar_verificador_codigo(codigo):
    codigo = normalizar_codigo(codigo)

    return hmac.new(
        CHAVE_DEMO,
        codigo.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def conferir_codigo(codigo, verificador):
    try:
        verificador_informado = gerar_verificador_codigo(codigo)
    except ValueError:
        return False

    return hmac.compare_digest(verificador_informado, verificador)


# ==========================================
# CADASTRO DOS BOLETOS
# ==========================================

def registrar_boleto(nome, documento, link_original):
    documento = re.sub(r"[^A-Z0-9]", "", str(documento).upper())

    if len(documento) not in (11, 14):
        raise ValueError("Documento com formato inválido.")

    link_original = str(link_original).strip()
    validar_link_original(link_original)

    codigo = documento[:4]
    token = gerar_token()

    boletos_por_token[token] = {
        "nome": str(nome),
        "link_original": link_original,
        "verificador_codigo": gerar_verificador_codigo(codigo),
        "tentativas_falhas": 0,
        "bloqueado_ate": None,
    }

    return token


def registrar_boletos_da_planilha(registros):
    registros = list(registros)

    if not registros:
        raise ValueError("A planilha não possui registros.")

    # Primeiro valida todos os registros; só depois cria os tokens.
    for numero, registro in enumerate(registros, start=1):
        situacao = registro.get("SituacaoDocumento", "")

        if situacao not in ("CPF válido", "CNPJ válido"):
            raise ValueError(f"Registro {numero}: documento inválido.")

        nome = str(registro.get("Nome", "")).strip()
        documento = str(registro.get("Cpf", "")).strip()
        link = str(registro.get("Var2", "")).strip()

        if not nome:
            raise ValueError(f"Registro {numero}: nome não informado.")

        if not documento:
            raise ValueError(f"Registro {numero}: documento não informado.")

        try:
            validar_link_original(link)
        except ValueError as erro:
            raise ValueError(f"Registro {numero}: {erro}") from erro

    resultado = []

    for registro in registros:
        token = registrar_boleto(
            nome=registro["Nome"],
            documento=registro["Cpf"],
            link_original=registro["Var2"],
        )

        resultado.append({
            "nome": registro["Nome"],
            "token": token,
        })

    return resultado


# ==========================================
# CONTROLE DE TENTATIVAS
# ==========================================

def acesso_bloqueado(token):
    boleto = boletos_por_token.get(token)

    if boleto is None:
        return True

    bloqueado_ate = boleto["bloqueado_ate"]

    if bloqueado_ate is None:
        return False

    agora = datetime.now(timezone.utc)

    if agora >= bloqueado_ate:
        boleto["tentativas_falhas"] = 0
        boleto["bloqueado_ate"] = None
        return False

    return True


def registrar_tentativa_falha(token):
    boleto = boletos_por_token.get(token)

    if boleto is None:
        return False

    boleto["tentativas_falhas"] += 1

    if boleto["tentativas_falhas"] >= MAX_TENTATIVAS:
        boleto["bloqueado_ate"] = (
            datetime.now(timezone.utc) + TEMPO_BLOQUEIO
        )
        return True

    return False


# ==========================================
# OBTENÇÃO DIRETA DE PDF (FLUXO ORIGO)
# ==========================================

async def obter_pdf_boleto(link_original):
    """Busca PDF diretamente quando o fornecedor entrega um PDF ao servidor.

    Esta função mantém a validação restrita à Origo e aos destinos que foram
    observados. Para a demonstração genérica com múltiplos bancos, a rota do
    main.py deve usar RedirectResponse após a autenticação, não esta função.
    """
    url_atual = str(link_original).strip()

    validar_endereco_https(url_atual, DOMINIOS_PERMITIDOS)

    dominios_autorizados = (
        DOMINIOS_PERMITIDOS | DOMINIOS_REDIRECIONAMENTO_PERMITIDOS
    )

    timeout = httpx.Timeout(30.0, connect=10.0)

    try:
        contexto_ssl = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            verify=contexto_ssl,
        ) as cliente:
            conteudo = bytearray()
            resposta = None

            for _ in range(4):
                requisicao = cliente.build_request(
                    "GET",
                    url_atual,
                    headers={"Accept": "application/pdf"},
                )

                resposta = await cliente.send(requisicao, stream=True)

                if resposta.status_code in (301, 302, 303, 307, 308):
                    destino_original = resposta.headers.get("location", "")
                    await resposta.aclose()
                    resposta = None

                    if not destino_original:
                        raise ValueError(
                            "Redirecionamento sem endereço de destino."
                        )

                    novo_endereco = urljoin(url_atual, destino_original)
                    partes_destino = urlsplit(novo_endereco)
                    dominio_destino = (
                        partes_destino.hostname or ""
                    ).lower().rstrip(".")

                    print(
                        "[ProtegeBoletos] Redirecionamento detectado. "
                        "Domínio de destino:",
                        dominio_destino,
                    )

                    validar_endereco_https(
                        novo_endereco,
                        dominios_autorizados,
                    )

                    url_atual = novo_endereco
                    continue

                break
            else:
                raise ValueError("Limite de redirecionamentos excedido.")

            try:
                if resposta.status_code != 200:
                    raise ValueError(
                        f"Não foi possível obter o boleto. "
                        f"Resposta HTTP: {resposta.status_code}"
                    )

                tamanho = resposta.headers.get("content-length")
                tipo_conteudo = resposta.headers.get(
                    "content-type", "não informado"
                )
                status_final = resposta.status_code

                if tamanho and tamanho.isdigit():
                    if int(tamanho) > TAMANHO_MAXIMO_PDF:
                        raise ValueError("O PDF ultrapassa o limite de 15 MB.")

                async for bloco in resposta.aiter_bytes():
                    conteudo.extend(bloco)
                    if len(conteudo) > TAMANHO_MAXIMO_PDF:
                        raise ValueError("O PDF ultrapassa o limite de 15 MB.")
            finally:
                if resposta is not None:
                    await resposta.aclose()

        pdf_bytes = bytes(conteudo)
        posicao_pdf = pdf_bytes.find(
            b"%PDF-", 0, min(len(pdf_bytes), 1024)
        )

        if posicao_pdf == -1:
            print("\n[ProtegeBoletos] Diagnóstico da resposta recebida:")
            print("Status HTTP:", status_final)
            print("Content-Type:", tipo_conteudo)
            print("Tamanho recebido:", len(pdf_bytes), "bytes")

            pagina_html = pdf_bytes[:8000].decode(
                "utf-8", errors="replace"
            )
            titulo = re.search(
                r"<title[^>]*>(.*?)</title>",
                pagina_html,
                flags=re.IGNORECASE | re.DOTALL,
            )

            if titulo:
                titulo_limpo = re.sub(
                    r"\s+", " ", titulo.group(1)
                ).strip()
                print("Título da página:", titulo_limpo[:150])
            else:
                print("Título da página: não encontrado")

            print(
                "Possui iframe:",
                bool(re.search(r"<iframe", pagina_html, re.I)),
            )
            print(
                "Possui visualizador PDF:",
                "application/pdf" in pagina_html.lower(),
            )
            print(
                "Possui JavaScript:",
                bool(re.search(r"<script", pagina_html, re.I)),
            )
            print(
                "Possui formulário:",
                bool(re.search(r"<form", pagina_html, re.I)),
            )
            print(
                "Possui indicação de login:",
                bool(re.search(r"login|sign in|autentica", pagina_html, re.I)),
            )

            raise ValueError(
                "O servidor respondeu, mas não entregou um PDF reconhecível."
            )

        if posicao_pdf > 0:
            pdf_bytes = pdf_bytes[posicao_pdf:]

        return pdf_bytes

    except httpx.TimeoutException as erro:
        raise ValueError(
            "O tempo de consulta do boleto foi excedido."
        ) from erro

    except httpx.RequestError as erro:
        raise ValueError(
            "Não foi possível acessar o endereço do boleto."
        ) from erro
