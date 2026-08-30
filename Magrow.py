"""
Magrow - gravador e reprodutor de macros
========================================
100% local. Nao usa rede, nao escreve no registro, nao cria servico nem
tarefa agendada, nao se copia para lugar nenhum. Fechou a janela, acabou.

Toda a logica do programa esta neste arquivo. Dependencias externas:
  - pynput        (captura/envio de input)   github.com/moses-palmer/pynput
  - customtkinter (interface)                github.com/TomSchimansky/CustomTkinter

Como conferir que nao ha nada escondido:
  - procure por socket / requests / urllib / subprocess / os.system:
    nao existe nenhum neste arquivo.
  - a captura so acumula eventos em memoria enquanto o modo gravacao esta
    ligado: veja o "if not self.active: return" no inicio de cada callback
    da classe Recorder.
  - o unico acesso a disco esta em Settings (config.json) e na Library
    (a pasta macros/, do lado deste arquivo). Nada fora daqui.
  - com "Capturar so com essa janela em foco" ligado, o programa descarta
    tudo que acontece fora da janela alvo antes de qualquer coisa: veja
    Recorder._in_scope.

Estrutura:
  PARTE 1  logica    - captura, reproducao, atalhos, configuracao  (intacta)
  PARTE 2  tema + componentes reutilizaveis de UI (CustomTkinter)
  PARTE 3  janela    - sidebar, abas, transporte, overlay

Requisitos:  pip install pynput customtkinter
Uso:         python magrow.py
"""

import ctypes
import json
import os
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from pynput import mouse, keyboard


APP_NAME = "Magrow"
APP_VERSION = "0.5"

IS_WINDOWS = (os.name == "nt")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MACRO_DIR = os.path.join(BASE_DIR, "macros")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")


# ===================================================================== #
#  PARTE 1 - LOGICA  (inalterada)                                       #
# ===================================================================== #

BTN_NAME = {
    mouse.Button.left: "left",
    mouse.Button.right: "right",
    mouse.Button.middle: "middle",
}
NAME_BTN = {v: k for k, v in BTN_NAME.items()}


# --------------------------------------------------------- serializacao
# As macros sao JSON de texto puro: abra num editor e leia evento a evento.

def key_to_str(key):
    if isinstance(key, keyboard.Key):
        return "key:" + key.name
    if isinstance(key, keyboard.KeyCode):
        if key.char is not None:
            return "char:" + key.char
        if key.vk is not None:
            return "vk:" + str(key.vk)
    return "key:unknown"


def str_to_key(s):
    kind, _, value = s.partition(":")
    if kind == "key":
        return getattr(keyboard.Key, value, None)
    if kind == "char":
        return keyboard.KeyCode.from_char(value)
    if kind == "vk":
        return keyboard.KeyCode.from_vk(int(value))
    return None


def key_label(key):
    """Nome curto da tecla para mostrar na interface."""
    if key is None:
        return "—"
    if isinstance(key, keyboard.Key):
        return key.name.replace("_", " ").upper()
    if isinstance(key, keyboard.KeyCode) and key.char:
        return key.char.upper()
    return "?"


def key_vk(key):
    """Codigo de tecla virtual do Windows, para o RegisterHotKey."""
    try:
        if isinstance(key, keyboard.Key):
            return key.value.vk
        return key.vk
    except Exception:
        return None


# ------------------------------------------------------- configuracao

DEFAULTS = {
    "hotkey_rec": "key:f9",
    "hotkey_stop": "key:f10",
    "hotkey_play": "key:f11",
    "hotkey_mini": "key:f8",
    # Um clique curto demais nao existe para o jogo: se o botao desce e sobe
    # dentro do mesmo quadro (16 ms a 60 fps), o jogo nao ve nada.
    "hold_ms": 55,        # tempo minimo com o botao pressionado
    "settle_ms": 25,      # pausa entre mover o cursor e apertar o botao
    "move_ms": 12,        # intervalo minimo entre movimentos gravados
    "countdown_s": 3,     # segundos entre apertar tocar e a macro comecar
    "topmost": True,
    "record_moves": True,
    "anchor_window": True,   # gravar/reproduzir ancorado na janela alvo
    "scope_only": False,     # so capturar com a janela alvo em foco
}


class Settings(dict):
    """config.json ao lado do script. So e escrito quando voce manda."""

    def __init__(self):
        super().__init__(DEFAULTS)
        self.load()

    def load(self):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            for k in DEFAULTS:
                if k in data:
                    self[k] = data[k]
        except Exception:
            pass          # sem arquivo ou arquivo invalido: fica no padrao

    def save(self):
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(dict(self), f, indent=2)
            return True
        except Exception:
            return False

    def reset(self):
        self.update(DEFAULTS)

    def key(self, name):
        return str_to_key(self.get("hotkey_" + name, DEFAULTS["hotkey_" + name]))


# ------------------------------------------- atalhos globais (Windows)

class WinHotkeys(threading.Thread):
    """Atalhos globais de verdade, via RegisterHotKey do Windows.

    Por que nao usar so o listener do pynput: ele e um hook de teclado, e
    hook e a primeira coisa que anticheat e jogo em tela cheia cortam - o
    resultado e a tecla funcionar com a janela em foco e sumir quando voce
    esta no jogo. RegisterHotKey reserva a tecla no proprio Windows e
    entrega a mensagem direto para este programa.

    Efeito colateral esperado: a tecla reservada deixa de chegar ao jogo.
    """

    WM_HOTKEY = 0x0312
    WM_QUIT = 0x0012
    MOD_NOREPEAT = 0x4000

    def __init__(self, actions):
        """actions: {tecla_pynput: funcao}"""
        super().__init__(daemon=True)
        self.actions = actions
        self.registered = set()
        self.ready = threading.Event()
        self._tid = None

    def run(self):
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()

        ids = {}
        for i, key in enumerate(self.actions, start=1):
            vk = key_vk(key)
            if vk and user32.RegisterHotKey(None, i, self.MOD_NOREPEAT, vk):
                ids[i] = key
                self.registered.add(key)
        self.ready.set()

        msg = wintypes.MSG()
        while True:
            got = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if got in (0, -1):
                break
            if msg.message == self.WM_HOTKEY:
                key = ids.get(msg.wParam)
                if key:
                    try:
                        self.actions[key]()
                    except Exception:
                        pass
        for i in ids:
            user32.UnregisterHotKey(None, i)

    def stop(self):
        if self._tid:
            try:
                ctypes.windll.user32.PostThreadMessageW(
                    self._tid, self.WM_QUIT, 0, 0)
            except Exception:
                pass


# ---------------------------------------- envio de mouse nativo (Windows)

class WinInput:
    """Move e clica via SendInput, a API que o Windows trata como input real.

    O pynput usa a API antiga (mouse_event) e posiciona o cursor com
    SetCursorPos - jogo com raw input costuma ignorar essa combinacao.
    """

    MOVE = 0x0001
    ABSOLUTE = 0x8000
    VIRTUALDESK = 0x4000
    WHEEL = 0x0800
    DOWN = {"left": 0x0002, "right": 0x0008, "middle": 0x0020}
    UP = {"left": 0x0004, "right": 0x0010, "middle": 0x0040}

    def __init__(self):
        from ctypes import wintypes
        self.user32 = ctypes.windll.user32

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                        ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("mi", MOUSEINPUT)]

        self.INPUT = INPUT
        self.vx = self.user32.GetSystemMetrics(76)   # SM_XVIRTUALSCREEN
        self.vy = self.user32.GetSystemMetrics(77)
        self.vw = self.user32.GetSystemMetrics(78) or 1
        self.vh = self.user32.GetSystemMetrics(79) or 1

    def _send(self, flags, dx=0, dy=0, data=0):
        inp = self.INPUT(0, (dx, dy, data, flags, 0, None))
        self.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))

    def move(self, x, y):
        nx = int((x - self.vx) * 65535 / (self.vw - 1))
        ny = int((y - self.vy) * 65535 / (self.vh - 1))
        self._send(self.MOVE | self.ABSOLUTE | self.VIRTUALDESK, nx, ny)

    def press(self, name):
        self._send(self.DOWN.get(name, 0x0002))

    def release(self, name):
        self._send(self.UP.get(name, 0x0004))

    def scroll(self, dy):
        self._send(self.WHEEL, data=int(dy * 120))


# ----------------------------------------------- janelas do Windows

