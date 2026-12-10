"""TorrentBox: просмотр и скачивание .torrent файлов из папки GitHub-репозитория.
Интерфейс в стиле DBI (homebrew для Switch). Работает на Windows и Android (Flet)."""

import json
import os
import sys
import threading
import urllib.parse
import urllib.request

import flet as ft

APP_NAME = "TorrentBox"
APP_VERSION = "1.0"

# Значения по умолчанию. Можно вписать свои, чтобы не вводить в настройках.
DEFAULTS = {
    "owner": "",          # например: timur
    "repo": "",           # например: torrents
    "branch": "main",
    "folder": "torrents",
    "token": "",          # необязательно, нужен для приватного репо или лимитов API
}

# Цвета в духе DBI
BG = "#0f0f0f"
BAR = "#1c1c1c"
TEXT = "#e6e6e6"
DIM = "#8a8a8a"
ACCENT = "#00c3e3"
SEL_BG = "#2a2a2a"
OK = "#4cd964"
ERR = "#ff5252"
FONT = "Consolas"


def human_size(n):
    if n is None:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def http_get(url, token=""):
    req = urllib.request.Request(url, headers={"User-Agent": APP_NAME})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def fetch_torrents(cfg):
    """Список .torrent из папки репозитория (с подпапками) одним запросом."""
    o, r, b = cfg["owner"], cfg["repo"], cfg["branch"]
    url = f"https://api.github.com/repos/{o}/{r}/git/trees/{urllib.parse.quote(b)}?recursive=1"
    data = json.loads(http_get(url, cfg["token"]))
    folder = cfg["folder"].strip("/")
    prefix = folder + "/" if folder else ""
    items = []
    for node in data.get("tree", []):
        path = node["path"]
        if node["type"] != "blob" or not path.lower().endswith(".torrent"):
            continue
        if prefix and not path.startswith(prefix):
            continue
        rel = path[len(prefix):]
        parts = rel.split("/")
        items.append({
            "path": path,
            "name": parts[-1][:-8],
            "category": "/".join(parts[:-1]) or "-",
            "size": node.get("size"),
        })
    return items


def raw_url(cfg, path):
    return "https://raw.githubusercontent.com/{}/{}/{}/{}".format(
        cfg["owner"], cfg["repo"], urllib.parse.quote(cfg["branch"]),
        urllib.parse.quote(path))


def downloads_dir():
    d = os.path.join(os.path.expanduser("~"), "Downloads")
    os.makedirs(d, exist_ok=True)
    return d


