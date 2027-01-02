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
    print("CN font not found, Chinese may show boxes")
    return None


register_cn_font()

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.core.image import Image as CoreImage
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.spinner import Spinner
from kivy.uix.filechooser import FileChooserListView

GRID_W = 240
DEFAULT_THRESHOLD = 0.78

IS_ANDROID = False
try:
    from jnius import autoclass
    IS_ANDROID = True
except Exception:
    pass


class AndroidBridge:
    _activity_bound = False
    _pick_callback = None

    @staticmethod
    def click(x, y):
        if not IS_ANDROID:
            print(f"[desktop] click ({x}, {y})")
            return True
        try:
            svc = autoclass("org.autotap.AutoAccessibilityService")
            return bool(svc.click(float(x), float(y)))
        except Exception as e:
            print("click 失败:", e)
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
            AndroidBridge._ensure_activity_bind()
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            helper = autoclass("org.autotap.ScreenCaptureHelper")
            helper.requestCapture(PythonActivity.mActivity)
            return True
        except Exception as e:
            print("request_capture 失败:", e)
            return False

    @staticmethod
    def capture_gray(path):
        if not IS_ANDROID:
            return False
        try:
            helper = autoclass("org.autotap.ScreenCaptureHelper")
            return bool(helper.captureGray(path, GRID_W))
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
    def open_all_files_settings():
        if not IS_ANDROID:
            print("[desktop] open_all_files_settings")
            return False
        try:
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Intent = autoclass("android.content.Intent")
            Settings = autoclass("android.provider.Settings")
            Uri = autoclass("android.net.Uri")
            activity = PythonActivity.mActivity

            intent = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION)
            intent.setData(Uri.parse("package:" + activity.getPackageName()))
            activity.startActivity(intent)
            return True
        except Exception as e:
            print("打开所有文件权限设置失败:", e)
            try:
                PythonActivity = autoclass("org.kivy.android.PythonActivity")
                Intent = autoclass("android.content.Intent")
                Settings = autoclass("android.provider.Settings")
                intent = Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)
                PythonActivity.mActivity.startActivity(intent)
                return True
            except Exception as e2:
                print("打开所有文件设置页也失败:", e2)
                return False

    @staticmethod
    def pick_image_async(callback):
        """调系统原生相册/文件选择器选一张图片，自动复制进 App 私有模板库"""
        AndroidBridge._pick_callback = callback
        if not IS_ANDROID:
            print("[desktop] pick_image_async")
            return False
        try:
            AndroidBridge._ensure_activity_bind()
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Intent = autoclass("android.content.Intent")
            activity = PythonActivity.mActivity

            intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            intent.setType("image/*")
            try:
                intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            except Exception:
                pass
            activity.startActivityForResult(intent, 1002)
            return True
        except Exception as e:
            print("pick_image_async 失败:", e)
            return False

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

            print("已复制图片进 App 模板库:", dst, "size=", os.path.getsize(dst))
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


def default_template_path():
    return os.path.join(get_template_dir(), "target.png")


