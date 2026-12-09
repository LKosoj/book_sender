#!/usr/bin/env python3
"""Ручной GUI-тест BookSender: профили читалок.

Запуск (нужен экран; окна не показываются):  .venv/bin/python tests/gui_smoke_profiles.py

Две mock-читалки с разными deviceId; невидимые окна, без mainloop."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

BS_DIR = Path(__file__).resolve().parents[1]
CFG = Path(tempfile.mkdtemp(prefix="guismoke3_cfg_")) / "settings.json"
os.environ["BOOKSENDER_SETTINGS"] = str(CFG)
sys.path.insert(0, str(BS_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tkinter as tk
from tkinter import messagebox, simpledialog

_RealTk = tk.Tk


class _SmokeTk(_RealTk):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.withdraw()

    def mainloop(self, *a, **kw):
        pass


tk.Tk = _SmokeTk
messagebox.askyesno = lambda *a, **kw: True
messagebox.showinfo = lambda *a, **kw: None

import book_sender as bs
import selftest as st

tmp = Path(tempfile.mkdtemp(prefix="guismoke3_"))
(tmp / "book.fb2").write_bytes(st.make_fb2("Проверка пера", "t1"))
(tmp / "plain.txt").write_text("Текст", "utf-8")
sd_a = Path(tempfile.mkdtemp(prefix="guismoke3_sd_"))
sd_b = Path(tempfile.mkdtemp(prefix="guismoke3_sd_"))
srv_a, host_a = st.make_mock(sd_a, device_id="a" * 64)
srv_b, host_b = st.make_mock(sd_b, device_id="b" * 64)
key_a, key_b = "id:" + "a" * 64, "id:" + "b" * 64
ident_a, ident_b = bs.device_identity(host_a), bs.device_identity(host_b)
BOOK = "тестов иван - проверка пера.epub"

# старые (допрофильные) настройки — их должна унаследовать ПЕРВАЯ читалка
CFG.write_text(json.dumps({
    "host": host_a, "dest": "/Lib", "mode": "Перезаписывать",
    "device_excluded": ["plain.epub"], "language": "ru"}, ensure_ascii=False),
    "utf-8")

app = bs.run_gui()
app.folder_var.set(str(tmp))
app.scan_files()
assert bs.current_language() == "ru", bs.current_language()


def pump(seconds=1.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.root.update()
        app.poll_queue()
        if app.browser is not None and not app.browser.closed:
            app.browser._poll()
        time.sleep(0.03)


def wait_online(flag, seconds=10):
    """Дождаться состояния онлайн/офлайн (опрос мог быть занят другим циклом)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end and app.device_online is not flag:
        app.poll_device()
        pump(0.5)
    assert app.device_online is flag, flag


def row_status(name):
    return app.tree.set(app.iids[[p.name for p in app.files].index(name)], "status")


# 1) первая читалка в сети: профиль создан, наследует старые настройки
pump(2)
assert app.device_online and app.P.current_key() == key_a, app.P.devices.keys()
A = app.P.devices[key_a]
assert A["excluded"] == ["plain.epub"] and A["dest"] == "/Lib" and A["replace"] is True, A
assert (app.host_var.get(), app.dest_var.get(), app.mode_var.get()) == \
    (host_a, "/Lib", "Перезаписывать"), (
    app.host_var.get(), app.dest_var.get(), app.mode_var.get())
assert row_status("plain.txt") == bs.t("status.excluded")
assert app.profile_box.get() == A["name"] and app.browser_btn.winfo_manager() == "pack"
print("первая читалка: профиль создан, наследует старые настройки — ОК")

# 2) переименование профиля
simpledialog.askstring = lambda *a, **kw: "  Моя читалка  "
app.rename_profile()
assert A["name"] == "Моя читалка" and app.profile_box.get() == "Моя читалка"
assert "Моя читалка" in app.device_lbl.cget("text")
print("переименование профиля — ОК")

# 3) «Найти» нашёл две: выбрана вторая -> свой профиль БЕЗ наследования
app._pick_device = lambda idents: next(i for i in idents if i["key"] == key_b)
app.q.put(("devices", [ident_a, ident_b]))
pump(1.5)
assert app.P.current_key() == key_b
B = app.P.devices[key_b]
assert B["excluded"] == [] and B["dest"] == "/Books" and B["replace"] is False, B
assert (app.host_var.get(), app.dest_var.get(), app.mode_var.get()) == \
    (host_b, "/Books", bs.t("gui.mode_skip"))
assert row_status("plain.txt") == "—"
assert len(app.profile_box["values"]) == 2 and app.profile_box.get() == B["name"]
simpledialog.askstring = lambda *a, **kw: "Вторая"
app.rename_profile()
assert B["name"] == "Вторая"
print("выбор из двух читалок: второй профиль чистый, поля переключены — ОК")

# 4) удаление через браузер пишется в профиль ЭТОЙ читалки
logs = []
s, _, e = bs.run_batch([tmp / "book.fb2"], host_b, "/Books", False,
                       bs.detect_tools(), logs.append, device_key=key_b,
                       excluded_resolver=lambda i: app.P.excluded(i["key"]))
assert s == 1 and e == 0, logs
app.open_browser()
pump(2)
br = app.browser
assert br.key == key_b
iid = br.iids[[x["path"] for x in br.entries].index(
    "/Books/Иван Тестов/Тестов Иван - Проверка пера.epub")]
