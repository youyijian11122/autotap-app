import os
import json
import time
import shutil
import threading

from kivy.core.text import LabelBase
from kivy.resources import resource_find


# ---------- 注册中文字体 ----------
def register_cn_font():
    names = ("simhei.ttf", "NotoSansSC-Regular.ttf", "DroidSansFallback.ttf")
    candidates = []
    for name in names:
        p = resource_find(name)
        if p:
            candidates.append(p)
        candidates.append(os.path.join(os.getcwd(), name))
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), name))

    for p in candidates:
        if p and os.path.exists(p):
            LabelBase.register(name="Roboto", fn_regular=p)
            LabelBase.register(name="CNFont", fn_regular=p)
            print("registered font:", p)
            return p
    print("CN font not found")
    return None


register_cn_font()

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label

import flow_engine as fe
from ui_flow import FlowScreen

IS_ANDROID = False
try:
    from jnius import autoclass
    IS_ANDROID = True
except Exception:
    pass


# ================= Android Bridge =================

class AndroidBridge:
    _activity_bound = False
    _pick_callback = None

    @staticmethod
    def tap(x, y, duration_ms=60):
        if not IS_ANDROID:
            print(f"[desktop] tap ({x}, {y}) {duration_ms}ms")
            return True
        try:
            svc = autoclass("org.autotap.AutoAccessibilityService")
            return bool(svc.tap(float(x), float(y), int(duration_ms)))
        except Exception as e:
            print("tap 失败:", e)
            return False

    @staticmethod
    def swipe(x1, y1, x2, y2, press_ms=100, swipe_ms=400, release_ms=100):
        if not IS_ANDROID:
            print(f"[desktop] swipe ({x1},{y1})->({x2},{y2}) p={press_ms} s={swipe_ms} r={release_ms}")
            return True
        try:
            svc = autoclass("org.autotap.AutoAccessibilityService")
            return bool(svc.swipeAdvanced(
                float(x1), float(y1), float(x2), float(y2),
                int(press_ms), int(swipe_ms), int(release_ms)
            ))
        except Exception as e:
            print("swipe 失败:", e)
            return False

    @staticmethod
    def _ensure_activity_bind():
        if AndroidBridge._activity_bound:
            return
        from android import activity

        def on_result(request_code, result_code, data):
            if request_code == 1001:
                try:
                    helper = autoclass("org.autotap.ScreenCaptureHelper")
                    helper.onResult(result_code, data)
                    print("截屏授权结果:", result_code)
                except Exception as e:
                    print("截屏授权回调失败:", e)
            elif request_code == 1002:
                AndroidBridge._handle_picked_image(result_code, data)

        activity.bind(on_activity_result=on_result)
        AndroidBridge._activity_bound = True

    @staticmethod
    def request_capture():
        if not IS_ANDROID:
            print("[desktop] request_capture")
            return False
        try:
            PythonActivity = autoclass("org.kivy.android.PythonActivity")

            def _do():
                try:
                    AndroidBridge._ensure_activity_bind()
                    helper = autoclass("org.autotap.ScreenCaptureHelper")
                    helper.requestCapture(PythonActivity.mActivity)
                except Exception as e:
                    print("request_capture 失败:", e)

            if IS_ANDROID:
                try:
                    from android.runnable import run_on_ui_thread
                    run_on_ui_thread(_do)()
                except Exception:
                    _do()
            else:
                _do()
            return True
        except Exception as e:
            print("request_capture 外层失败:", e)
            return False

    @staticmethod
    def capture_gray(path):
        if not IS_ANDROID:
            return False
        try:
            helper = autoclass("org.autotap.ScreenCaptureHelper")
            return bool(helper.captureGray(path, fe.GRID_W))
        except Exception as e:
            print("capture_gray 失败:", e)
            return False

    @staticmethod
    def screen_width():
        if not IS_ANDROID:
            return 1080
        try:
            helper = autoclass("org.autotap.ScreenCaptureHelper")
            w = int(helper.getScreenWidth())
            return w if w > 0 else 1080
        except Exception:
            return 1080

    @staticmethod
    def open_overlay_settings():
        if not IS_ANDROID:
            print("[desktop] open_overlay_settings")
            return False
        try:
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Intent = autoclass("android.content.Intent")
            Settings = autoclass("android.provider.Settings")
            Uri = autoclass("android.net.Uri")
            activity = PythonActivity.mActivity

            intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION)
            intent.setData(Uri.parse("package:" + activity.getPackageName()))
            activity.startActivity(intent)
            return True
        except Exception as e:
            print("open_overlay_settings 失败:", e)
            return False

    @staticmethod
    def open_accessibility_settings():
        if not IS_ANDROID:
            print("[desktop] open_accessibility_settings")
            return False
        try:
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Intent = autoclass("android.content.Intent")
            Settings = autoclass("android.provider.Settings")
            intent = Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)
            PythonActivity.mActivity.startActivity(intent)
            return True
        except Exception as e:
            print("open_accessibility_settings 失败:", e)
            return False

    @staticmethod
    def can_draw_overlay():
        if not IS_ANDROID:
            return True
        try:
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            helper = autoclass("org.autotap.FloatingWindowHelper")
            return bool(helper.canDrawOverlays(PythonActivity.mActivity))
        except Exception as e:
            print("can_draw_overlay 失败:", e)
            return False

    @staticmethod
    def show_overlay():
        if not IS_ANDROID:
            print("[desktop] show_overlay")
            return True
        try:
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            helper = autoclass("org.autotap.FloatingWindowHelper")
            return bool(helper.show(PythonActivity.mActivity))
        except Exception as e:
            print("show_overlay 失败:", e)
            return False

    @staticmethod
    def hide_overlay():
        if not IS_ANDROID:
            return
        try:
            helper = autoclass("org.autotap.FloatingWindowHelper")
            helper.hide()
        except Exception:
            pass

    @staticmethod
    def overlay_update_status(text):
        if not IS_ANDROID:
            return
        try:
            helper = autoclass("org.autotap.FloatingWindowHelper")
            helper.updateStatus(str(text))
        except Exception:
            pass

    @staticmethod
    def overlay_set_running(flag):
        if not IS_ANDROID:
            return
        try:
            helper = autoclass("org.autotap.FloatingWindowHelper")
            helper.setRunning(bool(flag))
        except Exception:
            pass

    @staticmethod
    def overlay_consume_start():
        if not IS_ANDROID:
            return False
        try:
            helper = autoclass("org.autotap.FloatingWindowHelper")
            return bool(helper.consumeStart())
        except Exception:
            return False

    @staticmethod
    def overlay_stop_requested():
        if not IS_ANDROID:
            return False
        try:
            helper = autoclass("org.autotap.FloatingWindowHelper")
            return bool(helper.isStopRequested())
        except Exception:
            return False

    @staticmethod
    def overlay_clear_stop():
        if not IS_ANDROID:
            return
        try:
            helper = autoclass("org.autotap.FloatingWindowHelper")
            helper.clearStop()
        except Exception:
            pass

    @staticmethod
    def overlay_consume_add_step():
        if not IS_ANDROID:
            return False
        try:
            helper = autoclass("org.autotap.FloatingWindowHelper")
            return bool(helper.consumeAddStep())
        except Exception:
            return False

    @staticmethod
    def overlay_consume_pick_image():
        if not IS_ANDROID:
            return False
        try:
            helper = autoclass("org.autotap.FloatingWindowHelper")
            return bool(helper.consumePickImage())
        except Exception:
            return False

    @staticmethod
    def overlay_get_action_mode():
        if not IS_ANDROID:
            return "click"
        try:
            helper = autoclass("org.autotap.FloatingWindowHelper")
            return str(helper.getActionMode())
        except Exception:
            return "click"

    @staticmethod
    def pick_image_async(callback):
        AndroidBridge._pick_callback = callback
        if not IS_ANDROID:
            print("[desktop] pick_image_async")
            return False

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Intent = autoclass("android.content.Intent")

        def _do():
            try:
                AndroidBridge._ensure_activity_bind()
                activity = PythonActivity.mActivity
                intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
                intent.addCategory(Intent.CATEGORY_OPENABLE)
                intent.setType("image/*")
                try:
                    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                except Exception:
                    pass
                activity.startActivityForResult(intent, 1002)
            except Exception as e:
                print("pick_image_async 失败:", e)
                cb = AndroidBridge._pick_callback
                AndroidBridge._pick_callback = None
                if cb:
                    Clock.schedule_once(lambda dt: cb(None), 0)

        try:
            from android.runnable import run_on_ui_thread
            run_on_ui_thread(_do)()
        except Exception:
            _do()
        return True

    @staticmethod
    def _handle_picked_image(result_code, data):
        cb = AndroidBridge._pick_callback
        AndroidBridge._pick_callback = None

        if result_code != -1 or data is None:
            print("取消选图或无数据，result_code=", result_code)
            if cb:
                Clock.schedule_once(lambda dt: cb(None), 0)
            return

        try:
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            uri = data.getData()
            resolver = activity.getContentResolver()
            pfd = resolver.openFileDescriptor(uri, "r")
            if pfd is None:
                raise RuntimeError("openFileDescriptor 返回空")
            fd = pfd.detachFd()
            if fd < 0:
                raise RuntimeError("detachFd 失败")

            lib = get_template_dir()
            seg = str(uri.getLastPathSegment() or "")
            ext = os.path.splitext(seg)[1].lower()
            if ext not in (".png", ".jpg", ".jpeg", ".bmp", ".webp"):
                ext = ".png"

            dst = os.path.join(lib, f"picked_{int(time.time())}{ext}")
            with os.fdopen(fd, "rb") as src:
                with open(dst, "wb") as out:
                    shutil.copyfileobj(src, out)

            print("已复制图片进 App:", dst)
            if cb:
                Clock.schedule_once(lambda dt: cb(dst), 0)
        except Exception as e:
            print("复制图片失败:", e)
            if cb:
                Clock.schedule_once(lambda dt: cb(None), 0)


