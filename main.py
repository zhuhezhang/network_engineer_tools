"""
@Time        : 2026/02/12
@Author      : zhuhezhang
@Description : 包含IPv4地址计算、网卡IP地址设置、TCP/UDP端口测试、tracert与文本对比、批量ping功能的网络工程师运维工具集


Linux安装pip和venv虚拟环境：sudo apt-get install python3-pip、sudo apt install python3.13-venv
Linux创建虚拟环境：python3 -m venv .venv
Windows/Linux进入虚拟环境：.venv/Scripts/activate、source .venv/bin/activate

以下nuitka打包命令是打包成一个独立运行的程序，同时不显示cmd控制窗口、清理打包生成的临时文件、指定产品名称、指定产品版本。
对于 PySide6 程序，建议加上 --nofollow-import-to=tkinter 减小打包体积，因为 PySide6 有时会误带入不必要的 Tkinter 依赖，
同时要 pip install zstandard 来压缩--onefile模式生成可执行文件的大小。但是用nuitka打包成单个文件容易被识别为病毒，所以用nuitka的话不建议--onefile模式
Windows nuitka打包：python -m nuitka --standalone --onefile --remove-output --enable-plugin=pyside6 --windows-console-mode=disable --nofollow-import-to=tkinter --product-name=网络工程师工具 --product-version=1.2 main.py
Linux nuitka打包：python -m nuitka --standalone --onefile --remove-output --enable-plugin=pyside6 --nofollow-import-to=tkinter --product-name=网络工程师工具 --product-version=1.2 main.py

Windows/Linux pyinstaller打包：pyinstaller -F -w main.py
"""
import json
import os
import subprocess
from pathlib import Path
from sys import exit, argv, platform

from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QSplitter,
    QStatusBar,
    QPushButton,
    QSplitterHandle,
    QStackedWidget,
    QSizePolicy,
    QLineEdit,
    QComboBox,
    QAbstractButton,
    QAbstractSpinBox,
    QDialog,
    QLabel,
    QDialogButtonBox,
    QStyleFactory,
)
from text_compare_page import TextComparePage
from ip_calculator_page import IpCalculatorPage
from batch_ping_page import BatchPingPage, run_privileged_ping_helper
from network_ip_setup_page import NetworkIpSetupPage
from tracert_port_test_page import TracertPortTestPage, run_privileged_tracert_helper
from app_version import APP_VERSION

# --- 语言配置字典 ---
TRANSLATIONS = {
    "zh": {
        "win_title": "网络工程师工具",
        "menu_file": "文件",
        "action_open_left": "打开左侧文件",
        "action_open_right": "打开右侧文件",
        "action_exit": "退出",
        "menu_edit": "编辑",
        "action_find": "查找",
        "action_find_next": "查找下一个",
        "action_find_prev": "查找上一个",
        "action_replace": "替换",
        "menu_compare": "比较",
        "action_compare": "开始比较",
        "menu_view": "视图",
        "action_zoom_in": "放大",
        "action_zoom_out": "缩小",
        "action_zoom_reset": "重置缩放",
        "action_pin_top": "置顶",
        "action_unpin_top": "取消置顶",
        "menu_lang": "语言/Language",
        "menu_help": "帮助",
        "action_about": "关于",
        "about_title": f"关于网络工程师工具 {APP_VERSION}",
        "about_description": "包含IPv4地址计算、网卡IP地址设置、TCP/UDP端口测试、tracert与文本对比、批量ping功能的网络工程师运维工具集（MIT 开源免费协议）",
        "about_project": "项目地址",
        "nav_text_compare": "文本对比",
        "nav_ip_calculator": "IP地址计算",
        "nav_batch_ping": "批量ping",
        "nav_network_ip_set": "网卡IP地址配置",
        "nav_tracert_port": "tracert与端口测试",
    },
    "en": {
        "win_title": "Network Engineer Tools",
        "menu_file": "File",
        "action_open_left": "Open Left File",
        "action_open_right": "Open Right File",
        "action_exit": "Exit",
        "menu_edit": "Edit",
        "action_find": "Find",
        "action_find_next": "Find Next",
        "action_find_prev": "Find Previous",
        "action_replace": "Replace",
        "menu_compare": "Compare",
        "action_compare": "Start Compare",
        "menu_view": "View",
        "action_zoom_in": "Zoom In",
        "action_zoom_out": "Zoom Out",
        "action_zoom_reset": "Zoom Reset",
        "action_pin_top": "Pin to Top",
        "action_unpin_top": "Unpin",
        "menu_lang": "Language/语言",
        "menu_help": "Help",
        "action_about": "About",
        "about_title": f"About Network Engineer Tools {APP_VERSION}",
        "about_description": "A network engineering operations toolkit featuring IPv4 address calculation, network adapter IP configuration, TCP/UDP port testing, traceroute, text comparison, and batch ping (MIT open source free license)",
        "about_project": "Project",
        "nav_text_compare": "Text Compare",
        "nav_ip_calculator": "IP Calculator",
        "nav_batch_ping": "Batch Ping",
        "nav_network_ip_set": "NIC IP Configuration",
        "nav_tracert_port": "Tracert & Port Test",
    },
}