class WinWindows:
    """Consulta janelas: qual esta em foco, titulo, classe e retangulo.

    E a base de dois recursos: ancorar as coordenadas na janela do jogo
    (para a macro nao quebrar quando a janela muda de lugar) e so capturar
    enquanto essa janela esta em foco.
    """

    @staticmethod
    def foreground():
        if not IS_WINDOWS:
            return 0
        try:
            return ctypes.windll.user32.GetForegroundWindow()
        except Exception:
            return 0

    @staticmethod
    def title(hwnd):
        if not (IS_WINDOWS and hwnd):
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, 512)
            return buf.value
        except Exception:
            return ""

    @staticmethod
    def cls(hwnd):
        if not (IS_WINDOWS and hwnd):
            return ""
        try:
            buf = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetClassNameW(hwnd, buf, 256)
            return buf.value
        except Exception:
            return ""

    @staticmethod
    def rect(hwnd):
        """(x, y, largura, altura) da janela, ou None."""
        if not (IS_WINDOWS and hwnd):
            return None
        try:
            from ctypes import wintypes
            r = wintypes.RECT()
            if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r)):
                return None
            return (r.left, r.top, r.right - r.left, r.bottom - r.top)
        except Exception:
            return None

    @staticmethod
    def find(titulo, classe=None):
        """Procura a janela pelo titulo exato; devolve 0 se nao achar."""
        if not (IS_WINDOWS and titulo):
            return 0
        try:
            return ctypes.windll.user32.FindWindowW(classe or None, titulo)
        except Exception:
            return 0


# ------------------------------------------------------------- gravacao

class Recorder:
    """Acumula eventos em memoria com o intervalo real entre eles."""

    def __init__(self):
        self.events = []
        self.active = False
        self.record_moves = True
        self.move_throttle = 0.012
        # janela alvo: ancora as coordenadas e (opcional) limita a captura
        self.anchor = True
        self.scope_only = False
        self.target_hwnd = 0
        self.window = None          # {title, class, x, y, w, h} da gravacao
        self._t_last = 0.0
        self._t_last_move = 0.0
        self._fg_cache = (0.0, 0)

    def start(self, hwnd=0):
        self.events = []
        self.active = True
        self.target_hwnd = hwnd
        self.window = None
        if hwnd and self.anchor:
            r = WinWindows.rect(hwnd)
            if r:
                self.window = {"title": WinWindows.title(hwnd),
                               "class": WinWindows.cls(hwnd),
                               "x": r[0], "y": r[1], "w": r[2], "h": r[3]}
        self._t_last = time.perf_counter()
        self._t_last_move = 0.0

    def _in_scope(self):
        """True se pode capturar agora (checa o foco no maximo 20x/s)."""
        if not (self.scope_only and self.target_hwnd):
            return True
        agora = time.perf_counter()
        if agora - self._fg_cache[0] > 0.05:
            self._fg_cache = (agora, WinWindows.foreground())
        return self._fg_cache[1] == self.target_hwnd

    def _rel(self, ev, x, y):
        """Guarda tambem a posicao relativa ao canto da janela alvo."""
        if self.window:
            ev["rx"] = x - self.window["x"]
            ev["ry"] = y - self.window["y"]
        return ev

    def stop(self):
        self.active = False

    def _dt(self):
        now = time.perf_counter()
        dt = now - self._t_last
        self._t_last = now
        return round(dt, 5)

    def on_move(self, x, y):
        if not self.active or not self.record_moves:
            return
        if not self._in_scope():
            return
        now = time.perf_counter()
        if now - self._t_last_move < self.move_throttle:
            return
        self._t_last_move = now
        self.events.append(self._rel(
            {"dt": self._dt(), "e": "move", "x": x, "y": y}, x, y))

    def on_click(self, x, y, button, pressed):
        if not self.active or not self._in_scope():
            return
        self.events.append(self._rel({
            "dt": self._dt(), "e": "click", "x": x, "y": y,
            "b": BTN_NAME.get(button, "left"), "down": bool(pressed)}, x, y))

    def on_scroll(self, x, y, dx, dy):
        if not self.active or not self._in_scope():
            return
        self.events.append(self._rel({
            "dt": self._dt(), "e": "scroll", "x": x, "y": y,
            "dx": dx, "dy": dy}, x, y))

    def on_key(self, key, pressed):
        if not self.active or not self._in_scope():
            return
        self.events.append({
            "dt": self._dt(), "e": "key",
            "k": key_to_str(key), "down": bool(pressed)})

    def duration(self):
        return sum(e.get("dt", 0) for e in self.events)


# ----------------------------------------------------------- reproducao

class Player:
    """Reproduz a lista de eventos numa thread separada."""

    def __init__(self, on_status, on_finish, on_progress=None):
        self.mouse_ctl = mouse.Controller()
        self.kb_ctl = keyboard.Controller()
        self.win = None
        if IS_WINDOWS:
            try:
                self.win = WinInput()
            except Exception:
                self.win = None       # cai no pynput se algo der errado
        self.hold = 0.055
        self.settle = 0.025
        self.anchor = True          # re-ancorar na janela alvo ao tocar
        self._off = None            # (dx, dy, escala_x, escala_y) resolvido
        self.stop_flag = threading.Event()
        self.thread = None
        self.on_status = on_status
        self.on_finish = on_finish
        self.on_progress = on_progress or (lambda frac: None)
        self._held_keys = set()
        self._held_buttons = set()
        self._t_press = {}

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, events, repeats, speed, window=None):
        if self.running or not events:
            return
        self._off = self._resolve_anchor(window)
        self.stop_flag.clear()
        self.thread = threading.Thread(
            target=self._run, args=(list(events), repeats, speed), daemon=True)
        self.thread.start()

    def _resolve_anchor(self, window):
        """Acha a janela alvo agora e calcula deslocamento e escala.

        Devolve None quando nao da para ancorar - ai a reproducao usa as
        coordenadas absolutas gravadas, como antes.
        """
        if not (self.anchor and window and IS_WINDOWS):
            return None
        hwnd = WinWindows.find(window.get("title"), window.get("class"))
        if not hwnd:
            hwnd = WinWindows.find(window.get("title"))
        r = WinWindows.rect(hwnd) if hwnd else None
        if not r:
            self.on_status("janela alvo não encontrada — usando coordenadas fixas")
            return None
        larg = window.get("w") or r[2] or 1
        alt = window.get("h") or r[3] or 1
        return (r[0], r[1], r[2] / larg, r[3] / alt)

    def _point(self, ev):
        """Coordenada final do evento, ancorada quando possivel."""
        if self._off and "rx" in ev:
            ox, oy, sx, sy = self._off
            return int(ox + ev["rx"] * sx), int(oy + ev["ry"] * sy)
        return ev["x"], ev["y"]

    def stop(self):
        self.stop_flag.set()

    def _sleep(self, seconds):
        if seconds > 0:
            self.stop_flag.wait(seconds)      # espera interrompivel

    def _run(self, events, repeats, speed):
        speed = max(0.1, speed)
        loop = 0
        try:
            while not self.stop_flag.is_set():
                loop += 1
                if repeats > 0:
                    self.on_status("volta %d de %d" % (loop, repeats))
                else:
                    self.on_status("volta %d  (infinito)" % loop)

                total = len(events)
                t_report = 0.0
                for i, ev in enumerate(events):
                    if self.stop_flag.is_set():
                        break
                    self._sleep(ev["dt"] / speed)
                    if self.stop_flag.is_set():
                        break
                    self._apply(ev)
                    now = time.perf_counter()
                    if now - t_report > 0.05:      # no maximo 20 avisos/s
                        t_report = now
                        self.on_progress((i + 1) / total)

                if repeats > 0 and loop >= repeats:
                    break
        finally:
            self._release_all()
            self.on_finish()

    # -- primitivas de mouse (nativas no Windows, pynput no resto) -----
    def _move(self, x, y):
        if self.win:
            self.win.move(x, y)
        else:
            self.mouse_ctl.position = (x, y)

    def _btn_down(self, name):
        if self.win:
            self.win.press(name)
        else:
            self.mouse_ctl.press(NAME_BTN.get(name, mouse.Button.left))
        self._held_buttons.add(name)
        self._t_press[name] = time.perf_counter()

    def _btn_up(self, name):
        held = time.perf_counter() - self._t_press.get(name, 0.0)
        if held < self.hold:
            self._sleep(self.hold - held)
        if self.win:
            self.win.release(name)
        else:
            self.mouse_ctl.release(NAME_BTN.get(name, mouse.Button.left))
        self._held_buttons.discard(name)

    def _apply(self, ev):
        kind = ev["e"]
        if kind == "move":
            self._move(*self._point(ev))
        elif kind == "click":
            name = ev["b"]
            if ev["down"]:
                self._move(*self._point(ev))
                self._sleep(self.settle)     # deixa o jogo notar o cursor
                self._btn_down(name)
            else:
                self._btn_up(name)
        elif kind == "scroll":
            self._move(*self._point(ev))
            if self.win:
                self.win.scroll(ev["dy"])
            else:
                self.mouse_ctl.scroll(ev["dx"], ev["dy"])
        elif kind == "key":
            key = str_to_key(ev["k"])
            if key is None:
                return
            if ev["down"]:
                self.kb_ctl.press(key)
                self._held_keys.add(ev["k"])
            else:
                self.kb_ctl.release(key)
                self._held_keys.discard(ev["k"])

    def panic(self):
        """Solta tudo, mesmo sem reproducao ativa.

        Se uma macro morre com Shift ou o botao do mouse pressionado, o
        sistema inteiro fica estranho ate voce apertar a tecla na mao. O
        botao de parar chama isto sempre, custe 1 ms.
        """
        self._release_all()
        if not IS_WINDOWS:
            return          # a solta preventiva abaixo e especifica do Windows
        for k in (keyboard.Key.shift, keyboard.Key.shift_r,
                  keyboard.Key.ctrl, keyboard.Key.ctrl_r,
                  keyboard.Key.alt, keyboard.Key.alt_gr, keyboard.Key.cmd):
            try:
                self.kb_ctl.release(k)
            except Exception:
                pass
        for b in ("left", "right", "middle"):
            try:
                if self.win:
                    self.win.release(b)
                else:
                    self.mouse_ctl.release(NAME_BTN[b])
            except Exception:
                pass

    def _release_all(self):
        """Solta o que ficou preso quando a reproducao para no meio."""
        for k in list(self._held_keys):
            key = str_to_key(k)
            if key is not None:
                try:
                    self.kb_ctl.release(key)
                except Exception:
                    pass
        self._held_keys.clear()
        for b in list(self._held_buttons):
            try:
                if self.win:
                    self.win.release(b)
                else:
                    self.mouse_ctl.release(NAME_BTN.get(b, mouse.Button.left))
            except Exception:
                pass
        self._held_buttons.clear()


