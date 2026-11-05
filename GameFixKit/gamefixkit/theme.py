"""共享的 Windows 桌面工作台样式。"""

from tkinter import ttk


COLORS = {
    "background": "#f2f5fa", "surface": "#ffffff", "rail": "#eaf0f8",
    "ink": "#172b4d", "muted": "#53647c", "border": "#d6deea",
    "accent": "#2459b8", "selected": "#d9e7fc", "success": "#176b43",
    "warning": "#995100", "danger": "#ad2834",
}
FONT = ("Microsoft YaHei UI", 10)


def apply_theme(root):
    root.option_add("*Text.Font", FONT)
    root.option_add("*Menu.Font", FONT)
    for option, color in (("background", "surface"), ("foreground", "ink"),
                          ("insertBackground", "accent"), ("selectBackground", "selected"),
                          ("selectForeground", "ink")):
        root.option_add("*Text." + option, COLORS[color])
    root.option_add("*Text.relief", "flat")
    root.option_add("*Text.borderWidth", 1)
    root.option_add("*Text.highlightThickness", 1)
    root.option_add("*Text.highlightBackground", COLORS["border"])
    root.option_add("*Text.highlightColor", COLORS["accent"])
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=FONT, background=COLORS["surface"], foreground=COLORS["ink"])
    style.configure("TFrame", background=COLORS["surface"])
    style.configure("Rail.TFrame", background=COLORS["rail"])
    style.configure("Rail.TLabel", background=COLORS["rail"], foreground=COLORS["muted"])
    style.configure("Brand.TLabel", background=COLORS["rail"], font=("Microsoft YaHei UI", 17, "bold"))
    style.configure("Title.TLabel", font=("Microsoft YaHei UI", 18, "bold"))
    style.configure("Section.TLabel", font=("Microsoft YaHei UI", 12, "bold"))
    style.configure("Muted.TLabel", foreground=COLORS["muted"])
    style.configure("TButton", padding=(12, 8), borderwidth=1, bordercolor=COLORS["border"],
                    background=COLORS["surface"], focusthickness=2, focuscolor=COLORS["accent"])
    style.map("TButton", background=[("active", "#eaf0fa")], foreground=[("disabled", "#67758a")])
    style.configure("Primary.TButton", background=COLORS["accent"], foreground="#ffffff",
                    bordercolor=COLORS["accent"])
    style.map("Primary.TButton", background=[("disabled", "#dae1ed"), ("active", "#19458f")],
              foreground=[("disabled", "#67758a"), ("!disabled", "#ffffff")])
    style.configure("Danger.TButton", foreground=COLORS["danger"])
    style.configure("Nav.TButton", anchor="w", background=COLORS["rail"], borderwidth=0, padding=(14, 10))
    style.map("Nav.TButton", background=[("active", "#dfe8f6")])
    style.configure("Selected.Nav.TButton", background=COLORS["selected"], foreground=COLORS["accent"],
                    font=("Microsoft YaHei UI", 10, "bold"))
    style.map("Selected.Nav.TButton", background=[("active", COLORS["selected"])])
    style.configure("TEntry", padding=7, fieldbackground=COLORS["surface"], bordercolor=COLORS["border"])
    style.configure("TCombobox", padding=6, fieldbackground=COLORS["surface"], bordercolor=COLORS["border"])
    style.map("TCombobox", fieldbackground=[("readonly", COLORS["surface"])])
    style.configure("Treeview", rowheight=34, background=COLORS["surface"],
                    fieldbackground=COLORS["surface"], bordercolor=COLORS["border"])
    style.configure("Treeview.Heading", padding=(10, 9), background="#eef3fa",
                    foreground=COLORS["muted"], font=("Microsoft YaHei UI", 9, "bold"))
    style.map("Treeview", background=[("selected", COLORS["selected"])], foreground=[("selected", COLORS["ink"])])
    style.configure("Workspace.TNotebook", borderwidth=0, tabmargins=0)
    style.layout("Workspace.TNotebook.Tab", [])
    style.configure("TCheckbutton", padding=(0, 4))
    style.configure("TScrollbar", borderwidth=0, arrowsize=14, background="#bdcadd", troughcolor="#f2f5fa")
    return style