DEFAULT_FONT_SIZE = 10  # 默认字体大小
if platform == "darwin":
    DEFAULT_FONT_SIZE = 15
MIN_FONT_SIZE = 5  # 最小字体大小
MAX_FONT_SIZE = 25  # 最大字体大小
GLOBAL_ZOOM_MIN = 0.4
GLOBAL_ZOOM_MAX = 4.0
GLOBAL_ZOOM_STEP = 1.2
CONFIG_FILE_NAME = "config.json"
DEFAULT_SIDEBAR_WIDTH = 210
MIN_SIDEBAR_WIDTH = 180
MAX_SIDEBAR_WIDTH = 350


def _config_file_path():
    """返回当前用户的数据配置文件路径"""
    if platform == "win32":
        base_dir = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif platform == "darwin":
        base_dir = str(Path.home() / "Library" / "Application Support")
    else:
        base_dir = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base_dir) / "network_engineer_tools" / CONFIG_FILE_NAME


# 视口理解：想象你面前有一张巨大的世界地图（这就是文档），但你手上只有一个小相框（这就是视口）。
# 你只能通过这个相框看到地图的一部分。当你移动相框（即滚动），你看到的地图区域就会变化。
# 也就是说视口就是你当前看到的窗口


class ResetHandle(QSplitterHandle):
    """自定义分割条句柄，支持双击重置。在 GUI 交互中，单点击分割条通常用于准备拖动，因此最合理的操作是双击分割条句柄（Handle）来重置比例。

    分割器和分割条句柄之间的关系:
    简单来说，QSplitter（分割器）是整个容器的“大脑”，而 QSplitterHandle（分割条句柄）则是它伸出去的“触角”或者说是“把手”。
    可以把它们的关系理解为 “框架”与“零件” 的关系：

    1. 形象的比喻：滑轨门
    QSplitter（分割器）： 相当于整套滑轨门系统。它负责规划空间，决定门（子控件）是横着排还是竖着排，以及每扇门能开多大。
    QSplitterHandle（分割条句柄）： 相当于门与门之间的那个缝隙里的拉手。你手摸到的、拽动的那个实实体就是句柄

    2. 它们的核心关系
    包含关系：谁是谁的谁？
    每个 QSplitter 内部会自动管理句柄。如果你在分割器里放了 N 个按钮，它就会自动创建 N-1 个句柄插在它们中间。
    句柄不能脱离分割器独立存在，它的唯一使命就是为了让用户能通过它来操作分割器。
    分工合作：谁在干活？
    句柄（Handle）负责感知：它专门监听鼠标的“压下”、“拖拽”和“双击”事件。
    分割器（Splitter）负责计算：当句柄被拖动了 10 个像素时，它会告诉分割器：“老板，用户往左拽了 10 像素。”分割器接着就会重新计算左边控件和右边控件的宽度，并刷新显示

    3. 为什么在代码里要分别重写它们？
    QSplitter 本身并不会直接告诉你“用户双击了分割线”。
    为什么要自定义 Handle？ 因为“双击”这个动作发生在“把手”上，而不是发生在背景板上。所以我们需要定制一个 ResetHandle 来专门捕捉这个双击信号。
    为什么要自定义 Splitter？ 当 Handle 捕捉到双击后，它需要找人去“重置比例”。虽然 Handle 知情，但它没有权限去改动其他控件的大小。
    它必须回头调用父类 ResetSplitter 里的 reset_layout 方法，让“大脑”来执行真正的尺寸分配

    技术小细节
    在 Qt 的源码里，QSplitter 有一个虚函数叫 createHandle()。每当分割器需要一个新的分割条时，它都会调用这个函数。
    这就是为什么我们重写 createHandle() 就能把官方默认的“死板把手”换成我们支持双击的“智能把手”的原因"""

    def mouseDoubleClickEvent(self, event):
        """当双击分割条时，触发父级 splitter 的重置方法。
        这里也可以直接使用self.splitter().reset_layout()这一行代码就行，但是IDE会提示reset_layout方法不存在。
        这是因为IDE 看到的是：“你从一个普通的 QSplitter 里调用了一个它没有的方法！”所以它会发出警告。但因为 Python 是动态语言，
        在程序实际运行时，这个 splitter() 返回的确实是定义的 ResetSplitter 实例，所以功能完全正常

        这就像是你手里拿着一个“水果篮子”（QSplitter），IDE 只知道它是篮子。你非要从篮子里拿出一个“苹果”（reset_layout），
        IDE 怕你拿不到会尴尬，所以提醒你。通过上面的修改，你告诉 IDE：“放心，这个篮子是我定制的苹果专供篮子（ResetSplitter）”
        """
        s = self.splitter()  # 获取 splitter 对象，使用类型检查在 ResetHandle 中显式指定类型
        if isinstance(s, ResetSplitter):  # 告诉 IDE：虽然官方说这是 QSplitter，但我敢保证它是 ResetSplitter才不会有警告
            s.reset_layout()


