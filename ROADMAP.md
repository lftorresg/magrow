# Roadmap

Estado do projeto e o que vem a seguir. Ordenado por quando dói, não por dificuldade.

## Já feito (v0.4)

- [x] Gravação de mouse e teclado com os intervalos reais
- [x] Reprodução com repetições e loop infinito
- [x] Velocidade de 0.25x a 4x
- [x] Atalhos globais via `RegisterHotKey` (funcionam dentro do jogo)
- [x] Atalhos reconfiguráveis pela interface
- [x] Watchdog que religa os listeners se o Windows derrubar o hook
- [x] Cliques por `SendInput` nativo com coordenada absoluta
- [x] Hold mínimo do clique e pausa após mover, ajustáveis
- [x] Consciência de DPI por monitor
- [x] Painel flutuante sobre o jogo, com transporte (F8)
- [x] Biblioteca de macros na pasta `macros/`
- [x] Aba de configurações com `config.json`
- [x] Rodar direto do fonte, sem compilar

## Em aberto

- [ ] **Confirmar se o clique chega no jogo.** Se funcionar fora do jogo e não dentro, o
      anticheat está filtrando input injetado e nada em user-mode resolve. Teste rápido
      antes: subir *Segurar o clique* para 100–150 ms nas Configurações.
- [ ] **Painel flutuante sem barra de título no Windows.** O `CTkToplevel` reaplica as
      decorações depois de criado; o código força o modo sem borda duas vezes, mas isso
      precisa ser visto rodando.

## 1 · Destravar o uso real

- [ ] **Coordenadas relativas à janela.** Hoje tudo é absoluto na tela: mover a janela do
      jogo quebra a macro inteira. Guardar `(x - win.x, y - win.y)` e re-ancorar com
      `win32gui.FindWindow` / `GetWindowRect` na reprodução.
- [ ] **Movimento de câmera por input relativo.** Gravar o delta entre pontos e reproduzir
      com `MOUSEEVENTF_MOVE` relativo, em vez de posição absoluta. É a falha número um de
      macro em jogo.
- [ ] **Contagem regressiva antes de tocar.** Três segundos entre apertar a tecla e a
      macro começar, para dar tempo de focar o jogo.

## 2 · Ganho rápido

- [ ] **Humanizar os intervalos.** Multiplicar cada `dt` por `random.uniform(0.9, 1.1)` e
      interpolar o movimento numa curva de Bézier em vez de teleportar o cursor.
- [ ] **Uma hotkey por macro.** Slots F1–F4 apontando para macros diferentes da
      biblioteca.
- [ ] **Minimizar para a bandeja.** `pystray` + `Pillow`, ou só `withdraw()` com hotkey.

## 3 · Confiabilidade

- [ ] **Editor da lista de eventos.** Apagar passos e cortar as pontas — toda gravação tem
      lixo no começo e no fim.
- [ ] **Compressão dos movimentos.** Simplificação de linha (Ramer–Douglas–Peucker) sobre
      as sequências de `move`, tolerância de ~3 px.
- [ ] **Botão de pânico de verdade.** O F10 chamar `_release_all()` sempre, mesmo sem
      reprodução ativa, e soltar os modificadores por precaução.
- [ ] **Testes automatizados.** `pytest` com round-trip de `key_to_str`/`str_to_key` e um
      controlador falso para conferir a ordem dos eventos.

## 4 · Automação de verdade

- [ ] **Gatilho por imagem.** `mss` + `cv2.matchTemplate` numa região da tela: "clique
      quando este ícone aparecer". Tira a macro da dependência de tempo fixo.
- [ ] **Passos escritos à mão.** Novos tipos de evento (`wait`, `loop`, `if_image`)
      tratados no `_apply` — o formato já é JSON.
- [ ] **Input em nível de driver.** Interception ou hardware tipo KMBox, para jogos que
      ignoram input injetado. Instala driver de terceiro em modo kernel: contraria o
      objetivo de auditabilidade do projeto e é o item com maior chance de detecção.
      Listado por honestidade, não por recomendação.

## 5 · Confiança

- [ ] **Capturar só na janela alvo.** Comparar `GetForegroundWindow()` com o handle da
      janela escolhida e descartar o evento se não bater. Com isso, nada do que você
      digita fora do jogo chega perto do programa — é o item mais valioso desta seção.
- [ ] **Hash do arquivo de macro.** SHA-256 exibido no painel, para saber se um `.json`
      foi trocado.
