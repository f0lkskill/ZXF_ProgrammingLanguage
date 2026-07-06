# -*- coding: utf-8 -*-
'''张雪峰语言 IDE —— 基于 tkinter 实现。

功能：
  1. 新建 / 打开 / 保存 .zxf 文件（另存为）
  2. 实时语法高亮：关键字、动作动词、比较符、数值、注释 ~ 着色不同颜色
  3. 关键词自动补全（Ctrl+Space 触发、边写边提示）
  4. 快速注释：选中行按 Ctrl+/ 在行首切换 ~ 注释
  5. 运行当前文件（调用同目录下 main.py）
  6. 项目图标：logo_64.ico / logo_256.ico（若存在则加载）
'''

import os
import re
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
from tkinter import font as tkfont

# ============================================================
# 语言关键字 / 符号定义
# ============================================================
# 第一关键字（张雪峰 —— 主前缀）
HEADER_KEYWORDS = {"张雪峰"}

# 动作动词（紧跟"张雪峰"，或用于赋值等）
ACTION_VERBS = {
    "起草",      # 类声明
    "构造",      # 函数声明
    "说",        # 输出（张雪峰 说）
}

# 类型关键字
TYPE_KEYWORDS = {
    "说过",      # str
    "高数",      # int
    "金融",      # float
    "逻辑",      # bool
    "志愿表",    # list
}

# 赋值 / 声明 动词
ASSIGN_VERBS = {
    "是",        # 声明 / 类型判断
    "三口一个",  # 赋值
    "吃掉",      # 赋值 / 类成员加入
    "为",        # 赋值
    "含有",      # 函数体
}

# 控制结构关键字
CONTROL_KEYWORDS = {
    "思索",      # if 结构
    "跑步机",    # 循环
    "稳了",      # true 分支
    "凉了",      # false 分支
    "跑",        # 循环体
    "动身",      # 手动触发
    "猝死",      # 销毁
    "回家种地",  # return
    "马拉松",    # 函数调用
}

# 输入输出
IO_KEYWORDS = {"输出", "说", "填志愿"}

# 比较运算符
CMP_OPS = {
    "等于", "等于说",
    "大于", "小于",
    "大于等于", "小于等于",
    "不小于", "不大于",
    "不是", "不等于",
}

# 算术运算符
ARITH_OPS = {"加", "减", "乘", "除以"}

# 第 n 个 / 数组操作关键字
ARRAY_KEYWORDS = {"第", "插入", "填错了"}

# 布尔字面量
BOOL_LITERALS = {"真", "假"}

# 用于补全提示的完整关键词列表（去重后按长度排序，便于匹配优先）
ALL_KEYWORDS = set()
for _s in (HEADER_KEYWORDS, ACTION_VERBS, TYPE_KEYWORDS, ASSIGN_VERBS,
           CONTROL_KEYWORDS, IO_KEYWORDS, CMP_OPS, ARITH_OPS,
           ARRAY_KEYWORDS, BOOL_LITERALS):
    ALL_KEYWORDS.update(_s)
# 附加一些常用提示词（便于理解，但不是关键字着色）
HELPER_HINTS = ["没有人逼着你"]
ALL_KEYWORDS_FOR_COMPLETE = sorted(ALL_KEYWORDS | set(HELPER_HINTS),
                                   key=lambda x: (-len(x), x))

# 注释符号
COMMENT_SYMBOL = "~"

# ============================================================
# 配色方案（深色主题，对用户可见的 token 着色）
# ============================================================
COLOR_BG = "#1e1e1e"
COLOR_FG = "#e4e4e4"
COLOR_LINE_NUM = "#6a6a6a"
COLOR_SELECT = "#264f78"
COLOR_CARET = "#e4e4e4"

TAG_COLORS = {
    "comment":   "#7f848e",  # 灰色：注释
    "header":    "#c678dd",  # 紫色：张雪峰
    "action":    "#61afef",  # 蓝色：起草/构造/说
    "type":      "#e5c07b",  # 黄色：类型关键字
    "assign":    "#d19a66",  # 橙色：赋值动词
    "control":   "#56b6c2",  # 青色：控制结构
    "io":        "#98c379",  # 绿色：输入输出
    "cmp":       "#e06c75",  # 红色：比较运算符
    "arith":     "#d08770",  # 土黄：算术运算符
    "array":     "#b48ead",  # 灰紫：数组操作
    "number":    "#d19a66",  # 橙色：数字字面量
    "bool":      "#56b6c2",  # 青色：真/假
    "string":    "#98c379",  # 绿色：引号字符串
    "quote":     "#98c379",
    "current_line": "#2a2d2e",
}

