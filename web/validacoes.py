import re

# Remove pontos, traços e outros caracteres,
# mantendo somente os números.
def somente_digitos(valor):

    return re.sub(r"[^0-9]","",str(valor))

# Verifica se um CPF possui formato e dígitos válidos.
def validar_cpf(valor):

    cpf = somente_digitos(valor)

    # CPF precisa ter exatamente 11 números.
    if len(cpf) != 11:
        return False

    # Rejeita sequências com todos os números iguais.
    if cpf == cpf[0] * 11:
        return False

    # Calcula o primeiro dígito verificador.
    soma = sum(
        int(cpf[i]) * (10 - i)
        for i in range(9)
    )

    resto = soma % 11

    primeiro_digito = (
        0 if resto < 2 else 11 - resto
    )

    # Calcula o segundo dígito verificador.
    soma = sum(
        int(cpf[i]) * (11 - i)
        for i in range(10)
    )

    resto = soma % 11

    segundo_digito = (
        0 if resto < 2 else 11 - resto
    )

    # Compara os dígitos calculados com os informados.
    return cpf[-2:] == (
        str(primeiro_digito) + str(segundo_digito)
    )

# Remove caracteres que não sejam letras ou números.
def somente_alfanumericos(valor):

    return re.sub(
        r"[^A-Z0-9]",
        "",
        str(valor).upper()
    )


# Calcula um dígito verificador do CNPJ.
def calcular_digito_cnpj(base):

    pesos = [2, 3, 4, 5, 6, 7, 8, 9]

    soma = 0

    # Percorre os caracteres da direita para a esquerda.
    for indice, caractere in enumerate(reversed(base)):

        # Converte o caractere usando ASCII menos 48.
        valor = ord(caractere) - 48

        peso = pesos[indice % 8]

        soma += valor * peso

    resto = soma % 11

    if resto < 2:
        return 0

    return 11 - resto


# Valida CNPJ numérico ou alfanumérico.
def validar_cnpj(valor):

    cnpj = somente_alfanumericos(valor)

    # Verifica o tamanho.
    if len(cnpj) != 14:
        return False

    # As primeiras 12 posições podem ter letras e números.
    # As duas últimas precisam ser numéricas.
    if not re.fullmatch(r"[A-Z0-9]{12}[0-9]{2}", cnpj):
        return False

    # Calcula o primeiro dígito.
    primeiro = calcular_digito_cnpj(cnpj[:12])

    # Acrescenta o primeiro dígito para calcular o segundo.
    segundo = calcular_digito_cnpj(cnpj[:12] + str(primeiro))

    # Compara os dígitos calculados com os informados.
    digitos_calculados = str(primeiro) + str(segundo)

    return cnpj[-2:] == digitos_calculados

# Identifica e valida automaticamente CPF ou CNPJ.
def validar_documento(valor):

    documento = somente_alfanumericos(valor)

    # Verifica se é um CPF.
    if len(documento) == 11 and documento.isdigit():

        if validar_cpf(documento):
            return "CPF válido"

        return "CPF inválido"

    # Verifica se é um CNPJ.
    if len(documento) == 14:

        if validar_cnpj(documento):
            return "CNPJ válido"

        return "CNPJ inválido"

    # Documento fora dos formatos aceitos.
    return "Formato inválido"