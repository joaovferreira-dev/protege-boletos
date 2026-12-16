from pathlib import Path

from io import BytesIO
import base64
import binascii
from html import escape
import hmac
import os
from urllib.parse import urlsplit

import pandas as pd

from fastapi import (

    FastAPI,

    Request,

    UploadFile,

    File,

    Form,

    HTTPException

)

from fastapi.templating import Jinja2Templates

from fastapi.staticfiles import StaticFiles

from fastapi.responses import StreamingResponse, RedirectResponse, Response, HTMLResponse

from validacoes import validar_documento

from boletos import (

    registrar_boletos_da_planilha,

    boletos_por_token,

    conferir_codigo,

    acesso_bloqueado,

    registrar_tentativa_falha,

    obter_pdf_boleto

)

# Identifica a pasta onde está este arquivo

BASE_DIR = Path(__file__).resolve().parent

# Colunas necessárias para importar uma planilha    

COLUNAS_OBRIGATORIAS = [

    "Nome",

    "Telefone",

    "Cpf",

    "Var1",

    "Var2"

]

# Limite de tamanho do arquivo: 10 MB

TAMANHO_MAXIMO = 10 * 1024 * 1024

# Configura a localização dos arquivos HTML

templates = Jinja2Templates(

    directory=str(BASE_DIR / "templates")

)

# Cria a aplicação web

app = FastAPI(

    title="ProtegeBoletos",

    description="Portal de proteção e disponibilização segura de boletos",

    version="0.1.0"

)

# O painel administrativo deve ter credenciais mesmo quando a aplicação
# estiver publicada por um túnel temporário. As páginas dos boletos continuam
# públicas para que os clientes possam validar o CPF.
USUARIO_PAINEL = os.getenv("PROTEGEBOLETOS_ADMIN_USER", "empresa")
SENHA_PAINEL = os.getenv("PROTEGEBOLETOS_ADMIN_PASSWORD", "")


@app.middleware("http")
async def proteger_painel(request: Request, call_next):
    caminho = request.url.path
    rota_publica = caminho.startswith("/boleto/") or caminho.startswith("/static/")

    if rota_publica:
        return await call_next(request)

    if not SENHA_PAINEL:
        return Response(
            "Painel desativado: configure PROTEGEBOLETOS_ADMIN_PASSWORD.",
            status_code=503,
        )

    cabecalho = request.headers.get("authorization", "")
    esquema = ""
    try:
        esquema, credenciais = cabecalho.split(" ", 1)
        usuario_senha = base64.b64decode(credenciais, validate=True).decode("utf-8")
        usuario, senha = usuario_senha.split(":", 1)
    except (ValueError, UnicodeDecodeError, binascii.Error):
        usuario = senha = ""

    usuario_valido = hmac.compare_digest(usuario, USUARIO_PAINEL)
    senha_valida = hmac.compare_digest(senha, SENHA_PAINEL)
    if esquema.lower() != "basic" or not (usuario_valido and senha_valida):
        return Response(
            "Autenticação necessária.",
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="ProtegeBoletos - equipe"'},
        )

    return await call_next(request)

# Disponibiliza os arquivos estaticos do portal

app.mount(

     "/static",

    StaticFiles(directory=str(BASE_DIR / "static")),

    name="static"

)

# Página inicial do portal

@app.get("/")

def pagina_inicial(request: Request):

    return templates.TemplateResponse(

        request=request,

        name="index.html",

        context={}

    )

# Mascara os dados, mostrando apenas os dois últimos digitos

def mascara_dado(valor):

    digitos = "".join(

        caractere

        for caractere in str(valor)

        if caractere.isdigit()

    )

    if not digitos:

        return ""

    return "*" * (len(digitos) - 2) + digitos[-2:]

# Rota para consultar o status do sistema

@app.get("/api/status")

def consultar_status():

    return {

        "mensagem": "Portal ProtegeBoletos iniciado com sucesso!",

        "status": "Funcionando"

    }

