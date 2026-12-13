# Trimui Smart Pro — Baixar Port & Limpar Ports

Conjunto de aplicativos nativos em **SDL2 (`1280×720`)** para **Trimui Smart Pro (CrossMix OS)** que permitem baixar, descompactar e instalar ports direto das suas **Mensagens Salvas do Telegram** (ou do Google Drive) pelo Wi-Fi, além de limpar sobras de ports excluídos da memória do cartão SD.

> **Desenvolvido por Rhuan Felipe** (`@rhuanfelipee`)

---

## O que vem neste pacote

| Ícone | Aplicativo | Função |
| :---: | :--- | :--- |
| <img src="Apps/BaixarPort/icon.png" width="72" /> | **Baixar Port** | Lista arquivos (`.rar`, `.zip`, `.7z`) e pacotes divididos em partes (`.part1.rar`, `.part2.rar`, `.001`...) direto das **Mensagens Salvas do Telegram** (ou Google Drive), exibe capas em 3 níveis (oficial, relacionada ou genérica), baixa em conexões paralelas com criptografia nativa (`libcrypto`), permite cancelar a qualquer momento, suporta **standby com tela apagada** e instala automaticamente em `Roms/PORTS`, `Data/ports` e `Imgs/PORTS`. |
| <img src="Apps/LimparPorts/icon.png" width="72" /> | **Limpar Ports** | Faz a varredura em `Data/ports/` e `Imgs/PORTS/` comparando com os `.sh` em `Roms/PORTS/`. Detecta e apaga pastas e capas órfãs deixadas para trás quando você exclui um port pelo menu nativo do Trimui. |

---

## Pré-requisitos

- **Console:** Trimui Smart Pro (TG5040)
- **Sistema:** **CrossMix OS** com **PortMaster** instalado (utiliza `python3`, `7zz`, `DejaVuSans.ttf` e `exlibs/sdl2` já presentes no cartão SD)
- **Rede:** Wi-Fi conectado (para o *Baixar Port*)
- **PC com Python 3** *(apenas uma única vez para gerar a sessão do Telegram)*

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
         │   ├── baixar_port.py
         │   ├── telegram_login.py
         │   ├── libs/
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
4. **Configure o Telegram** (veja a seção abaixo).
5. **Ejete o cartão SD com segurança**, insira no Trimui Smart Pro e ligue o console.
6. Os dois aplicativos aparecerão na aba **Apps** do menu principal.

---

## Como Configurar o Telegram (Mensagens Salvas)

O **Baixar Port** usa as **Mensagens Salvas** da sua conta do Telegram (sem limite de cota de download como o Google Drive). A autenticação é feita **uma única vez no PC**:

1. **Crie suas credenciais da API do Telegram:**
   - Acesse **https://my.telegram.org** e faça login com seu número.
   - Entre em **API development tools**.
   - Preencha o formulário (ex.: Título `BaixarPort`, Nome curto `baixarport`, Plataforma **Desktop**) e clique em **Create application**.
   - Anote o **`App api_id`** (números) e o **`App api_hash`**.

2. **Crie o arquivo `Apps/BaixarPort/telegram_config.json`** no cartão SD (ou na pasta do projeto antes de copiar):
   ```json
   {
     "api_id": 12345678,
     "api_hash": "seu_api_hash_aqui",
     "session_name": "baixarport"
   }
   ```

3. **Gere a sessão no PC (única vez):**
   - Abra o terminal (PowerShell / CMD) e execute:
     ```powershell
     python D:\Apps\BaixarPort\telegram_login.py
     ```
     *(ajuste a letra da unidade conforme o seu cartão SD).*
   - Informe seu telefone com **`+` + DDI + DDD** (exemplo no Brasil: `+5581999999999`).
   - Digite o código de confirmação enviado pelo Telegram (e a senha em duas etapas, se houver).
   - O script salva automaticamente o `string_session` dentro de `telegram_config.json` (que funciona direto no Trimui sem depender de `sqlite3`) e cria o arquivo `baixarport.session`.

4. **Envie seus ports para as Mensagens Salvas:**
   - No Telegram (PC ou celular), envie os arquivos `.rar`, `.zip` ou `.7z` para **Mensagens Salvas** (`Saved Messages`).
   - Se o jogo for grande e estiver dividido em partes (ex.: `jogo.part1.rar` e `jogo.part2.rar`), basta enviar todas as partes: o **Baixar Port** agrupa tudo em um único jogo na lista, baixa todas as partes e extrai juntas.

> ⚠️ **Segurança:** nunca compartilhe ou envie para o GitHub os arquivos `telegram_config.json` e `*.session`, pois eles dão acesso à sua conta do Telegram.

---

## Como Usar o Google Drive (Alternativo / Opcional)

Se `telegram_config.json` não estiver configurado (ou se você apertar **`L2` / `R2`** dentro do aplicativo), o **Baixar Port** também suporta baixar de uma pasta pública do Google Drive:

1. Crie uma pasta no Google Drive e deixe o compartilhamento como **"Qualquer pessoa com o link"** (Leitor).
2. Copie o **ID da pasta** na URL do Drive:
   ```text
   https://drive.google.com/drive/folders/SEU_ID_AQUI
   ```
3. Abra `Apps/BaixarPort/baixar_port_gui.py` e altere a linha:
   ```python
   DRIVE_FOLDER_ID = "SEU_ID_AQUI"
   ```
4. Salve o arquivo mantendo a quebra de linha **Unix (`LF`)**.

### Formatos de pacotes suportados
O **Baixar Port** reconhece automaticamente os padrões usados no Trimui e PortMaster:
- **Padrão Trimui:** pastas `Roms/PORTS/`, `Data/ports/` e `Imgs/PORTS/` dentro do `.rar`/`.zip`/`.7z`.
- **Padrão PortMaster:** arquivo `.sh` + pasta do jogo + capa `.png`/`.jpg` na raiz do pacote (ou dentro de uma subpasta), inclusive pacotes híbridos.
- **Arquivos divididos:** `.part1.rar`/`.part2.rar`, `.zip.001`/`.7z.001`, `.z01`, `.r00` (baixa todas as partes e extrai em conjunto).

---

## Controles

### Baixar Port
| Botão | Ação |
| :---: | :--- |
| **D-Pad Cima / Baixo** | Navegar pela lista de ports |
| **L1 / R1** | Pular página |
| **L2 / R2** | Alternar fonte (**Telegram Salvos** ↔ **Google Drive**) |
| **A** | Ver detalhes / Baixar e instalar (bloqueado se já estiver no SD) |
| **Y** | Abrir teclado na tela para buscar jogo por nome |
| **X** | Atualizar lista |
| **B** | Cancelar download/extração em andamento / Limpar busca / Voltar / Sair |
| **Power (toque curto)** | Apagar tela e LEDs (**Standby**): continua baixando e instalando com Wi-Fi ativo; aperte novamente para acender a tela |

### Limpar Ports
| Botão | Ação |
| :---: | :--- |
| **D-Pad Cima / Baixo** | Navegar pelas sobras encontradas |
| **A** | Limpar todas as sobras órfãs de uma vez (com confirmação) |
| **Y** | Apagar apenas o item selecionado |
| **X** | Re-escanear o cartão SD |
| **B** | Sair |