class ResetSplitter(QSplitter):
    """支持比例重置的分割器"""

    def __init__(self, orientation, weights=None, parent=None):
        super().__init__(orientation, parent)
        self.weights = weights if weights else [1, 1]  # 存储默认权重比例，例如 [1, 1] 或 [1, 2]

    def createHandle(self):
        """覆盖此方法以使用自定义句柄。句柄劫持：通过 createHandle 替换了原生的分割线对象，这是 Qt 中深度定制 QSplitter 的标准做法"""
        return ResetHandle(self.orientation(), self)

    def reset_layout(self):
        """根据初始权重重新计算各部分尺寸。
        比例自适应：reset_layout 方法会获取当前窗口的总像素高度/宽度，
        并根据设置的 weights（如 1:2）动态计算像素值，确保无论窗口多大都能完美恢复比例"""
        total_size = sum(self.sizes())
        if total_size <= 0:
            return

        total_weight = sum(self.weights)
        new_sizes = [int(total_size * w / total_weight) for w in self.weights]  # 按权重分配像素大小
        self.setSizes(new_sizes)


class NetworkEngineerTools(QMainWindow):
    """应用主窗口框架"""

    def __init__(self):
        super().__init__()
        self._settings = self._load_settings()
        saved_language = self._settings.get("language", "zh")
        self.current_lang = saved_language if saved_language in TRANSLATIONS else "zh"
        self.sidebar_width = self._validated_sidebar_width(self._settings.get("sidebar_width"))
        self.global_zoom = 1.0
        # macOS 原生 QComboBox 忽略高度约束，缩放时需切换到 Fusion（须保持引用防回收）
        self._fusion_style = QStyleFactory.create("Fusion")
        self._install_global_zoom_filter()
        self.resize(1300, 800)
        self._init_ui()
        self._apply_global_zoom(1.0)
        self._center()

    def _init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # 先创建页面，再绑定菜单事件，避免在初始化阶段访问尚未创建的 compare_page
        self.compare_page = TextComparePage(self)
        self.ip_page = IpCalculatorPage(self)
        self.ping_page = BatchPingPage(self)
        self.network_page = NetworkIpSetupPage(self)
        self.tracert_port_page = TracertPortTestPage(self)

        menubar = self.menuBar()

        self.menu_file = menubar.addMenu("")
        self.action_open_left = QAction("", self)
        self.action_open_left.triggered.connect(lambda: self.compare_page._open_file(self.compare_page.text_left_input))
        self.action_open_right = QAction("", self)
        self.action_open_right.triggered.connect(lambda: self.compare_page._open_file(self.compare_page.text_right_input))
        self.action_exit = QAction("", self)
        self.action_exit.setMenuRole(QAction.MenuRole.NoRole)
        self.action_exit.triggered.connect(self.close)
        self.menu_file.addAction(self.action_open_left)
        self.menu_file.addAction(self.action_open_right)
        self.menu_file.addSeparator()
        self.menu_file.addAction(self.action_exit)

        self.menu_edit = menubar.addMenu("")
        self.action_find = QAction("", self)
        self.action_find.triggered.connect(lambda: self.compare_page._show_find_dialog())
        self.action_find.setShortcut(QKeySequence.Find)
        self.action_find_next = QAction("", self)
        self.action_find_next.triggered.connect(lambda: self.compare_page._find_next())
        self.action_find_next.setShortcut(QKeySequence.FindNext)
        self.action_find_prev = QAction("", self)
        self.action_find_prev.triggered.connect(lambda: self.compare_page._find_prev())
        self.action_find_prev.setShortcut(QKeySequence.FindPrevious)
        self.action_replace = QAction("", self)
        self.action_replace.triggered.connect(lambda: self.compare_page._show_replace_dialog())
        if platform == "darwin":
            self.action_replace.setShortcut("Ctrl+T")
        else:
            self.action_replace.setShortcut(QKeySequence.Replace)
        self.menu_edit.addAction(self.action_find)
        self.menu_edit.addAction(self.action_find_next)
        self.menu_edit.addAction(self.action_find_prev)
        self.menu_edit.addSeparator()
        self.menu_edit.addAction(self.action_replace)

        self.menu_compare = menubar.addMenu("")
        self.action_compare = QAction("", self)
        self.action_compare.triggered.connect(lambda: self.compare_page._compare_texts())
        self.action_compare.setShortcut("Ctrl+R")
        self.menu_compare.addAction(self.action_compare)

        self.menu_view = menubar.addMenu("")
        self.action_zoom_in = QAction("", self)
        self.action_zoom_in.triggered.connect(self.zoom_in)
        self.action_zoom_in.setShortcut("Ctrl+=")
        self.action_zoom_out = QAction("", self)
        self.action_zoom_out.triggered.connect(self.zoom_out)
        self.action_zoom_out.setShortcut(QKeySequence.ZoomOut)
        self.action_zoom_reset = QAction("", self)
        self.action_zoom_reset.triggered.connect(self._zoom_reset)
        self.action_zoom_reset.setShortcut("Ctrl+0")
        self.action_pin_top = QAction("", self)
        self.action_pin_top.setCheckable(True)
        self.action_pin_top.toggled.connect(self._toggle_always_on_top)
        self.menu_view.addAction(self.action_zoom_in)
        self.menu_view.addAction(self.action_zoom_out)
        self.menu_view.addAction(self.action_zoom_reset)
        self.menu_view.addSeparator()
        self.menu_view.addAction(self.action_pin_top)

        self.menu_lang = menubar.addMenu("")
        self.action_lang_zh = QAction("简体中文", self)
        self.action_lang_en = QAction("English", self)
        self.action_lang_zh.triggered.connect(lambda: self._switch_language("zh"))
        self.action_lang_en.triggered.connect(lambda: self._switch_language("en"))
        self.menu_lang.addAction(self.action_lang_zh)
        self.menu_lang.addAction(self.action_lang_en)

        self.menu_help = menubar.addMenu("")
        self.action_about = QAction("", self)
        # macOS 会按文案把 “About” 挪到应用菜单；固定留在帮助菜单里
        self.action_about.setMenuRole(QAction.MenuRole.NoRole)
        self.action_about.triggered.connect(self._show_about)
        self.menu_help.addAction(self.action_about)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self.nav_widget = QWidget()
        self.nav_widget.setMinimumWidth(180)
        self.nav_widget.setMaximumWidth(350)
        self.nav_layout = QVBoxLayout(self.nav_widget)
        self.nav_layout.setContentsMargins(10, 10, 4, 10)
        self.nav_layout.setSpacing(8)
        self.nav_layout.setAlignment(Qt.AlignTop)

        self.nav_buttons = {}
        self.nav_button_order = [
            "nav_ip_calculator",
            "nav_network_ip_set",
            "nav_tracert_port",
            "nav_text_compare",
            "nav_batch_ping",
        ]
        for item in self.nav_button_order:
            btn = QPushButton("")
            btn.setCheckable(True)
            btn.setAutoDefault(False)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.clicked.connect(lambda checked=False, key=item: self._on_nav_button_clicked(key))
            self.nav_layout.addWidget(btn)
            self.nav_buttons[item] = btn

        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.stacked_widget = QStackedWidget()
        self.content_layout.addWidget(self.stacked_widget)

        self.stacked_widget.addWidget(self.ip_page)
        self.stacked_widget.addWidget(self.network_page)
        self.stacked_widget.addWidget(self.tracert_port_page)
        self.stacked_widget.addWidget(self.compare_page)
        self.stacked_widget.addWidget(self.ping_page)

        self.nav_splitter = QSplitter(Qt.Horizontal)
        self.nav_splitter.setChildrenCollapsible(False)
        self.nav_splitter.setHandleWidth(6)
        self.nav_splitter.addWidget(self.nav_widget)
        self.nav_splitter.addWidget(self.content_widget)
        self.nav_splitter.setSizes([self.sidebar_width, max(1, self.width() - self.sidebar_width)])
        self.nav_splitter.splitterMoved.connect(self._on_sidebar_width_changed)

        main_layout.addWidget(self.nav_splitter)
        self.nav_buttons["nav_ip_calculator"].setChecked(True)
        self.stacked_widget.setCurrentIndex(0)
        self._update_nav_menus()
        self._retranslate_ui()

    @staticmethod
    def _validated_sidebar_width(width):
        try:
            width = int(width)
        except (TypeError, ValueError):
            return DEFAULT_SIDEBAR_WIDTH
        return max(MIN_SIDEBAR_WIDTH, min(MAX_SIDEBAR_WIDTH, width))

    @staticmethod
    def _load_settings():
        config_path = _config_file_path()
        try:
            with config_path.open("r", encoding="utf-8") as config_file:
                settings = json.load(config_file)
            return settings if isinstance(settings, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_settings(self):
        if hasattr(self, "nav_splitter") and self.nav_splitter.sizes():
            self.sidebar_width = self._validated_sidebar_width(self.nav_splitter.sizes()[0])
        self._settings.update({"language": self.current_lang, "sidebar_width": self.sidebar_width})
        config_path = _config_file_path()
        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            with config_path.open("w", encoding="utf-8") as config_file:
                json.dump(self._settings, config_file, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def _on_sidebar_width_changed(self, position, index):
        del position, index
        self._save_settings()

    def closeEvent(self, event):
        self.tracert_port_page.shutdown()
        self._save_settings()
        super().closeEvent(event)

    def _install_global_zoom_filter(self):
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel and event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            delta = event.angleDelta().y()
            if delta > 0:
                self.zoom_in()
            elif delta < 0:
                self.zoom_out()
            return True
        return super().eventFilter(obj, event)

    def _apply_global_zoom(self, scale: float):
        if scale <= 0:
            scale = 1.0
        target_scale = min(GLOBAL_ZOOM_MAX, max(GLOBAL_ZOOM_MIN, scale))

        dialog_windows = set()
        if hasattr(self, "compare_page") and hasattr(self.compare_page, "find_dialog"):
            dialog_windows.add(self.compare_page.find_dialog)
        for top_widget in QApplication.topLevelWidgets():
            if isinstance(top_widget, QDialog):
                dialog_windows.add(top_widget)

        saved_dialog_sizes = {dialog: dialog.size() for dialog in dialog_windows}
        widgets = [self] + self.findChildren(QWidget)
        for dialog in dialog_windows:
            widgets.append(dialog)
            widgets.extend(dialog.findChildren(QWidget))

        for widget in widgets:
            try:
                font = widget.font()
            except Exception:
                continue

            point_size = font.pointSizeF() or font.pointSize() or 10
            if not hasattr(widget, "_network_zoom_base_size"):
                widget._network_zoom_base_size = point_size
            base_size = getattr(widget, "_network_zoom_base_size", point_size)
            new_size = max(6.0, base_size * target_scale)
            if abs(new_size - (font.pointSizeF() or font.pointSize())) > 0.01:
                font.setPointSizeF(new_size)
                widget.setFont(font)

            # 单行输入类控件需要显式缩放高度；布局容器只改字体即可
            height_scale_types = (QLineEdit, QComboBox, QAbstractButton, QAbstractSpinBox)
            is_layout_container = isinstance(widget, (QWidget, QMainWindow)) and not isinstance(
                widget, height_scale_types
            )
            if is_layout_container:
                if hasattr(widget, "update_line_number_width"):
                    widget.update_line_number_width()
                continue

            try:
                base_hint_h = widget.sizeHint().height()
            except Exception:
                base_hint_h = 0
            if base_hint_h > 0:
                if not hasattr(widget, "_network_zoom_base_hint_height"):
                    widget._network_zoom_base_hint_height = base_hint_h
                base_hint_h = getattr(widget, "_network_zoom_base_hint_height", base_hint_h)
                scaled_hint_h = max(16, int(base_hint_h * target_scale))
                # SpinBox/ComboBox 垂直策略多为 Fixed，需固定高度；
                # macOS 原生 QComboBox 即使 fixedHeight 也只放大外框、不拉高绘制，
                # 缩放时切换 Fusion 才能让可视高度跟随比例
                if isinstance(widget, QComboBox):
                    self._apply_combo_zoom_height(widget, scaled_hint_h, target_scale)
                elif isinstance(widget, QAbstractSpinBox):
                    widget.setFixedHeight(scaled_hint_h)
                else:
                    widget.setMinimumHeight(scaled_hint_h)

            if hasattr(widget, "update_line_number_width"):
                widget.update_line_number_width()

        for dialog, size in saved_dialog_sizes.items():
            dialog.resize(size)

        self.global_zoom = target_scale

    def _apply_combo_zoom_height(self, combo: QComboBox, scaled_hint_h: int, target_scale: float):
        """按缩放比例拉高下拉框。macOS 原生样式会忽略高度，需临时切到 Fusion"""
        use_fusion = platform == "darwin" and abs(target_scale - 1.0) > 0.01
        using_fusion = getattr(combo, "_network_zoom_using_fusion", False)

        if use_fusion and self._fusion_style is not None:
            if not using_fusion:
                combo.setStyle(self._fusion_style)
                combo._network_zoom_using_fusion = True
            combo.setFixedHeight(scaled_hint_h)
            return

        if using_fusion:
            combo.setStyle(None)
            combo._network_zoom_using_fusion = False
        combo.setMinimumHeight(0)
        combo.setMaximumHeight(16777215)
        if abs(target_scale - 1.0) > 0.01:
            combo.setFixedHeight(scaled_hint_h)

    def _on_nav_button_clicked(self, nav_key: str):
        index_map = {
            "nav_ip_calculator": 0,
            "nav_network_ip_set": 1,
            "nav_tracert_port": 2,
            "nav_text_compare": 3,
            "nav_batch_ping": 4,
        }
        self.stacked_widget.setCurrentIndex(index_map.get(nav_key, 0))
        self._update_nav_menus()
        for key, btn in self.nav_buttons.items():
            btn.setChecked(key == nav_key)

    def _update_nav_menus(self):
        is_compare_page = self.stacked_widget.currentIndex() == 3
        for menu in (self.menu_file, self.menu_edit, self.menu_compare):
            menu.menuAction().setVisible(is_compare_page)
            menu.setEnabled(is_compare_page)

    def _switch_language(self, lang_code: str):
        if lang_code not in TRANSLATIONS:
            return
        self.current_lang = lang_code
        self._save_settings()
        self._retranslate_ui()
        if hasattr(self.compare_page, "find_dialog"):
            self.compare_page.find_dialog.retranslate_ui()

    def _retranslate_ui(self):
        tr = TRANSLATIONS[self.current_lang]
        self.setWindowTitle(tr["win_title"])
        self.menu_file.setTitle(tr["menu_file"])
        self.action_open_left.setText(tr["action_open_left"])
        self.action_open_right.setText(tr["action_open_right"])
        self.action_exit.setText(tr["action_exit"])

        self.menu_edit.setTitle(tr["menu_edit"])
        self.action_find.setText(tr["action_find"])
        self.action_find_next.setText(tr["action_find_next"])
        self.action_find_prev.setText(tr["action_find_prev"])
        self.action_replace.setText(tr["action_replace"])

        self.menu_compare.setTitle(tr["menu_compare"])
        self.action_compare.setText(tr["action_compare"])

        self.menu_view.setTitle(tr["menu_view"])
        self.action_zoom_in.setText(tr["action_zoom_in"])
        self.action_zoom_out.setText(tr["action_zoom_out"])
        self.action_zoom_reset.setText(tr["action_zoom_reset"])
        self._update_pin_action_text()

        self.menu_lang.setTitle(tr["menu_lang"])
        help_title = tr["menu_help"]
        if platform == "darwin" and help_title == "Help":
            # 标题恰好为 Help 时，AppKit 会把它当成系统帮助菜单，只留下搜索框
            help_title += "\u200b"
        self.menu_help.setTitle(help_title)
        self.action_about.setText(tr["action_about"])

        for item, btn in self.nav_buttons.items():
            btn.setText(tr[item])

        if hasattr(self.compare_page, "retranslate_ui"):
            self.compare_page.retranslate_ui()
        if hasattr(self.ip_page, "retranslate_ui"):
            self.ip_page.retranslate_ui()
        if hasattr(self.ping_page, "retranslate_ui"):
            self.ping_page.retranslate_ui()
        if hasattr(self.network_page, "retranslate_ui"):
            self.network_page.retranslate_ui()
        if hasattr(self.tracert_port_page, "retranslate_ui"):
            self.tracert_port_page.retranslate_ui()

    def _center(self):
        screen = self.screen().availableGeometry()
        size = self.geometry()
        self.move(int((screen.width() - size.width()) / 2), int((screen.height() - size.height()) / 2))

    def _show_about(self):
        tr = TRANSLATIONS[self.current_lang]
        dialog = QDialog(self)
        dialog.setWindowTitle(tr["about_title"])
        dialog.setModal(True)

        dialog.setMinimumSize(500, 170)
        dialog.resize(600, 170)

        layout = QVBoxLayout(dialog)
        description = QLabel(tr["about_description"])
        description.setWordWrap(True)
        layout.addWidget(description)
        project_label = QLabel(
            f'{tr["about_project"]}:\n'
            "https://github.com/zhuhezhang/network_engineer_tools\n"
            "https://gitee.com/zhuhezhang/network_engineer_tools"
        )
        project_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        project_label.setWordWrap(True)
        layout.addWidget(project_label)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)

        dialog.adjustSize()
        dialog.exec()

    def zoom_in(self):
        self._apply_global_zoom(self.global_zoom * GLOBAL_ZOOM_STEP)

    def zoom_out(self):
        self._apply_global_zoom(self.global_zoom / GLOBAL_ZOOM_STEP)

    def _zoom_reset(self):
        self._apply_global_zoom(1.0)

    def _update_pin_action_text(self):
        tr = TRANSLATIONS[self.current_lang]
        if self.action_pin_top.isChecked():
            self.action_pin_top.setText(tr["action_unpin_top"])
        else:
            self.action_pin_top.setText(tr["action_pin_top"])

    def _toggle_always_on_top(self, checked: bool):
        flags = self.windowFlags()
        if checked:
            self.setWindowFlags(flags | Qt.WindowType.WindowStaysOnTopHint)
        else:
            self.setWindowFlags(flags & ~Qt.WindowType.WindowStaysOnTopHint)
        self.show()
        self._update_pin_action_text()
    


def relaunch_as_admin(arguments):
    """通过 UAC 重新启动当前程序，并返回是否成功提交了提权请求"""
    if platform != "win32":
        return False
    try:
        import ctypes
        import sys

        if getattr(sys, "frozen", False):
            file_name = sys.executable
            parameters = subprocess.list2cmdline(list(arguments))
        else:
            file_name = sys.executable
            script = os.path.abspath(__file__)
            parameters = subprocess.list2cmdline([script, *arguments])
        result = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", file_name, parameters, os.path.dirname(file_name), 1
        )
        return result > 32
    except (OSError, AttributeError):
        return False


