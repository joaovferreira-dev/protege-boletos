
import sys
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QFileDialog,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QHeaderView,
)
from PySide6.QtCore import Qt


class ProtegeBoletos(QMainWindow):

    def __init__(self):
        super().__init__()

        self.arquivos = []
        self.pasta_destino = str(
            Path.home() / "Documents" / "Boletos_Protegidos"
        )

        self.setWindowTitle("ProtegeBoletos")
        self.resize(1000, 650)

        self.criar_interface()

    def criar_interface(self):

        central = QWidget()
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)
        layout.setContentsMargins(30, 25, 30, 25)
        layout.setSpacing(15)

        titulo = QLabel("ProtegeBoletos")
        titulo.setStyleSheet(
            "font-size: 28px; font-weight: bold; color: #2563EB;"
        )

        subtitulo = QLabel(
            "Sistema de proteção de boletos bancários em PDF"
        )
        subtitulo.setStyleSheet("font-size: 13px; color: #777;")

        layout.addWidget(titulo)
        layout.addWidget(subtitulo)

        layout.addSpacing(15)

        # Botões de arquivos

        botoes = QHBoxLayout()

        btn_adicionar = QPushButton("Adicionar boletos PDF")
        btn_adicionar.clicked.connect(self.adicionar_arquivos)

        btn_remover = QPushButton("Remover selecionado")
        btn_remover.clicked.connect(self.remover_arquivo)

        btn_limpar = QPushButton("Limpar lista")
        btn_limpar.clicked.connect(self.limpar_lista)

        botoes.addWidget(btn_adicionar)
        botoes.addWidget(btn_remover)
        botoes.addWidget(btn_limpar)

        layout.addLayout(botoes)

        # Tabela de arquivos

        self.tabela = QTableWidget()
        self.tabela.setColumnCount(3)

        self.tabela.setHorizontalHeaderLabels([
            "Arquivo",
            "Tamanho",
            "Status"
        ])

        self.tabela.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.Stretch
        )

        self.tabela.setColumnWidth(1, 120)
        self.tabela.setColumnWidth(2, 180)

        self.tabela.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )

        layout.addWidget(self.tabela)

        # Pasta de destino

        self.lbl_destino = QLabel(
            f"Pasta de saída: {self.pasta_destino}"
        )
        self.lbl_destino.setWordWrap(True)

        btn_destino = QPushButton("Selecionar pasta de saída")
        btn_destino.clicked.connect(self.selecionar_destino)

        layout.addWidget(self.lbl_destino)
        layout.addWidget(btn_destino)

        # Resumo

        self.lbl_total = QLabel("Arquivos selecionados: 0")
        self.lbl_total.setStyleSheet(
            "font-weight: bold; font-size: 14px;"
        )

        layout.addWidget(self.lbl_total)

        self.btn_processar = QPushButton(
            "PROTEGER BOLETOS"
        )

        self.btn_processar.setMinimumHeight(48)
        self.btn_processar.setEnabled(False)

        self.btn_processar.setStyleSheet("""
            QPushButton {
                background-color: #2563EB;
                color: white;
                font-size: 15px;
                font-weight: bold;
                border-radius: 7px;
            }

            QPushButton:disabled {
                background-color: #999999;
            }
        """)

        layout.addWidget(self.btn_processar)

        self.statusBar().showMessage(
            "Sistema iniciado. Aguardando arquivos PDF."
        )

    def adicionar_arquivos(self):

        arquivos, _ = QFileDialog.getOpenFileNames(
            self,
            "Selecionar boletos",
            "",
            "Arquivos PDF (*.pdf)"
        )

        for arquivo in arquivos:

            if arquivo not in self.arquivos:

                self.arquivos.append(arquivo)

        self.atualizar_tabela()

    def atualizar_tabela(self):

        self.tabela.setRowCount(0)

        for arquivo in self.arquivos:

            caminho = Path(arquivo)

            tamanho = caminho.stat().st_size / 1024

            linha = self.tabela.rowCount()
            self.tabela.insertRow(linha)

            self.tabela.setItem(
                linha, 0,
                QTableWidgetItem(caminho.name)
            )

            self.tabela.setItem(
                linha, 1,
                QTableWidgetItem(f"{tamanho:.2f} KB")
            )

            self.tabela.setItem(
                linha, 2,
                QTableWidgetItem("Aguardando processamento")
            )

        self.lbl_total.setText(
            f"Arquivos selecionados: {len(self.arquivos)}"
        )

    def remover_arquivo(self):

        linha = self.tabela.currentRow()

        if linha < 0:
            QMessageBox.warning(
                self,
                "Atenção",
                "Selecione um arquivo para remover."
            )
            return

        self.arquivos.pop(linha)
        self.atualizar_tabela()

    def limpar_lista(self):

        self.arquivos.clear()
        self.atualizar_tabela()

    def selecionar_destino(self):

        pasta = QFileDialog.getExistingDirectory(
            self,
            "Selecionar pasta de destino",
            self.pasta_destino
        )

        if pasta:

            self.pasta_destino = pasta

            self.lbl_destino.setText(
                f"Pasta de saída: {pasta}"
            )


if __name__ == "__main__":

    app = QApplication(sys.argv)

    janela = ProtegeBoletos()
    janela.show()

    sys.exit(app.exec())