# ---------- 模板库弹窗（只列 App 内已有模板 + 顶部按钮系统选图导入） ----------
class TemplatePickerPopup(Popup):
    def __init__(self, on_pick, **kwargs):
        super().__init__(title="模板库 / 导入图片", size_hint=(0.95, 0.92), **kwargs)
        self.on_pick = on_pick
        root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(4))

        # 顶部大按钮：系统选图并复制进 App
        root.add_widget(Button(
            text="从手机相册/文件选图并复制进 App",
            size_hint_y=None,
            height=dp(44),
            font_size=sp(13),
            on_release=self.import_from_phone
        ))

        self.hint = Label(
            text=f"App 内模板库：{get_template_dir()}",
            size_hint_y=None,
            height=dp(26),
            font_size=sp(11),
        )
        root.add_widget(self.hint)

        self.chooser = FileChooserListView(
            path=get_template_dir(),
            filters=["*.png", "*.jpg", "*.jpeg", "*.bmp", "*.webp"],
        )
        root.add_widget(self.chooser)

        btns = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        btns.add_widget(Button(text="使用此图", on_release=self.use_selected))
        btns.add_widget(Button(text="删除模板", on_release=self.delete_selected))
        btns.add_widget(Button(text="取消", on_release=lambda *a: self.dismiss()))
        root.add_widget(btns)
        self.content = root

    def import_from_phone(self, *a):
        self.hint.text = "正在打开系统选择器..."
        AndroidBridge.pick_image_async(self._on_system_picked)

    def _on_system_picked(self, path):
        if not path:
            self.hint.text = "未选择图片或复制失败"
            return
        self.on_pick(path)
        self.dismiss()

    def use_selected(self, *a):
        sel = self.chooser.selection
        if not sel:
            return
        src = sel[0]
        if not os.path.isfile(src):
            return
        self.on_pick(src)
        self.dismiss()

    def delete_selected(self, *a):
        sel = self.chooser.selection
        if not sel:
            return
        p = os.path.abspath(sel[0])
        lib = os.path.abspath(get_template_dir())
        if p.startswith(lib + os.sep) and os.path.isfile(p):
            try:
                os.remove(p)
                self.chooser.path = lib
            except Exception as e:
                print("删除失败:", e)


# ---------- 模板读取与匹配 ----------
def load_template_gray(path, ratio):
    if not path or not os.path.exists(path):
        raise FileNotFoundError(f"模板不存在：{path}")

    img = CoreImage(path)
    tex = img.texture
    w, h = tex.size
    data = tex.pixels

    gtw = max(1, int(round(w / ratio)))
    gth = max(1, int(round(h / ratio)))
    out = bytearray(gtw * gth)

    for gy in range(gth):
        y0 = int((gth - 1 - gy) * h / gth)
        y1 = max(y0 + 1, int((gth - gy) * h / gth))
        for gx in range(gtw):
            x0 = int(gx * w / gtw)
            x1 = max(x0 + 1, int((gx + 1) * w / gtw))
            s = 0
            c = 0
            for yy in range(y0, y1):
                row_off = yy * w * 4
                for xx in range(x0, x1):
                    idx = row_off + xx * 4
                    r = data[idx]
                    g = data[idx + 1]
                    b = data[idx + 2]
                    s += (r * 77 + g * 150 + b * 29) >> 8
                    c += 1
            out[gy * gtw + gx] = s // c if c else 0

    return bytes(out), gtw, gth


def match_template(screen_bytes, sw, sh, tpl_bytes, tw, th, threshold):
    if tw > sw or th > sh or tw <= 0 or th <= 0:
        return None

    tpl = list(tpl_bytes)
    n = tw * th
    max_allowed = max(1, int((1.0 - threshold) * 255.0))
    step = 2 if (sw > 180 or sh > 320) else 1

    best_sad = 10 ** 9
    best_x = best_y = 0

    for y in range(0, sh - th + 1, step):
        row_base = y * sw
        for x in range(0, sw - tw + 1, step):
            sad = 0
            k = 0
            limit = best_sad if best_sad < max_allowed * n else max_allowed * n
            for ty in range(th):
                srow = row_base + (y + ty) * sw + x
                for tx in range(tw):
                    d = screen_bytes[srow + tx] - tpl[k]
                    if d < 0:
                        d = -d
                    sad += d
                    k += 1
                    if sad > limit:
                        break
                if sad > limit:
                    break
            if sad < best_sad:
                best_sad = sad
                best_x, best_y = x, y

    if best_sad > max_allowed * n:
        return None

    cx0, cy0 = best_x, best_y
    x_min = max(0, cx0 - step)
    x_max = min(sw - tw, cx0 + step)
    y_min = max(0, cy0 - step)
    y_max = min(sh - th, cy0 + step)

    for y in range(y_min, y_max + 1):
        row_base = y * sw
        for x in range(x_min, x_max + 1):
            sad = 0
            k = 0
            for ty in range(th):
                srow = row_base + (y + ty) * sw + x
                for tx in range(tw):
                    d = screen_bytes[srow + tx] - tpl[k]
                    if d < 0:
                        d = -d
                    sad += d
                    k += 1
            if sad < best_sad:
                best_sad = sad
                best_x, best_y = x, y

    score = 1.0 - (best_sad / (255.0 * n))
    return best_x + tw / 2.0, best_y + th / 2.0, score