def _arg_value(marker):
    if marker not in argv:
        return None
    index = argv.index(marker)
    if index + 1 >= len(argv):
        return None
    return argv[index + 1]


def _icmp_helper_from_args():
    encoded = _arg_value("--icmp-helper")
    if encoded is None:
        return False, None
    try:
        import base64

        payload = json.loads(base64.urlsafe_b64decode(encoded).decode("utf-8"))
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return True, None
    return True, payload if isinstance(payload, dict) else None


def _elevated_config_from_args():
    payload = _arg_value("--elevated-config")
    if not payload:
        return None
    try:
        import base64

        return json.loads(base64.urlsafe_b64decode(payload).decode("utf-8"))
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _elevated_port_config_from_args():
    payload = _arg_value("--elevated-port-config")
    if not payload:
        return None
    try:
        import base64

        return json.loads(base64.urlsafe_b64decode(payload).decode("utf-8"))
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return None


if __name__ == "__main__":
    if "--version" in argv or "-V" in argv:
        print(f"network_engineer_tools {APP_VERSION}")
        exit(0)

    helper_requested, helper_payload = _icmp_helper_from_args()
    if helper_requested:
        if not helper_payload:
            exit(2)
        helper_mode = helper_payload.get("mode")
        if helper_mode == "ping":
            exit(run_privileged_ping_helper(helper_payload))
        if helper_mode == "tracert":
            exit(run_privileged_tracert_helper(helper_payload))
        exit(2)

    app = QApplication(argv)
    window = NetworkEngineerTools()
    if _arg_value("--page") == "network_ip":
        window._on_nav_button_clicked("nav_network_ip_set")
    elif _arg_value("--page") == "tracert_port":
        window._on_nav_button_clicked("nav_tracert_port")
    elevated_config = _elevated_config_from_args()
    if elevated_config:
        window.network_page.apply_elevated_config(elevated_config)
    elevated_port_config = _elevated_port_config_from_args()
    if elevated_port_config:
        window.tracert_port_page.apply_elevated_port_config(elevated_port_config)
    window.show()
    exit(app.exec())

