"""段评最小原型（只验证交互，不接真实书稿）。

要验证的两件事：
1. 安卓/桌面点击段尾的“💬 N / ＋”是否可靠（正文 Text 必须 selectable=False）；
2. 底部 BottomSheet 里的输入框在手机上弹键盘时会不会被挡住。

原型数据只放在内存里，退出即丢；没有改 library.json，也没有改 main.py。
"""

from __future__ import annotations

from pathlib import Path

import flet as ft

HERE = Path(__file__).resolve().parent
ASSETS = str(HERE / "assets")

PARAGRAPHS = [
    "　　雨是半夜开始下的。她原本已经睡着了，却被窗台上那盆薄荷的叶子拍醒。"
    "风从纱窗的破口里灌进来，带着一股潮湿的土腥味。",
    "　　她把伞收在门外，抖了抖水，才轻手轻脚地进屋。桌上那盏台灯还亮着，"
    "灯下压着一张写到一半的信纸，最后一行墨迹已经干了。",
    "　　天亮的时候，雨停了。巷口的早点摊支起了棚子，热气从蒸笼里一团一团地冒出来，"
    "把整条街都熏得暖烘烘的。",
]

# 第 0 段先放两条，方便看“有段评”的样子；第 1、2 段没有，显示加号。
COMMENTS: dict[int, list[str]] = {
    0: [
        "这里“薄荷的叶子拍醒”有点突然，前面可以补一句窗台的位置。",
        "“土腥味”很好，但和上一段的雨声接得有点紧，建议加个停顿。",
    ],
    1: [],
    2: [],
}


