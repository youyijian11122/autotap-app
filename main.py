import os
import json
import time
import threading

from kivy.core.text import LabelBase
from kivy.resources import resource_find


# ---------- 先注册中文字体，再创建界面 ----------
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
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

# ---------- 常量 ----------
GRID_W = 240
DEFAULT_THRESHOLD = 0.78

# ---------- 安卓桥 ----------
IS_ANDROID = False
try:
    from jnius import autoclass
    IS_ANDROID = True
except Exception:
    pass


class AndroidBridge:
    _activity_bound = False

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


# ---------- 模板读取：Kivy CoreImage -> 灰度网格 ----------
def load_template_gray(path, ratio):
    if not path or not os.path.exists(path):
        raise FileNotFoundError(f"模板不存在：{path}")

    img = CoreImage(path) if False else None  # placeholder, 下面真正导入
    from kivy.core.image import Image as CoreImage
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


# ---------- 纯 Python 模板匹配 ----------
def match_template(screen_bytes, sw, sh, tpl_bytes, tw, th, threshold):
    if tw > sw or th > sh or tw <= 0 or th <= 0:
        return None

    tpl = list(tpl_bytes)
    n = tw * th
    max_allowed = int((1.0 - threshold) * 255.0)
    if max_allowed < 1:
        max_allowed = 1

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

    cx0 = best_x
    cy0 = best_y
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
    cx_grid = best_x + tw / 2.0
    cy_grid = best_y + th / 2.0
    return cx_grid, cy_grid, score


# ---------- 流程线程 ----------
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

                for i, step in enumerate(self.steps):
                    if self.stop_event.is_set():
                        break

                    self.emit(f"步骤 {i + 1}/{len(self.steps)}: {step.get('type')}")
                    ok = self.exec_step(step, shot_path)

                    if not ok:
                        if not step.get("optional", False):
                            self.emit(f"步骤 {i + 1} 失败/超时，中止")
                            return
                        self.emit(f"步骤 {i + 1} 可选跳过")

                    interval = step.get("interval")
                    if interval in (None, ""):
                        interval = self.default_interval
                    try:
                        interval = float(interval)
                    except Exception:
                        interval = self.default_interval

                    if interval > 0:
                        if self.stop_event.wait(interval):
                            break

                self.stop_event.wait(0.05)

        except Exception as e:
            self.emit(f"运行错误：{type(e).__name__}: {e}")
        finally:
            self.emit("已停止")

    def exec_step(self, step, shot_path):
        t = step.get("type")

        if t == "wait":
            end = time.time() + float(step.get("seconds", 1.0))
            while time.time() < end:
                if self.stop_event.is_set():
                    return False
                time.sleep(0.05)
            return True

        if t == "coord":
            x, y = step.get("pos", [0, 0])
            self.emit(f"点击坐标 ({x},{y})")
            return AndroidBridge.click(x, y)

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
                self.emit(f"模板错误：{e}")
                return False

            start = time.time()
            while not self.stop_event.is_set():
                if not AndroidBridge.capture_gray(shot_path):
                    self.emit("截屏失败：请先点“授权截屏”")
                    return False

                with open(shot_path, "rb") as f:
                    screen_bytes = f.read()

                sw = GRID_W
                sh = len(screen_bytes) // sw
                if sh <= 0:
                    self.emit("截图尺寸异常")
                    return False

                found = match_template(screen_bytes, sw, sh, tpl_bytes, tw, th, threshold)
                if found:
                    cx_g, cy_g, score = found
                    cx_px = int(cx_g * ratio)
                    cy_px = int(cy_g * ratio)
                    tx = cx_px + int(dx)
                    ty = cy_px + int(dy)
                    self.emit(f"找到图 score={score:.2f}，点击({tx},{ty})")
                    return AndroidBridge.click(tx, ty)

                if timeout <= 0 or time.time() - start >= timeout:
                    self.emit("找图超时")
                    return bool(step.get("optional", False))

                self.stop_event.wait(0.2)

            return False

        self.emit(f"未知步骤：{t}")
        return False


# ---------- 主界面 ----------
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
    kw = {
        "text": text,
        "on_release": on_release,
        "font_size": sp(13),
    }
    if width is not None:
        kw["size_hint_x"] = None
        kw["width"] = width
    return Button(**kw)