def main(page: ft.Page):
    page.title = APP_NAME
    page.bgcolor = BG
    page.padding = 0
    page.theme_mode = ft.ThemeMode.DARK
    page.theme = ft.Theme(font_family=FONT)
    page.window.width = 1100
    page.window.height = 680

    is_mobile = page.platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS)

    # ---------- состояние ----------
    cfg = dict(DEFAULTS)
    for k in cfg:
        v = page.client_storage.get(f"tb_{k}")
        if v is not None:
            cfg[k] = v

    state = {
        "all": [], "shown": [], "sel": 0, "marked": set(),
        "sort": "name", "category": None, "screen": "list",
    }

    def T(text, size=15, color=TEXT, weight=None, expand=False):
        return ft.Text(text, size=size, color=color, weight=weight, font_family=FONT,
                       no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS, expand=expand)

    # ---------- верхняя панель ----------
    header_info = T("", 13, DIM)
    header = ft.Container(
        bgcolor=BAR, padding=ft.padding.symmetric(10, 16),
        content=ft.Row([
            T(f"{APP_NAME} {APP_VERSION}", 17, ACCENT, ft.FontWeight.BOLD),
            ft.Container(expand=True),
            header_info,
        ]),
    )

    search = ft.TextField(
        hint_text="Поиск...", text_size=15, height=44, dense=True,
        border_color=DIM, focused_border_color=ACCENT, cursor_color=ACCENT,
        prefix_icon=ft.Icons.SEARCH, text_style=ft.TextStyle(font_family=FONT),
        content_padding=ft.padding.symmetric(8, 10), expand=True,
    )

    cat_label = T("Категория: все", 13, DIM)
    sort_label = T("Сортировка: имя", 13, DIM)
    count_label = T("", 13, DIM)

    toolbar = ft.Container(
        padding=ft.padding.only(16, 10, 16, 4),
        content=ft.Column([
            ft.Row([search]),
            ft.Row([cat_label, T("|", 13, DIM), sort_label,
                    ft.Container(expand=True), count_label]),
        ], spacing=6),
    )

    list_view = ft.ListView(expand=True, spacing=0, padding=ft.padding.symmetric(0, 8))

    status = T("", 13, DIM, expand=True)

    def hint(btn, label, action):
        return ft.Container(
            content=ft.Row([
                ft.Container(T(btn, 12, BG, ft.FontWeight.BOLD), bgcolor=TEXT,
                             border_radius=10, padding=ft.padding.symmetric(1, 7)),
                T(label, 13, TEXT),
            ], spacing=5),
            on_click=lambda e: action(), ink=True, border_radius=6,
            padding=ft.padding.symmetric(4, 6),
        )

    # ---------- логика списка ----------
    def apply_filter(keep_sel=False):
        q = (search.value or "").lower().strip()
        items = state["all"]
        if state["category"]:
            items = [i for i in items if i["category"] == state["category"]]
        if q:
            words = q.split()
            items = [i for i in items
                     if all(w in (i["name"] + " " + i["category"]).lower() for w in words)]
        if state["sort"] == "name":
            items = sorted(items, key=lambda i: i["name"].lower())
        elif state["sort"] == "size":
            items = sorted(items, key=lambda i: -(i["size"] or 0))
        else:
            items = sorted(items, key=lambda i: (i["category"].lower(), i["name"].lower()))
        state["shown"] = items
        if not keep_sel:
            state["sel"] = 0
        state["sel"] = min(state["sel"], max(len(items) - 1, 0))
        render_list()

    def row(i, item):
        selected = i == state["sel"]
        marked = item["path"] in state["marked"]
        return ft.Container(
            key=str(i),
            bgcolor=SEL_BG if selected else None,
            border=ft.border.only(left=ft.BorderSide(3, ACCENT if selected else BG)),
            padding=ft.padding.symmetric(9, 12),
            on_click=lambda e, idx=i: click_row(idx),
            content=ft.Row([
                T("[x]" if marked else "[ ]", 14, OK if marked else DIM),
                T(item["name"], 15, ACCENT if selected else TEXT, expand=True),
                T(item["category"], 13, DIM),
                ft.Container(T(human_size(item["size"]), 13, DIM), width=80,
                             alignment=ft.alignment.center_right),
            ], spacing=12),
        )

    def render_list():
        shown = state["shown"]
        list_view.controls = [row(i, it) for i, it in enumerate(shown)]
        if not shown:
            list_view.controls = [ft.Container(T("Ничего не найдено", 15, DIM), padding=20)]
        count_label.value = f"{len(shown)} из {len(state['all'])}" + (
            f"  | отмечено: {len(state['marked'])}" if state["marked"] else "")
        cat_label.value = f"Категория: {state['category'] or 'все'}"
        sort_label.value = "Сортировка: " + {"name": "имя", "size": "размер", "cat": "категория"}[state["sort"]]
        page.update()

    def move(delta):
        if not state["shown"]:
            return
        old = state["sel"]
        state["sel"] = max(0, min(len(state["shown"]) - 1, old + delta))
        for idx in (old, state["sel"]):
            list_view.controls[idx] = row(idx, state["shown"][idx])
        list_view.scroll_to(key=str(state["sel"]), duration=80)
        page.update()

    def click_row(idx):
        if idx == state["sel"]:
            download([state["shown"][idx]])
        else:
            move(idx - state["sel"])

    def toggle_mark():
        if not state["shown"]:
            return
        p = state["shown"][state["sel"]]["path"]
        state["marked"].symmetric_difference_update({p})
        apply_filter(keep_sel=True)

    def cycle_sort():
        state["sort"] = {"name": "size", "size": "cat", "cat": "name"}[state["sort"]]
        apply_filter()

    def cycle_category():
        cats = sorted({i["category"] for i in state["all"]})
        order = [None] + cats
        cur = order.index(state["category"]) if state["category"] in order else 0
        state["category"] = order[(cur + 1) % len(order)]
        apply_filter()

    def set_status(text, color=DIM):
        status.value = text
        status.color = color
        page.update()

    # ---------- загрузка ----------
    def refresh():
        if not cfg["owner"] or not cfg["repo"]:
            open_settings()
            set_status("Укажи владельца и репозиторий в настройках", ERR)
            return
        header_info.value = f"{cfg['owner']}/{cfg['repo']}  [{cfg['branch']}]  /{cfg['folder']}"
        set_status("Загрузка списка...")

        def work():
            try:
                state["all"] = fetch_torrents(cfg)
                state["marked"].clear()
                apply_filter()
                set_status(f"Загружено: {len(state['all'])} файлов", OK)
            except Exception as ex:
                set_status(f"Ошибка: {ex}", ERR)
        threading.Thread(target=work, daemon=True).start()

    def download(items=None):
        if items is None:
            if state["marked"]:
                items = [i for i in state["all"] if i["path"] in state["marked"]]
            elif state["shown"]:
                items = [state["shown"][state["sel"]]]
            else:
                return
        if is_mobile:
            # На Android файл скачает браузер, потом открывается торрент-клиентом
            for it in items:
                page.launch_url(raw_url(cfg, it["path"]))
            set_status(f"Открыто в браузере: {len(items)}", OK)
            return

        def work():
            saved = []
            for n, it in enumerate(items, 1):
                set_status(f"Скачивание {n}/{len(items)}: {it['name']}")
                try:
                    data = http_get(raw_url(cfg, it["path"]), cfg["token"])
                    dst = os.path.join(downloads_dir(), it["name"] + ".torrent")
                    with open(dst, "wb") as f:
                        f.write(data)
                    saved.append(dst)
                except Exception as ex:
                    set_status(f"Ошибка: {it['name']}: {ex}", ERR)
                    return
            set_status(f"Сохранено в Загрузки: {len(saved)}", OK)
            if auto_open.value and sys.platform == "win32":
                for p in saved:
                    os.startfile(p)  # откроется в торрент-клиенте по умолчанию
        threading.Thread(target=work, daemon=True).start()

    auto_open = ft.Checkbox(label="Открывать в торрент-клиенте", value=True,
                            active_color=ACCENT, visible=not is_mobile,
                            label_style=ft.TextStyle(size=13, color=DIM, font_family=FONT))

    # ---------- настройки ----------
    fields = {
        "owner": ft.TextField(label="Владелец (GitHub username)"),
        "repo": ft.TextField(label="Репозиторий"),
        "branch": ft.TextField(label="Ветка"),
        "folder": ft.TextField(label="Папка с торрентами (пусто = весь репо)"),
        "token": ft.TextField(label="Токен GitHub (необязательно)", password=True,
                              can_reveal_password=True),
    }
    for f in fields.values():
        f.border_color = DIM
        f.focused_border_color = ACCENT
        f.text_style = ft.TextStyle(font_family=FONT)

    def save_settings(e=None):
        for k, f in fields.items():
            cfg[k] = (f.value or "").strip()
            page.client_storage.set(f"tb_{k}", cfg[k])
        page.close(settings_dlg)
        state["screen"] = "list"
        refresh()

    settings_dlg = ft.AlertDialog(
        modal=True, bgcolor=BAR,
        title=T("Настройки", 18, ACCENT, ft.FontWeight.BOLD),
        content=ft.Container(width=460, content=ft.Column(list(fields.values()),
                                                          tight=True, spacing=12)),
        actions=[
            ft.TextButton("Отмена", on_click=lambda e: (page.close(settings_dlg),
                                                        state.update(screen="list"))),
            ft.FilledButton("Сохранить", on_click=save_settings,
                            style=ft.ButtonStyle(bgcolor=ACCENT, color=BG)),
        ],
    )

    def open_settings():
        for k, f in fields.items():
            f.value = cfg[k]
        state["screen"] = "settings"
        page.open(settings_dlg)

    # ---------- нижняя панель ----------
    footer = ft.Container(
        bgcolor=BAR, padding=ft.padding.symmetric(4, 10),
        content=ft.Column([
            ft.Row([status, auto_open]),
            ft.Row([
                hint("A", "Скачать", lambda: download()),
                hint("X", "Отметить", toggle_mark),
                hint("Y", "Поиск", lambda: search.focus()),
                hint("L", "Категория", cycle_category),
                hint("R", "Сортировка", cycle_sort),
                hint("−", "Обновить", refresh),
                hint("+", "Настройки", open_settings),
            ], wrap=True, spacing=2, run_spacing=0),
        ], spacing=2),
    )

    search.on_change = lambda e: apply_filter()
    search.on_submit = lambda e: download() if state["shown"] else None

    # ---------- клавиатура / геймпад ----------
    def on_key(e: ft.KeyboardEvent):
        if state["screen"] != "list":
            if e.key == "Escape":
                page.close(settings_dlg)
                state["screen"] = "list"
            return
        k = e.key
        if k == "Arrow Down":
            move(1)
        elif k == "Arrow Up":
            move(-1)
        elif k == "Page Down":
            move(10)
        elif k == "Page Up":
            move(-10)
        elif k == "Enter":
            download()
        elif k == "Escape":
            search.value = ""
            apply_filter()
        elif e.ctrl and k == "F":
            search.focus()
        elif e.ctrl and k == "M" or k == "Insert":
            toggle_mark()
        elif k == "F5":
            refresh()
        elif k == "F2":
            cycle_sort()
        elif k == "F3":
            cycle_category()
        elif k == "F1":
            open_settings()

    page.on_keyboard_event = on_key

    page.add(ft.Column([
        header, toolbar,
        ft.Container(list_view, expand=True),
        footer,
    ], expand=True, spacing=0))

    refresh()


if __name__ == "__main__":
    ft.app(target=main)