def get_template_dir():
    app = App.get_running_app()
    base = app.user_data_dir if app else os.getcwd()
    d = os.path.join(base, "templates")
    os.makedirs(d, exist_ok=True)
    return d


def get_save_path():
    app = App.get_running_app()
    base = app.user_data_dir if app else os.getcwd()
    return os.path.join(base, "saved_flow.json")


# ================= 继承引擎，轮询悬浮窗请求 =================

class AppFlowRunner(fe.FlowRunner):
    def __init__(self, flow, bridge, shot_path, loops=0,
                 default_interval_ms=200, stop_event=None,
                 status_cb=None, on_overlay_add=None, on_overlay_pick=None):
        super().__init__(
            flow=flow,
            bridge=bridge,
            shot_path=shot_path,
            loops=loops,
            default_interval_ms=default_interval_ms,
            stop_event=stop_event,
            status_cb=status_cb,
        )
        self.on_overlay_add = on_overlay_add
        self.on_overlay_pick = on_overlay_pick

    def poll_overlay_actions(self):
        # 悬浮窗“加”
        try:
            if self.bridge.overlay_consume_add_step():
                mode = self.bridge.overlay_get_action_mode()
                if self.on_overlay_add:
                    self.on_overlay_add(mode)
        except Exception:
            pass

        # 悬浮窗“图片/相对”
        try:
            if self.bridge.overlay_consume_pick_image():
                mode = self.bridge.overlay_get_action_mode()
                if self.on_overlay_pick:
                    self.on_overlay_pick(mode)
        except Exception:
            pass

    def abort_now(self):
        self.poll_overlay_actions()
        return super().abort_now()