@app.post("/api/demo/gerar-planilha")
def gerar_planilha_demo(request: Request):
    """Gera novos links usando os dados e URLs originais da planilha do projeto."""
    caminho_planilha = BASE_DIR.parent / "arquivos" / "demonstracao.xlsx"
    try:
        df = pd.read_excel(
            caminho_planilha,
            dtype=str,
            keep_default_na=False,
            engine="openpyxl",
        )
    except Exception as erro:
        raise HTTPException(
            status_code=500,
            detail="Não foi possível abrir arquivos/demonstracao.xlsx.",
        ) from erro

    df.columns = [str(coluna).strip() for coluna in df.columns]
    colunas_faltantes = [coluna for coluna in COLUNAS_OBRIGATORIAS if coluna not in df.columns]
    if colunas_faltantes or df.empty:
        raise HTTPException(
            status_code=422,
            detail="A planilha demonstracao.xlsx não possui os dados necessários.",
        )

    registros = df.to_dict(orient="records")
    for registro in registros:
        registro["SituacaoDocumento"] = validar_documento(registro["Cpf"])

    documentos_invalidos = sum(
        registro["SituacaoDocumento"] not in ("CPF válido", "CNPJ válido")
        for registro in registros
    )
    if documentos_invalidos:
        raise HTTPException(
            status_code=422,
            detail=f"A planilha de demonstração contém {documentos_invalidos} documento(s) inválido(s).",
        )

    try:
        tokens = registrar_boletos_da_planilha(registros)
    except ValueError as erro:
        raise HTTPException(status_code=422, detail=str(erro)) from erro

    endereco_portal = str(request.base_url).rstrip("/")
    links = []
    for registro, item in zip(registros, tokens):
        link = f"{endereco_portal}/boleto/{item['token']}"
        registro["Var2"] = link
        codigo = "".join(
            caractere
            for caractere in registro["Cpf"].upper()
            if caractere.isalnum()
        )[:4]
        links.append({"nome": registro["Nome"], "codigo": codigo, "link": link})

    planilha = df.copy()
    planilha["Var2"] = [item["link"] for item in links]
    arquivo_excel = BytesIO()
    planilha.to_excel(arquivo_excel, index=False, engine="openpyxl")

    return {
        "arquivo": "planilha_links_demonstracao.xlsx",
        "planilha_base64": base64.b64encode(arquivo_excel.getvalue()).decode("ascii"),
        "links": links,
    }


# Recebe e valida uma planilha Excel

@app.post("/api/planilhas/validar")

