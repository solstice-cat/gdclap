import tkinter as tk
from tkinter import ttk
import threading
import queue
import time
import audioop
import sounddevice as sd
from pynput.keyboard import Key, Controller as KeyboardController
import sys

# ====== НАСТРОЙКИ ======
JUMP_KEY = "space"          # клавиша прыжка (space / up / w)
THRESHOLD = 0.50            # порог громкости (подбери под микрофон, обычно 0.01–0.05)
HOLD_THRESHOLD = 0.2        # граница тап/зажим (сек)
SAMPLE_RATE = 44100
CHUNK_DURATION = 0.01       # 10 мс
# =======================

keyboard = KeyboardController()

# Глобальные переменные
NORMAL_IDLE, NORMAL_WAITING, NORMAL_HOLDING = 0, 1, 2
normal_state = NORMAL_IDLE
normal_sound_start = 0
normal_holding = False

action_queue = queue.Queue()
stop_event = threading.Event()

def press(key):
    if key == "space": keyboard.press(Key.space)
    elif key == "up": keyboard.press(Key.up)
    elif key == "w": keyboard.press('w')
    else: keyboard.press(key)

def release(key):
    if key == "space": keyboard.release(Key.space)
    elif key == "up": keyboard.release(Key.up)
    elif key == "w": keyboard.release('w')
    else: keyboard.release(key)

def tap(key, dur=0.05):
    press(key)
    time.sleep(dur)
    release(key)

# Аудиоколбэк
def audio_callback(indata, frames, time_info, status):
    global normal_state, normal_sound_start, normal_holding
    if status:
        action_queue.put(("log", f"Audio status: {status}"))
    # RMS громкость (16-бит, 0..1)
    rms = audioop.rms(indata, 2) / 32768.0
    now = time.time()

    # Отправляем громкость в GUI
    action_queue.put(("volume", rms))

    # Машина состояний
    if rms > THRESHOLD:
        if normal_state == NORMAL_IDLE:
            normal_sound_start = now
            normal_state = NORMAL_WAITING
        elif normal_state == NORMAL_WAITING:
            if now - normal_sound_start >= HOLD_THRESHOLD:
                press(JUMP_KEY)
                normal_state = NORMAL_HOLDING
                normal_holding = True
                action_queue.put(("log", "🔊 ЗАЖИМ"))
    else:
        if normal_state == NORMAL_WAITING:
            if now - normal_sound_start >= 0.02:
                tap(JUMP_KEY)
                action_queue.put(("log", "⚡ ТАП"))
            normal_state = NORMAL_IDLE
        elif normal_state == NORMAL_HOLDING:
            release(JUMP_KEY)
            normal_state = NORMAL_IDLE
            normal_holding = False
            action_queue.put(("log", "🔇 ОТПУСКАЮ"))

# Поток аудио
def audio_thread_func():
    try:
        with sd.InputStream(callback=audio_callback,
                            channels=1,
                            samplerate=SAMPLE_RATE,
                            blocksize=int(SAMPLE_RATE * CHUNK_DURATION)):
            while not stop_event.is_set():
                time.sleep(0.1)
    except Exception as e:
        action_queue.put(("log", f"❌ Ошибка аудио: {e}"))

# ====== GUI ======
class GdClapsApp:
    def __init__(self, root):
        self.root = root
        self.root.title("gdclaps")
        self.root.geometry("400x300")
        self.root.resizable(False, False)

        title = ttk.Label(root, text="gdclaps – управление хлопками", font=("Arial", 14))
        title.pack(pady=10)

        self.volume_var = tk.DoubleVar(value=0.0)
        self.volume_bar = ttk.Progressbar(root, variable=self.volume_var, maximum=1.0, length=300)
        self.volume_bar.pack(pady=5)
        self.volume_label = ttk.Label(root, text="Громкость: 0.00")
        self.volume_label.pack()

        self.log_frame = ttk.LabelFrame(root, text="Лог", padding=5)
        self.log_frame.pack(fill="both", expand=True, padx=10, pady=10)
        self.log_text = tk.Text(self.log_frame, height=8, state="disabled", bg="#f0f0f0")
        self.log_text.pack(fill="both", expand=True)

        self.exit_btn = ttk.Button(root, text="Выход", command=self.safe_exit)
        self.exit_btn.pack(pady=5)

        # Запускаем аудиопоток
        self.audio_thread = threading.Thread(target=audio_thread_func, daemon=True)
        self.audio_thread.start()

        self.process_queue()

    def process_queue(self):
        try:
            while True:
                msg = action_queue.get_nowait()
                if msg[0] == "volume":
                    vol = msg[1]
                    self.volume_var.set(vol)
                    self.volume_label.config(text=f"Громкость: {vol:.2f}")
                elif msg[0] == "log":
                    self.log_text.config(state="normal")
                    self.log_text.insert("end", msg[1] + "\n")
                    self.log_text.see("end")
                    self.log_text.config(state="disabled")
        except queue.Empty:
            pass
        self.root.after(100, self.process_queue)

    def safe_exit(self):
        stop_event.set()
        if normal_holding:
            release(JUMP_KEY)
        self.root.destroy()
        sys.exit(0)

if __name__ == "__main__":
    root = tk.Tk()
    app = GdClapsApp(root)
    root.protocol("WM_DELETE_WINDOW", app.safe_exit)
    root.mainloop()