# ================= 主界面 =================

def mk_btn(text, cb=None, width=None, fs=11):
    kw = {"text": text, "on_release": cb, "font_size": sp(fs)}
    if width is not None:
        kw["size_hint_x"] = None
        kw["width"] = dp(width)
    return Button(**kw)


class MainUI(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=dp(4), spacing=dp(3), **kwargs)

        self.stop_event = threading.Event()
        self.worker = None

        # 流程数据
        self.flow = fe.default_flow()
        self._load_saved_quietly()

        # 顶部权限/执行栏
        row0 = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(3))
        row0.add_widget(mk_btn("截屏授权", lambda *a: AndroidBridge.request_capture(), 58))
        row0.add_widget(mk_btn("悬浮窗权限", self._req_overlay, 68))
        row0.add_widget(mk_btn("无障碍", lambda *a: AndroidBridge.open_accessibility_settings(), 52))
        row0.add_widget(mk_btn("悬浮窗", self._show_overlay, 48))
        row0.add_widget(mk_btn("保存", self._save_flow, 40))
        row0.add_widget(mk_btn("读取", self._load_flow, 40))
        self.add_widget(row0)

        # 执行栏
        row1 = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(3))
        self.loop_input = fe_input("0", width=36)
        self.interval_input = fe_input("200", width=48)
        row1.add_widget(fe_label("循环:", 34))
        row1.add_widget(self.loop_input)
        row1.add_widget(fe_label("间隔ms:", 52))
        row1.add_widget(self.interval_input)
        row1.add_widget(mk_btn("开始执行", self._start, 68, 12))
        row1.add_widget(mk_btn("停止", self._stop, 44, 12))
        self.status_lbl = fe_label("就绪", 120, 11)
        row1.add_widget(self.status_lbl)
        self.add_widget(row1)

        # 流程图主体
        self.flow_screen = FlowScreen(
            self.flow,
            AndroidBridge,
            on_exit=self._on_flow_root_back,
        )
        self.add_widget(self.flow_screen)

    def set_status(self, msg):
        def _upd(dt):
            self.status_lbl.text = str(msg)
        Clock.schedule_once(_upd, 0)

    def _on_flow_root_back(self):
        self.set_status("已在主流程顶层")

    def _req_overlay(self, *a):
        if AndroidBridge.can_draw_overlay():
            self.set_status("悬浮窗权限已开")
        else:
            self.set_status("去系统设置打开“显示在其他应用上层”")
            AndroidBridge.open_overlay_settings()

    def _show_overlay(self, *a):
        if not AndroidBridge.can_draw_overlay():
            self.set_status("先开悬浮窗权限")
            AndroidBridge.open_overlay_settings()
            return
        if AndroidBridge.show_overlay():
            self.set_status("悬浮窗已显示")
        else:
            self.set_status("显示悬浮窗失败")

    def _save_flow(self, *a):
        try:
            path = get_save_path()
            fe.save_flow(self.flow, path)
            self.set_status(f"已保存: {os.path.basename(path)}")
        except Exception as e:
            self.set_status(f"保存失败: {e}")

    def _load_flow(self, *a):
        try:
            path = get_save_path()
            if not os.path.exists(path):
                self.set_status("没有存档")
                return
            self.flow = fe.load_flow(path)
            self.flow_screen.flow_stack = [("主流程", self.flow)]
            self.flow_screen.refresh()
            self.set_status("已读取存档")
        except Exception as e:
            self.set_status(f"读取失败: {e}")

    def _load_saved_quietly(self):
        try:
            path = get_save_path()
            if os.path.exists(path):
                self.flow = fe.load_flow(path)
        except Exception:
            pass

    def _append_node(self, node):
        nodes = self.flow.setdefault("nodes", [])
        nodes.append(node)
        if not self.flow.get("start_id"):
            self.flow["start_id"] = node["id"]
        if len(nodes) >= 2:
            prev = nodes[-2]
            if not fe.next_edges(self.flow, prev["id"]):
                self.flow.setdefault("edges", []).append(
                    fe.default_edge(prev["id"], node["id"], 100)
                )
        Clock.schedule_once(lambda dt: self.flow_screen.refresh(), 0)

    def _overlay_add_node(self, mode):
        # 跨应用悬浮窗点“加”：按当前动作模式追加一个默认节点
        node = fe.default_node(mode)
        sw = AndroidBridge.screen_width()
        cx = max(200, sw // 2)
        cy = max(200, 600)
        node["coord"] = [cx, cy]
        if mode == "swipe":
            node["end_coord"] = [cx, max(50, cy - 300)]
        self._append_node(node)
        self.set_status(f"悬浮窗已加: {mode}")
        AndroidBridge.overlay_update_status(f"加:{mode}")

    def _overlay_pick_and_add(self, mode):
        # 跨应用悬浮窗点“图片/相对”：选图并追加一个相对图坐标节点
        def cb(path):
            if not path:
                self.set_status("取消选图")
                return
            node = fe.default_node(mode)
            node["image"] = path
            node["offset"] = [0, 0]
            if mode == "swipe":
                node["end_offset"] = [0, -300]
            self._append_node(node)
            self.set_status(f"已加图节点: {os.path.basename(path)}")
            AndroidBridge.overlay_update_status("已加图节点")

        AndroidBridge.pick_image_async(cb)

    def _start(self, *a):
        if self.worker and self.worker.is_alive():
            return
        if not self.flow.get("nodes"):
            self.set_status("流程为空，先加步骤")
            return

        if not AndroidBridge.can_draw_overlay():
            self.set_status("请先给悬浮窗权限")
            AndroidBridge.open_overlay_settings()
            return

        AndroidBridge.overlay_clear_stop()
        AndroidBridge.show_overlay()
        AndroidBridge.overlay_set_running(True)

        try:
            loops = int(self.loop_input.text or 0)
            interval_ms = float(self.interval_input.text or 200)
        except Exception:
            self.set_status("循环/间隔参数错误")
            return

        app = App.get_running_app()
        shot_path = os.path.join(app.user_data_dir, "screen.gray")

        self.stop_event.clear()
        self.worker = AppFlowRunner(
            flow=self.flow,
            bridge=AndroidBridge,
            shot_path=shot_path,
            loops=loops,
            default_interval_ms=interval_ms,
            stop_event=self.stop_event,
            status_cb=self.set_status,
            on_overlay_add=self._overlay_add_node,
            on_overlay_pick=self._overlay_pick_and_add,
        )
        self.worker.start()
        self.set_status("已开始：切到目标应用，用悬浮窗控制")

    def _stop(self, *a):
        self.stop_event.set()
        AndroidBridge.overlay_set_running(False)
        self.set_status("正在停止...")


def fe_input(text="", width=40):
    from kivy.uix.textinput import TextInput
    return TextInput(
        text=str(text),
        multiline=False,
        size_hint_x=None,
        width=dp(width),
        font_size=sp(13),
        padding=(dp(3), dp(7), dp(3), dp(3)),
    )


def fe_label(text="", width=None, fs=12):
    kw = {"text": text, "font_size": sp(fs), "halign": "left", "valign": "middle"}
    if width is not None:
        kw["size_hint_x"] = None
        kw["width"] = dp(width)
    return Label(**kw)


class AutoTapApp(App):
    def build(self):
        self.title = "图片点击助手"
        return MainUI()


if __name__ == "__main__":
    AutoTapApp().run()