async def validar_planilha(

    arquivo: UploadFile = File(...)

):

    # Verifica o nome e a extensão do arquivo

    nome_arquivo = arquivo.filename or ""

    if not nome_arquivo.lower().endswith(".xlsx"):

        raise HTTPException(

            status_code=400,

            detail="Envie um arquivo Excel com extensão .xlsx."

        )

    # Lê o arquivo na memória

    conteudo = await arquivo.read(TAMANHO_MAXIMO + 1)

    await arquivo.close()

    # Verifica o tamanho

    if len(conteudo) > TAMANHO_MAXIMO:

        raise HTTPException(

            status_code=413,

            detail="O arquivo ultrapassa o limite de 10 MB."

        )

    if not conteudo:

        raise HTTPException(

            status_code=400,

            detail="O arquivo está vazio."

        )

    # Tenta abrir a planilha

    try:

        df = pd.read_excel(

            BytesIO(conteudo),

            dtype=str,

            keep_default_na=False,

            engine="openpyxl"

        )

    except Exception as erro:

        raise HTTPException(

            status_code=400,

            detail="Não foi possível ler a planilha Excel."

        ) from erro

    # Limpa espaços extras dos nomes das colunas

    df.columns = [str(coluna).strip() for coluna in df.columns]

    # Verifica se existem nomes de colunas repetidos

    if df.columns.duplicated().any():

        raise HTTPException(

            status_code=422,

            detail="A planilha possui colunas duplicadas."

        )

    # Verifica as colunas obrigatórias

    colunas_faltantes = [

        coluna

        for coluna in COLUNAS_OBRIGATORIAS

        if coluna not in df.columns

    ]

    if colunas_faltantes:

        raise HTTPException(

            status_code=422,

            detail={

                "mensagem": "A planilha não possui todas as colunas necessárias.",

                "colunas_faltantes": colunas_faltantes

            }

        )

    # Verifica se existem registros

    if df.empty:

        raise HTTPException(

            status_code=422,

            detail="A planilha não possui registros."

        )

    # Valida automaticamente cada CPF OU CNPJ

    df["SituacaoDocumento"] = df["Cpf"].apply(

        validar_documento

    )

    # Conta quantos documentos foram aprovados

    documentos_validos = int(

        df["SituacaoDocumento"].isin([

            "CPF válido",

            "CNPJ válido"

        ]).sum()

    )

    # Conta quantos documentos foram rejeitados

    documentos_invalidos = len(df) - documentos_validos

    # Define se a planilha está liberada para processamento

    pode_processar = documentos_invalidos == 0

    # Define a situação feral dos documentos

    status_documentos = (

        "Aprovados"

        if pode_processar

        else "Pendências encontradas"

    )

    # Monta uma prévia protegida dos primeiros cinco registros

    amostra = []

    for _, linha in df.head(5).iterrows():

        amostra.append({

            "Nome": str(linha["Nome"]),

            "Telefone": mascara_dado(linha["Telefone"]),

            "Cpf": mascara_dado(linha["Cpf"]),

            "Var1": str(linha["Var1"]),

            "Var2": (

                "Link ocultado"

                if str(linha["Var2"]).strip()

                else "Não informado"

            ),

            "SituacaoDocumento": str(linha["SituacaoDocumento"])

        })

    # Retorna o resultado da validação

    return {

        "status": "Validado",

        "arquivo": nome_arquivo,

        "total_registros": len(df),

        "colunas": list(df.columns),

        "amostra": amostra,

        "documentos_validos": documentos_validos,

        "documentos_invalidos": documentos_invalidos,

        "status_documentos": status_documentos,

        "pode_processar": pode_processar

    }

# Recebe uma planilha e gera os links individuais

@app.post("/api/planilhas/gerar-links")