class Worker(threading.Thread):
    def __init__(self, steps, loops, default_interval, stop_event, status_cb):
        super().__init__(daemon=True)
        self.steps = steps
        self.loops = loops
        self.default_interval = default_interval
        self.stop_event = stop_event
        self.status_cb = status_cb

    def emit(self, msg):
        self.status_cb(msg)

    def run(self):
        app = App.get_running_app()
        shot_path = os.path.join(app.user_data_dir, "screen.gray")

        round_idx = 0
        try:
            while not self.stop_event.is_set():
                round_idx += 1
                if self.loops != 0 and round_idx > self.loops:
                    break
                self.emit(f"第 {round_idx} 轮")

                ok = self.exec_steps(self.steps, shot_path, "主流程")
                if not ok and not self.stop_event.is_set():
                    self.emit("主流程中止")

                self.stop_event.wait(0.05)

        except Exception as e:
            self.emit(f"运行错误：{type(e).__name__}: {e}")
        finally:
            self.emit("已停止")

    def wait_interval(self, step):
        interval = step.get("interval")
        if interval in (None, ""):
            interval = self.default_interval
        try:
            interval = float(interval)
        except Exception:
            interval = self.default_interval
        if interval > 0:
            return not self.stop_event.wait(interval)
        return True

    def exec_steps(self, steps, shot_path, prefix=""):
        for i, step in enumerate(steps):
            if self.stop_event.is_set():
                return False

            label = f"{prefix}·{i + 1}/{len(steps)}:{step.get('type')}"
            self.emit(label)

            ok, found = self.exec_step(step, shot_path, prefix)

            if step.get("type") == "image":
                if found:
                    sub = step.get("sub_steps") or []
                    if sub:
                        self.emit(f"{prefix} 找到图，进入子流程({len(sub)}步)")
                        sub_ok = self.exec_steps(sub, shot_path, prefix=" 子")
                        if not sub_ok and not self.stop_event.is_set():
                            return False
                else:
                    self.emit(f"{prefix} 未找到图，跳过子流程")
                    if not step.get("optional", True):
                        return False
            else:
                if not ok:
                    return False

            if not self.wait_interval(step):
                return False

        return True

    def exec_step(self, step, shot_path, prefix=""):
        t = step.get("type")

        if t == "wait":
            end = time.time() + float(step.get("seconds", 1.0))
            while time.time() < end:
                if self.stop_event.is_set():
                    return False, False
                time.sleep(0.05)
            return True, False

        if t == "coord":
            x, y = step.get("pos", [0, 0])
            self.emit(f"{prefix} 点击坐标 ({x},{y})")
            return AndroidBridge.click(x, y), False

        if t == "image":
            path = step.get("template", "")
            threshold = float(step.get("threshold", DEFAULT_THRESHOLD))
            timeout = float(step.get("timeout", 5.0))
            dx, dy = step.get("offset", [0, 0])

            sw_px = AndroidBridge.screen_width()
            ratio = sw_px / float(GRID_W)

            try:
                tpl_bytes, tw, th = load_template_gray(path, ratio)
            except Exception as e:
                self.emit(f"{prefix} 模板错误：{e}")
                return False, False

            start = time.time()
            while not self.stop_event.is_set():
                if not AndroidBridge.capture_gray(shot_path):
                    self.emit(f"{prefix} 截屏失败：请先点“授权截屏”")
                    return False, False

                with open(shot_path, "rb") as f:
                    screen_bytes = f.read()

                sw = GRID_W
                sh = len(screen_bytes) // sw
                if sh <= 0:
                    self.emit(f"{prefix} 截图尺寸异常")
                    return False, False

                found = match_template(screen_bytes, sw, sh, tpl_bytes, tw, th, threshold)
                if found:
                    cx_g, cy_g, score = found
                    tx = int(cx_g * ratio) + int(dx)
                    ty = int(cy_g * ratio) + int(dy)
                    self.emit(f"{prefix} 找到图 score={score:.2f}，点击({tx},{ty})")
                    clicked = AndroidBridge.click(tx, ty)
                    return clicked, True

                if timeout <= 0 or time.time() - start >= timeout:
                    self.emit(f"{prefix} 找图超时")
                    return False, False

                self.stop_event.wait(0.2)

            return False, False

        self.emit(f"{prefix} 未知步骤：{t}")
        return False, False