br.tree.selection_set(iid)
br.delete_selected()
pump(2)
assert B["excluded"] == [BOOK], B["excluded"]
assert A["excluded"] == ["plain.epub"], "профиль первой читалки не должен измениться"
assert row_status("book.fb2") == bs.t("status.excluded")
br.close()
app._menu_row = app.iids[[p.name for p in app.files].index("plain.txt")]
app._set_excluded(True)
assert set(B["excluded"]) == {BOOK, "plain.epub"} and A["excluded"] == ["plain.epub"]
print("исключения раздельные: удаление в браузере и правый клик — в профиль своей читалки — ОК")

# 5) переключение обратно на первую: её поля и её отметки
app.profile_box.current(app._profile_keys.index(key_a))
app.on_profile_pick()
assert app.P.current_key() == key_a
assert (app.host_var.get(), app.dest_var.get(), app.mode_var.get()) == \
    (host_a, "/Lib", "Перезаписывать")
assert row_status("plain.txt") == bs.t("status.excluded")
assert row_status("book.fb2") == "—"
assert "Моя читалка" in app.device_lbl.cget("text")
print("переключение профилей: свои поля и отметки — ОК")

# 6) сохранение: оба профиля, текущая — первая
app.save_settings()
data = json.loads(CFG.read_text("utf-8"))
assert set(data["devices"]) == {key_a, key_b} and data["current_device"] == key_a
assert data["devices"][key_a]["name"] == "Моя читалка"
assert data["devices"][key_b]["name"] == "Вторая"
assert set(data["devices"][key_b]["excluded"]) == {BOOK, "plain.epub"}
assert data["devices"][key_a]["excluded"] == ["plain.epub"]
print("сохранение профилей — ОК")

# 7) своя читалка молчит, в сети чужая: НЕ переключаемся, пишем один раз
real_check = bs.check_presence
bs.check_presence = lambda key, host: (None, ident_b)
notice = bs.t("log.other_reader", name=bs.default_profile_name(ident_b), ip=ident_b["host"])


def log_count():
    return app.log_text.get("1.0", "end").count(notice)


wait_online(False)
assert app.P.current_key() == key_a
end = time.monotonic() + 10
while time.monotonic() < end and log_count() == 0:
    app.poll_device()
    pump(0.5)
n1 = log_count()
for _ in range(3):  # ещё три «обнаружения» — уведомление не должно дублироваться
    app.q.put(("presence", None, ident_b, app._presence_host()))
pump(0.5)
assert n1 == 1 and log_count() == 1, (n1, log_count())
assert len(app.P.devices) == 2, "чужая читалка не должна получить профиль сама"
print("чужая читалка в сети: без молчаливого переключения, уведомление один раз — ОК")

# 8) своя читалка реально ушла из сети
bs.check_presence = real_check
srv_a.shutdown()
srv_a.server_close()
wait_online(False)
assert app.P.current_key() == key_a
assert app.device_lbl.cget("text") == f"○ Моя читалка — {bs.t('gui.not_connected')}"
assert app.browser_btn.winfo_manager() == ""
print("своя читалка ушла: офлайн, кнопка браузера скрыта — ОК")

# 9) отмена в диалоге выбора ничего не меняет
app._pick_device = lambda idents: None
app.q.put(("devices", [ident_a, ident_b]))  # диалог возможен только при нескольких
pump(1)
assert app.P.current_key() == key_a and len(app.P.devices) == 2
print("отмена выбора читалки — ОК")

# 10) своя читалка вернулась по НОВОМУ адресу (deviceId тот же)
srv_a2, host_a2 = st.make_mock(sd_a, device_id="a" * 64)
app.q.put(("presence", bs.device_identity(host_a2), None))
pump(0.5)
assert app.P.current_key() == key_a and app.host_var.get() == host_a2
assert app.device_online and app.P.devices[key_a] is A
app.host_var.set("10.0.0.5")  # пользователь набивает адрес — не затираем
app.q.put(("presence", ident_a, None))
pump(0.5)
assert app.host_var.get() == "10.0.0.5"
print("возврат своей читалки по новому IP; набранный адрес не затирается — ОК")

# 11) ручное переключение на другую читалку: до подтверждения опросом — «не в сети»
app.profile_box.current(app._profile_keys.index(key_b))
app.on_profile_pick()
assert app.P.current_key() == key_b and app.device_online is False
assert app.browser_btn.winfo_manager() == ""
wait_online(True)  # читалка B в сети (сервер работает) -> подтверждена
assert app.device_online and "Вторая" in app.device_lbl.cget("text")
print("ручное переключение: без подтверждения офлайн, затем онлайн — ОК")

# 12) смена языка: список профилей и подпись сохраняются
app.lang_var.set("English")
app.change_language()
pump(0.3)
assert bs.t("gui.find") == "Find"
assert app.profile_box.get() == B["name"] and len(app.profile_box["values"]) == 2
assert "Вторая" in app.device_lbl.cget("text")
app.lang_var.set("Русский")
app.change_language()
pump(0.3)
assert bs.t("gui.find") == "Найти" and app.profile_box.get() == B["name"]
print("смена языка: профили и подпись на месте — ОК")

srv_b.shutdown()
srv_a2.shutdown()
app.root.destroy()
print("GUI-ПРОФИЛИ: ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ ✔")