class MainUI(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(6), **kwargs)

        self.steps = []
        self.stop_event = threading.Event()
        self.worker = None

        # 行0：授权截屏
        row0 = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
        row0.add_widget(mk_button("授权截屏", lambda *a: AndroidBridge.request_capture(), width=dp(90)))
        row0.add_widget(Label(
            text="并到系统设置→无障碍 开启本应用服务",
            font_size=sp(12),
            halign="left",
            valign="middle",
        ))
        self.add_widget(row0)

        # 行1：模板 + 阈值
        row1 = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
        self.tpl_input = mk_input("/sdcard/Download/target.png", size_hint_x=3)
        self.threshold_input = mk_input("0.78", size_hint_x=1)
        row1.add_widget(mk_label("模板:", dp(44)))
        row1.add_widget(self.tpl_input)
        row1.add_widget(mk_label("阈值:", dp(44)))
        row1.add_widget(self.threshold_input)
        self.add_widget(row1)

        # 行2：dx/dy/间隔 + 加找图
        row2 = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
        self.dx_input = mk_input("0", size_hint_x=1)
        self.dy_input = mk_input("0", size_hint_x=1)
        self.interval_input = mk_input("", size_hint_x=1)
        row2.add_widget(mk_label("dx:", dp(32)))
        row2.add_widget(self.dx_input)
        row2.add_widget(mk_label("dy:", dp(32)))
        row2.add_widget(self.dy_input)
        row2.add_widget(mk_label("步隔:", dp(44)))
        row2.add_widget(self.interval_input)
        row2.add_widget(mk_button("加找图点击", self.add_image_step, width=dp(96)))
        self.add_widget(row2)

        # 行3：坐标点击 + 等待
        row3 = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
        self.x_input = mk_input("400", size_hint_x=1)
        self.y_input = mk_input("300", size_hint_x=1)
        row3.add_widget(mk_label("X:", dp(26)))
        row3.add_widget(self.x_input)
        row3.add_widget(mk_label("Y:", dp(26)))
        row3.add_widget(self.y_input)
        row3.add_widget(mk_button("加坐标点击", self.add_coord_step, width=dp(90)))
        row3.add_widget(mk_button("加等待1秒", self.add_wait_step, width=dp(82)))
        self.add_widget(row3)

        # 步骤显示
        scroll = ScrollView(size_hint=(1, 1))
        self.step_label = Label(
            text="暂无步骤",
            size_hint_y=None,
            halign="left",
            valign="top",
            font_size=sp(13),
            padding=(dp(4), dp(4)),
        )
        self.step_label.bind(
            texture_size=lambda inst, val: setattr(inst, "height", val[1])
        )
        scroll.add_widget(self.step_label)
        self.add_widget(scroll)

        # 底部控制
        row4 = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
        self.loop_input = mk_input("1", size_hint_x=1)
        self.default_interval_input = mk_input("0.2", size_hint_x=1)
        row4.add_widget(mk_label("循环(0无限):", dp(86)))
        row4.add_widget(self.loop_input)
        row4.add_widget(mk_label("默认间隔:", dp(66)))
        row4.add_widget(self.default_interval_input)
        row4.add_widget(mk_button("开始", self.start_run, width=dp(56)))
        row4.add_widget(mk_button("停止", self.stop_run, width=dp(56)))
        row4.add_widget(mk_button("清空", self.clear_steps, width=dp(56)))
        self.add_widget(row4)

        self.status = Label(text="就绪", size_hint_y=None, height=dp(28), font_size=sp(13))
        self.add_widget(self.status)

    def refresh_steps(self):
        if not self.steps:
            self.step_label.text = "暂无步骤"
            return
        lines = [f"{i}. {json.dumps(s, ensure_ascii=False)}" for i, s in enumerate(self.steps, 1)]
        self.step_label.text = "\n".join(lines)

    def add_image_step(self, *a):
        try:
            interval_text = self.interval_input.text.strip()
            interval = float(interval_text) if interval_text else None

            step = {
                "type": "image",
                "template": self.tpl_input.text.strip(),
                "threshold": float(self.threshold_input.text or DEFAULT_THRESHOLD),
                "timeout": 5.0,
                "offset": [
                    int(float(self.dx_input.text or 0)),
                    int(float(self.dy_input.text or 0)),
                ],
                "optional": True,
            }
            if interval is not None:
                step["interval"] = interval

            if not step["template"]:
                raise ValueError("模板路径不能为空")

            self.steps.append(step)
            self.refresh_steps()
        except Exception as e:
            self.set_status(f"添加失败：{e}")

    def add_coord_step(self, *a):
        try:
            step = {
                "type": "coord",
                "pos": [int(float(self.x_input.text)), int(float(self.y_input.text))],
            }
            self.steps.append(step)
            self.refresh_steps()
        except Exception as e:
            self.set_status(f"添加失败：{e}")

    def add_wait_step(self, *a):
        self.steps.append({"type": "wait", "seconds": 1.0})
        self.refresh_steps()

    def clear_steps(self, *a):
        self.steps.clear()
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