# 正则（用于高亮）
_RE_NUMBER = re.compile(r'-?\d+(\.\d+)?')
_RE_QUOTED = re.compile(r'"[^"]*"|“[^”]*”|‘[^’]*’|\'[^\']*\'')


# ============================================================
# 代码编辑控件：带行号 + 语法高亮 + 自动补全
# ============================================================
class ZxfCodeEditor(tk.Frame):
    def __init__(self, master: tk.Misc):
        super().__init__(master, bg=COLOR_BG)
        self._build_fonts()

        # 行号列
        self.line_num_canvas = tk.Canvas(
            self, width=48, bg=COLOR_BG, highlightthickness=0,
            bd=0, takefocus=0,
        )
        self.line_num_canvas.pack(side="left", fill="y")

        # 主编辑区
        self.text = scrolledtext.ScrolledText(
            self,
            bg=COLOR_BG, fg=COLOR_FG,
            insertbackground=COLOR_CARET,
            selectbackground=COLOR_SELECT,
            selectforeground=COLOR_FG,
            font=self.code_font,
            wrap="none",
            undo=True,
            bd=0,
            padx=6, pady=4,
            highlightthickness=0,
            tabs=self.font_width * 4,
        )
        self.text.pack(side="left", fill="both", expand=True)

        # 注册高亮 tag
        for tag, color in TAG_COLORS.items():
            if tag == "current_line":
                self.text.tag_configure(tag, background=color)
            else:
                self.text.tag_configure(tag, foreground=color)
        # 确保 current_line 不覆盖字符颜色
        self.text.tag_lower("current_line")

        # 事件绑定
        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<KeyRelease>", self._on_key_release)
        self.text.bind("<KeyPress>", self._on_key_press)
        self.text.bind("<Configure>", lambda e: self._refresh_line_numbers())
        self.text.bind("<MouseWheel>", lambda e: self._refresh_line_numbers())
        self.text.bind("<Button-4>", lambda e: self._refresh_line_numbers())  # Linux
        self.text.bind("<Button-5>", lambda e: self._refresh_line_numbers())  # Linux
        self.text.bind("<Button-1>", lambda e: self.after(10, self._refresh_current_line))
        self.text.bind("<<Selection>>", lambda e: self._refresh_current_line())

        # 补全弹出框
        self.complete_popup: tk.Toplevel | None = None
        self.complete_listbox: tk.Listbox | None = None
        self.complete_candidates: list[str] = []
        self.complete_prefix_start: str | None = None
        self._complete_visible = False

        # 初始刷新
        self._pending_highlight = False
        self._refresh_line_numbers()
        self._refresh_current_line()

    # ---------- 字体 ----------
    def _build_fonts(self):
        if sys.platform.startswith("win"):
            family = "微软雅黑"
        elif sys.platform.startswith("darwin"):
            family = "PingFang SC"
        else:
            family = "Monospace"
        self.code_font = tkfont.Font(family=family, size=12)
        self.font_width = self.code_font.measure("0")
        self.font_height = self.code_font.metrics("linespace")

    # ---------- 行号 ----------
    def _refresh_line_numbers(self):
        canvas = self.line_num_canvas
        canvas.delete("all")
        # 可视区域首行
        try:
            first_line = int(self.text.index("@0,0").split(".")[0])
        except Exception:
            first_line = 1
        last_line = int(self.text.index("end-1c").split(".")[0])
        for line_no in range(first_line, last_line + 1):
            # 获取这一行的 y 坐标
            bbox = self.text.dlineinfo(f"{line_no}.0")
            if bbox is None:
                continue
            y = bbox[1] + 2
            canvas.create_text(
                42, y,
                text=str(line_no),
                anchor="ne",
                font=self.code_font,
                fill=COLOR_LINE_NUM,
            )

    # ---------- 当前行高亮 ----------
    def _refresh_current_line(self):
        self.text.tag_remove("current_line", "1.0", "end")
        try:
            pos = self.text.index("insert")
            line_start = pos.split(".")[0] + ".0"
            line_end = pos.split(".")[0] + ".end"
            self.text.tag_add("current_line", line_start, line_end)
        except tk.TclError:
            pass
        self._refresh_line_numbers()

    # ---------- 编辑事件 ----------
    def _on_key_press(self, event):
        # Tab：若有补全则应用，否则插入 4 空格
        if event.keysym == "Tab":
            if self.complete_popup is not None and self._complete_visible:
                self._apply_complete()
                return "break"
            self.text.insert("insert", " " * 4)
            return "break"

        # Escape：关闭补全
        if event.keysym == "Escape":
            self._hide_complete()
            return None

        # 上/下键：在补全列表中移动
        if self.complete_popup is not None and self._complete_visible:
            if event.keysym == "Up":
                self._move_complete_selection(-1)
                return "break"
            if event.keysym == "Down":
                self._move_complete_selection(1)
                return "break"
            if event.keysym == "Prior":   # PageUp
                self._move_complete_selection(-5)
                return "break"
            if event.keysym == "Next":    # PageDown
                self._move_complete_selection(5)
                return "break"

        # 回车永远只换行，不触发补全
        if event.keysym == "Return":
            self._hide_complete()
            return None

        # 输入空格、标点等非词字符时：若有补全则先关闭
        if event.char and not re.search(r'[\w\u4e00-\u9fff]', event.char):
            self._hide_complete()
            return None

        return None

    def _on_key_release(self, event):
        self._refresh_current_line()
        keysym = event.keysym
        # 只有在输入中英文词字符或退格时才尝试显示补全
        is_word_char = len(keysym) == 1 and event.char and \
            bool(re.search(r'[\w\u4e00-\u9fff]', event.char))
        is_backspace = keysym == "BackSpace"
        if is_word_char or is_backspace:
            self.after(40, self._try_show_complete)
        elif keysym in ("Left", "Right"):
            # 光标移动后也重新评估一次
            self.after(40, self._try_show_complete)

    def _on_modified(self, event):
        # 重置 modified 标志 + 调度高亮
        if self.text.edit_modified():
            self.text.edit_modified(False)
            if not self._pending_highlight:
                self._pending_highlight = True
                self.after(60, self._do_highlight)
        self._refresh_line_numbers()
        # 通知上层（判断文件是否被修改）
        top = self.winfo_toplevel()
        if hasattr(top, "mark_dirty"):
            top.mark_dirty()

    # ---------- 语法高亮 ----------
    def _do_highlight(self):
        self._pending_highlight = False
        content = self.text.get("1.0", "end-1c")
        # 清空所有着色 tag
        for tag in TAG_COLORS.keys():
            if tag == "current_line":
                continue
            self.text.tag_remove(tag, "1.0", "end-1c")

        lines = content.split("\n")
        for line_idx, line in enumerate(lines, start=1):
            # 1) 整行注释：以 ~ 开头（含前导空格）
            stripped = line.lstrip()
            if stripped.startswith(COMMENT_SYMBOL):
                # 注释：~ 之后全部注释
                tilde_pos = line.find(COMMENT_SYMBOL)
                self.text.tag_add(
                    "comment",
                    f"{line_idx}.{tilde_pos}",
                    f"{line_idx}.end",
                )
                continue

            # 2) 先标记字符串（引号包围）
            self._highlight_pattern(line, line_idx, _RE_QUOTED, "string")

            # 3) 行内注释标记（如果 ~ 出现在行中）—— 这里简单地在未标记处找 ~
            self._highlight_comment_inline(line, line_idx)

            # 4) 数字
            self._highlight_pattern(line, line_idx, _RE_NUMBER, "number",
                                    skip_tags={"string", "comment"})

            # 5) 按 token 着色
            self._highlight_tokens(line, line_idx)

        # 刷新当前行
        self._refresh_current_line()

    def _highlight_pattern(self, line: str, line_idx: int,
                           pattern: re.Pattern, tag: str,
                           skip_tags: set[str] | None = None):
        for m in pattern.finditer(line):
            start, end = m.start(), m.end()
            if skip_tags:
                # 检查该区间是否已被 skip_tags 标记
                if self._range_has_tag(line_idx, start, end, skip_tags):
                    continue
            self.text.tag_add(tag, f"{line_idx}.{start}", f"{line_idx}.{end}")

    def _highlight_comment_inline(self, line: str, line_idx: int):
        # 只高亮未被引号覆盖的 ~ 起始注释
        in_quote = False
        quote_char = ""
        i = 0
        while i < len(line):
            ch = line[i]
            if in_quote:
                if ch == quote_char:
                    in_quote = False
            else:
                if ch in ('"', "'", '“', '”', '‘', '’'):
                    in_quote = True
                    quote_char = ch
                elif ch == COMMENT_SYMBOL:
                    # 确认其后紧跟空白或内容（不要求，但简单处理）
                    self.text.tag_add(
                        "comment", f"{line_idx}.{i}", f"{line_idx}.end")
                    return
            i += 1

    def _range_has_tag(self, line_idx: int, start: int, end: int,
                       skip_tags: set[str]) -> bool:
        pos = f"{line_idx}.{start}"
        tags = self.text.tag_names(pos)
        for t in tags:
            if t in skip_tags:
                return True
        # 检查末端
        pos2 = f"{line_idx}.{end - 1 if end > start else start}"
        tags2 = self.text.tag_names(pos2)
        for t in tags2:
            if t in skip_tags:
                return True
        return False

    def _highlight_tokens(self, line: str, line_idx: int):
        # 使用正则切出"词"：中文/英文字母/数字序列
        for m in re.finditer(r'[\w\u4e00-\u9fff]+', line):
            start, end = m.start(), m.end()
            token = m.group(0)

            # 若此区间已被字符串/注释覆盖则跳过
            if self._range_has_tag(line_idx, start, end, {"string", "comment"}):
                continue

            tag = None
            if token in HEADER_KEYWORDS:
                tag = "header"
            elif token in CONTROL_KEYWORDS:
                tag = "control"
            elif token in IO_KEYWORDS:
                tag = "io"
            elif token in TYPE_KEYWORDS:
                tag = "type"
            elif token in ACTION_VERBS:
                tag = "action"
            elif token in ASSIGN_VERBS:
                tag = "assign"
            elif token in CMP_OPS:
                tag = "cmp"
            elif token in ARITH_OPS:
                tag = "arith"
            elif token in ARRAY_KEYWORDS:
                tag = "array"
            elif token in BOOL_LITERALS:
                tag = "bool"

            if tag:
                self.text.tag_add(tag, f"{line_idx}.{start}",
                                  f"{line_idx}.{end}")

    # ---------- 自动补全 ----------
    def _try_show_complete(self):
        try:
            insert = self.text.index("insert")
            line_text = self.text.get(insert.split(".")[0] + ".0", insert)
        except tk.TclError:
            self._hide_complete()
            return
        # 取末尾 token（中文或字母数字）
        m = re.search(r'([\w\u4e00-\u9fff]+)$', line_text)
        if not m:
            self._hide_complete()
            return
        prefix = m.group(1)
        if len(prefix) < 1:
            self._hide_complete()
            return
        # 过滤候选
        cands = [k for k in ALL_KEYWORDS_FOR_COMPLETE
                 if k.startswith(prefix) and k != prefix]
        if not cands:
            self._hide_complete()
            return

        self._show_complete(cands, prefix)

    def _show_complete(self, candidates: list[str], prefix: str):
        self.complete_candidates = candidates
        self.complete_prefix_start = prefix

        if self.complete_popup is None:
            self.complete_popup = tk.Toplevel(self.text)
            self.complete_popup.overrideredirect(True)
            self.complete_popup.configure(bg="#333333")
            self.complete_listbox = tk.Listbox(
                self.complete_popup,
                bg="#2b2b2b", fg=COLOR_FG,
                selectbackground=COLOR_SELECT,
                selectforeground=COLOR_FG,
                highlightthickness=0, bd=0,
                font=self.code_font,
                height=min(8, max(3, len(candidates))),
                width=max(12, max((len(c) for c in candidates), default=10)),
            )
            self.complete_listbox.pack(fill="both", expand=True, padx=1, pady=1)
            self.complete_listbox.bind(
                "<Double-Button-1>", lambda e: self._apply_complete())
            # 点击弹出框外部时关闭
            self.complete_popup.bind(
                "<FocusOut>", lambda e: self._hide_complete())

        # 更新位置：光标下方
        try:
            bbox = self.text.bbox("insert")
        except tk.TclError:
            bbox = None
        if bbox is None:
            x = self.winfo_pointerx() - self.text.winfo_rootx()
            y = self.winfo_pointery() - self.text.winfo_rooty()
        else:
            x, y, _, h = bbox
            y += h

        root_x = self.text.winfo_rootx() + x
        root_y = self.text.winfo_rooty() + y + 2
        self.complete_popup.geometry(f"+{root_x}+{root_y}")

        self.complete_listbox.delete(0, "end")
        for c in candidates:
            self.complete_listbox.insert("end", c)
        self.complete_listbox.selection_clear(0, "end")
        self.complete_listbox.selection_set(0)
        self.complete_listbox.see(0)
        self.complete_popup.deiconify()
        self.complete_popup.lift()
        self._complete_visible = True

    def _hide_complete(self):
        self._complete_visible = False
        if self.complete_popup is not None:
            try:
                self.complete_popup.withdraw()
            except tk.TclError:
                pass

    def _move_complete_selection(self, delta: int):
        if self.complete_listbox is None:
            return
        size = self.complete_listbox.size()
        if size == 0:
            return
        cur = self.complete_listbox.curselection()
        idx = cur[0] if cur else 0
        idx = max(0, min(size - 1, idx + delta))
        self.complete_listbox.selection_clear(0, "end")
        self.complete_listbox.selection_set(idx)
        self.complete_listbox.see(idx)

    def _apply_complete(self):
        if self.complete_listbox is None:
            return
        cur = self.complete_listbox.curselection()
        if not cur:
            return
        choice = self.complete_listbox.get(cur[0])
        # 删除 prefix 并插入 choice
        try:
            insert = self.text.index("insert")
            line_idx = insert.split(".")[0]
            line_text = self.text.get(line_idx + ".0", insert)
            m = re.search(r'([\w\u4e00-\u9fff]+)$', line_text)
            if m:
                start_col = m.start(1)
                self.text.delete(f"{line_idx}.{start_col}", insert)
            self.text.insert("insert", choice)
        except tk.TclError:
            pass
        self._hide_complete()

    # ---------- 外部接口 ----------
    def get_content(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set_content(self, text: str):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.edit_modified(False)
        self._do_highlight()

    def toggle_comment(self):
        '''在选中行首切换"~ "注释。'''
        try:
            sel_first = self.text.index("sel.first")
            sel_last = self.text.index("sel.last")
        except tk.TclError:
            # 没有选择 → 使用当前行
            insert = self.text.index("insert")
            line_first = int(insert.split(".")[0])
            line_last = line_first
            sel_first = None
            sel_last = None
        else:
            line_first = int(sel_first.split(".")[0])
            line_last = int(sel_last.split(".")[0])
            # 若末尾恰好是行首（.0），则不需要算那一行
            if sel_last.endswith(".0") and line_last > line_first:
                line_last -= 1

        # 读取全部行并判断是否全部已有注释
        lines_text = []
        all_commented = True
        for i in range(line_first, line_last + 1):
            line = self.text.get(f"{i}.0", f"{i}.end")
            lines_text.append(line)
            if not line.lstrip().startswith(COMMENT_SYMBOL):
                all_commented = False

        # 修改
        new_lines = []
        for line in lines_text:
            if all_commented:
                # 移除：先剥离前导空格，去掉开头的 ~ 和后续一个空格
                stripped = line.lstrip()
                leading_len = len(line) - len(stripped)
                rest = stripped[1:]
                if rest.startswith(" "):
                    rest = rest[1:]
                new_lines.append(" " * leading_len + rest)
            else:
                # 添加：在行首插入 "~ "（保留原前导空格则看起来更好——这里简单在最前加 ~）
                new_lines.append(COMMENT_SYMBOL + " " + line)

        # 写回
        self.text.delete(f"{line_first}.0", f"{line_last}.end")
        self.text.insert(f"{line_first}.0", "\n".join(new_lines))
        self.text.edit_modified(True)
        self._do_highlight()


# ============================================================
# 主窗口
# ============================================================
class ZxfIdeApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("张雪峰语言 IDE")
        self.geometry("550x720")
        self.configure(bg=COLOR_BG)

        self.current_file: str | None = None
        self._dirty = False

        self._setup_icon()
        self._build_menu()
        self._build_toolbar()
        self._build_body()
        self._build_statusbar()

        # 快捷键
        self.bind_all("<Control-n>", lambda e: self.new_file())
        self.bind_all("<Control-o>", lambda e: self.open_file())
        self.bind_all("<Control-s>", lambda e: self.save_file())
        self.bind_all("<Control-Shift-S>", lambda e: self.save_as_file())
        self.bind_all("<Control-slash>", lambda e: self.editor.toggle_comment())
        self.bind_all("<Control-/>", lambda e: self.editor.toggle_comment())
        self.bind_all("<F5>", lambda e: self.run_file())
        self.bind_all("<Control-space>", lambda e: self.editor._try_show_complete())

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # 自动打开示例
        example = os.path.join(os.path.dirname(__file__), "examples.zxf")
        if os.path.exists(example):
            try:
                self._open_file_internal(example)
            except Exception:
                pass
        self._update_title()

    # ---------- 图标 ----------
    def _setup_icon(self):
        base = os.path.dirname(os.path.abspath(__file__))
        for name in ("logo_256.ico", "logo_64.ico"):
            path = os.path.join(base, name)
            if os.path.exists(path):
                try:
                    self.iconbitmap(path)
                    return
                except tk.TclError:
                    continue

    # ---------- 菜单 ----------
    def _build_menu(self):
        menubar = tk.Menu(self, bg="#2d2d2d", fg=COLOR_FG,
                          activebackground=COLOR_SELECT,
                          activeforeground=COLOR_FG, tearoff=0)
        self.config(menu=menubar)

        # 文件
        m_file = tk.Menu(menubar, tearoff=0, bg="#2d2d2d", fg=COLOR_FG,
                         activebackground=COLOR_SELECT,
                         activeforeground=COLOR_FG)
        menubar.add_cascade(label="文件(F)", menu=m_file, underline=3)
        m_file.add_command(label="新建  Ctrl+N", command=self.new_file)
        m_file.add_command(label="打开  Ctrl+O", command=self.open_file)
        m_file.add_separator()
        m_file.add_command(label="保存  Ctrl+S", command=self.save_file)
        m_file.add_command(label="另存为  Ctrl+Shift+S", command=self.save_as_file)
        m_file.add_separator()
        m_file.add_command(label="运行  F5", command=self.run_file)
        m_file.add_separator()
        m_file.add_command(label="退出", command=self._on_close)

        # 编辑
        m_edit = tk.Menu(menubar, tearoff=0, bg="#2d2d2d", fg=COLOR_FG,
                         activebackground=COLOR_SELECT,
                         activeforeground=COLOR_FG)
        menubar.add_cascade(label="编辑(E)", menu=m_edit, underline=3)
        m_edit.add_command(label="切换注释  Ctrl+/",
                           command=lambda: self.editor.toggle_comment())
        m_edit.add_separator()
        m_edit.add_command(label="撤销  Ctrl+Z",
                           command=lambda: self.editor.text.event_generate("<<Undo>>"))
        m_edit.add_command(label="重做  Ctrl+Y",
                           command=lambda: self.editor.text.event_generate("<<Redo>>"))
        m_edit.add_separator()
        m_edit.add_command(label="剪切  Ctrl+X",
                           command=lambda: self.editor.text.event_generate("<<Cut>>"))
        m_edit.add_command(label="复制  Ctrl+C",
                           command=lambda: self.editor.text.event_generate("<<Copy>>"))
        m_edit.add_command(label="粘贴  Ctrl+V",
                           command=lambda: self.editor.text.event_generate("<<Paste>>"))
        m_edit.add_separator()
        m_edit.add_command(label="关键词补全  Ctrl+Space",
                           command=lambda: self.editor._try_show_complete())

        # 帮助
        m_help = tk.Menu(menubar, tearoff=0, bg="#2d2d2d", fg=COLOR_FG,
                         activebackground=COLOR_SELECT,
                         activeforeground=COLOR_FG)
        menubar.add_cascade(label="帮助(H)", menu=m_help, underline=3)
        m_help.add_command(label="关于", command=self._show_about)

    # ---------- 工具栏 ----------
    def _build_toolbar(self):
        tb = tk.Frame(self, bg="#2d2d2d", height=34)
        tb.pack(side="top", fill="x")

        def _mk_btn(text: str, cmd) -> tk.Button:
            return tk.Button(tb, text=text, command=cmd,
                             bg="#2d2d2d", fg=COLOR_FG,
                             activebackground=COLOR_SELECT,
                             activeforeground=COLOR_FG,
                             bd=0, padx=10, pady=4, cursor="hand2")

        _mk_btn("  新建  ", self.new_file).pack(side="left", padx=2, pady=3)
        _mk_btn("  打开  ", self.open_file).pack(side="left", padx=2, pady=3)
        _mk_btn("  保存  ", self.save_file).pack(side="left", padx=2, pady=3)
        _mk_btn("  另存为  ", self.save_as_file).pack(side="left", padx=2, pady=3)
        tk.Frame(tb, width=2, bg="#1e1e1e").pack(side="left", fill="y", padx=4)
        _mk_btn("  注释  ", lambda: self.editor.toggle_comment()).pack(
            side="left", padx=2, pady=3)
        _mk_btn("  运行  ", self.run_file).pack(side="left", padx=2, pady=3)

    # ---------- 主体：编辑器 + 输出窗口 ----------
    def _build_body(self):
        body = tk.PanedWindow(self, orient="vertical",
                              bg="#1e1e1e", sashwidth=4,
                              sashrelief="flat", bd=0)
        body.pack(fill="both", expand=True)

        # 编辑器
        self.editor = ZxfCodeEditor(body)
        body.add(self.editor, minsize=200)

        # 输出窗口
        bottom = tk.Frame(body, bg=COLOR_BG)
        tk.Label(bottom, text="  日志/运行状态  ", bg="#2d2d2d", fg="#cccccc",
                 anchor="w").pack(fill="x")
        # 输出字体：Windows 使用 Consolas + 微软雅黑混合
        if sys.platform.startswith("win"):
            out_font = ("微软雅黑", 11)
        elif sys.platform.startswith("darwin"):
            out_font = ("PingFang SC", 12)
        else:
            out_font = ("Monospace", 12)
        # self.output = scrolledtext.ScrolledText(
        #     bottom, bg="#252526", fg="#d4d4d4",
        #     font=out_font, bd=0, padx=6, pady=6,
        #     insertbackground=COLOR_CARET,
        #     selectbackground=COLOR_SELECT,
        #     highlightthickness=0,
        # )
        # self.output.pack(fill="both", expand=True)
        # body.add(bottom, minsize=120)

    # ---------- 状态栏 ----------
    def _build_statusbar(self):
        self.status_var = tk.StringVar(value="就绪")
        sb = tk.Label(self, textvariable=self.status_var,
                      bg="#007acc", fg="white", anchor="w",
                      padx=10, pady=2)
        sb.pack(side="bottom", fill="x")

    # ---------- 文件操作 ----------
    def new_file(self):
        if not self._confirm_discard():
            return
        self.editor.set_content("")
        self.current_file = None
        self._dirty = False
        self._update_title()
        self.status_var.set("已创建新文件")

    def open_file(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            title="打开张雪峰语言文件",
            filetypes=[("张雪峰语言文件", "*.zxf"),
                       ("文本文件", "*.txt"),
                       ("所有文件", "*.*")],
        )
        if not path:
            return
        try:
            self._open_file_internal(path)
        except OSError as e:
            messagebox.showerror("打开失败", f"无法打开文件：\n{e}")

    def _open_file_internal(self, path: str):
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        self.editor.set_content(content)
        self.current_file = path
        self._dirty = False
        self._update_title()
        self.status_var.set(f"已打开：{path}")

    def save_file(self):
        if self.current_file is None:
            return self.save_as_file()
        try:
            with open(self.current_file, "w", encoding="utf-8") as f:
                f.write(self.editor.get_content())
            self._dirty = False
            self._update_title()
            self.status_var.set(f"已保存：{self.current_file}")
            return True
        except OSError as e:
            messagebox.showerror("保存失败", f"无法写入文件：\n{e}")
            return False

    def save_as_file(self):
        initial = self.current_file or "untitled.zxf"
        path = filedialog.asksaveasfilename(
            title="另存为",
            defaultextension=".zxf",
            initialfile=os.path.basename(initial),
            initialdir=os.path.dirname(initial) if os.path.exists(
                os.path.dirname(initial)) else None,
            filetypes=[("张雪峰语言文件", "*.zxf"),
                       ("所有文件", "*.*")],
        )
        if not path:
            return False
        self.current_file = path
        return self.save_file()

    def mark_dirty(self):
        self._dirty = True
        self._update_title()

    def _update_title(self):
        name = os.path.basename(self.current_file) if self.current_file else "未命名.zxf"
        star = " *" if self._dirty else ""
        self.title(f"{name}{star} — 张雪峰语言 IDE")

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        res = messagebox.askyesnocancel(
            "保存更改", "当前文件有未保存的更改，是否先保存？")
        if res is None:
            return False
        if res:
            return self.save_file() is not False
        return True

    # ---------- 运行 ----------
    def run_file(self):
        # 先保存，避免运行旧内容
        if self.current_file is None or self._dirty:
            if self.current_file is None:
                messagebox.showinfo("请先保存", "请先保存文件后再运行。")
                if not self.save_as_file():
                    return
            else:
                if not self.save_file():
                    return

        target = self.current_file
        base_dir = os.path.dirname(os.path.abspath(__file__))
        main_py = os.path.join(base_dir, "main.py")

        if not os.path.exists(main_py):
            return

        # 确定 python 解释器（优先使用 venv 中的解释器）
        interpreter = sys.executable
        venv_python = os.path.join(base_dir, ".venv", "Scripts", "python.exe")
        if os.path.exists(venv_python):
            interpreter = venv_python

        # 构造运行命令
        # 使用短路径（8.3 路径）避免中文路径问题，同时构造 & pause 保留窗口
        target_quoted = subprocess.list2cmdline([target])
        interpreter_quoted = subprocess.list2cmdline([interpreter])
        main_quoted = subprocess.list2cmdline([main_py])

        try:
            if sys.platform.startswith("win"):
                # Windows：启动独立 cmd 终端窗口，保持显示直到用户按任意键
                # 使用 chcp 65001 切换到 UTF-8 代码页以正确显示中文
                cmd_args = [
                    "cmd", "/c",
                    "@echo off && chcp 65001 >nul 2>&1 && "
                    f"echo. && echo === 运行：{target} === && echo. && "
                    f"{interpreter_quoted} {main_quoted} {target_quoted} & "
                    "echo. && echo === 运行结束，请按任意键关闭窗口 === && "
                    "pause >nul"
                ]
                # shell=False 配合 CREATE_NEW_CONSOLE
                DETACHED_PROCESS = 0x00000008
                CREATE_NEW_CONSOLE = 0x00000010
                CREATE_NEW_PROCESS_GROUP = 0x00000200
                subprocess.Popen(
                    cmd_args,
                    creationflags=CREATE_NEW_CONSOLE | CREATE_NEW_PROCESS_GROUP,
                    cwd=os.path.dirname(target) or base_dir,
                )
            else:
                # 非 Windows：启动一个终端模拟器执行脚本
                term = None
                for t in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
                    if shutil.which(t):
                        term = t
                        break
                if term:
                    subprocess.Popen([
                        term, "-e",
                        f"bash -c '{interpreter} \"{main_py}\" \"{target}\"; echo; echo 按回车键关闭; read _'"
                    ], cwd=os.path.dirname(target) or base_dir)
                else:
                    # 退而求其次：在当前终端运行
                    subprocess.Popen([interpreter, main_py, target],
                                     cwd=os.path.dirname(target) or base_dir)
            self.status_var.set("已在新窗口启动运行")
        except Exception as e:  # noqa: BLE001
            pass

    # ---------- 关于 ----------
    def _show_about(self):
        messagebox.showinfo(
            "关于",
            "张雪峰语言 IDE\n\n"
            "—— 一个为张雪峰(.zxf)语言打造的简易 IDE ——\n\n"
            "快捷键：\n"
            "  Ctrl+N / O / S    新建 / 打开 / 保存\n"
            "  Ctrl+/            切换 ~ 注释\n"
            "  Ctrl+Space        触发关键词补全\n"
            "  F5                运行当前文件\n"
        )

    # ---------- 关闭 ----------
    def _on_close(self):
        if not self._confirm_discard():
            return
        self.destroy()


# ============================================================
# 入口
# ============================================================
def main():
    app = ZxfIdeApp()
    app.mainloop()


if __name__ == "__main__":
    main()