# --------------------------------------------------- biblioteca de macros

class Library:
    """A pasta macros/ ao lado do script. Nada fora dela e tocado."""

    @staticmethod
    def ensure():
        try:
            os.makedirs(MACRO_DIR, exist_ok=True)
            return True
        except Exception:
            return False

    @staticmethod
    def list():
        """[{nome, caminho, eventos, duracao}] ordenado pelo mais recente."""
        out = []
        try:
            nomes = os.listdir(MACRO_DIR)
        except Exception:
            return out
        for nome in nomes:
            if not nome.lower().endswith(".json"):
                continue
            caminho = os.path.join(MACRO_DIR, nome)
            try:
                with open(caminho, "r", encoding="utf-8") as f:
                    eventos = json.load(f)["events"]
                out.append({
                    "nome": nome[:-5],
                    "caminho": caminho,
                    "eventos": len(eventos),
                    "duracao": sum(e.get("dt", 0) for e in eventos),
                    "mtime": os.path.getmtime(caminho)})
            except Exception:
                continue       # arquivo quebrado: ignora, nao derruba a lista
        out.sort(key=lambda d: d["mtime"], reverse=True)
        return out

    @staticmethod
    def save(nome, eventos, janela=None):
        Library.ensure()
        seguro = "".join(c for c in nome if c.isalnum() or c in " -_").strip()
        seguro = seguro or "macro"
        caminho = os.path.join(MACRO_DIR, seguro + ".json")
        dados = {"version": 2, "window": janela, "events": eventos}
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(dados, f, indent=1)
        return caminho

    @staticmethod
    def read(caminho):
        """Devolve (eventos, janela). Aceita o formato antigo sem janela."""
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return dados["events"], dados.get("window")

    @staticmethod
    def delete(caminho):
        try:
            os.remove(caminho)
            return True
        except Exception:
            return False


# ===================================================================== #
#  PARTE 2 - TEMA E COMPONENTES DE UI (CustomTkinter)                   #
# ===================================================================== #

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class T:
    """Paleta unica do aplicativo. Mude aqui, muda em todo lugar."""

    BG        = "#0d0f15"    # fundo da area principal
    SIDE      = "#101320"    # barra lateral
    CARD      = "#161a25"    # blocos
    CARD_2    = "#1c2130"    # blocos dentro de blocos
    HOVER     = "#232a3a"
    LINE      = "#232838"

    TEXT      = "#e9ecf5"
    MUTED     = "#8b93a8"
    FAINT     = "#5d6579"

    ACCENT    = "#5b6cff"    # azul royal - reproducao / destaque
    ACCENT_H  = "#7382ff"
    ACCENT_D  = "#1b2140"    # variante fosca para botoes secundarios
    VIOLET    = "#8b5cf6"
    REC       = "#f2415a"    # gravacao
    REC_H     = "#ff5a70"
    OK        = "#2fd68a"
    WARN      = "#ffb454"

    FAMILY    = "Segoe UI"
    MONO      = "Consolas"

    R_LG      = 12           # raio dos cards
    R_MD      = 9            # raio dos botoes
    R_SM      = 8


def font(size=13, weight="normal", mono=False):
    return ctk.CTkFont(family=T.MONO if mono else T.FAMILY,
                       size=size, weight=weight)


class Card(ctk.CTkFrame):
    """Bloco arredondado. Substitui o Card desenhado no Canvas."""

    def __init__(self, master, fill=T.CARD, radius=T.R_LG, border=1, **kw):
        super().__init__(master, fg_color=fill, corner_radius=radius,
                         border_width=border, border_color=T.LINE, **kw)


class SectionTitle(ctk.CTkLabel):
    """Rotulo de secao: caixa alta, pequeno, discreto."""

    def __init__(self, master, text, **kw):
        super().__init__(master, text=text.upper(), text_color=T.MUTED,
                         font=font(10, "bold"), anchor="w", **kw)


class Stat(ctk.CTkFrame):
    """Bloco de metrica: titulo pequeno + valor grande em monoespacada."""

    def __init__(self, master, titulo, valor="—"):
        super().__init__(master, fg_color=T.CARD_2, corner_radius=T.R_MD)
        self.var = tk.StringVar(value=valor)
        ctk.CTkLabel(self, text=titulo.upper(), text_color=T.FAINT,
                     font=font(9, "bold"), anchor="w").pack(
            fill="x", padx=11, pady=(6, 0))
        ctk.CTkLabel(self, textvariable=self.var, text_color=T.TEXT,
                     font=font(15, "bold", mono=True), anchor="w").pack(
            fill="x", padx=11, pady=(0, 7))

    def set(self, value):
        self.var.set(value)


class Stepper(ctk.CTkFrame):
    """−  valor  +   com limites, passo e sufixo. Nao existe no CTk."""

    def __init__(self, master, value=1, lo=0, hi=9999, step=1, suffix="",
                 command=None, infinite_zero=False, fg_color="transparent"):
        super().__init__(master, fg_color=fg_color)
        self.value, self.lo, self.hi, self.step = value, lo, hi, step
        self.command = command
        self.infinite_zero = infinite_zero
        self.var = tk.StringVar()

        self._btn("−", -1).pack(side="left")
        ctk.CTkLabel(self, textvariable=self.var, width=40, text_color=T.TEXT,
                     font=font(13, "bold", mono=True)).pack(side="left")
        self._btn("+", 1).pack(side="left")
        if suffix:
            ctk.CTkLabel(self, text=suffix, text_color=T.MUTED,
                         font=font(12)).pack(side="left", padx=(8, 0))
        self._render()

    def _btn(self, texto, direcao):
        return ctk.CTkButton(
            self, text=texto, width=26, height=26, corner_radius=T.R_SM,
            fg_color=T.CARD_2, hover_color=T.HOVER, text_color=T.TEXT,
            font=font(14, "bold"), command=lambda: self.bump(direcao))

    def bump(self, direction):
        self.value = min(self.hi, max(self.lo,
                                      self.value + direction * self.step))
        self._render()
        if self.command:
            self.command(self.value)

    def _render(self):
        self.var.set("∞" if (self.infinite_zero and self.value == 0)
                     else str(self.value))

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        self._render()


