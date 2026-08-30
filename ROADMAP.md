# Roadmap

Estado do projeto e o que vem a seguir. Ordenado por quando dói, não por dificuldade.

## Já feito (v0.5)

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
- [x] Coordenadas ancoradas na janela alvo (formato de macro v2)
- [x] Contagem regressiva antes de reproduzir
- [x] Botão de pânico que solta teclas e botões presos sempre
- [x] Captura opcional só com a janela alvo em foco

## Em aberto

- [ ] **Confirmar se o clique chega no jogo.** Se funcionar fora do jogo e não dentro, o
      anticheat está filtrando input injetado e nada em user-mode resolve. Teste rápido
      antes: subir *Segurar o clique* para 100–150 ms nas Configurações.
- [ ] **Painel flutuante sem barra de título no Windows.** O `CTkToplevel` reaplica as
      decorações depois de criado; o código força o modo sem borda duas vezes, mas isso
      precisa ser visto rodando.

## 1 · Destravar o uso real

- [ ] **Movimento de câmera por input relativo.** Gravar o delta entre pontos e reproduzir
      com `MOUSEEVENTF_MOVE` relativo, em vez de posição absoluta. É a falha número um de
      macro em jogo.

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

- [ ] **Hash do arquivo de macro.** SHA-256 exibido no painel, para saber se um `.json`
      foi trocado.
