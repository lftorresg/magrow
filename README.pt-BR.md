# Magrow

Gravador de macros local para Windows — grava mouse e teclado e reproduz em loop.
Igual ao TinyTask, só que você consegue ler cada linha dele.

*[Read in English](README.md)*

![Janela principal do Magrow](docs/janela.png)

## Por quê

Todo gravador de macro é, tecnicamente, um capturador global de teclado — precisa ser.
Isso torna "baixa esse .exe aí" um péssimo negócio: você está instalando algo que vê tudo
o que você digita, e não tem como conferir o que ele faz com isso.

O Magrow é a mesma ferramenta escrita para você auditar:

- **Um arquivo.** Sem ofuscação, sem binário embutido. Procure por `socket`, `requests`,
  `urllib`, `subprocess` — não existe nenhum.
- **Sem rede.** O programa nunca abre conexão. Bloqueie o `python.exe` no firewall e nada
  muda.
- **Persistência mínima e visível.** Não escreve no registro, não cria serviço, não cria
  tarefa agendada, não se copia para lugar nenhum. Toca em disco em exatamente dois
  lugares, os dois do lado do programa e só quando você manda: a pasta `macros/` e o
  `config.json`.
- **A captura é condicionada.** Eventos só são acumulados enquanto a gravação está ligada
  — veja o `if not self.active: return` no começo de cada callback do `Recorder`.
- **Escopo de janela opcional.** Ligue *capturar só com a janela alvo em foco* e nada do
  que você digita fora do jogo chega a ser lido — a checagem acontece antes de tudo, no
  `Recorder._in_scope`.

## Instalação

Precisa de Python 3.8+ ([python.org](https://www.python.org/downloads/) — marque
**"Add python.exe to PATH"** na primeira tela do instalador).

```
pip install -r requirements.txt
python Magrow.py
```

No Windows você também pode deixar o `Magrow.bat` na mesma pasta do `Magrow.py` e dar
duplo clique. Se o Python não estiver instalado, ele se oferece para instalar pelo `winget`
(o gerenciador de pacotes do próprio Windows, sem precisar de administrador); depois
instala as duas dependências e abre o programa. Nada para baixar na mão.

## Uso

| Tecla | Ação |
|-------|------|
| F9    | começa a gravar (aperta de novo para parar) |
| F10   | para tudo — gravação ou reprodução (botão de pânico) |
| F11   | reproduz |
| F8    | modo compacto: esconde a janela e deixa um painel flutuante |

As quatro são reconfiguráveis na aba Configurações.

- **Biblioteca** (à esquerda) — tudo que está na pasta `macros/`, um clique carrega.
- **Repetições** — `0` significa repetir até você mandar parar.
- **Velocidade** — de 0.25x a 4x.
- **Modo compacto** — um painel de 252px sempre por cima, com os mesmos botões de
  transporte, para controlar a macro sem sair do jogo.
- **Janela alvo** — ancora a macro na janela do jogo, então mover a janela não quebra mais
  a gravação. Detectada sozinha quando você começa a gravar de dentro do jogo, ou definida
  na mão nas Configurações.
- **Contagem regressiva** — 3 segundos entre apertar reproduzir e a macro começar, tempo
  de clicar de volta no jogo.

<p align="center">
  <img src="docs/compacto.png" width="380" alt="Painel compacto">
</p>

As macros são JSON puro. Abra uma num editor de texto e você lê cada evento gravado.

## Como funciona

Três detalhes de implementação importam mais que o resto, e os três existem por causa de
jogos:

**Os atalhos usam `RegisterHotKey`, não hook de teclado.** Hook é a primeira coisa que
jogo em tela cheia e anticheat cortam — o sintoma é a tecla funcionar com a sua janela em
foco e morrer calada quando você está no jogo. O `RegisterHotKey` reserva a tecla no
próprio Windows. Efeito colateral: a tecla reservada deixa de chegar ao jogo.

**Os cliques vão por `SendInput` com coordenada absoluta**, e não `SetCursorPos` +
`mouse_event`. Jogo que lê raw input costuma ignorar a combinação antiga.

**As coordenadas são ancoradas na janela alvo.** Cada evento guarda a posição relativa ao
canto da janela junto com a absoluta; na reprodução a janela é localizada de novo e o
deslocamento (mais qualquer mudança de tamanho) é aplicado. A macro sobrevive a mover a
janela e pode ser compartilhada com alguém cuja janela está em outro lugar. Gravações
antigas, sem os campos relativos, continuam tocando por coordenada absoluta.

**O clique fica pressionado no mínimo 55 ms.** Clique mais curto que um quadro não existe
do ponto de vista do jogo: se o botão desce e sobe dentro dos mesmos 16 ms a 60 fps, não
aconteceu nada. Há também uma pausa de 25 ms entre mover o cursor e apertar, para o jogo
registrar o que está embaixo dele. Os dois são ajustáveis nas Configurações.

## Limitações

- **Movimento de câmera.** Jogos travam o cursor e leem o mouse por raw input, então
  reproduzir posições absolutas frequentemente não gira a câmera. Cliques e teclas
  funcionam; câmera é a parte que costuma falhar. Gravar deltas relativos está no
  roadmap.
- **A âncora é pelo título da janela.** Se a janela do jogo não for encontrada pelo título
  gravado, a reprodução cai nas coordenadas absolutas e avisa na linha de status.
- **Tela cheia exclusiva.** Nenhum programa consegue desenhar por cima dela, nem este —
  troque para tela cheia em janela se quiser o painel flutuante.
- **Só Windows** para o envio nativo de input e os atalhos globais. O resto do código é
  multiplataforma e cai no pynput fora do Windows.

Veja o [ROADMAP.md](ROADMAP.md) para o que está planejado e o que já foi feito.

## Sobre automatizar jogos

Automatizar gameplay contraria os termos de uso da maioria dos jogos online, Roblox
incluído, e um loop perfeitamente regular rodando por horas é o padrão mais fácil de
sinalizar que existe. O risco de ban é real e a decisão é sua. Para trabalho repetitivo
fora de jogos — formulários, edição, testes — nada disso se aplica.

## Licença

MIT — veja o [LICENSE](LICENSE).