class Dot(ctk.CTkFrame):
    """Bolinha de estado (cinza / vermelho / verde)."""

    def __init__(self, master, size=12, color=T.MUTED):
        super().__init__(master, width=size, height=size,
                         corner_radius=size // 2, fg_color=color)
        self.pack_propagate(False)

    def set_color(self, color):
        self.configure(fg_color=color)


class Chip(ctk.CTkLabel):
    """Pilula de atalho na barra de status."""

    def __init__(self, master, text):
        super().__init__(master, text=text, fg_color=T.CARD,
                         text_color=T.MUTED, corner_radius=T.R_SM,
                         font=font(10, mono=True), padx=8, pady=2)


class MacroRow(ctk.CTkFrame):
    """Linha da biblioteca: nome + metadados, com hover e selecao."""

    def __init__(self, master, item, selected, on_open, on_delete):
        self.bg = T.ACCENT_D if selected else "transparent"
        super().__init__(master, fg_color=self.bg, corner_radius=T.R_MD)
        self.item = item
        self.selected = selected
        self.on_open = on_open

        texto = ctk.CTkFrame(self, fg_color="transparent")
        texto.pack(side="left", fill="both", expand=True, padx=(10, 0),
                   pady=5)
        self.nome = ctk.CTkLabel(
            texto, text=item["nome"], anchor="w", font=font(12, "bold"),
            text_color=T.ACCENT if selected else T.TEXT)
        self.nome.pack(fill="x")
        self.meta = ctk.CTkLabel(
            texto, anchor="w", font=font(10, mono=True), text_color=T.FAINT,
            text="%d eventos · %.1f s" % (item["eventos"], item["duracao"]))
        self.meta.pack(fill="x")

        self.lixo = ctk.CTkButton(
            self, text="✕", width=22, height=22, corner_radius=T.R_SM,
            fg_color="transparent", hover_color=T.REC, text_color=T.FAINT,
            font=font(11), command=lambda: on_delete(item))
        self.lixo.pack(side="right", padx=(0, 6))

        for w in (self, texto, self.nome, self.meta):
            w.bind("<Button-1>", self._abrir)
            w.bind("<Enter>", self._entra)
            w.bind("<Leave>", self._sai)
            try:
                w.configure(cursor="hand2")
            except Exception:
                pass

    def _abrir(self, _=None):
        self.on_open(self.item)

    def _entra(self, _=None):
        if not self.selected:
            self.configure(fg_color=T.CARD)

    def _sai(self, _=None):
        if not self.selected:
            self.configure(fg_color=self.bg)


class Overlay(ctk.CTkToplevel):
    """Painel flutuante que fica por cima do jogo.

    Mostra o estado E controla: os tres botoes de transporte estao aqui,
    junto com um botao de voltar bem visivel - o modo compacto nao pode
    virar uma caixinha sem saida.
    """

    W = 252

    def __init__(self, master, on_restore, actions):
        super().__init__(master)
        self.on_restore = on_restore
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.95)
        self.configure(fg_color=T.CARD)

        body = ctk.CTkFrame(self, fg_color=T.CARD, corner_radius=T.R_LG,
                            border_width=1, border_color=T.LINE)
        body.pack(fill="both", expand=True)

        # ---- topo: estado + voltar
        top = ctk.CTkFrame(body, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(10, 0))
        self.dot = Dot(top, 10)
        self.dot.pack(side="left", pady=(4, 0))
        self.title_var = tk.StringVar(value="Pronto")
        ctk.CTkLabel(top, textvariable=self.title_var, text_color=T.TEXT,
                     font=font(13, "bold")).pack(side="left", padx=(7, 0))
        self.voltar = ctk.CTkButton(
            top, text="⤢  voltar", width=68, height=22, corner_radius=T.R_SM,
            fg_color=T.CARD_2, hover_color=T.HOVER, text_color=T.MUTED,
            font=font(10), command=on_restore)
        self.voltar.pack(side="right")

        self.sub_var = tk.StringVar(value="")
        ctk.CTkLabel(body, textvariable=self.sub_var, text_color=T.MUTED,
                     font=font(11), anchor="w").pack(fill="x", padx=12,
                                                     pady=(1, 0))

        self.bar = ctk.CTkProgressBar(body, height=4, corner_radius=2,
                                      progress_color=T.ACCENT,
                                      fg_color=T.CARD_2)
        self.bar.set(0)
        self.bar.pack(fill="x", padx=12, pady=(7, 0))

        # ---- transporte: os mesmos tres botoes da janela cheia
        linha = ctk.CTkFrame(body, fg_color="transparent")
        linha.pack(fill="x", padx=12, pady=(9, 11))
        linha.grid_columnconfigure((0, 1, 2), weight=1)
        self.b_rec = ctk.CTkButton(
            linha, text="●", width=10, height=26, corner_radius=T.R_SM,
            fg_color=T.REC, hover_color=T.REC_H, text_color="#ffffff",
            font=font(12, "bold"), command=actions["rec"])
        self.b_stop = ctk.CTkButton(
            linha, text="■", width=10, height=26, corner_radius=T.R_SM,
            fg_color=T.CARD_2, hover_color=T.HOVER, text_color=T.TEXT,
            font=font(12, "bold"), command=actions["stop"])
        self.b_play = ctk.CTkButton(
            linha, text="▶", width=10, height=26, corner_radius=T.R_SM,
            fg_color=T.ACCENT, hover_color=T.ACCENT_H, text_color="#ffffff",
            font=font(12, "bold"), command=actions["play"])
        for i, b in enumerate((self.b_rec, self.b_stop, self.b_play)):
            b.grid(row=0, column=i, sticky="ew",
                   padx=(0 if i == 0 else 4, 0 if i == 2 else 4))

        # arrastar pelo corpo - os botoes seguem clicaveis
        for w in (self, body, top):
            w.bind("<Button-1>", self._grab)
            w.bind("<B1-Motion>", self._drag)
        self._off = (0, 0)

        self.update_idletasks()
        self.geometry("%dx126+%d+%d" % (self.W,
                                        self.winfo_screenwidth() - self.W - 24,
                                        28))
        # o CTkToplevel reaplica decoracoes depois de criar: reforca o modo
        # sem borda um instante depois, senao a barra de titulo volta.
        self.after(120, lambda: self.overrideredirect(True))
        self.withdraw()

    def _grab(self, event):
        self._off = (event.x_root - self.winfo_x(),
                     event.y_root - self.winfo_y())

    def _drag(self, event):
        self.geometry("+%d+%d" % (event.x_root - self._off[0],
                                  event.y_root - self._off[1]))

    def set_state(self, title, color, sub):
        self.title_var.set(title)
        self.sub_var.set(sub)
        self.dot.set_color(color)
        self.bar.configure(progress_color=color)
        gravando = (title == "Gravando")
        self.b_rec.configure(text="■" if gravando else "●")
        self.b_play.configure(state="disabled" if gravando else "normal")

    def set_progress(self, frac):
        self.bar.set(max(0.0, min(1.0, frac)))


# ===================================================================== #
#  PARTE 3 - JANELA                                                     #
# ===================================================================== #

