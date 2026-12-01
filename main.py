"""爽写 —— 极简小说写作 App（2.0，版本 2.0.0）

v2.0 设置（2026-11-29，第一条 2.0 需求）：
- 新增设置页（书架、写作页都有齿轮入口）：正文字号 14–24，全局等比缩放；
  日夜间模式支持 跟随系统 / 白天 / 夜间
- 设置存到 settings.json 的 font_size / theme 字段；旧版只有 symbols 的文件继续能读

v2.0 起点（2026-11-29）：
- 从 v0.7 原样复制到独立目录 MyFirstApk-v2，原项目 MyFirstApk 保持不动
- 包名改为 com.example.shuangxie2，可与旧版同时安装；显示名“爽写2.0”
- 在 v0.7 功能基础上按用户需求逐条增加，未确认的需求不自行开工
- 数据目录仍沿用 ~/MoJiNovel（桌面端与旧版共用同一份稿子，改动 schema 时必须兼容）

v0.7 稳定性（正式使用前）：
- 每次保存前把上一版 library.json 留成 library.json.bak；读到坏文件时先用备份恢复，
  坏文件改名成“library.损坏-时间.json”留证，绝不静默覆盖
- 关窗口 / 断开连接时再存一次，避免最后 1.5 秒内的输入丢掉

v0.6 更名：
- App 显示名从“墨记”改成“爽写”，桌面图标是 😋
- 稿子目录仍沿用旧的 MoJiNovel，改名不影响已经写下的内容

v0.5 新增：
- 页脚加“整章首行缩进”按钮：确认后每段开头补两个全角空格，空行不动、已缩进的不会重复加

v0.4 版面：
- 整页放进安全区，顶部不再被状态栏压住、底部不再被手势条挡住
- 快捷符号条按屏幕宽度自动折行，最多 3 行；装不下的仍可在顶部齿轮里编辑
- 收紧间距（控件间隔 10→5、标题行 48→40 等），多一行符号也不挤掉正文

v0.3 修正：
- 点快捷符号后光标不再自己跳回文末，而是停在插入的符号后面

v0.2 新增：
- 书名可以随时修改（书架和写作页都能改）
- 写作页标题下方有一排快捷符号，点一下就插到光标处；符号内容可以自定义

第一次运行会自带一本示例书，可以直接点开体验：
- 书架：新建小说、改书名、看总字数
- 写作页：章节切换、章节标题、正文输入、快捷符号、自动保存、实时字数

数据保存在本地 library.json，采用“先写临时文件再替换”的方式，避免写到一半断电把稿子写坏。
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import shutil
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import flet as ft


# ---------------------------------------------------------------- 版面尺寸
PAGE_PAD_H = 12        # 左右留白（上下留给安全区去避状态栏/手势条）
GAP = 5                # 控件之间的纵向间隔，原来默认 10，太松
SYMBOL_GAP = 5         # 符号 chip 之间的间隔
SYMBOL_MAX_ROWS = 3    # 符号条最多 3 行，多出来的在顶部齿轮里编辑
HEAD_H = 40            # 顶部标题行高度（IconButton 默认 48）
CHIP_H = 34            # 章节条高度（TextButton 默认 40）

INDENT = "　　"         # 首行缩进用两个全角空格，中文排版惯例
INDENT_CHARS = "　 \t"  # 判断“这行已经缩进过”时要清掉的前导空白


# ---------------------------------------------------------------- 数据

@dataclass
class Chapter:
    id: str
    title: str
    content: str = ""
    updated_at: str = ""


@dataclass
class Book:
    id: str
    title: str
    created_at: str = ""
    chapters: list[Chapter] = field(default_factory=list)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def data_dir() -> Path:
    """选一个能写的目录存稿子：安卓用 Flet 注入的目录，电脑用用户目录，
    万一用户目录不可写（公司电脑、OneDrive 出错等）就退到程序旁边或临时目录。"""
    raw = os.environ.get("FLET_APP_STORAGE_DATA")
    candidates: list[Path] = []
    if raw:
        candidates.append(Path(raw))
    candidates.append(Path.home() / "MoJiNovel")
    try:
        candidates.append(Path(__file__).resolve().parent / "data")
    except Exception:
        pass
    candidates.append(Path(tempfile.gettempdir()) / "MoJiNovel")

    for base in candidates:
        try:
            base.mkdir(parents=True, exist_ok=True)
            return base
        except OSError:
            continue
    raise RuntimeError("找不到可以写入的文件夹，无法保存稿子")


LIB_FILE = data_dir() / "library.json"
LIB_BAK = LIB_FILE.with_name(LIB_FILE.name + ".bak")  # 上一版，防手滑/防坏文件
SETTINGS_FILE = data_dir() / "settings.json"

# 默认的快捷符号：中文写作最常用的标点
DEFAULT_SYMBOLS = [
    "，", "。", "！", "？", "；", "：", "、", "…",
    "“", "”", "《", "》", "（", "）", "——",
]

# 设置项：正文字号（其他文字按比例跟着变）与显示模式
DEFAULT_FONT_SIZE = 17
FONT_MIN_SIZE = 14
FONT_MAX_SIZE = 24
DEFAULT_THEME = "system"
THEME_LABELS = {"system": "跟随系统", "light": "白天", "dark": "夜间"}


def word_count(text: str) -> int:
    return len(re.sub(r"\s", "", text or ""))


def indent_paragraphs(text: str, caret: int = -1) -> tuple[str, int]:
    """整章首行缩进：每个非空行开头补两个全角空格，空行原样保留。

    已经缩进过的行会被规整成正好两个（而不是再加两个），所以点第二次不会有变化。
    返回 (新正文, 新光标位置)；caret 传 -1 表示“没有光标”，新光标落在文末。
    """
    if not text:
        return "", 0
    lines = text.split("\n")
    out: list[str] = []
    caret_out = caret
    pos = 0  # 当前行在旧正文里的起始下标
    for line in lines:
        body = line.lstrip(INDENT_CHARS)
        new_line = INDENT + body if body else line
        if 0 <= caret <= pos + len(line):
            caret_out = caret + (len(new_line) - len(line))
        out.append(new_line)
        pos += len(line) + 1  # +1 是那个换行符
    new_text = "\n".join(out)
    if caret < 0:
        return new_text, len(new_text)
    return new_text, min(max(caret_out, 0), len(new_text))


def load_settings() -> dict:
    """读设置（快捷符号、字号、日夜间模式）。

    老版本的 settings.json 只有 symbols 一项，这里要能继续读；
    文件坏了或值不合法就回到默认，绝不让设置问题影响正文保存。
    """
    data: dict = {}
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            data = raw
    except Exception:
        pass

    raw_symbols = data.get("symbols", [])
    symbols = [str(s) for s in raw_symbols if str(s).strip()] if isinstance(raw_symbols, list) else []
    if not symbols:
        symbols = list(DEFAULT_SYMBOLS)

    try:
        font_size = int(data.get("font_size", DEFAULT_FONT_SIZE))
    except (TypeError, ValueError):
        font_size = DEFAULT_FONT_SIZE
    font_size = max(FONT_MIN_SIZE, min(FONT_MAX_SIZE, font_size))

    theme = data.get("theme", DEFAULT_THEME)
    if theme not in THEME_LABELS:
        theme = DEFAULT_THEME

    return {"symbols": symbols[:60], "font_size": font_size, "theme": theme}


def save_settings(settings: dict) -> None:
    """设置写坏了大不了回到默认，不该影响正文保存，所以这里吞掉错误。"""
    try:
        payload = json.dumps(settings, ensure_ascii=False, indent=2)
        tmp = SETTINGS_FILE.with_name(SETTINGS_FILE.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
    except OSError:
        pass


def apply_theme(page: ft.Page, theme: str) -> None:
    """把 "system/light/dark" 落到 Flet 的 theme_mode 上。"""
    page.theme_mode = {
        "light": ft.ThemeMode.LIGHT,
        "dark": ft.ThemeMode.DARK,
    }.get(theme, ft.ThemeMode.SYSTEM)


def seed_books() -> list[Book]:
    return [
        Book(
            id=uuid.uuid4().hex[:8],
            title="示例：山海之间",
            created_at=now_iso(),
            chapters=[
                Chapter(
                    id=uuid.uuid4().hex[:8],
                    title="第一章 出发",
                    content=(
                        "天还没亮，码头上的灯一盏一盏地灭了。\n\n"
                        "他把最后一只箱子搬上船，回头看了一眼身后的城。"
                    ),
                    updated_at=now_iso(),
                ),
                Chapter(
                    id=uuid.uuid4().hex[:8],
                    title="第二章 海上",
                    content="风从东南来，带着咸味。",
                    updated_at=now_iso(),
                ),
            ],
        )
    ]


def parse_books(raw: dict) -> list[Book]:
    books: list[Book] = []
    for b in raw.get("books", []):
        chapters = [
            Chapter(
                id=c.get("id") or uuid.uuid4().hex[:8],
                title=c.get("title", "未命名章节"),
                content=c.get("content", ""),
                updated_at=c.get("updated_at", ""),
            )
            for c in b.get("chapters", [])
        ]
        books.append(
            Book(
                id=b.get("id") or uuid.uuid4().hex[:8],
                title=b.get("title", "未命名"),
                created_at=b.get("created_at", ""),
                chapters=chapters,
            )
        )
    return books


def quarantine_lib() -> None:
    """坏文件不删，改名留证——用户还有机会人工抢救。"""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")  # 带微秒，连坏两次也不会撞名
    try:
        LIB_FILE.rename(LIB_FILE.with_name(f"library.损坏-{stamp}.json"))
    except OSError:
        pass


def load_books() -> list[Book]:
    if not LIB_FILE.exists():
        books = seed_books()
        write_books(books)
        return books
    try:
        return parse_books(json.loads(LIB_FILE.read_text(encoding="utf-8")))
    except Exception:
        pass  # 读不出来就走下面的恢复流程，绝不直接返回空表覆盖掉
    # 主文件坏了：先试上一版备份
    try:
        books = parse_books(json.loads(LIB_BAK.read_text(encoding="utf-8")))
    except Exception:
        books = []
    quarantine_lib()
    if books:
        write_books(books)  # 备份内容写回成正常的主文件
    return books


def write_books(books: list[Book]) -> None:
    payload = {"books": [asdict(b) for b in books]}
    tmp = LIB_FILE.with_name(LIB_FILE.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if LIB_FILE.exists():
        try:
            shutil.copyfile(LIB_FILE, LIB_BAK)  # 替换前留上一版，防手滑
        except OSError:
            pass
    os.replace(tmp, LIB_FILE)


# ---------------------------------------------------------------- 界面

class App:
    def __init__(self, page: ft.Page):
        self.page = page
        self.books = load_books()
        self.book: Book | None = None
        self.chapter: Chapter | None = None
        self.last_save = 0.0
        self.status_text: ft.Text | None = None
        self.count_text: ft.Text | None = None
        self.chip_texts: dict[str, ft.Text] = {}
        self.head_title: ft.Text | None = None
        self.text_field: ft.TextField | None = None
        # 光标位置：点快捷符号时插到这里。没收到过事件就插到末尾。
        self.cursor: ft.TextSelection | None = None
        # 正在由代码改写正文时，客户端回传的“文末光标”事件要忽略掉
        self._writing_text = False
        prefs = load_settings()
        self.symbols: list[str] = prefs["symbols"]
        self.font_size: int = prefs["font_size"]
        self.theme_mode: str = prefs["theme"]
        self.settings: dict = prefs
        self.size_value: ft.Text | None = None
        self.size_slider: ft.Slider | None = None
        self.preview_text: ft.Text | None = None
        self.theme_group: ft.RadioGroup | None = None
        self.symbol_box: ft.Control | None = None
        self.toggle_button: ft.IconButton | None = None
        self.symbols_collapsed = False
        self._layout_width = 0.0
        apply_theme(page, self.theme_mode)

    def fs(self, base: float) -> int:
        """按“正文字号”等比缩放其他文字，保证整体观感一致。"""
        return max(9, int(round(base * self.font_size / DEFAULT_FONT_SIZE)))

    def persist_settings(self) -> None:
        self.settings = {
            "symbols": self.symbols,
            "font_size": self.font_size,
            "theme": self.theme_mode,
        }
        save_settings(self.settings)

    # ---------- 版面骨架 ----------
    def _mount(self, body: ft.Control) -> None:
        """把整页塞进安全区：上面避开状态栏，下面避开手势条和输入法。"""
        page = self.page
        page.controls.clear()
        page.add(
            ft.SafeArea(
                content=ft.Container(
                    content=body,
                    padding=ft.Padding(left=PAGE_PAD_H, top=0, right=PAGE_PAD_H, bottom=0),
                    expand=True,
                ),
                maintain_bottom_view_padding=True,
                # 浏览器不报安全区时（返回 0）也能有一点呼吸空间；
                # 真机上报了真实内边距时，会取两者中较大的那个
                minimum_padding=ft.Padding(left=0, top=6, right=0, bottom=2),
                expand=True,
            )
        )
        page.update()

    # ---------- 设置 ----------
    def open_settings(self, e=None) -> None:
        """从书架或写作页进设置；写作页先落盘，返回时按新字号重建。"""
        if self.chapter is not None:
            self.save()
        self.settings_page()

    def close_settings(self, e=None) -> None:
        self.persist_settings()
        if self.book is not None and self.chapter is not None:
            self.editor()
        else:
            self.shelf()

    def settings_page(self) -> None:
        page = self.page
        self.head_title = None
        self.text_field = None
        self.cursor = None
        page.controls.clear()

        head = ft.Row(
            [
                ft.IconButton(
                    ft.Icons.ARROW_BACK,
                    icon_size=20,
                    height=HEAD_H,
                    width=HEAD_H,
                    tooltip="返回",
                    on_click=self.close_settings,
                ),
                ft.Text("设置", size=self.fs(22), weight=ft.FontWeight.BOLD, expand=True),
            ],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self.size_value = ft.Text(str(self.font_size), size=self.fs(14), color=ft.Colors.PRIMARY)
        self.size_slider = ft.Slider(
            min=FONT_MIN_SIZE,
            max=FONT_MAX_SIZE,
            divisions=FONT_MAX_SIZE - FONT_MIN_SIZE,
            value=self.font_size,
            on_change=self.on_font_size_change,
            on_change_end=self.on_font_size_commit,
            expand=True,
        )
        self.preview_text = ft.Text(
            "示例：夜色像一层薄墨，慢慢浸过窗纸。",
            size=self.font_size,
            color=ft.Colors.ON_SURFACE,
        )
        font_box = ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text("字体大小", size=self.fs(14)),
                            ft.Container(expand=True),
                            self.size_value,
                        ],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Row(
                        [
                            ft.Text("A", size=self.fs(11), color=ft.Colors.OUTLINE),
                            self.size_slider,
                            ft.Text("A", size=self.fs(20), color=ft.Colors.OUTLINE),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Container(
                        content=self.preview_text,
                        padding=12,
                        border_radius=10,
                        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    ),
                ],
                spacing=8,
            ),
            padding=14,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
        )

        self.theme_group = ft.RadioGroup(
            value=self.theme_mode,
            on_change=self.on_theme_change,
            content=ft.Column(
                [ft.Radio(value=key, label=label) for key, label in THEME_LABELS.items()],
                spacing=0,
            ),
        )
        theme_box = ft.Container(
            content=ft.Column(
                [
                    ft.Text("日夜间模式", size=self.fs(14)),
                    self.theme_group,
                ],
                spacing=4,
            ),
            padding=14,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
        )

        tip = ft.Text(
            "设置会自动保存，回到写作页立刻生效。",
            size=self.fs(12),
            color=ft.Colors.OUTLINE,
        )
        reset = ft.TextButton("恢复默认字体与模式", on_click=self.reset_settings)

        self._mount(
            ft.Column(
                [head, font_box, theme_box, tip, reset],
                spacing=GAP + 8,
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            )
        )
        page.update()

    def on_font_size_change(self, e) -> None:
        value = int(round(float(e.control.value or DEFAULT_FONT_SIZE)))
        self.font_size = max(FONT_MIN_SIZE, min(FONT_MAX_SIZE, value))
        if self.size_value is not None:
            self.size_value.value = str(self.font_size)
        if self.preview_text is not None:
            self.preview_text.size = self.font_size
        self.page.update()

    def on_font_size_commit(self, e) -> None:
        self.persist_settings()

    def on_theme_change(self, e) -> None:
        value = e.control.value or DEFAULT_THEME
        if value not in THEME_LABELS:
            value = DEFAULT_THEME
        self.theme_mode = value
        self.persist_settings()
        apply_theme(self.page, value)
        self.page.update()

    def reset_settings(self, e=None) -> None:
        # 只重置字体和显示模式；用户自定义的快捷符号特意保留
        self.font_size = DEFAULT_FONT_SIZE
        self.theme_mode = DEFAULT_THEME
        self.persist_settings()
        apply_theme(self.page, self.theme_mode)
        self.settings_page()

    # ---------- 书架 ----------
    def shelf(self) -> None:
        page = self.page
        self.book = None
        self.chapter = None
        self.head_title = None
        self.text_field = None
        self.cursor = None
        page.controls.clear()
        total = sum(word_count(c.content) for b in self.books for c in b.chapters)
        header = ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("爽写", size=self.fs(30), weight=ft.FontWeight.BOLD),
                        ft.Text(
                            f"共 {len(self.books)} 本书 · {total} 字",
                            size=self.fs(13),
                            color=ft.Colors.OUTLINE,
                        ),
                    ],
                    spacing=2,
                    expand=True,
                ),
                ft.IconButton(
                    ft.Icons.SETTINGS_OUTLINED,
                    icon_size=20,
                    tooltip="设置",
                    on_click=self.open_settings,
                ),
            ],
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self.new_title = ft.TextField(
            hint_text="新书名，例如：山海之间", expand=True, dense=True, text_size=self.fs(15)
        )
        new_row = ft.Row(
            [self.new_title, ft.FilledButton("新建", on_click=self.create_book)], spacing=8
        )

        tiles = [self.book_tile(b) for b in self.books]
        if tiles:
            body = ft.ListView(tiles, spacing=10, expand=True)
        else:
            body = ft.Text(
                "还没有书。在上面输入书名，点“新建”开始。",
                size=self.fs(14),
                color=ft.Colors.OUTLINE,
            )

        self._mount(ft.Column([header, new_row, body], spacing=GAP + 4, expand=True,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH))

    def book_tile(self, book: Book) -> ft.Control:
        words = sum(word_count(c.content) for c in book.chapters)
        # 文字区域负责“打开这本书”，铅笔负责“改名”——分开绑事件，
        # 免得点铅笔时又顺带把书打开。
        return ft.Container(
            content=ft.Row(
                [
                    ft.Container(
                        content=ft.Column(
                            [
                                ft.Text(
                                    book.title,
                                    size=self.fs(17),
                                    weight=ft.FontWeight.W_600,
                                    max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                                ft.Text(
                                    f"{len(book.chapters)} 章 · {words} 字",
                                    size=self.fs(12),
                                    color=ft.Colors.OUTLINE,
                                ),
                            ],
                            spacing=4,
                        ),
                        expand=True,
                        on_click=lambda e, b=book: self.open_book(b),
                    ),
                    ft.IconButton(
                        ft.Icons.EDIT,
                        icon_size=18,
                        tooltip="修改书名",
                        on_click=lambda e, b=book: self.rename_book(b),
                    ),
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=14,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        )

    def create_book(self, e=None) -> None:
        title = (self.new_title.value or "").strip()
        if not title:
            return
        book = Book(
            id=uuid.uuid4().hex[:8],
            title=title,
            created_at=now_iso(),
            chapters=[
                Chapter(id=uuid.uuid4().hex[:8], title="第一章", content="", updated_at=now_iso())
            ],
        )
        self.books.insert(0, book)
        write_books(self.books)
        self.open_book(book)

    def rename_book(self, book: Book) -> None:
        """弹窗改书名。书架、写作页都能进来，改完两边都刷新。"""
        page = self.page
        field = ft.TextField(value=book.title, autofocus=True, dense=True, label="书名", text_size=self.fs(16))

        def close(ev=None) -> None:
            page.pop_dialog()
            page.update()

        def commit(ev=None) -> None:
            new_title = (field.value or "").strip()
            if new_title and new_title != book.title:
                book.title = new_title
                write_books(self.books)
            page.pop_dialog()
            if self.head_title is not None and self.book is book:
                self.head_title.value = book.title
                page.update()
            else:
                self.shelf()

        field.on_submit = commit
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("修改书名"),
            content=field,
            actions=[
                ft.TextButton("取消", on_click=close),
                ft.FilledButton("保存", on_click=commit),
            ],
        )
        page.show_dialog(dialog)

    def open_book(self, book: Book) -> None:
        if not book.chapters:
            book.chapters.append(
                Chapter(id=uuid.uuid4().hex[:8], title="第一章", content="", updated_at=now_iso())
            )
            write_books(self.books)
        self.book = book
        self.chapter = book.chapters[0]
        self.editor()

    # ---------- 写作页 ----------
    def editor(self) -> None:
        page = self.page
        page.controls.clear()
        self.chip_texts = {}
        self.last_save = time.time()
        self.cursor = None
        self._writing_text = False

        self.head_title = ft.Text(
            self.book.title,
            size=self.fs(18),
            weight=ft.FontWeight.BOLD,
            expand=True,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        head = ft.Row(
            [
                ft.IconButton(
                    ft.Icons.ARROW_BACK,
                    icon_size=20,
                    height=HEAD_H,
                    width=HEAD_H,
                    tooltip="返回书架",
                    on_click=self.go_back,
                ),
                self.head_title,
                ft.IconButton(
                    ft.Icons.EDIT,
                    icon_size=18,
                    height=HEAD_H,
                    width=HEAD_H,
                    tooltip="修改书名",
                    on_click=lambda e: self.rename_book(self.book),
                ),
                # 齿轮放顶部、不进符号条：符号多到 3 行装不下时，
                # 多出来的照样能在这里编辑和使用
                ft.IconButton(
                    ft.Icons.TUNE,
                    icon_size=18,
                    height=HEAD_H,
                    width=HEAD_H,
                    tooltip="自定义快捷符号",
                    on_click=self.edit_symbols,
                ),
                ft.IconButton(
                    ft.Icons.SETTINGS_OUTLINED,
                    icon_size=18,
                    height=HEAD_H,
                    width=HEAD_H,
                    tooltip="设置",
                    on_click=self.open_settings,
                ),
            ],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        chips = ft.Row(
            self.chapter_chips() + [ft.TextButton("＋ 章节", height=CHIP_H, on_click=self.add_chapter)],
            spacing=5,
            scroll=ft.ScrollMode.AUTO,
        )
        self.title_field = ft.TextField(
            value=self.chapter.title,
            text_size=self.fs(20),
            dense=True,
            border=ft.InputBorder.NONE,
            content_padding=ft.Padding(left=0, top=0, right=0, bottom=2),
            on_change=self.title_changed,
        )
        # 快捷符号条：最多 3 行、高度固定，输入法弹出时它只会把正文压矮，不会自己被顶掉
        self.symbol_box = self.symbol_block()
        self.text_field = ft.TextField(
            value=self.chapter.content,
            multiline=True,
            expand=True,
            text_size=self.font_size,
            border=ft.InputBorder.NONE,
            hint_text="从这里开始写…",
            on_change=self.text_changed,
            on_selection_change=self.selection_changed,
        )
        self.count_text = ft.Text("", size=self.fs(12), color=ft.Colors.OUTLINE)
        self.status_text = ft.Text("自动保存已开启", size=self.fs(12), color=ft.Colors.OUTLINE)
        self.indent_button = ft.IconButton(
            ft.Icons.FORMAT_INDENT_INCREASE,
            icon_size=16,
            height=26,
            width=26,
            tooltip="整章首行缩进",
            on_click=self.indent_chapter,
        )
        self.toggle_button = ft.IconButton(
            ft.Icons.UNFOLD_LESS,
            icon_size=16,
            height=26,
            width=26,
            tooltip="收起符号条",
            on_click=self.toggle_symbols,
        )
        footer = ft.Row(
            [
                self.count_text,
                ft.Container(expand=True),
                self.status_text,
                self.indent_button,
                self.toggle_button,
            ],
            spacing=6,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self._layout_width = float(getattr(page, "width", 0) or 0)
        self._mount(
            ft.Column(
                [head, chips, self.title_field, self.symbol_box, self.text_field, footer],
                spacing=GAP,
                expand=True,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            )
        )
        self.refresh_count()
        page.update()

    # ---------- 快捷符号 ----------
    def symbol_rows_data(self, avail: float) -> list[list[str]]:
        """挑一种排法：行数尽量少、各行个数尽量平均，且每行都放得下。

        Flet 里拿不到文字真实宽度，只能按字号估（中文标点约 15dp 一个，再多算 4dp）。
        估宽故意偏保守：宁可少排一个，也不让它横向溢出手机边缘。
        3 行还装不下时，最后几个符号不上屏，但照样能在顶部齿轮里编辑和使用。
        """
        symbols = list(self.symbols)
        for count in range(len(symbols), 0, -1):
            for rows in range(1, SYMBOL_MAX_ROWS + 1):
                per = math.ceil(count / rows)
                chunks = [symbols[i : i + per] for i in range(0, count, per)]
                if len(chunks) != rows:
                    continue
                if all(self.row_fits(chunk, avail) for chunk in chunks):
                    return chunks
        return []

    def row_fits(self, symbols: list[str], avail: float) -> bool:
        width = sum(self.chip_width(s) for s in symbols) + SYMBOL_GAP * max(0, len(symbols) - 1)
        return width <= avail

    def symbol_block(self) -> ft.Control:
        page = self.page
        width = float(getattr(page, "width", 0) or 0) or 400.0
        avail = max(160.0, width - 2 * PAGE_PAD_H - 6)
        rows = self.symbol_rows_data(avail)
        return ft.Column(
            [ft.Row([self.symbol_chip(s) for s in row], spacing=SYMBOL_GAP) for row in rows],
            spacing=SYMBOL_GAP,
            visible=not self.symbols_collapsed,
        )

    def chip_width(self, symbol: str) -> float:
        """估一个符号 chip 的宽度：左右内边距 20 + 字宽 + 4 余量。

        字宽要跟着字号缩放，否则字号调大后符号条会横向溢出。
        """
        scale = self.font_size / DEFAULT_FONT_SIZE
        return 20 + 15 * scale * max(1, len(symbol)) + 4

    def toggle_symbols(self, e=None) -> None:
        """折叠/展开符号条，写作想要大画面时用。"""
        self.symbols_collapsed = not self.symbols_collapsed
        if self.symbol_box is not None:
            self.symbol_box.visible = not self.symbols_collapsed
        if self.toggle_button is not None:
            self.toggle_button.icon = (
                ft.Icons.UNFOLD_MORE if self.symbols_collapsed else ft.Icons.UNFOLD_LESS
            )
            self.toggle_button.tooltip = "展开符号条" if self.symbols_collapsed else "收起符号条"
        self.page.update()

    def on_resize(self, e=None) -> None:
        """窗口/屏幕宽度变了（转屏、拖窗口）才重排，键盘弹出只改高度，不重建。"""
        if self.chapter is None or self.text_field is None:
            return
        width = float(getattr(self.page, "width", 0) or 0)
        if abs(width - self._layout_width) < 24:
            return
        self.save()
        self.editor()

    def symbol_chip(self, symbol: str) -> ft.Control:
        return ft.Container(
            content=ft.Text(symbol, size=self.fs(15)),
            padding=ft.Padding.symmetric(horizontal=10, vertical=3),
            border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            on_click=lambda e, s=symbol: self.insert_symbol(s),
        )

    def selection_changed(self, e) -> None:
        """记住光标/选区，点符号时才知道往哪儿插。"""
        if self._writing_text:  # 是我们自己改的正文，不是用户挪的光标
            return
        selection = e.selection
        if selection is None or not selection.is_valid:
            return
        self.cursor = selection

    def insert_symbol(self, symbol: str) -> None:
        field = self.text_field
        if field is None or self.chapter is None:
            return
        value = field.value or ""
        selection = self.cursor
        if selection is None or not selection.is_valid:
            start = end = len(value)
        else:
            start = min(max(selection.start, 0), len(value))
            end = min(max(selection.end, 0), len(value))
            if end < start:
                start, end = end, start

        self._apply_content(value[:start] + symbol + value[end:], start + len(symbol))

    # ---------- 整章首行缩进 ----------
    def indent_chapter(self, e=None) -> None:
        """页脚按钮：先问一句，确认了才动正文（整章一次性改，不好撤销）。"""
        if self.chapter is None or self.text_field is None:
            return
        page = self.page

        def close(ev=None) -> None:
            page.pop_dialog()
            page.update()

        def confirm(ev=None) -> None:
            close()
            self.apply_indent()

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("首行缩进"),
                content=ft.Text(
                    "是否将这一章进行首行缩进？\n每段开头加两个全角空格，空行不动。",
                    size=self.fs(14),
                ),
                actions=[
                    ft.TextButton("取消", on_click=close),
                    ft.FilledButton("是", on_click=confirm),
                ],
            )
        )
        page.update()

    def apply_indent(self) -> None:
        field = self.text_field
        if field is None or self.chapter is None:
            return
        value = field.value or ""
        caret = self.cursor.start if self.cursor is not None and self.cursor.is_valid else -1
        new_value, new_caret = indent_paragraphs(value, caret)
        if new_value == value:
            self.status_text.value = "每段都已经缩进过了"
            self.page.update()
            return
        changed = sum(
            1 for old, new in zip(value.split("\n"), new_value.split("\n")) if old != new
        )
        self._apply_content(new_value, new_caret)
        self.status_text.value = f"已缩进 {changed} 段"
        self.page.update()

    def _apply_content(self, new_value: str, caret: int) -> None:
        """把新正文推给输入框并保住光标——点符号、整章缩进都走这里。"""
        field = self.text_field
        if field is None or self.chapter is None:
            return
        caret = max(0, min(caret, len(new_value)))

        self._writing_text = True
        field.value = new_value
        self.chapter.content = new_value
        # 先自己记住新光标：客户端稍后会回传一个“文末光标”，别让它覆盖掉这里
        self.cursor = ft.TextSelection(base_offset=caret, extent_offset=caret)
        self.refresh_count()
        self.save()
        field.update()  # 只推正文，避免整页重排把视口一起带到底部
        self.page.update()  # 字数、保存状态

        # 光标要比正文晚一步到客户端。同一个更新里 value 和 selection 的先后顺序
        # 并不确定，若光标先到，正文一刷新它就会被顶到文末——这就是“跳到最下面”。
        try:
            self.page.run_task(self._restore_caret, field, caret)
        except Exception:
            self._writing_text = False

    async def _restore_caret(self, field: ft.TextField, caret: int) -> None:
        try:
            await asyncio.sleep(0.03)
            if field is not self.text_field:
                return
            length = len(field.value or "")
            caret = min(max(caret, 0), length)
            field.selection = ft.TextSelection(base_offset=caret, extent_offset=caret)
            field.update()
            self.cursor = field.selection
            try:
                await field.focus()  # 保住输入焦点，可以接着打字
            except Exception:
                pass
        finally:
            self._writing_text = False

    def edit_symbols(self, e=None) -> None:
        """自定义符号：用户按空格分隔写一串，存到 settings.json。"""
        page = self.page
        field = ft.TextField(
            value=" ".join(self.symbols),
            multiline=True,
            min_lines=2,
            max_lines=6,
            text_size=self.fs(15),
            hint_text="用空格隔开，例如：， 。 ！ ？ …",
        )

        def close(ev=None) -> None:
            page.pop_dialog()
            page.update()

        def reset(ev=None) -> None:
            field.value = " ".join(DEFAULT_SYMBOLS)
            page.update()

        def commit(ev=None) -> None:
            parts = [p for p in re.split(r"\s+", field.value or "") if p]
            # 去重但保留顺序，避免用户同一符号写两遍
            seen: set[str] = set()
            cleaned: list[str] = []
            for p in parts:
                if p not in seen:
                    seen.add(p)
                    cleaned.append(p)
            if cleaned:
                self.symbols = cleaned[:60]
                self.persist_settings()
            page.pop_dialog()
            if self.chapter is not None:
                self.save()
                self.editor()
            else:
                self.shelf()

        field.on_submit = commit
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("自定义快捷符号"),
            content=ft.Column(
                [
                    ft.Text(
                        "每个符号之间用空格隔开，可以写多个字符（如 ——）。",
                        size=self.fs(12),
                        color=ft.Colors.OUTLINE,
                    ),
                    field,
                ],
                tight=True,
                spacing=10,
            ),
            actions=[
                ft.TextButton("恢复默认", on_click=reset),
                ft.TextButton("取消", on_click=close),
                ft.FilledButton("保存", on_click=commit),
            ],
        )
        page.show_dialog(dialog)

    def chapter_chips(self) -> list[ft.Control]:
        chips: list[ft.Control] = []
        for c in self.book.chapters:
            selected = c.id == self.chapter.id
            label = ft.Text(
                c.title,
                size=self.fs(13),
                color=ft.Colors.ON_PRIMARY if selected else ft.Colors.ON_SURFACE_VARIANT,
            )
            self.chip_texts[c.id] = label
            chips.append(
                ft.Container(
                    content=label,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                    border_radius=20,
                    bgcolor=ft.Colors.PRIMARY if selected else ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    on_click=lambda e, ch=c: self.switch_chapter(ch),
                )
            )
        return chips

    def switch_chapter(self, chapter: Chapter) -> None:
        if chapter.id == self.chapter.id:
            return
        self.save()
        self.chapter = chapter
        self.editor()

    def add_chapter(self, e=None) -> None:
        self.save()
        chapter = Chapter(
            id=uuid.uuid4().hex[:8],
            title=f"第{len(self.book.chapters) + 1}章",
            content="",
            updated_at=now_iso(),
        )
        self.book.chapters.append(chapter)
        self.chapter = chapter
        write_books(self.books)
        self.editor()

    def title_changed(self, e) -> None:
        self.chapter.title = e.control.value
        label = self.chip_texts.get(self.chapter.id)
        if label is not None:
            label.value = e.control.value
        if time.time() - self.last_save >= 1.5:
            self.save()

    def text_changed(self, e) -> None:
        self.chapter.content = e.control.value
        self.refresh_count()
        if time.time() - self.last_save >= 1.5:
            self.save()

    def refresh_count(self) -> None:
        if self.count_text is not None:
            self.count_text.value = f"{word_count(self.chapter.content)} 字"

    def save(self) -> None:
        self.last_save = time.time()
        self.chapter.updated_at = now_iso()
        try:
            write_books(self.books)
            if self.status_text is not None:
                self.status_text.value = "已保存 " + datetime.now().strftime("%H:%M:%S")
        except Exception as ex:  # 保存失败要让人看见，而不是悄悄丢稿
            if self.status_text is not None:
                self.status_text.value = f"保存失败：{ex}"

    def go_back(self, e=None) -> None:
        self.save()
        self.shelf()

    def save_on_exit(self, e=None) -> None:
        """关窗口 / 断连接时补存一次——自动保存有 1.5 秒节流，最后几个字别丢。"""
        try:
            if self.chapter is not None:
                self.save()
        except Exception:
            pass


FONT_FAMILY = "app-cjk"
FONT_ASSET = "fonts/simhei.ttf"
ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def main(page: ft.Page) -> None:
    page.title = "爽写2.0 · 小说创作"
    # 自带中文字体：网页版/安卓上系统不一定有中文字体，
    # 不打包字体时文字会变成空白（图标能显示、字全丢）。
    page.fonts = {FONT_FAMILY: FONT_ASSET}
    page.theme = ft.Theme(font_family=FONT_FAMILY)
    # 夜间模式用同一套中文字体，否则深色主题下中文可能回退成空白
    page.dark_theme = ft.Theme(font_family=FONT_FAMILY)
    # 上下留白交给 SafeArea，左右自己控制；控件间隔改由 Column 的 spacing 管
    page.padding = 0
    try:
        page.spacing = 0
    except Exception:
        pass
    try:  # 桌面预览时用手机比例，安卓上会自动忽略
        page.window.width = 400
        page.window.height = 820
    except Exception:
        pass
    app = App(page)
    page.on_resize = app.on_resize
    try:  # 关窗口 / 手机端退出时补存一次
        page.on_close = app.save_on_exit
        page.on_disconnect = app.save_on_exit
    except Exception:
        pass
    app.shelf()


def run() -> None:
    ft.run(main, assets_dir=str(ASSETS_DIR))


if __name__ == "__main__":
    run()