def mk_label(text, width=dp(44)):
    return Label(
        text=text,
        size_hint_x=None,
        width=width,
        font_size=sp(13),
        halign="left",
        valign="middle",
    )


def mk_input(text, size_hint_x=1):
    return TextInput(
        text=text,
        multiline=False,
        size_hint_x=size_hint_x,
        font_size=sp(14),
        padding=(dp(4), dp(9), dp(4), dp(4)),
    )


def mk_button(text, on_release=None, width=None):
    kw = {"text": text, "on_release": on_release, "font_size": sp(12)}
    if width is not None:
        kw["size_hint_x"] = None
        kw["width"] = width
    return Button(**kw)


def step_brief(step):
    t = step.get("type")
    if t == "image":
        name = os.path.basename(step.get("template", ""))
        sub_n = len(step.get("sub_steps") or [])
        return f"找图 {name} (子{sub_n})"
    if t == "coord":
        x, y = step.get("pos", [0, 0])
        return f"点({x},{y})"
    if t == "wait":
        return f"等{step.get('seconds', 1.0)}s"
    return str(t)


class MainUI(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(5), **kwargs)

        self.steps = []
        self.flow_stack = [("主流程", self.steps)]
        self.stop_event = threading.Event()
        self.worker = None

        # 行0：权限
        row0 = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        row0.add_widget(mk_button("授权截屏", lambda *a: AndroidBridge.request_capture(), width=dp(76)))
        row0.add_widget(mk_button("导入图片", self.import_image_direct, width=dp(76)))
        row0.add_widget(Label(
            text="无障碍服务也要打开",
            font_size=sp(11),
            halign="left",
            valign="middle",
        ))
        self.add_widget(row0)

        # 行1：模板 + 选图 + 阈值
        row1 = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        self.tpl_input = mk_input(default_template_path(), size_hint_x=2)
        self.threshold_input = mk_input("0.78", size_hint_x=1)
        row1.add_widget(mk_label("模板:", dp(36)))
        row1.add_widget(self.tpl_input)
        row1.add_widget(mk_button("模板库", self.open_picker, width=dp(56)))
        row1.add_widget(mk_label("阈值:", dp(36)))
        row1.add_widget(self.threshold_input)
        self.add_widget(row1)

        # 行2：dx/dy/间隔 + 加找图
        row2 = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        self.dx_input = mk_input("0", size_hint_x=1)
        self.dy_input = mk_input("0", size_hint_x=1)
        self.interval_input = mk_input("", size_hint_x=1)
        row2.add_widget(mk_label("dx:", dp(26)))
        row2.add_widget(self.dx_input)
        row2.add_widget(mk_label("dy:", dp(26)))
        row2.add_widget(self.dy_input)
        row2.add_widget(mk_label("步隔:", dp(36)))
        row2.add_widget(self.interval_input)
        row2.add_widget(mk_button("加找图点击", self.add_image_step, width=dp(90)))
        self.add_widget(row2)

        # 行3：坐标 + 等待
        row3 = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        self.x_input = mk_input("400", size_hint_x=1)
        self.y_input = mk_input("300", size_hint_x=1)
        row3.add_widget(mk_label("X:", dp(22)))
        row3.add_widget(self.x_input)
        row3.add_widget(mk_label("Y:", dp(22)))
        row3.add_widget(self.y_input)
        row3.add_widget(mk_button("加坐标点击", self.add_coord_step, width=dp(84)))
        row3.add_widget(mk_button("加等待1秒", self.add_wait_step, width=dp(78)))
        self.add_widget(row3)

        # 子流程导航
        row_nav = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        self.flow_label = Label(text="当前: 主流程", size_hint_x=None, width=dp(100), font_size=sp(11))
        self.step_spinner = Spinner(text="选中步骤", values=[], font_size=sp(11))
        row_nav.add_widget(self.flow_label)
        row_nav.add_widget(self.step_spinner)
        row_nav.add_widget(mk_button("进子流程", self.enter_subflow, width=dp(66)))
        row_nav.add_widget(mk_button("返回主", self.back_to_main, width=dp(52)))
        row_nav.add_widget(mk_button("删选中", self.delete_selected_step, width=dp(52)))
        self.add_widget(row_nav)

        scroll = ScrollView(size_hint=(1, 1))
        self.step_label = Label(
            text="暂无步骤",
            size_hint_y=None,
            halign="left",
            valign="top",
            font_size=sp(12),
            padding=(dp(4), dp(4)),
        )
        self.step_label.bind(
            texture_size=lambda inst, val: setattr(inst, "height", val[1])
        )
        scroll.add_widget(self.step_label)
        self.add_widget(scroll)

        # 底部控制
        row4 = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        self.loop_input = mk_input("1", size_hint_x=1)
        self.default_interval_input = mk_input("0.2", size_hint_x=1)
        row4.add_widget(mk_label("循环(0无限):", dp(80)))
        row4.add_widget(self.loop_input)
        row4.add_widget(mk_label("默认间隔:", dp(60)))
        row4.add_widget(self.default_interval_input)
        row4.add_widget(mk_button("开始", self.start_run, width=dp(50)))
        row4.add_widget(mk_button("停止", self.stop_run, width=dp(50)))
        row4.add_widget(mk_button("清空", self.clear_steps, width=dp(50)))
        self.add_widget(row4)

        self.status = Label(
            text="就绪：点“导入图片”选图复制进App",
            size_hint_y=None,
            height=dp(26),
            font_size=sp(11),
        )
        self.add_widget(self.status)

        self.refresh_steps()

    def current_list(self):
        return self.flow_stack[-1][1]

    def current_name(self):
        return self.flow_stack[-1][0]

    def import_image_direct(self, *a):
        self.set_status("正在打开系统相册/文件选择器...")
        AndroidBridge.pick_image_async(self.on_template_picked)

    def open_picker(self, *a):
        TemplatePickerPopup(self.on_template_picked).open()

    def on_template_picked(self, path):
        if not path:
            self.set_status("未导入图片")
            return
        self.tpl_input.text = path
        self.set_status(f"已复制进App：{os.path.basename(path)}")

    def build_tree_text(self, steps, indent=0):
        lines = []
        pad = "  " * indent
        for i, s in enumerate(steps, 1):
            lines.append(f"{pad}{i}. {step_brief(s)}")
            sub = s.get("sub_steps") or []
            if sub:
                lines.extend(self.build_tree_text(sub, indent + 1))
        return lines

    def refresh_steps(self):
        cur = self.current_list()
        self.flow_label.text = f"当前: {self.current_name()}"
        self.step_spinner.values = [
            f"{i}. {step_brief(s)}" for i, s in enumerate(cur, 1)
        ]
        self.step_spinner.text = "选中步骤" if cur else "空"

        lines = self.build_tree_text(self.steps)
        self.step_label.text = "\n".join(lines) if lines else "暂无步骤"

    def get_selected_index(self):
        txt = self.step_spinner.text
        if not txt or "." not in txt:
            return None
        try:
            return int(txt.split(".", 1)[0]) - 1
        except Exception:
            return None

    def enter_subflow(self, *a):
        idx = self.get_selected_index()
        cur = self.current_list()
        if idx is None or idx < 0 or idx >= len(cur):
            self.set_status("先在下拉框选中一个找图步骤")
            return
        step = cur[idx]
        if step.get("type") != "image":
            self.set_status("只有找图步骤才能进子流程")
            return
        if "sub_steps" not in step or not isinstance(step["sub_steps"], list):
            step["sub_steps"] = []
        name = f"子:{os.path.basename(step.get('template', ''))}"
        self.flow_stack.append((name, step["sub_steps"]))
        self.refresh_steps()
        self.set_status(f"进入 {name}")

    def back_to_main(self, *a):
        if len(self.flow_stack) > 1:
            self.flow_stack.pop()
            self.refresh_steps()
            self.set_status("返回主流程")

    def delete_selected_step(self, *a):
        idx = self.get_selected_index()
        cur = self.current_list()
        if idx is None or idx < 0 or idx >= len(cur):
            self.set_status("先选中要删的步骤")
            return
        del cur[idx]
        self.refresh_steps()
        self.set_status("已删除")

    def add_image_step(self, *a):
        try:
            path = self.tpl_input.text.strip()
            if not path:
                raise ValueError("模板路径不能为空，请先点“导入图片”")
            if not os.path.exists(path):
                raise ValueError("模板文件不存在，请先点“导入图片”复制进App")

            interval_text = self.interval_input.text.strip()
            interval = float(interval_text) if interval_text else None

            step = {
                "type": "image",
                "template": path,
                "threshold": float(self.threshold_input.text or DEFAULT_THRESHOLD),
                "timeout": 5.0,
                "offset": [
                    int(float(self.dx_input.text or 0)),
                    int(float(self.dy_input.text or 0)),
                ],
                "optional": True,
                "sub_steps": [],
            }
            if interval is not None:
                step["interval"] = interval
            self.current_list().append(step)
            self.refresh_steps()
        except Exception as e:
            self.set_status(f"添加失败：{e}")

    def add_coord_step(self, *a):
        try:
            step = {
                "type": "coord",
                "pos": [int(float(self.x_input.text)), int(float(self.y_input.text))],
            }
            self.current_list().append(step)
            self.refresh_steps()
        except Exception as e:
            self.set_status(f"添加失败：{e}")

    def add_wait_step(self, *a):
        self.current_list().append({"type": "wait", "seconds": 1.0})
        self.refresh_steps()

    def clear_steps(self, *a):
        self.steps.clear()
        self.flow_stack = [("主流程", self.steps)]
        self.refresh_steps()
        self.set_status("已清空")

    def set_status(self, msg):
        Clock.schedule_once(lambda dt: setattr(self.status, "text", msg), 0)

    def start_run(self, *a):
        if self.worker and self.worker.is_alive():
            return
        if not self.steps:
            self.set_status("请先添加步骤")
            return

        try:
            loops = int(self.loop_input.text or 1)
            default_interval = float(self.default_interval_input.text or 0)
        except Exception:
            self.set_status("循环/间隔参数错误")
            return

        self.stop_event.clear()
        self.worker = Worker(
            self.steps,
            loops,
            default_interval,
            self.stop_event,
            self.set_status,
        )
        self.worker.start()

    def stop_run(self, *a):
        self.stop_event.set()
        self.set_status("正在停止...")


class AutoTapApp(App):
    def build(self):
        self.title = "图片点击助手"
        return MainUI()


if __name__ == "__main__":
    AutoTapApp().run()