WIN_W, WIN_H = 772, 556
SIDE_W = 206


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = Settings()
        self.recorder = Recorder()
        self.recorder.move_throttle = self.cfg["move_ms"] / 1000.0
        self.recorder.record_moves = self.cfg["record_moves"]
        self.hotkeys = None
        self.capture_target = None      # qual atalho esta esperando tecla
        self.selected_path = None
        self.target_hwnd = 0            # janela alvo (0 = nenhuma)
        self.target_title = ""
        self.macro_window = None        # janela em que a macro foi gravada
        self._count = 0                 # contagem regressiva
        self._count_job = None
        self._det = 0
        self.player = Player(self.set_sub_async, self.on_play_finish,
                             self.set_progress_async)
        self.player.hold = self.cfg["hold_ms"] / 1000.0
        self.player.settle = self.cfg["settle_ms"] / 1000.0
        self.player.anchor = self.cfg["anchor_window"]
        self.recorder.anchor = self.cfg["anchor_window"]
        self.recorder.scope_only = self.cfg["scope_only"]

        root.title("%s %s" % (APP_NAME, APP_VERSION))
        root.configure(fg_color=T.BG)
        root.geometry("%dx%d" % (WIN_W, WIN_H))
        root.minsize(700, 520)

        root.grid_columnconfigure(1, weight=1)
        root.grid_rowconfigure(0, weight=1)

        self._build_sidebar(root)
        self._build_main(root)
        self._build_statusbar(root)

        self.overlay = Overlay(root, self.exit_mini, {
            "rec": self.toggle_record,
            "stop": self.stop_all,
            "play": self.play,
        })
        self.mini = False
        self.set_topmost(self.cfg["topmost"])

        self._start_listeners()
        self._start_hotkeys()
        self.root.after(3000, self.watchdog)
        self.refresh_library()
        self.refresh()

        root.protocol("WM_DELETE_WINDOW", self.quit)

    # ================================================ construcao da tela

    # ------------------------------------------------------- sidebar
    def _build_sidebar(self, root):
        side = ctk.CTkFrame(root, width=SIDE_W, fg_color=T.SIDE,
                            corner_radius=0)
        side.grid(row=0, column=0, sticky="nsew")
        side.grid_propagate(False)
        side.grid_rowconfigure(2, weight=1)
        side.grid_columnconfigure(0, weight=1)

        # marca
        brand = ctk.CTkFrame(side, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 0))
        linha = ctk.CTkFrame(brand, fg_color="transparent")
        linha.pack(fill="x")
        ctk.CTkLabel(linha, text=APP_NAME, text_color=T.TEXT,
                     font=font(18, "bold")).pack(side="left")
        ctk.CTkLabel(linha, text="v" + APP_VERSION, fg_color=T.ACCENT_D,
                     text_color=T.ACCENT, corner_radius=T.R_SM,
                     font=font(10, mono=True), padx=6, pady=1).pack(
            side="left", padx=(8, 0), pady=(5, 0))
        ctk.CTkLabel(brand, text="gravador de macros local", anchor="w",
                     text_color=T.FAINT, font=font(10)).pack(fill="x")

        # cabecalho da lista
        head = ctk.CTkFrame(side, fg_color="transparent")
        head.grid(row=1, column=0, sticky="ew", padx=16, pady=(16, 4))
        SectionTitle(head, "Biblioteca").pack(side="left")
        self.lib_count = tk.StringVar(value="0")
        ctk.CTkLabel(head, textvariable=self.lib_count, text_color=T.FAINT,
                     font=font(10, mono=True)).pack(side="right")

        self.lib_area = ctk.CTkScrollableFrame(
            side, fg_color="transparent", corner_radius=0,
            scrollbar_button_color=T.CARD_2,
            scrollbar_button_hover_color=T.HOVER)
        self.lib_area.grid(row=2, column=0, sticky="nsew", padx=(8, 4))
        self.lib_area.grid_columnconfigure(0, weight=1)

        # acoes
        acoes = ctk.CTkFrame(side, fg_color="transparent")
        acoes.grid(row=3, column=0, sticky="ew", padx=14, pady=(8, 2))
        ctk.CTkButton(acoes, text="Salvar macro atual",
                      command=self.save_to_library, height=32,
                      corner_radius=T.R_MD, fg_color=T.ACCENT_D,
                      hover_color="#242c55", text_color=T.ACCENT,
                      font=font(12, "bold")).pack(fill="x")
        par = ctk.CTkFrame(acoes, fg_color="transparent")
        par.pack(fill="x", pady=(8, 0))
        par.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(par, text="Importar…", command=self.load_file,
                      height=28, corner_radius=T.R_MD, fg_color=T.CARD,
                      hover_color=T.HOVER, text_color=T.TEXT,
                      font=font(11)).grid(row=0, column=0, sticky="ew",
                                          padx=(0, 3))
        ctk.CTkButton(par, text="Atualizar", command=self.refresh_library,
                      height=28, corner_radius=T.R_MD, fg_color=T.CARD,
                      hover_color=T.HOVER, text_color=T.TEXT,
                      font=font(11)).grid(row=0, column=1, sticky="ew",
                                          padx=(3, 0))

        ctk.CTkLabel(side, text="pasta  macros/  ao lado do programa",
                     text_color=T.FAINT, font=font(9, mono=True)).grid(
            row=4, column=0, pady=(5, 8))

    # ---------------------------------------------------------- main
    def _build_main(self, root):
        main = ctk.CTkFrame(root, fg_color=T.BG, corner_radius=0)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(main, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 10))
        self.tabs = ctk.CTkSegmentedButton(
            bar, values=["Controle", "Configurações"], command=self.show_tab,
            height=30, corner_radius=T.R_MD, font=font(12, "bold"),
            fg_color=T.CARD, selected_color=T.ACCENT,
            selected_hover_color=T.ACCENT_H, unselected_color=T.CARD,
            unselected_hover_color=T.HOVER, text_color=T.TEXT)
        self.tabs.set("Controle")
        self.tabs.pack(side="left")
        ctk.CTkButton(bar, text="Modo compacto  F8", command=self.toggle_mini,
                      width=132, height=30, corner_radius=T.R_MD,
                      fg_color=T.CARD, hover_color=T.HOVER,
                      text_color=T.TEXT, font=font(11)).pack(side="right")

        self.pages = ctk.CTkFrame(main, fg_color="transparent")
        self.pages.grid(row=1, column=0, sticky="nsew", padx=16)

        self.page_ctrl = ctk.CTkFrame(self.pages, fg_color="transparent")
        self.page_cfg = ctk.CTkScrollableFrame(
            self.pages, fg_color="transparent", corner_radius=0,
            scrollbar_button_color=T.CARD_2,
            scrollbar_button_hover_color=T.HOVER)
        self._build_control(self.page_ctrl)
        self._build_config(self.page_cfg)
        self.show_tab("Controle")

    # ---------------------------------------------------- aba Controle
    def _build_control(self, page):
        page.grid_columnconfigure(0, weight=1)

        # ---- painel de estado
        status = Card(page)
        status.grid(row=0, column=0, sticky="ew")
        status.grid_columnconfigure(0, weight=1)

        topo = ctk.CTkFrame(status, fg_color="transparent")
        topo.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 0))
        self.dot = Dot(topo, 11)
        self.dot.pack(side="left", pady=(6, 0))
        self.status = tk.StringVar(value="Pronto")
        ctk.CTkLabel(topo, textvariable=self.status, text_color=T.TEXT,
                     font=font(17, "bold")).pack(side="left", padx=(8, 0))
        self.macro_name = tk.StringVar(value="sem macro carregada")
        ctk.CTkLabel(topo, textvariable=self.macro_name, text_color=T.FAINT,
                     font=font(10, mono=True)).pack(side="right", pady=(6, 0))

        self.sub = tk.StringVar(value="nenhuma macro na memória")
        ctk.CTkLabel(status, textvariable=self.sub, text_color=T.MUTED,
                     font=font(11), anchor="w").grid(row=1, column=0,
                                                     sticky="ew", padx=14)

        self.bar = ctk.CTkProgressBar(status, height=5, corner_radius=3,
                                      progress_color=T.ACCENT,
                                      fg_color=T.CARD_2)
        self.bar.set(0)
        self.bar.grid(row=2, column=0, sticky="ew", padx=14, pady=(10, 0))

        stats = ctk.CTkFrame(status, fg_color="transparent")
        stats.grid(row=3, column=0, sticky="ew", padx=14, pady=(10, 12))
        stats.grid_columnconfigure((0, 1, 2), weight=1)
        self.tile_ev = Stat(stats, "eventos", "0")
        self.tile_dur = Stat(stats, "duração", "0.0 s")
        self.tile_loop = Stat(stats, "volta", "—")
        for i, t in enumerate((self.tile_ev, self.tile_dur, self.tile_loop)):
            t.grid(row=0, column=i, sticky="ew",
                   padx=(0 if i == 0 else 4, 0 if i == 2 else 4))

        # ---- transporte
        transport = ctk.CTkFrame(page, fg_color="transparent")
        transport.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        transport.grid_columnconfigure((0, 1, 2), weight=1)
        self.btn_rec = ctk.CTkButton(
            transport, text="●  Gravar", command=self.toggle_record,
            height=40, corner_radius=T.R_MD, fg_color=T.REC,
            hover_color=T.REC_H, text_color="#ffffff", font=font(13, "bold"))
        self.btn_stop = ctk.CTkButton(
            transport, text="■  Parar", command=self.stop_all, height=40,
            corner_radius=T.R_MD, fg_color=T.CARD_2, hover_color=T.HOVER,
            text_color=T.TEXT, font=font(13, "bold"))
        self.btn_play = ctk.CTkButton(
            transport, text="▶  Reproduzir", command=self.play, height=40,
            corner_radius=T.R_MD, fg_color=T.ACCENT, hover_color=T.ACCENT_H,
            text_color="#ffffff", font=font(13, "bold"))
        for i, b in enumerate((self.btn_rec, self.btn_stop, self.btn_play)):
            b.grid(row=0, column=i, sticky="ew",
                   padx=(0 if i == 0 else 6, 0 if i == 2 else 6))

        # ---- opcoes de reproducao
        opts = Card(page)
        opts.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        opts.grid_columnconfigure(0, weight=0)
        opts.grid_columnconfigure(1, weight=1)

        rep = ctk.CTkFrame(opts, fg_color="transparent")
        rep.grid(row=0, column=0, sticky="nw", padx=14, pady=(12, 0))
        SectionTitle(rep, "Repetições").pack(anchor="w")
        self.repeats = Stepper(rep, value=1, lo=0, hi=9999,
                               command=self.on_repeats, infinite_zero=True)
        self.repeats.pack(anchor="w", pady=(6, 0))
        self.rep_hint = tk.StringVar(value="uma vez")
        ctk.CTkLabel(rep, textvariable=self.rep_hint, text_color=T.FAINT,
                     font=font(10)).pack(anchor="w", pady=(3, 0))

        spd = ctk.CTkFrame(opts, fg_color="transparent")
        spd.grid(row=0, column=1, sticky="new", padx=(18, 14), pady=(12, 0))
        cab = ctk.CTkFrame(spd, fg_color="transparent")
        cab.pack(fill="x")
        SectionTitle(cab, "Velocidade").pack(side="left")
        self.speed_lbl = tk.StringVar(value="1.00x")
        ctk.CTkLabel(cab, textvariable=self.speed_lbl, text_color=T.ACCENT,
                     font=font(11, "bold", mono=True)).pack(side="right")
        self.speed = ctk.CTkSlider(
            spd, from_=0.25, to=4.0, number_of_steps=75,
            command=self.on_speed, height=16, button_color=T.ACCENT,
            button_hover_color=T.ACCENT_H, progress_color=T.ACCENT,
            fg_color=T.CARD_2)
        self.speed.set(1.0)
        self.speed.pack(fill="x", pady=(8, 0))
        ctk.CTkLabel(spd, text="0.25x lento   ·   4x rápido", anchor="w",
                     text_color=T.FAINT, font=font(10)).pack(fill="x")

        chaves = ctk.CTkFrame(opts, fg_color="transparent")
        chaves.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14,
                    pady=(12, 12))
        self.moves = ctk.CTkSwitch(
            chaves, text="Gravar movimento do mouse", command=self.on_moves,
            progress_color=T.ACCENT, button_color="#ffffff",
            fg_color=T.CARD_2, text_color=T.TEXT, font=font(12),
            switch_width=38, switch_height=18)
        self.moves.select() if self.cfg["record_moves"] else self.moves.deselect()
        self.moves.pack(side="left")
        self.topmost = ctk.CTkSwitch(
            chaves, text="Janela sempre por cima", command=self.on_topmost,
            progress_color=T.ACCENT, button_color="#ffffff",
            fg_color=T.CARD_2, text_color=T.TEXT, font=font(12),
            switch_width=38, switch_height=18)
        self.topmost.select() if self.cfg["topmost"] else self.topmost.deselect()
        self.topmost.pack(side="left", padx=(22, 0))

    # ----------------------------------------------- aba Configurações
    def _build_config(self, page):
        page.grid_columnconfigure(0, weight=1)

        hk = Card(page)
        hk.grid(row=0, column=0, sticky="ew")
        hk.grid_columnconfigure(0, weight=1)
        SectionTitle(hk, "Atalhos globais").grid(row=0, column=0, sticky="ew",
                                                 padx=14, pady=(12, 2))
        ctk.CTkLabel(hk, text="Reservados no Windows, funcionam dentro do "
                             "jogo. A tecla escolhida deixa de chegar ao jogo.",
                     text_color=T.FAINT, font=font(11), anchor="w",
                     justify="left", wraplength=430).grid(
            row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        self.key_btns = {}
        rows = ctk.CTkFrame(hk, fg_color="transparent")
        rows.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))
        rows.grid_columnconfigure(0, weight=1)
        for i, (nome, titulo) in enumerate((
                ("rec", "Gravar / parar gravação"),
                ("stop", "Parar tudo"),
                ("play", "Reproduzir"),
                ("mini", "Modo compacto"))):
            ctk.CTkLabel(rows, text=titulo, text_color=T.TEXT, anchor="w",
                         font=font(12)).grid(row=i, column=0, sticky="ew",
                                             pady=2)
            b = ctk.CTkButton(
                rows, text=key_label(self.cfg.key(nome)), width=92,
                height=28, corner_radius=T.R_SM, fg_color=T.CARD_2,
                hover_color=T.HOVER, text_color=T.TEXT,
                font=font(11, "bold", mono=True),
                command=lambda n=nome: self.capture_key(n))
            b.grid(row=i, column=1, sticky="e", pady=3)
            self.key_btns[nome] = b

        tm = Card(page)
        tm.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        tm.grid_columnconfigure(0, weight=1)
        SectionTitle(tm, "Tempos de reprodução").grid(
            row=0, column=0, sticky="ew", padx=14, pady=(12, 8))
        corpo = ctk.CTkFrame(tm, fg_color="transparent")
        corpo.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 12))
        corpo.grid_columnconfigure(0, weight=1)

        self.step_hold = self._time_row(
            corpo, 0, "Segurar o clique", self.cfg["hold_ms"], 5, 500, 5,
            "Clique curto demais não existe para o jogo: se desce e sobe "
            "dentro do mesmo quadro, o jogo não vê nada.")
        self.step_settle = self._time_row(
            corpo, 1, "Pausa após mover", self.cfg["settle_ms"], 0, 300, 5,
            "Tempo entre posicionar o cursor e apertar o botão, para o jogo "
            "registrar o que está sob o cursor.")
        self.step_move = self._time_row(
            corpo, 2, "Intervalo de movimento", self.cfg["move_ms"], 4, 100,
            2, "Na gravação: intervalo mínimo entre dois pontos de "
               "movimento. Maior = macro mais leve, menos fiel.")
        self.step_count = self._time_row(
            corpo, 3, "Contagem antes de tocar", self.cfg["countdown_s"], 0,
            10, 1, "Segundos entre apertar reproduzir e a macro começar — "
                   "tempo de clicar no jogo e tirar a mão.", sufixo="s")

        # ---- janela alvo
        jn = Card(page)
        jn.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        jn.grid_columnconfigure(0, weight=1)
        SectionTitle(jn, "Janela alvo").grid(row=0, column=0, sticky="ew",
                                             padx=14, pady=(12, 2))
        ctk.CTkLabel(jn, text="Ancora a macro na janela do jogo: as posições "
                              "passam a ser relativas a ela, então mover a "
                              "janela não quebra mais a gravação.",
                     text_color=T.FAINT, font=font(11), anchor="w",
                     justify="left", wraplength=430).grid(
            row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        alvo = ctk.CTkFrame(jn, fg_color="transparent")
        alvo.grid(row=2, column=0, sticky="ew", padx=14)
        alvo.grid_columnconfigure(0, weight=1)
        self.target_var = tk.StringVar(value="nenhuma — usa a janela em foco "
                                             "quando a gravação começa")
        ctk.CTkLabel(alvo, textvariable=self.target_var, text_color=T.TEXT,
                     font=font(11, mono=True), anchor="w",
                     wraplength=300, justify="left").grid(row=0, column=0,
                                                          sticky="ew")
        self.target_btn = ctk.CTkButton(
            alvo, text="Detectar (3s)", command=self.detect_target, width=104,
            height=28, corner_radius=T.R_SM, fg_color=T.CARD_2,
            hover_color=T.HOVER, text_color=T.TEXT, font=font(11),
            state="normal" if IS_WINDOWS else "disabled")
        self.target_btn.grid(row=0, column=1, padx=(8, 0))
        ctk.CTkButton(alvo, text="Limpar", command=self.clear_target, width=64,
                      height=28, corner_radius=T.R_SM, fg_color=T.CARD_2,
                      hover_color=T.HOVER, text_color=T.MUTED,
                      font=font(11)).grid(row=0, column=2, padx=(6, 0))

        sw = ctk.CTkFrame(jn, fg_color="transparent")
        sw.grid(row=3, column=0, sticky="ew", padx=14, pady=(12, 12))
        self.anchor_sw = ctk.CTkSwitch(
            sw, text="Ancorar coordenadas na janela", command=self.on_anchor,
            progress_color=T.ACCENT, button_color="#ffffff",
            fg_color=T.CARD_2, text_color=T.TEXT, font=font(12),
            switch_width=38, switch_height=18)
        self.anchor_sw.select() if self.cfg["anchor_window"] else \
            self.anchor_sw.deselect()
        self.anchor_sw.pack(anchor="w")
        self.scope_sw = ctk.CTkSwitch(
            sw, text="Capturar só com essa janela em foco",
            command=self.on_scope, progress_color=T.ACCENT,
            button_color="#ffffff", fg_color=T.CARD_2, text_color=T.TEXT,
            font=font(12), switch_width=38, switch_height=18)
        self.scope_sw.select() if self.cfg["scope_only"] else \
            self.scope_sw.deselect()
        self.scope_sw.pack(anchor="w", pady=(8, 0))
        ctk.CTkLabel(sw, text="Com isso ligado, nada do que você digita fora "
                              "do jogo chega a ser lido pelo programa.",
                     text_color=T.FAINT, font=font(10), anchor="w",
                     justify="left", wraplength=430).pack(anchor="w",
                                                          pady=(4, 0))

        acoes = ctk.CTkFrame(page, fg_color="transparent")
        acoes.grid(row=3, column=0, sticky="ew", pady=(10, 4))
        ctk.CTkButton(acoes, text="Salvar configurações",
                      command=self.save_config, width=168, height=34,
                      corner_radius=T.R_MD, fg_color=T.ACCENT_D,
                      hover_color="#242c55", text_color=T.ACCENT,
                      font=font(12, "bold")).pack(side="left")
        ctk.CTkButton(acoes, text="Restaurar padrões",
                      command=self.reset_config, width=150, height=34,
                      corner_radius=T.R_MD, fg_color=T.CARD,
                      hover_color=T.HOVER, text_color=T.TEXT,
                      font=font(12)).pack(side="left", padx=8)
        self.cfg_msg = tk.StringVar(value="")
        ctk.CTkLabel(acoes, textvariable=self.cfg_msg, text_color=T.OK,
                     font=font(11)).pack(side="left", padx=6)

    def _time_row(self, master, row, titulo, valor, lo, hi, step, explicacao,
                  sufixo="ms"):
        esq = ctk.CTkFrame(master, fg_color="transparent")
        esq.grid(row=row, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(esq, text=titulo, text_color=T.TEXT, anchor="w",
                     font=font(12)).pack(fill="x")
        ctk.CTkLabel(esq, text=explicacao, text_color=T.FAINT, anchor="w",
                     justify="left", wraplength=330,
                     font=font(10)).pack(fill="x")
        s = Stepper(master, value=valor, lo=lo, hi=hi, step=step,
                    suffix=sufixo, command=self.on_timing)
        s.grid(row=row, column=1, sticky="e", padx=(20, 0), pady=(0, 10))
        return s

    # ----------------------------------------------------- barra inferior
    def _build_statusbar(self, root):
        bar = ctk.CTkFrame(root, height=30, fg_color=T.SIDE, corner_radius=0)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        bar.grid_propagate(False)

        self.chips = ctk.CTkFrame(bar, fg_color="transparent")
        self.chips.pack(side="left", padx=12)
        self.render_chips()

        self.target_chip = tk.StringVar(value="alvo: automático")
        ctk.CTkLabel(bar, textvariable=self.target_chip, text_color=T.FAINT,
                     font=font(10, mono=True)).pack(side="left", padx=(6, 0))

        direita = ctk.CTkFrame(bar, fg_color="transparent")
        direita.pack(side="right", padx=12)
        self.hk_dot = Dot(direita, 8, T.FAINT)
        self.hk_dot.pack(side="left", pady=(2, 0))
        self.hint = tk.StringVar(value="iniciando…")
        ctk.CTkLabel(direita, textvariable=self.hint, text_color=T.MUTED,
                     font=font(10)).pack(side="left", padx=(6, 0))

    def render_chips(self):
        for w in self.chips.winfo_children():
            w.destroy()
        for nome, titulo in (("rec", "gravar"), ("stop", "parar"),
                             ("play", "tocar"), ("mini", "compacto")):
            Chip(self.chips, "%s  %s" % (key_label(self.cfg.key(nome)),
                                         titulo)).pack(side="left",
                                                       padx=(0, 6))

    # ================================================== biblioteca

    def refresh_library(self):
        for w in self.lib_area.winfo_children():
            w.destroy()
        itens = Library.list()
        self.lib_count.set(str(len(itens)))
        if not itens:
            ctk.CTkLabel(self.lib_area, justify="left", anchor="w",
                         text_color=T.FAINT, font=font(12),
                         text="nenhuma macro salva ainda\n\nGrave algo e "
                              "clique em\nSalvar macro atual").grid(
                row=0, column=0, sticky="ew", padx=10, pady=12)
            return
        for i, item in enumerate(itens):
            MacroRow(self.lib_area, item,
                     selected=(item["caminho"] == self.selected_path),
                     on_open=lambda it: self.load_path(it["caminho"]),
                     on_delete=self.delete_macro).grid(
                row=i, column=0, sticky="ew", pady=2)

    def save_to_library(self):
        if not self.recorder.events:
            messagebox.showinfo(APP_NAME, "Não há nada gravado para salvar.")
            return
        dlg = ctk.CTkInputDialog(title=APP_NAME, text="Nome da macro:",
                                 button_fg_color=T.ACCENT,
                                 button_hover_color=T.ACCENT_H,
                                 button_text_color="#ffffff",
                                 fg_color=T.CARD, entry_fg_color=T.CARD_2,
                                 entry_border_color=T.LINE,
                                 entry_text_color=T.TEXT)
        nome = (dlg.get_input() or "").strip()
        if not nome:
            return
        try:
            caminho = Library.save(nome, self.recorder.events,
                                   self.macro_window)
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Não consegui salvar: %s" % exc)
            return
        self.selected_path = caminho
        self.macro_name.set(os.path.basename(caminho))
        self.refresh_library()

    def delete_macro(self, item):
        if not messagebox.askyesno(APP_NAME, "Apagar “%s”?" % item["nome"]):
            return
        if Library.delete(item["caminho"]):
            if self.selected_path == item["caminho"]:
                self.selected_path = None
                self.macro_name.set("sem macro carregada")
            self.refresh_library()

    def load_path(self, caminho):
        try:
            self.recorder.events, self.macro_window = Library.read(caminho)
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Não consegui ler: %s" % exc)
            return
        self.selected_path = caminho
        self.macro_name.set(os.path.basename(caminho))
        self.refresh_library()
        self.refresh()

    def load_file(self):
        caminho = filedialog.askopenfilename(
            filetypes=[("Macro JSON", "*.json")], title="Abrir macro")
        if caminho:
            self.load_path(caminho)

    # ================================================== configuracoes

    def capture_key(self, nome):
        """Espera a proxima tecla e usa como atalho."""
        self.capture_target = nome
        self.key_btns[nome].configure(text="aperte…", fg_color=T.ACCENT_D,
                                      text_color=T.ACCENT)

    def apply_captured(self, key):
        nome = self.capture_target
        self.capture_target = None
        if nome is None:
            return
        self.cfg["hotkey_" + nome] = key_to_str(key)
        self.key_btns[nome].configure(text=key_label(key), fg_color=T.CARD_2,
                                      text_color=T.TEXT)
        self.render_chips()
        self._start_hotkeys()          # registra de novo com a tecla nova

    # ------------------------------------------------ janela alvo
    def _is_own(self, hwnd):
        """A janela e do proprio Magrow?"""
        try:
            if hwnd == self.root.winfo_id():
                return True
        except Exception:
            pass
        return WinWindows.title(hwnd).startswith(APP_NAME)

    def set_target(self, hwnd):
        self.target_hwnd = hwnd
        self.target_title = WinWindows.title(hwnd) or "(sem título)"
        self.target_var.set(self.target_title)
        self.target_chip.set("alvo: " + self.target_title[:28])

    def clear_target(self):
        self.target_hwnd = 0
        self.target_title = ""
        self.target_var.set("nenhuma — usa a janela em foco quando a "
                            "gravação começa")
        self.target_chip.set("alvo: automático")

    def detect_target(self):
        """Espera 3 s para voce clicar no jogo e pega a janela em foco."""
        self._det = 3
        self._detect_tick()

    def _detect_tick(self):
        if self._det > 0:
            self.target_btn.configure(text="clique nela… %d" % self._det)
            self._det -= 1
            self.root.after(1000, self._detect_tick)
            return
        self.target_btn.configure(text="Detectar (3s)")
        hwnd = WinWindows.foreground()
        if hwnd and not self._is_own(hwnd):
            self.set_target(hwnd)
        else:
            self.target_var.set("não deu — o Magrow estava em foco na hora")

    def on_anchor(self):
        ligado = bool(self.anchor_sw.get())
        self.recorder.anchor = ligado
        self.player.anchor = ligado

    def on_scope(self):
        self.recorder.scope_only = bool(self.scope_sw.get())

    def on_timing(self, _=None):
        self.player.hold = self.step_hold.get() / 1000.0
        self.player.settle = self.step_settle.get() / 1000.0
        self.recorder.move_throttle = self.step_move.get() / 1000.0

    def on_moves(self):
        self.recorder.record_moves = bool(self.moves.get())

    def on_topmost(self):
        self.set_topmost(bool(self.topmost.get()))

    def save_config(self):
        self.cfg["hold_ms"] = self.step_hold.get()
        self.cfg["settle_ms"] = self.step_settle.get()
        self.cfg["move_ms"] = self.step_move.get()
        self.cfg["countdown_s"] = self.step_count.get()
        self.cfg["topmost"] = bool(self.topmost.get())
        self.cfg["record_moves"] = bool(self.moves.get())
        self.cfg["anchor_window"] = bool(self.anchor_sw.get())
        self.cfg["scope_only"] = bool(self.scope_sw.get())
        ok = self.cfg.save()
        self.cfg_msg.set("salvo em config.json" if ok else "falhou ao salvar")
        self.root.after(2500, lambda: self.cfg_msg.set(""))

    def reset_config(self):
        self.cfg.reset()
        self.step_hold.set(self.cfg["hold_ms"])
        self.step_settle.set(self.cfg["settle_ms"])
        self.step_move.set(self.cfg["move_ms"])
        self.step_count.set(self.cfg["countdown_s"])
        self.anchor_sw.select() if self.cfg["anchor_window"] else \
            self.anchor_sw.deselect()
        self.scope_sw.select() if self.cfg["scope_only"] else \
            self.scope_sw.deselect()
        self.moves.select() if self.cfg["record_moves"] else self.moves.deselect()
        self.topmost.select() if self.cfg["topmost"] else self.topmost.deselect()
        for nome, b in self.key_btns.items():
            b.configure(text=key_label(self.cfg.key(nome)))
        self.on_timing()
        self.on_moves()
        self.on_anchor()
        self.on_scope()
        self.set_topmost(self.cfg["topmost"])
        self.render_chips()
        self._start_hotkeys()
        self.cfg_msg.set("padrões restaurados")
        self.root.after(2500, lambda: self.cfg_msg.set(""))

    # ================================================== entrada global

    def _start_listeners(self):
        self.mouse_listener = mouse.Listener(
            on_move=self.recorder.on_move,
            on_click=self.recorder.on_click,
            on_scroll=self.recorder.on_scroll)
        self.kb_listener = keyboard.Listener(
            on_press=lambda k: self.on_key(k, True),
            on_release=lambda k: self.on_key(k, False))
        self.mouse_listener.start()
        self.kb_listener.start()

    def _start_hotkeys(self):
        if not IS_WINDOWS:
            self.hint.set("atalhos globais: só no Windows")
            return
        if self.hotkeys:
            self.hotkeys.stop()
        self.hotkeys = WinHotkeys({
            self.cfg.key("rec"): lambda: self.root.after(0,
                                                         self.toggle_record),
            self.cfg.key("stop"): lambda: self.root.after(0, self.stop_all),
            self.cfg.key("play"): lambda: self.root.after(0, self.play),
            self.cfg.key("mini"): lambda: self.root.after(0, self.toggle_mini),
        })
        self.hotkeys.start()
        self.hotkeys.ready.wait(timeout=2.0)
        self.report_hotkeys()

    def report_hotkeys(self):
        if not self.hotkeys:
            return
        faltando = [key_label(self.cfg.key(n))
                    for n in ("rec", "stop", "play", "mini")
                    if self.cfg.key(n) not in self.hotkeys.registered]
        if faltando:
            self.hk_dot.set_color(T.WARN)
            self.hint.set("%s em uso por outro programa" % ", ".join(faltando))
        else:
            self.hk_dot.set_color(T.OK)
            self.hint.set("atalhos globais ativos")

    def on_key(self, key, pressed):
        try:
            self._on_key(key, pressed)
        except Exception:
            pass          # nunca deixar uma excecao derrubar o listener

    def _on_key(self, key, pressed):
        if self.capture_target is not None:
            if pressed:
                self.root.after(0, lambda k=key: self.apply_captured(k))
            return
        atalhos = {self.cfg.key(n) for n in ("rec", "stop", "play", "mini")}
        if key in atalhos:
            # se o Windows ja reservou a tecla, quem dispara e o
            # RegisterHotKey - aqui so ignoramos para nao agir duas vezes
            if self.hotkeys and key in self.hotkeys.registered:
                return
            if pressed:
                if key == self.cfg.key("rec"):
                    self.root.after(0, self.toggle_record)
                elif key == self.cfg.key("stop"):
                    self.root.after(0, self.stop_all)
                elif key == self.cfg.key("play"):
                    self.root.after(0, self.play)
                elif key == self.cfg.key("mini"):
                    self.root.after(0, self.toggle_mini)
            return          # atalho nunca entra na gravacao
        self.recorder.on_key(key, pressed)

    def watchdog(self):
        """O Windows derruba hooks lentos sem avisar; aqui religamos."""
        try:
            if not self.kb_listener.running:
                self.kb_listener = keyboard.Listener(
                    on_press=lambda k: self.on_key(k, True),
                    on_release=lambda k: self.on_key(k, False))
                self.kb_listener.start()
            if not self.mouse_listener.running:
                self.mouse_listener = mouse.Listener(
                    on_move=self.recorder.on_move,
                    on_click=self.recorder.on_click,
                    on_scroll=self.recorder.on_scroll)
                self.mouse_listener.start()
        except Exception:
            pass
        self.root.after(3000, self.watchdog)

    # ================================================== acoes

    def show_tab(self, nome):
        for p in (getattr(self, "page_ctrl", None),
                  getattr(self, "page_cfg", None)):
            if p:
                p.pack_forget()
        if nome == "Controle" and hasattr(self, "page_ctrl"):
            self.page_ctrl.pack(fill="both", expand=True)
        elif hasattr(self, "page_cfg"):
            self.page_cfg.pack(fill="both", expand=True)

    def toggle_record(self):
        if self.recorder.active:
            self.stop_all()
            return
        if self.player.running:
            return
        self.recorder.record_moves = bool(self.moves.get())
        # alvo explicito, ou a janela que estava em foco ao apertar F9
        hwnd = self.target_hwnd
        if not hwnd:
            fg = WinWindows.foreground()
            if fg and not self._is_own(fg):
                hwnd = fg
                self.set_target(fg)
        self.recorder.start(hwnd)
        self.macro_window = None
        self.macro_name.set("gravação nova")
        self.selected_path = None
        self.refresh_library()
        self.set_state("Gravando", T.REC, "0 eventos capturados")
        self._tick()

    def play(self):
        if self.recorder.active or self.player.running or self._count_job:
            return
        if not self.recorder.events:
            messagebox.showinfo(APP_NAME, "Grave ou carregue uma macro antes.")
            return
        self._count = self.step_count.get()
        if self._count > 0:
            self.set_state("Preparando", T.WARN, "clique no jogo…")
            self._countdown()
        else:
            self._start_play()

    def _countdown(self):
        """Tempo de clicar no jogo antes da macro comecar."""
        if self._count <= 0:
            self._count_job = None
            self._start_play()
            return
        texto = "começando em %d…" % self._count
        self.sub.set(texto)
        self.overlay.sub_var.set(texto)
        self._count -= 1
        self._count_job = self.root.after(1000, self._countdown)

    def _start_play(self):
        self._count = 0
        self.set_state("Reproduzindo", T.OK, "iniciando")
        self.player.start(self.recorder.events, self.repeats.get(),
                          self.speed.get(), self.macro_window)

    def stop_all(self):
        # cancela a contagem regressiva, se estiver rolando
        if self._count_job:
            self.root.after_cancel(self._count_job)
            self._count_job = None
        self._count = 0
        if self.recorder.active:
            self.recorder.stop()
            self.macro_window = self.recorder.window
            self.refresh()
        if self.player.running:
            self.player.stop()
        # botao de panico: solta teclas e botoes presos, sempre
        self.player.panic()
        if not (self.recorder.active or self.player.running):
            self.refresh()

    def on_play_finish(self):
        self.root.after(0, self.refresh)

    def on_repeats(self, value):
        self.rep_hint.set("até você parar" if value == 0
                          else ("uma vez" if value == 1
                                else "%d vezes" % value))

    def on_speed(self, value):
        self.speed_lbl.set("%.2fx" % value)

    # ------------------------------------------------------ estado

    def set_state(self, title, color, sub):
        self.status.set(title)
        self.dot.set_color(color)
        self.sub.set(sub)
        self.bar.configure(progress_color=color)
        gravando = (title == "Gravando")
        self.btn_rec.configure(
            text="■  Parar gravação" if gravando else "●  Gravar")
        self.btn_play.configure(state="disabled" if gravando else "normal")
        self.overlay.set_state(title, color, sub)
        if title == "Pronto":
            self.set_progress(0)
            self.tile_loop.set("—")

    def refresh(self):
        n = len(self.recorder.events)
        dur = self.recorder.duration()
        self.tile_ev.set(str(n))
        self.tile_dur.set("%.1f s" % dur)
        if n:
            sub = "%d eventos · %.1f s gravados" % (n, dur)
        else:
            sub = "nenhuma macro na memória"
            self.macro_name.set("sem macro carregada")
        self.set_state("Pronto", T.MUTED, sub)

    def _tick(self):
        """Contador ao vivo enquanto grava."""
        if not self.recorder.active:
            return
        n = len(self.recorder.events)
        texto = "%d eventos capturados" % n
        self.sub.set(texto)
        self.overlay.sub_var.set(texto)
        self.tile_ev.set(str(n))
        self.tile_dur.set("%.1f s" % self.recorder.duration())
        self.root.after(300, self._tick)

    def set_progress(self, frac):
        frac = max(0.0, min(1.0, frac))
        self.bar.set(frac)
        self.overlay.set_progress(frac)

    def set_sub_async(self, text):
        def aplicar():
            self.sub.set(text)
            self.overlay.sub_var.set(text)
            self.tile_loop.set(text.split()[1] if text.startswith("volta")
                               else "—")
        self.root.after(0, aplicar)

    def set_progress_async(self, frac):
        self.root.after(0, lambda: self.set_progress(frac))

    # -------------------------------------------- painel flutuante

    def set_topmost(self, on=True):
        self.root.attributes("-topmost", bool(on))

    def toggle_mini(self):
        self.exit_mini() if self.mini else self.enter_mini()

    def enter_mini(self):
        self.mini = True
        self.root.withdraw()
        self.overlay.deiconify()
        self.overlay.after(50, lambda: self.overlay.overrideredirect(True))

    def exit_mini(self):
        self.mini = False
        self.overlay.withdraw()
        self.root.deiconify()

    # -------------------------------------------------------- fim

    def quit(self):
        self.stop_all()
        try:
            self.mouse_listener.stop()
            self.kb_listener.stop()
            if self.hotkeys:
                self.hotkeys.stop()
            self.overlay.destroy()
        except Exception:
            pass
        self.root.destroy()


def main():
    # sem isso, em tela com escala 125% o Windows mente sobre as coordenadas
    # e todo clique da macro cai alguns pixels fora do alvo.
    # O customtkinter tambem mexe em DPI: mantemos a escala de widgets ligada
    # (interface nitida) e forcamos a consciencia por monitor aqui.
    if IS_WINDOWS:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

    root = ctk.CTk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
