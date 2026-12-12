# Trimui Smart Pro — Baixar Port & Limpar Ports

Conjunto de aplicativos nativos em **SDL2 (`1280×720`)** para **Trimui Smart Pro (CrossMix OS)** que permitem baixar, descompactar e instalar ports direto do Google Drive pelo Wi-Fi, além de limpar sobras de ports excluídos da memória do cartão SD.

> **Desenvolvido por Rhuan Felipe** (`@rhuanfelipee`)

---

## O que vem neste pacote

| Ícone | Aplicativo | Função |
| :---: | :--- | :--- |
| <img src="Apps/BaixarPort/icon.png" width="72" /> | **Baixar Port** | Lista arquivos (`.rar`, `.zip`, `.7z`) e pastas multiparte (`.part1.rar`, `.part2.rar`...) do Google Drive, exibe capas e detalhes (tamanho, data, status no SD), busca por nome, baixa, descompacta e instala automaticamente em `Roms/PORTS`, `Data/ports` e `Imgs/PORTS`. |
| <img src="Apps/LimparPorts/icon.png" width="72" /> | **Limpar Ports** | Faz a varredura em `Data/ports/` e `Imgs/PORTS/` comparando com os `.sh` em `Roms/PORTS/`. Detecta e apaga pastas e capas órfãs deixadas para trás quando você exclui um port pelo menu nativo do Trimui. |

---

## Pré-requisitos

- **Console:** Trimui Smart Pro (TG5040)
- **Sistema:** **CrossMix OS** com **PortMaster** instalado (utiliza `python3`, `7zz`, `DejaVuSans.ttf` e `exlibs/sdl2` já presentes no cartão SD)
- **Rede:** Wi-Fi conectado (para o *Baixar Port*)

---

## Como Instalar no seu Trimui Smart Pro

1. **Baixe o projeto:**
   - Clique em **Code → Download ZIP** aqui no GitHub e extraia o arquivo no seu PC.
2. **Conecte o cartão SD** do Trimui Smart Pro no computador.
3. **Copie a pasta `Apps/`** deste repositório para a **raiz do cartão SD** (mesclando com a pasta `Apps/` já existente).
   - Ao final, seu cartão SD deve ficar com esta estrutura:
     ```text
     SDCARD/
     └── Apps/
         ├── BaixarPort/
         │   ├── baixar_port_gui.py
         │   ├── config.json
         │   ├── icon.png
         │   ├── iconsel.png
         │   ├── launch.sh
         │   └── covers/
         └── LimparPorts/
             ├── limpar_ports.py
             ├── config.json
             ├── icon.png
             ├── iconsel.png
             └── launch.sh
     ```
4. **Ejete o cartão SD com segurança**, insira no Trimui Smart Pro e ligue o console.
5. Os dois aplicativos aparecerão na aba **Apps** do menu principal.

---

## Como Configurar sua Própria Pasta do Google Drive (Opcional)

Por padrão, o **Baixar Port** já vem configurado com a pasta pública do projeto. Caso queira usar o seu próprio Google Drive:

1. Crie uma pasta no Google Drive e deixe o compartilhamento como **"Qualquer pessoa com o link"** (Leitor).
2. Copie o **ID da pasta** na URL do Drive:
   ```text
   https://drive.google.com/drive/folders/SEU_ID_AQUI
   ```
3. Abra o arquivo `Apps/BaixarPort/baixar_port_gui.py` e altere a linha:
   ```python
   DRIVE_FOLDER_ID = "SEU_ID_AQUI"
   ```
4. Salve o arquivo mantendo a quebra de linha **Unix (`LF`)**.

### Formatos de pacotes suportados no Drive
O **Baixar Port** reconhece automaticamente os dois padrões mais usados no Trimui:
- **Padrão Trimui:** pastas `Roms/PORTS/`, `Data/ports/` e `Imgs/PORTS/` dentro do `.rar`/`.zip`/`.7z`.
- **Padrão PortMaster:** arquivo `.sh` + pasta do jogo + capa `.png`/`.jpg` na raiz do pacote (ou dentro de uma subpasta).
- **Arquivos divididos:** pastas contendo `.part1.rar`, `.part2.rar`, etc. (ele baixa todas as partes e extrai em conjunto).

---

## Controles

### Baixar Port
| Botão | Ação |
| :---: | :--- |
| **D-Pad Cima / Baixo** | Navegar pela lista de ports |
| **L1 / R1** | Pular página |
| **A** | Ver detalhes / Baixar e instalar (bloqueado se já estiver no SD) |
| **Y** | Abrir teclado na tela para buscar jogo por nome |
| **X** | Atualizar lista do Google Drive |
| **B** | Limpar busca / Voltar / Sair |

### Limpar Ports
| Botão | Ação |
| :---: | :--- |
| **D-Pad Cima / Baixo** | Navegar pelas sobras encontradas |
| **A** | Limpar todas as sobras órfãs de uma vez (com confirmação) |
| **Y** | Apagar apenas o item selecionado |
| **X** | Re-escanear o cartão SD |
| **B** | Sair |
