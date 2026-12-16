# Protege Boletos

Programa que importa uma planilha com links de boletos e gera um link
protegido para cada cliente: o cliente só acessa o boleto depois de
digitar os 4 últimos dígitos do CPF.

## Proteções

- Token aleatório e imprevisível em cada link gerado
- Verificação dos dígitos do CPF com HMAC, sem guardar o documento
- Bloqueio temporário após tentativas erradas
- Validação de CPF e CNPJ da planilha importada
- Só aceita links HTTPS de domínios permitidos (configuráveis)
- Painel administrativo protegido por usuário e senha do ambiente

## Estrutura

- `web/` — aplicação FastAPI com painel de importação e página pública
  de acesso ao boleto
- `src/` — versão desktop em PySide6

## Como rodar (web)

```bash
pip install -r requirements.txt
cp .env.example .env   # ajuste usuário, senha e domínios permitidos
uvicorn main:app --app-dir web --reload
```

> Versão demonstrativa para portfólio: nenhum dado real de cliente,
> CPF, link de boleto ou marca de empresa acompanha este repositório.