class CommentPrototype:
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.comments = {i: list(v) for i, v in COMMENTS.items()}
        self.mode = "writing"  # writing / comment
        self.sheet: ft.BottomSheet | None = None
        self.sheet_index: int | None = None
        self.focus_input = False
        self.sheet_input: ft.TextField | None = None

        # 原型固定成手机正文宽度，避免桌面窗口太宽时一行拉得太长；
        # 这个宽度也足够在 360–430dp 的手机上显示。
        self.text_width = 330
        self.status = ft.Text(
            "写作模式：正文可以选中复制。点右下角「段评」进入段评模式。",
            size=12,
            color=ft.Colors.OUTLINE,
            width=self.text_width,
        )
        self.mode_hint = ft.Text(
            "段评模式：点段尾 💬 看评论，点 ＋ 直接写。",
            size=12,
            color=ft.Colors.OUTLINE,
            visible=False,
            width=self.text_width,
        )

        self.paragraph_texts = [
            ft.Text(
                value=PARAGRAPHS[i],
                selectable=True,
                size=18,
                style=ft.TextStyle(height=1.7),
                width=self.text_width,
            )
            for i in range(len(PARAGRAPHS))
        ]

        self.indent_button = ft.IconButton(
            ft.Icons.FORMAT_INDENT_INCREASE,
            icon_size=18,
            height=30,
            width=30,
            tooltip="首行缩进（原型不实现）",
            on_click=self._indent_demo,
        )
        self.mode_button = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.CHAT_BUBBLE_OUTLINE, size=15, color=ft.Colors.WHITE),
                    ft.Text("段评", size=13, color=ft.Colors.WHITE, weight=ft.FontWeight.W_600),
                ],
                spacing=4,
                tight=True,
            ),
            padding=ft.Padding.symmetric(horizontal=13, vertical=7),
            border_radius=18,
            bgcolor=ft.Colors.PRIMARY,
            on_click=self.toggle_mode,
            tooltip="切换段评模式",
        )

        self.view = ft.Column(
            [
                ft.Row(
                    [
                        ft.Text("段评原型", size=22, weight=ft.FontWeight.BOLD),
                        ft.Container(expand=True),
                        ft.Text("最小验证", size=11, color=ft.Colors.OUTLINE),
                    ],
                    width=self.text_width,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                self.status,
                self.mode_hint,
                ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT),
                ft.Column(
                    self.paragraph_texts,
                    spacing=14,
                    scroll=ft.ScrollMode.AUTO,
                    expand=True,
                    horizontal_alignment=ft.CrossAxisAlignment.START,
                ),
                ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT),
                ft.Row(
                    [
                        ft.Text("段评数：💬 2 / 共 3 段", size=11, color=ft.Colors.OUTLINE),
                        ft.Container(expand=True),
                        self.indent_button,
                        self.mode_button,
                    ],
                    width=self.text_width,
                    spacing=6,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            ],
            spacing=8,
            expand=True,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        )

        self.render_paragraphs()

    # ---------- 模式 ----------
    def toggle_mode(self, e=None) -> None:
        self.mode = "comment" if self.mode == "writing" else "writing"
        self.render_paragraphs()
        is_comment = self.mode == "comment"
        self.mode_button.content.controls[1].value = "退出段评" if is_comment else "段评"
        self.mode_button.bgcolor = (
            ft.Colors.SECONDARY_CONTAINER if is_comment else ft.Colors.PRIMARY
        )
        self.mode_button.content.controls[0].color = (
            ft.Colors.ON_SECONDARY_CONTAINER if is_comment else ft.Colors.WHITE
        )
        self.mode_button.content.controls[1].color = (
            ft.Colors.ON_SECONDARY_CONTAINER if is_comment else ft.Colors.WHITE
        )
        self.mode_hint.visible = is_comment
        self.status.value = (
            "段评模式：正文不可选中；点段尾 💬 看评论，点 ＋ 直接写。段评文本在面板里可选中复制。"
            if is_comment
            else "写作模式：正文可以选中复制。点右下角「段评」进入段评模式。"
        )
        self.page.update()

    def render_paragraphs(self) -> None:
        for i, control in enumerate(self.paragraph_texts):
            if self.mode == "writing":
                control.value = PARAGRAPHS[i]
                control.spans = None
                control.selectable = True
            else:
                control.value = ""
                control.spans = self._spans_for(i)
                control.selectable = False

    def _spans_for(self, index: int) -> list[ft.TextSpan]:
        spans = [
            ft.TextSpan(
                PARAGRAPHS[index],
                style=ft.TextStyle(size=18, height=1.7),
            )
        ]
        count = len(self.comments.get(index, []))
        if count:
            spans.append(
                ft.TextSpan(
                    f"  💬 {count}",
                    style=ft.TextStyle(
                        size=15,
                        color=ft.Colors.PRIMARY,
                        weight=ft.FontWeight.BOLD,
                    ),
                    on_click=lambda e, i=index: self.open_sheet(i, focus=False),
                )
            )
        else:
            spans.append(
                ft.TextSpan(
                    "  ＋",
                    style=ft.TextStyle(
                        size=17,
                        color=ft.Colors.OUTLINE,
                        weight=ft.FontWeight.BOLD,
                    ),
                    on_click=lambda e, i=index: self.open_sheet(i, focus=True),
                )
            )
        return spans

    # ---------- 段评面板 ----------
    def open_sheet(self, index: int, focus: bool) -> None:
        self.sheet_index = index
        self.focus_input = focus
        self.status.value = f"点击了第 {index + 1} 段（共 {len(self.comments.get(index, []))} 条段评）"
        if self.sheet is not None:
            self.page.pop_dialog()
        self.sheet = ft.BottomSheet(
            content=self._sheet_content(index),
            show_drag_handle=True,
            maintain_bottom_view_insets_padding=True,
        )
        self.page.show_dialog(self.sheet)
        self.page.update()

    def _sheet_content(self, index: int) -> ft.Control:
        comments = self.comments.get(index, [])
        self.sheet_input = ft.TextField(
            hint_text="写这一段的段评…",
            multiline=True,
            min_lines=2,
            max_lines=4,
            autofocus=self.focus_input,
            text_size=14,
            border_radius=10,
            on_submit=lambda e: self.add_comment(),
        )

        items: list[ft.Control] = []
        for pos, text in enumerate(comments):
            items.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Text(text, size=14, selectable=True, style=ft.TextStyle(height=1.5)),
                            ft.Row(
                                [
                                    ft.Text(f"第 {pos + 1} 条", size=10, color=ft.Colors.OUTLINE),
                                    ft.Container(expand=True),
                                    ft.TextButton(
                                        "删除",
                                        style=ft.ButtonStyle(
                                            color=ft.Colors.ERROR,
                                            padding=ft.Padding.symmetric(horizontal=6, vertical=0),
                                        ),
                                        on_click=lambda e, i=index, p=pos: self.delete_comment(i, p),
                                    ),
                                ],
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                        ],
                        spacing=2,
                        tight=True,
                    ),
                    padding=ft.Padding.symmetric(horizontal=10, vertical=8),
                    border_radius=10,
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                )
            )

        if not items:
            items.append(
                ft.Text(
                    "这一段还没有段评，在下面写第一条。",
                    size=13,
                    color=ft.Colors.OUTLINE,
                )
            )

        return ft.Column(
            [
                ft.Row(
                    [
                        ft.Text(
                            f"第 {index + 1} 段 · {len(comments)} 条段评",
                            size=16,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Container(expand=True),
                        ft.Text("段评可选中复制", size=10, color=ft.Colors.OUTLINE),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Column(
                    items,
                    spacing=8,
                    scroll=ft.ScrollMode.AUTO,
                    height=220 if len(comments) > 2 else None,
                ),
                ft.Row(
                    [
                        self.sheet_input,
                        ft.FilledButton("添加", on_click=lambda e: self.add_comment()),
                    ],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.END,
                ),
            ],
            spacing=12,
            tight=True,
        )

    def refresh_sheet(self) -> None:
        if self.sheet is None or self.sheet_index is None:
            return
        self.sheet.content = self._sheet_content(self.sheet_index)
        self.page.update()

    def add_comment(self) -> None:
        if self.sheet_input is None or self.sheet_index is None:
            return
        text = (self.sheet_input.value or "").strip()
        if not text:
            return
        index = self.sheet_index
        self.comments.setdefault(index, []).append(text)
        self.sheet_input.value = ""
        self.render_paragraphs()
        self.refresh_sheet()
        self.status.value = f"第 {index + 1} 段已加一条段评，现在共 {len(self.comments[index])} 条。"
        self.page.update()

    def delete_comment(self, index: int, pos: int) -> None:
        items = self.comments.get(index, [])
        if 0 <= pos < len(items):
            items.pop(pos)
        self.render_paragraphs()
        self.refresh_sheet()
        self.status.value = f"第 {index + 1} 段删了一条，现在共 {len(items)} 条。"
        self.page.update()

    def _indent_demo(self, e=None) -> None:
        self.status.value = "原型里不实现缩进；这里只验证它和段评胶囊的并排位置。"
        self.page.update()


def main(page: ft.Page) -> None:
    page.title = "段评原型"
    page.padding = 0
    page.fonts = {"app-cjk": "fonts/simhei.ttf"}
    page.theme = ft.Theme(font_family="app-cjk")
    page.dark_theme = ft.Theme(font_family="app-cjk")
    proto = CommentPrototype(page)
    page.add(
        ft.SafeArea(
            content=ft.Container(
                content=proto.view,
                padding=ft.Padding(left=12, top=6, right=12, bottom=4),
                alignment=ft.Alignment.TOP_CENTER,
                expand=True,
            ),
            maintain_bottom_view_padding=True,
            expand=True,
        )
    )
    page.update()


if __name__ == "__main__":
    ft.run(main, assets_dir=ASSETS)
