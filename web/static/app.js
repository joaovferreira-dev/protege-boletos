
// Aguarda o carregamento completo da página
document.addEventListener("DOMContentLoaded", function () {

    // ==========================================
    // 1. LOCALIZA OS ELEMENTOS DO PORTAL
    // ==========================================

    const formulario = document.getElementById("form-importacao");
    const resultado = document.getElementById("resultado-importacao");

    // Verifica se os elementos principais existem
    if (!formulario || !resultado) {
        console.error("Elementos do formulário não encontrados.");
        return;
    }

    const botao = formulario.querySelector('button[type="submit"]');
    const botaoGerar = document.getElementById("btn-gerar-links");
    const botaoDemo = document.getElementById("btn-gerar-demonstracao");
    const campoArquivo = document.getElementById("arquivo");

    if (!botao || !botaoGerar || !campoArquivo) {
        console.error("Botões ou campo de arquivo não encontrados.");
        return;
    }

    // Guarda se a última planilha foi aprovada
    let planilhaAprovada = false;

    // Começa com a geração bloqueada
    botaoGerar.disabled = true;


    // ==========================================
    // 2. CONTROLA A SELEÇÃO DO ARQUIVO
    // ==========================================

    campoArquivo.addEventListener("change", function () {

        // Um novo arquivo precisa ser validado novamente
        planilhaAprovada = false;
        botaoGerar.disabled = true;

        // Limpa o resultado anterior
        resultado.replaceChildren();
    });


    // ==========================================
    // 3. VALIDA A PLANILHA
    // ==========================================

    formulario.addEventListener("submit", async function (evento) {

        // Impede que o navegador saia da página
        evento.preventDefault();

        // Bloqueia a geração durante a validação
        planilhaAprovada = false;
        botaoGerar.disabled = true;

        // Informa que o processamento começou
        resultado.textContent = "Validando planilha...";

        botao.disabled = true;
        botao.textContent = "Validando...";

        // Reúne os dados do formulário
        const dadosFormulario = new FormData(formulario);

        try {

            // Envia a planilha para o FastAPI
            const resposta = await fetch(formulario.action, {
                method: "POST",
                body: dadosFormulario
            });

            // Converte a resposta para JSON
            const dados = await resposta.json();

            // Verifica se ocorreu algum erro
            if (!resposta.ok) {

                const detalhe = dados.detail;

                const mensagem = typeof detalhe === "string"
                    ? detalhe
                    : JSON.stringify(detalhe);

                throw new Error(
                    mensagem || "Erro ao validar a planilha."
                );
            }

            // Guarda a autorização recebida do backend
            planilhaAprovada = dados.pode_processar === true;

            // Libera o botão somente quando todos os documentos passaram
            botaoGerar.disabled = !planilhaAprovada;


            // ==========================================
            // 4. MONTA O RESULTADO DA VALIDAÇÃO
            // ==========================================

            resultado.replaceChildren();

            // Título
            const titulo = document.createElement("h3");

            titulo.textContent = "Análise da planilha concluída";

            resultado.appendChild(titulo);

            // Quantidade de documentos válidos e inválidos
            const resumo = document.createElement("p");

            resumo.textContent =
                "Documentos válidos: " + dados.documentos_validos +
                " | Documentos inválidos: " + dados.documentos_invalidos;

            resultado.appendChild(resumo);

            // Mensagem de alerta para documentos inválidos
            if (dados.documentos_invalidos > 0) {

                const alerta = document.createElement("p");

                alerta.textContent =
                    "Atenção: existem documentos inválidos que precisam de correção antes do processamento.";

                alerta.classList.add("status-invalido");

                resultado.appendChild(alerta);
            }

            // Mensagem quando todos os documentos foram aprovados
            if (planilhaAprovada) {

                const aviso = document.createElement("p");

                aviso.textContent =
                    "Todos os documentos foram aprovados. A geração dos links está liberada.";

                aviso.classList.add("status-valido");

                resultado.appendChild(aviso);
            }

            // Nome do arquivo
            const arquivo = document.createElement("p");

            arquivo.textContent = "Arquivo: " + dados.arquivo;

            resultado.appendChild(arquivo);

            // Quantidade de registros
            const total = document.createElement("p");

            total.textContent =
                "Total de registros: " + dados.total_registros;

            resultado.appendChild(total);


            // ==========================================
            // 5. CRIA A TABELA DE PRÉ-VISUALIZAÇÃO
            // ==========================================

            const tabela = document.createElement("table");

            // Cabeçalho da tabela
            const cabecalho = document.createElement("tr");

            const colunas = [
                "Nome",
                "Telefone",
                "Cpf",
                "Var1",
                "Var2",
                "SituacaoDocumento"
            ];

            colunas.forEach(function (coluna) {

                const th = document.createElement("th");

                th.textContent = coluna;

                cabecalho.appendChild(th);
            });

            tabela.appendChild(cabecalho);


            // Preenche a tabela com os registros recebidos
            dados.amostra.forEach(function (registro) {

                const linha = document.createElement("tr");

                colunas.forEach(function (coluna) {

                    const celula = document.createElement("td");

                    // Obtém o valor da coluna atual
                    const valor = registro[coluna] || "";

                    // Insere o conteúdo na célula
                    celula.textContent = valor;

                    // Destaca a situação do documento
                    if (coluna === "SituacaoDocumento") {

                        const documentoValido = [
                            "CPF válido",
                            "CNPJ válido"
                        ].includes(valor);

                        celula.classList.add(
                            "status-documento",
                            documentoValido
                                ? "status-valido"
                                : "status-invalido"
                        );
                    }

                    linha.appendChild(celula);
                });

                tabela.appendChild(linha);
            });

            resultado.appendChild(tabela);


        } catch (erro) {

            // Bloqueia a geração quando ocorre erro na validação
            planilhaAprovada = false;
            botaoGerar.disabled = true;

            // Exibe a mensagem de erro
            resultado.textContent =
                "Não foi possível validar: " + erro.message;

        } finally {

            // Libera novamente o botão de validação
            botao.disabled = false;
            botao.textContent = "Validar Planilha";
        }
    });


    // ==========================================
    // 6. GERA OS LINKS E BAIXA O EXCEL
    // ==========================================

    botaoGerar.addEventListener("click", async function () {

        // Confere se a planilha foi aprovada
        if (!planilhaAprovada) {
            return;
        }

        // Confere se existe arquivo selecionado
        if (!campoArquivo.files.length) {
            return;
        }

        // Bloqueia o botão durante a geração
        botaoGerar.disabled = true;
        botaoGerar.textContent = "Gerando links...";

        // Exibe mensagem de acompanhamento
        const mensagem = document.createElement("p");

        mensagem.textContent =
            "Gerando links protegidos e preparando o Excel...";

        resultado.appendChild(mensagem);

        try {

            // Reúne novamente o arquivo selecionado
            const dadosFormulario = new FormData(formulario);

            // Envia a planilha para a rota de geração
            const resposta = await fetch(
                "/api/planilhas/gerar-links",
                {
                    method: "POST",
                    body: dadosFormulario
                }
            );

            // Verifica se o backend retornou erro
            if (!resposta.ok) {

                let textoErro = "Erro ao gerar os links.";

                try {

                    const dadosErro = await resposta.json();

                    const detalhe = dadosErro.detail;

                    textoErro = typeof detalhe === "string"
                        ? detalhe
                        : detalhe?.mensagem ||
                          JSON.stringify(detalhe);

                } catch (erroLeitura) {

                    textoErro = "Não foi possível interpretar a resposta do servidor.";
                }

                throw new Error(textoErro);
            }

            // Confere se o servidor devolveu um arquivo Excel
            const tipoResposta =
                resposta.headers.get("content-type") || "";

            if (!tipoResposta.includes("spreadsheetml.sheet")) {
                throw new Error(
                    "O servidor não retornou um arquivo Excel válido."
                );
            }

            // Recebe o arquivo Excel
            const arquivoExcel = await resposta.blob();

            // Confere se o arquivo possui conteúdo
            if (arquivoExcel.size === 0) {
                throw new Error("O arquivo gerado está vazio.");
            }

            // Cria um endereço temporário para o download
            const enderecoDownload =
                URL.createObjectURL(arquivoExcel);

            // Cria um link de download
            const link = document.createElement("a");

            link.href = enderecoDownload;

            // Define o nome do arquivo
            const disposicao =
                resposta.headers.get("content-disposition") || "";

            const correspondencia =
                disposicao.match(/filename="?([^"]+)"?/i);

            link.download = correspondencia
                ? correspondencia[1]
                : "planilha_links_protegidos.xlsx";

            document.body.appendChild(link);

            // Inicia o download
            link.click();

            link.remove();

            // Libera o endereço temporário
            window.setTimeout(function () {
                URL.revokeObjectURL(enderecoDownload);
            }, 1000);

            // Informa o sucesso
            mensagem.textContent =
                "Planilha gerada com sucesso! O download foi iniciado.";

            // Exige uma nova validação para outra geração
            planilhaAprovada = false;


        } catch (erro) {

            // Exibe o erro
            mensagem.textContent =
                "Não foi possível gerar a planilha: " + erro.message;

            // Exige nova validação antes de tentar novamente
            planilhaAprovada = false;

        } finally {

            // Restaura o botão
            botaoGerar.disabled = !planilhaAprovada;

            botaoGerar.textContent =
                "Gerar Links Protegidos e Baixar Excel";
        }
    });


    // ==========================================
    // 7. GERA UMA PLANILHA E BOLETOS DE TESTE
    // ==========================================

    if (botaoDemo) {
        botaoDemo.addEventListener("click", async function () {
            botaoDemo.disabled = true;
            botaoDemo.textContent = "Preparando demonstração...";
            resultado.replaceChildren();
            resultado.textContent = "Gerando novos links de teste...";

            try {
                const resposta = await fetch("/api/demo/gerar-planilha", {
                    method: "POST"
                });
                const dados = await resposta.json();

                if (!resposta.ok) {
                    throw new Error(dados.detail || "Erro ao gerar a demonstração.");
                }

                const bytes = Uint8Array.from(
                    atob(dados.planilha_base64),
                    caractere => caractere.charCodeAt(0)
                );
                const arquivoExcel = new Blob([bytes], {
                    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                });
                const enderecoDownload = URL.createObjectURL(arquivoExcel);
                const linkDownload = document.createElement("a");
                linkDownload.href = enderecoDownload;
                linkDownload.download = dados.arquivo;
                document.body.appendChild(linkDownload);
                linkDownload.click();
                linkDownload.remove();
                window.setTimeout(() => URL.revokeObjectURL(enderecoDownload), 1000);

                resultado.replaceChildren();
                const titulo = document.createElement("h3");
                titulo.textContent = "Planilha e links gerados";
                resultado.appendChild(titulo);

                const instrucoes = document.createElement("p");
                instrucoes.textContent = "A planilha foi baixada. Abra um link e informe os quatro primeiros caracteres do CPF/CNPJ correspondente:";
                resultado.appendChild(instrucoes);

                const lista = document.createElement("ul");
                lista.className = "demo-links";
                dados.links.forEach(item => {
                    const linha = document.createElement("li");
                    const linkCliente = document.createElement("a");
                    linkCliente.href = item.link;
                    linkCliente.target = "_blank";
                    linkCliente.rel = "noopener";
                    linkCliente.textContent = `Abrir link de ${item.nome}`;

                    const codigo = document.createElement("span");
                    codigo.textContent = `Código CPF/CNPJ: ${item.codigo}`;

                    linha.append(linkCliente, codigo);
                    lista.appendChild(linha);
                });
                resultado.appendChild(lista);

                const aviso = document.createElement("p");
                aviso.className = "demo-disclaimer";
                aviso.textContent = "Os links usam os boletos originais da planilha. Compartilhe cada link somente com o cliente correspondente.";
                resultado.appendChild(aviso);
            } catch (erro) {
                resultado.textContent = "Não foi possível gerar a demonstração: " + erro.message;
            } finally {
                botaoDemo.disabled = false;
                botaoDemo.textContent = "Gerar planilha de demonstração e links";
            }
        });
    }

});