async def gerar_links_planilha(

    request: Request,

    arquivo: UploadFile = File(...)

):

    # Verifica a extensão

    nome_arquivo = arquivo.filename or ""

    if not nome_arquivo.lower().endswith(".xlsx"):

        raise HTTPException(

            status_code=400,

            detail="Envie um arquivo Excel .xlsx."

        )

    # Lê o arquivo na memória

    conteudo = await arquivo.read(TAMANHO_MAXIMO + 1)

    await arquivo.close()

    if len(conteudo) > TAMANHO_MAXIMO:

        raise HTTPException(

            status_code=413,

            detail="O arquivo ultrapassa 10 MB."

        )

    if not conteudo:

        raise HTTPException(

            status_code=400,

            detail="A planilha está vazia."

        )

    # Abre a planilha

    try:

        df = pd.read_excel(

            BytesIO(conteudo),

            dtype=str,

            keep_default_na=False,

            engine="openpyxl"

        )

    except Exception as erro:

        raise HTTPException(

            status_code=400,

            detail="Não foi possível ler a planilha."

        ) from erro

    # Padroniza os nomes das colunas

    df.columns = [str(coluna).strip() for coluna in df.columns]

    # Verifica colunas duplicadas

    if df.columns.duplicated().any():

        raise HTTPException(

            status_code=422,

            detail="A planilha possui colunas duplicadas."

        )

    # Verifica as colunas obrigatórias

    colunas_faltantes = [

        coluna

        for coluna in COLUNAS_OBRIGATORIAS

        if coluna not in df.columns

    ]

    if colunas_faltantes:

        raise HTTPException(

            status_code=422,

            detail={

                "mensagem": "Existem colunas obrigatórias ausentes.",

                "colunas_faltantes": colunas_faltantes

            }

        )

    if df.empty:

        raise HTTPException(

            status_code=422,

            detail="A planilha não possui registros."

        )

    # Valida novamente todos os documentos

    df["SituacaoDocumento"] = df["Cpf"].apply(

        validar_documento

    )

    documentos_invalidos = int(

        (~df["SituacaoDocumento"].isin([

            "CPF válido",

            "CNPJ válido"

        ])).sum()

    )

    # Bloqueia a geração se houver pendências

    if documentos_invalidos > 0:

        raise HTTPException(

            status_code=422,

            detail={

                "mensagem": "Geração bloqueada. Existem documentos inválidos.",

                "documentos_invalidos": documentos_invalidos

            }

        )

    # Gera um token para cada cliente

    try:

        registros = df.to_dict(orient="records")

        boletos_gerados = registrar_boletos_da_planilha(

            registros

        )

    except ValueError as erro:

        raise HTTPException(

            status_code=422,

            detail=str(erro)

        ) from erro

    # Monta os novos links protegidos

    endereco_portal = str(request.base_url).rstrip("/")

    novos_links = [

        f"{endereco_portal}/boleto/{item['token']}"

        for item in boletos_gerados

    ]

    # Prepara uma cópia da planilha original

    planilha_saida = df.drop(

        columns=["SituacaoDocumento"]

    ).copy()

    # Substitui somente a coluna Var2

    planilha_saida["Var2"] = novos_links

    # Cria o novo arquivo Excel na memória

    arquivo_saida = BytesIO()

    planilha_saida.to_excel(

        arquivo_saida,

        index=False,

        engine="openpyxl"

    )

    arquivo_saida.seek(0)

    # Devolve o Excel para download

    return StreamingResponse(

        arquivo_saida,

        media_type=(

            "application/vnd.openxmlformats-officedocument."

            "spreadsheetml.sheet"

        ),

        headers={

            "Content-Disposition":

                'attachment; filename="planilha_links_protegidos.xlsx"'

        }

    )

# Abre a página de acesso ao boleto

@app.get("/boleto/{token}")

def pagina_acesso_boleto(

    request: Request,

    token: str

):

    # Procura o boleto associado ao token

    boleto = boletos_por_token.get(token)

    # Verifica se o token existe

    if boleto is None:

        raise HTTPException(

            status_code=404,

            detail="Link não encontrado ou expirado."

        )

    # Apresenta a página de autenticação

    return templates.TemplateResponse(

        request=request,

        name="acesso_boleto.html",

        context={

            "token": token,

            "mensagem": None

        }

    )

# Recebe o código e controla a entrega do boleto

@app.post("/boleto/{token}/verificar")

