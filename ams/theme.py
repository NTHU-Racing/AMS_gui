"""Appearance modes. Color is only used where it means something."""
import ctypes
import sys
import winreg

from PyQt5.QtGui import QColor, QPalette

MODES = (("system", "Follow Windows"), ("light", "Light"), ("dark", "Dark"), ("contrast", "High contrast (sunlight)"))

LIGHT = dict(bg="#EDEEEF", panel="#FAFAFA", line="#C9CBCE", text="#17191C", dim="#62676E", track="#DCDEE1",
             bar="#5E8F68", high="#C8741A", low="#2F6DB5", warn_bg="#F6DDA0", warn_text="#4F3500",
             bad_bg="#BE2B2B", bad_text="#FFFFFF", ok_bg="#DCE9DD", ok_text="#234A2B",
             line_a="#C8741A", line_b="#2F6DB5", select="#D5DCE5", dark=False)
DARK = dict(bg="#191B1E", panel="#212428", line="#3A3E44", text="#E3E5E8", dim="#969CA5", track="#2E3237",
            bar="#5F8F69", high="#D98A35", low="#5A94D6", warn_bg="#6B4E0E", warn_text="#FFE3A3",
            bad_bg="#C23434", bad_text="#FFFFFF", ok_bg="#24382A", ok_text="#A9D3B1",
            line_a="#D98A35", line_b="#5A94D6", select="#37404C", dark=True)
CONTRAST = dict(bg="#FFFFFF", panel="#FFFFFF", line="#000000", text="#000000", dim="#000000", track="#FFFFFF",
                bar="#3C3C3C", high="#B34700", low="#0040C0", warn_bg="#FFD400", warn_text="#000000",
                bad_bg="#C00000", bad_text="#FFFFFF", ok_bg="#FFFFFF", ok_text="#005A18",
                line_a="#B34700", line_b="#0040C0", select="#C9DDFF", dark=False)


def windows_is_dark():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def colors(mode):
    if mode == "system":
        mode = "dark" if windows_is_dark() else "light"
    return {"light": LIGHT, "dark": DARK, "contrast": CONTRAST}.get(mode, LIGHT)


def qcolors(c):
    return {k: QColor(v) for k, v in c.items() if isinstance(v, str)}


def palette(c):
    """For the parts that the style sheet leaves to Qt: input fields, check boxes, sliders."""
    p = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Button, "bg"), (QPalette.Base, "panel"),
                      (QPalette.AlternateBase, "bg"), (QPalette.WindowText, "text"), (QPalette.Text, "text"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "low"), (QPalette.HighlightedText, "bad_text")):
        p.setColor(role, QColor(c[key]))
    return p


def stylesheet(c):
    return """
    * {{ font-family: "Segoe UI", "Microsoft JhengHei UI"; font-size: 12px; color: {text}; }}
    QMainWindow, QDialog, QMessageBox {{ background: {bg}; }}
    QMenuBar {{ background: {bg}; border-bottom: 1px solid {line}; padding: 1px 4px; }}
    QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
    QMenuBar::item:selected, QMenu::item:selected {{ background: {select}; }}
    QMenu {{ background: {panel}; border: 1px solid {line}; }}
    QMenu::item {{ padding: 5px 28px 5px 26px; }}
    QMenu::item:disabled {{ color: {dim}; }}
    QMenu::separator {{ height: 1px; background: {line}; margin: 3px 0; }}
    QStatusBar {{ background: {bg}; border-top: 1px solid {line}; }}
    QStatusBar::item {{ border: none; }}
    QWidget#side {{ background: {panel}; border-left: 1px solid {line}; }}
    QLabel#dim, QLabel#section {{ color: {dim}; }}
    QLabel#value {{ font-size: 14px; }}
    QLabel#state {{ font-size: 19px; font-weight: 600; padding: 8px 12px 0 12px; }}
    QLabel#detail {{ padding: 0 12px 8px 12px; }}
    QLabel#state[kind="ok"], QLabel#detail[kind="ok"] {{ background: {ok_bg}; color: {ok_text}; }}
    QLabel#state[kind="bad"], QLabel#detail[kind="bad"] {{ background: {bad_bg}; color: {bad_text}; }}
    QLabel#state[kind="off"], QLabel#detail[kind="off"] {{ background: {track}; color: {text}; }}
    QLabel#warning {{ background: {warn_bg}; color: {warn_text}; padding: 6px 12px; }}
    QListWidget, QTableWidget {{ background: {panel}; border: none; outline: none; }}
    QTableWidget {{ border: 1px solid {line}; gridline-color: {line}; }}
    QHeaderView::section {{ background: {bg}; border: none; border-bottom: 1px solid {line}; padding: 4px 6px; }}
    QTableCornerButton::section {{ background: {bg}; border: none; }}
    QPushButton {{ background: {bg}; border: 1px solid {line}; border-radius: 2px; padding: 5px 14px; }}
    QPushButton:hover {{ background: {select}; }}
    QPushButton:focus {{ border-color: {low}; }}
    QGroupBox {{ border: none; border-top: 1px solid {line}; margin-top: 18px; padding-top: 8px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 0; padding: 0 6px 2px 0; font-weight: 600; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; }}
    QScrollBar::handle:vertical {{ background: {line}; min-height: 24px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
    QToolTip {{ background: {panel}; color: {text}; border: 1px solid {line}; }}
    """.format(**c)


def set_title_bar(widget, dark):
    """Dark title bar on Windows 10 2004 and later. Older versions ignore it."""
    if sys.platform == "win32":
        try:
            value = ctypes.c_int(int(dark))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(int(widget.winId())), 20, ctypes.byref(value), ctypes.sizeof(value))
        except (AttributeError, OSError):
            pass
