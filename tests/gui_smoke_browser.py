#!/usr/bin/env python3
"""Ручной GUI-тест BookSender: превью обложек + браузер читалки (поверх профилей).

Запуск (нужен экран; окна не показываются):  .venv/bin/python tests/gui_smoke_browser.py
Невидимые окна, без mainloop; mock-читалка из tests/selftest.py."""
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

BS_DIR = Path(__file__).resolve().parents[1]
os.environ["BOOKSENDER_SETTINGS"] = str(
    Path(tempfile.mkdtemp(prefix="gs4_cfg_")) / "settings.json")
sys.path.insert(0, str(BS_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tkinter as tk
from tkinter import messagebox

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

tmp = Path(tempfile.mkdtemp(prefix="gs4_"))
(tmp / "book.fb2").write_bytes(st.make_fb2("Проверка пера", "t1"))
(tmp / "plain.txt").write_text("Текст без обложки", "utf-8")
# EPUB с обложкой, который есть ТОЛЬКО на устройстве (вне папки каталога)
other = Path(tempfile.mkdtemp(prefix="gs4_other_"))
with zipfile.ZipFile(other / "device_only.epub", "w") as z:
    z.writestr("mimetype", "application/epub+zip")
    z.writestr("META-INF/container.xml",
               '<?xml version="1.0"?><container version="1.0" '
               'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
               '<rootfiles><rootfile full-path="OEBPS/content.opf" '
               'media-type="application/oebps-package+xml"/></rootfiles></container>')
    z.writestr("OEBPS/content.opf",
               '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" '
               'version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
               '<dc:title>Только на читалке</dc:title>'
               '<dc:creator>Пётр Сетевой</dc:creator></metadata>'
               '<manifest><item id="ch1" href="ch1.xhtml" '
               'media-type="application/xhtml+xml"/>'
               '<item id="cimg" href="cover.png" media-type="image/png" '
               'properties="cover-image"/></manifest>'
               '<spine><itemref idref="ch1"/></spine></package>')
    z.writestr("OEBPS/ch1.xhtml", "<html><body><p>x</p></body></html>")
    z.writestr("OEBPS/cover.png", st.PNG)
storage = Path(tempfile.mkdtemp(prefix="gs4_sd_"))  # вне папки каталога
srv, host = st.make_mock(storage, device_id="c" * 64)
key = "id:" + "c" * 64

app = bs.run_gui()
app.folder_var.set(str(tmp))
app.scan_files()


def pump(seconds=2.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.root.update()
        app.poll_queue()
        if app.browser is not None and not app.browser.closed:
            app.browser._poll()
        time.sleep(0.03)


def select(name):
    idx = next(i for i, p in enumerate(app.files) if p.name == name)
    app.tree.selection_set(app.iids[idx])
    app.tree.event_generate("<<TreeviewSelect>>")


# --- A. превью обложки в главном окне
select("book.fb2")
pump()
assert app._cover_photo is not None, "обложка не показалась"
info = app.cover_info.cget("text")
assert "Проверка пера" in info and "Тестов" in info, info
assert str(tmp / "book.fb2") in app._cover_cache, "кэш не заполнен"
app._cover_photo = None
select("plain.txt")
pump(0.5)
select("book.fb2")
assert app._cover_photo is not None, "кэш не сработал"
select("plain.txt")
pump()
assert app._cover_photo is None
assert app.cover_label.cget("text") == bs.t("gui.cover_none")
app.tree.selection_remove(*app.tree.selection())
app.tree.event_generate("<<TreeviewSelect>>")
assert app._cover_photo is None
print("превью обложек: обложка, кэш, заглушка, очистка — ОК")

# --- B. браузер читалки поверх профилей
assert not app.device_online and app.browser_btn.winfo_manager() == ""
app.q.put(("presence", bs.device_identity(host), None))
pump(0.5)
assert app.device_online and app.P.current_key() == key
assert app.browser_btn.winfo_manager() == "pack"
print("читалка в сети: профиль создан, кнопка браузера видна — ОК")

tools = bs.detect_tools()
logs = []
_s, _k, e = bs.run_batch(app.files, host, "/Books", False, tools, logs.append,
                         device_key=key,
                         excluded_resolver=lambda i: app.P.excluded(i["key"]))
assert e == 0, logs
(storage / "Books").mkdir(exist_ok=True)
(storage / "Books" / "device_only.epub").write_bytes(
    (other / "device_only.epub").read_bytes())
app.open_browser()
pump(2.5)
br = app.browser
assert br is not None and br.key == key
BOOK = "/Books/Иван Тестов/Тестов Иван - Проверка пера.epub"


def brow(path):
    return br.iids[[x["path"] for x in br.entries].index(path)]


paths = [x["path"] for x in br.entries]
assert {BOOK, "/Books/plain.epub", "/Books/device_only.epub"} <= set(paths), paths
assert br.tree.set(brow(BOOK), "sync") == bs.t("browser.sync_yes")
assert br.tree.set(brow("/Books/device_only.epub"), "sync") == bs.t("browser.sync_no")
print(f"браузер: список устройства ({len(paths)} файлов), отметки каталога — ОК")

br.tree.selection_set(brow(BOOK))
br.tree.event_generate("<<TreeviewSelect>>")
pump()
assert br._cover_photo is not None, "обложка из каталога не показалась"
assert br.cover_src.cget("text") == bs.t("browser.cover_local")
br.tree.selection_set(brow("/Books/device_only.epub"))
br.tree.event_generate("<<TreeviewSelect>>")
pump(3)
assert br._cover_photo is not None, "обложка с устройства не скачалась"
assert br.cover_src.cget("text") == bs.t("browser.cover_device")
assert "Только на читалке" in br.cover_info.cget("text")
print("обложки: из каталога и скачанная с читалки — ОК")

br.tree.selection_set(brow("/Books/device_only.epub"), brow("/Books/plain.epub"))
br.delete_selected()
pump(2.5)
assert not (storage / "Books" / "device_only.epub").exists()
assert not (storage / "Books" / "plain.epub").exists()
assert (storage / "Books" / "Иван Тестов"
        / "Тестов Иван - Проверка пера.epub").is_file(), "невыбранное цело"
assert "/Books/device_only.epub" not in [x["path"] for x in br.entries]
excl = app.excluded_set()
assert "plain.epub" in excl and "device_only.epub" in excl, excl
print("удаление с читалки: выбранное удалено, исключения в профиле — ОК")

iid_main = app.iids[[p.name for p in app.files].index("plain.txt")]
assert app.tree.set(iid_main, "status") == bs.t("status.excluded")
app._menu_row = iid_main
app._set_excluded(False)
assert "plain.epub" not in app.excluded_set()
assert app.tree.set(iid_main, "status") != bs.t("status.excluded")
sre, _, ere = bs.run_batch([tmp / "plain.txt"], host, "/Books", False, tools,
                           logs.append, device_key=key,
                           excluded_resolver=lambda i: app.P.excluded(i["key"]))
assert sre == 1 and ere == 0 and (storage / "Books" / "plain.epub").is_file()
print("«Снова отправлять»: запрет снят, книга загружена повторно — ОК")

br.close()
assert app.browser is None
srv.shutdown()
srv.server_close()
app.poll_device()
pump(2)
assert app.device_online is False and app.browser_btn.winfo_manager() == ""
srv2, host2 = st.make_mock(storage, device_id="c" * 64)  # та же читалка, новый адрес
app.q.put(("presence", bs.device_identity(host2), None))
pump(0.5)
assert app.device_online and app.P.current_key() == key and app.host_var.get() == host2
print("уход/возврат читалки: кнопка скрыта/показана, тот же профиль по новому IP — ОК")

srv2.shutdown()
app.root.destroy()
print("GUI-РЕГРЕССИЯ: ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ ✔")