async def verificar_acesso_boleto(

    request: Request,

    token: str,

    codigo: str = Form(...)

):

    # 1. Procura o boleto associado ao token

    boleto = boletos_por_token.get(token)

    if boleto is None:

        raise HTTPException(

            status_code=404,

            detail="Link não encontrado ou expirado."

        )

    # 2. Verifica se o acesso está bloqueado

    if acesso_bloqueado(token):

        return templates.TemplateResponse(

            request=request,

            name="acesso_boleto.html",

            context={

                "token": token,

                "mensagem": (

                    "Acesso bloqueado por 15 minutos. "

                    "Tente novamente mais tarde."

                )

            },

            status_code=429

        )

    # 3. Confere os quatro primeiros caracteres

    codigo_correto = conferir_codigo(

        codigo.strip().upper(),

        boleto["verificador_codigo"]

    )

    # 4. Trata o código incorreto

    if not codigo_correto:

        bloqueado = registrar_tentativa_falha(token)

        if bloqueado:

            mensagem = (

                "Você atingiu o limite de 3 tentativas. "

                "Acesso bloqueado por 15 minutos."

            )

        else:

            restantes = 3 - boleto["tentativas_falhas"]

            mensagem = (

                f"Código incorreto. Você ainda possui "

                f"{restantes} tentativa(s)."

            )

        return templates.TemplateResponse(

            request=request,

            name="acesso_boleto.html",

            context={

                "token": token,

                "mensagem": mensagem

            },

            status_code=401

        )

    # 5. Código correto

    boleto["tentativas_falhas"] = 0

    # Os arquivos de demonstração usam o domínio reservado .invalid. Nesses
    # casos, confirma a validação sem tentar acessar um boleto fictício.
    dominio_boleto = (urlsplit(boleto["link_original"]).hostname or "").lower()
    if dominio_boleto.endswith(".invalid"):
        nome = escape(boleto["nome"])
        return HTMLResponse(
            "<!doctype html><html lang='pt-BR'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Boleto de demonstração</title>"
            "<body style='font:16px Arial,sans-serif;background:#f1f4f8;"
            "margin:0;padding:32px 16px;color:#14243a'>"
            "<main style='max-width:760px;margin:auto;background:white;"
            "padding:28px;border:1px solid #ccd4df;border-radius:12px'>"
            "<div style='padding:12px;background:#fff4df;color:#744b00;"
            "font-weight:bold;text-align:center;border-radius:6px'>"
            "DEMONSTRAÇÃO — SEM VALOR PARA PAGAMENTO</div>"
            "<h1 style='font-size:24px;margin-top:24px'>Boleto de teste</h1>"
            "<p>Identidade confirmada para "
            f"<strong>{nome}</strong>.</p>"
            "<hr style='border:0;border-top:1px dashed #aeb8c5;margin:24px 0'>"
            "<p><strong>Beneficiário:</strong> ProtegeBoletos — Demonstração</p>"
            "<p><strong>Pagador:</strong> Cliente de teste</p>"
            "<p><strong>Vencimento:</strong> 01/01/2099</p>"
            "<p style='font-size:20px'><strong>Valor: R$ 0,00</strong></p>"
            "<div style='margin-top:26px;padding:14px;background:#f1f4f8;"
            "font-family:monospace;overflow-wrap:anywhere'>"
            "00000.00000 00000.000000 00000.000000 0 00000000000000</div>"
            "<p style='color:#667386;font-size:13px;margin-top:22px'>"
            "Boleto fictício para apresentação. Não pode ser pago.</p>"
            "</main></body></html>"
        )

    # 6. Consulta o endereço original do boleto

    try:

        pdf = await obter_pdf_boleto(

            boleto["link_original"]

        )

    except ValueError as erro:

        # Registra o motivo técnico sem imprimir URL ou credenciais.
        print(
            "[ProtegeBoletos] Falha ao obter PDF:",
            str(erro)
        )

        # MODO DEMONSTRAÇÃO:
        # Alguns links da Origo retornam uma página de checkout HTML,
        # em vez de entregar o PDF diretamente ao backend.
        # Após validar o código, encaminha o navegador ao link original.
        # ATENÇÃO: o link original ficará visível no navegador do cliente.
        if "não entregou um pdf reconhecível" in str(erro).lower():
            print(
                "[ProtegeBoletos] Checkout HTML detectado; "
                "encaminhando para a origem original (modo demonstração)."
            )
            return RedirectResponse(
                url=boleto["link_original"],
                status_code=303
            )

        # Para os demais erros, mantém a mensagem amigável ao cliente.
        return templates.TemplateResponse(
            request=request,
            name="acesso_boleto.html",
            context={
                "token": token,
                "mensagem": (
                    "Identidade confirmada, mas não foi "
                    "possível obter o boleto. "
                    "Entre em contato com o atendimento."
                )
            },
            status_code=502
        )

    # 7. Entrega o PDF pelo próprio ProtegeBoletos

    return StreamingResponse(

        BytesIO(pdf),

        media_type="application/pdf",

        headers={

            "Content-Disposition": 'inline; filename="boleto.pdf"',

            "Cache-Control": "no-store, no-cache, must-revalidate",

            "Pragma": "no-cache",

            "X-Content-Type-Options": "nosniff"

        }

    )

