import os
import json
import time
import threading

import cv2
import numpy as np
from kivy.app import App
from kivy.clock import Clock
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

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
        """通过无障碍服务单击屏幕坐标"""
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
        """只绑定一次截屏授权回调，避免重复点授权时叠加"""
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
        """弹出系统截屏授权"""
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
    def capture(path):
        """截当前屏幕保存为 png，成功返回 True"""
        if not IS_ANDROID:
            return False
        try:
            helper = autoclass("org.autotap.ScreenCaptureHelper")
            return bool(helper.captureToFile(path))
        except Exception as e:
            print("capture 失败:", e)
            return False


# ---------- 图片匹配 ----------
def load_template(path):
    if not path or not os.path.exists(path):
        raise FileNotFoundError(f"模板不存在：{path}")
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError(f"图片无法读取：{path}")
    return img


def find_template_center(gray, template, threshold):
    gh, gw = gray.shape[:2]
    th, tw = template.shape[:2]
    if th > gh or tw > gw:
        return None
    res = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    if max_val < threshold:
        return None
    return max_loc[0] + tw // 2, max_loc[1] + th // 2, float(max_val)


# ---------- 流程执行线程 ----------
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
        shot_path = os.path.join(app.user_data_dir, "screen.png")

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
                        self.emit(f"步骤 {i + 1} 超时但可选，跳过")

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
            threshold = float(step.get("threshold", 0.8))
            timeout = float(step.get("timeout", 5.0))
            dx, dy = step.get("offset", [0, 0])

            try:
                tpl = load_template(path)
            except Exception as e:
                self.emit(f"模板错误：{e}")
                return False

            start = time.time()
            while not self.stop_event.is_set():
                if not AndroidBridge.capture(shot_path):
                    self.emit("截屏失败：请先点“授权截屏”")
                    return False

                data = np.fromfile(shot_path, dtype=np.uint8)
                gray = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
                if gray is None:
                    self.emit("截图读不出来")
                    return False

                found = find_template_center(gray, tpl, threshold)
                if found:
                    cx, cy, score = found
                    tx, ty = cx + int(dx), cy + int(dy)
                    self.emit(f"找到图 score={score:.2f}，点击({tx},{ty})")
                    return AndroidBridge.click(tx, ty)

                if timeout <= 0 or time.time() - start >= timeout:
                    self.emit("找图超时")
                    return bool(step.get("optional", False))

                self.stop_event.wait(0.15)

            return False

        self.emit(f"未知步骤类型：{t}")
        return False


# ---------- 主界面 ----------
class MainUI(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=8, spacing=6, **kwargs)

        self.steps = []
        self.stop_event = threading.Event()
        self.worker = None

        # 权限按钮
        row0 = BoxLayout(size_hint_y=None, height=44, spacing=6)
        row0.add_widget(Button(
            text="授权截屏",
            on_release=lambda *a: AndroidBridge.request_capture()
        ))
        row0.add_widget(Label(
            text="并到系统设置→无障碍 开启本应用服务"
        ))
        self.add_widget(row0)

        # 添加找图步骤：模板路径 + 阈值
        row1 = BoxLayout(size_hint_y=None, height=44, spacing=4)
        self.tpl_input = TextInput(
            text="/sdcard/Download/target.png",
            multiline=False,
            size_hint_x=3
        )
        self.threshold_input = TextInput(
            text="0.8",
            multiline=False,
            size_hint_x=1
        )
        row1.add_widget(Label(text="模板:"))
        row1.add_widget(self.tpl_input)
        row1.add_widget(Label(text="阈值:"))
        row1.add_widget(self.threshold_input)
        self.add_widget(row1)

        # 偏移 + 步间隔 + 加找图
        row2 = BoxLayout(size_hint_y=None, height=44, spacing=4)
        self.dx_input = TextInput(text="0", multiline=False)
        self.dy_input = TextInput(text="0", multiline=False)
        self.interval_input = TextInput(text="", multiline=False)
        row2.add_widget(Label(text="dx:"))
        row2.add_widget(self.dx_input)
        row2.add_widget(Label(text="dy:"))
        row2.add_widget(self.dy_input)
        row2.add_widget(Label(text="步间隔:"))
        row2.add_widget(self.interval_input)
        row2.add_widget(Button(text="加找图点击", on_release=self.add_image_step))
        self.add_widget(row2)

        # 坐标点击 + 等待
        row3 = BoxLayout(size_hint_y=None, height=44, spacing=4)
        self.x_input = TextInput(text="400", multiline=False)
        self.y_input = TextInput(text="300", multiline=False)
        row3.add_widget(Label(text="X:"))
        row3.add_widget(self.x_input)
        row3.add_widget(Label(text="Y:"))
        row3.add_widget(self.y_input)
        row3.add_widget(Button(text="加坐标点击", on_release=self.add_coord_step))
        row3.add_widget(Button(text="加等待1秒", on_release=self.add_wait_step))
        self.add_widget(row3)

        # 步骤显示
        scroll = ScrollView()
        self.step_label = Label(
            text="暂无步骤",
            size_hint_y=None,
            halign="left",
            valign="top"
        )
        self.step_label.bind(
            texture_size=lambda inst, val: setattr(inst, "height", val[1])
        )
        scroll.add_widget(self.step_label)
        self.add_widget(scroll)

        # 控制区
        row4 = BoxLayout(size_hint_y=None, height=44, spacing=4)
        self.loop_input = TextInput(text="1", multiline=False, size_hint_x=1)
        self.default_interval_input = TextInput(text="0.2", multiline=False, size_hint_x=1)

        row4.add_widget(Label(text="循环(0无限):"))
        row4.add_widget(self.loop_input)
        row4.add_widget(Label(text="默认间隔:"))
        row4.add_widget(self.default_interval_input)
        row4.add_widget(Button(text="开始", on_release=self.start_run))
        row4.add_widget(Button(text="停止", on_release=self.stop_run))
        row4.add_widget(Button(text="清空", on_release=self.clear_steps))
        self.add_widget(row4)

        self.status = Label(text="就绪", size_hint_y=None, height=30)
        self.add_widget(self.status)

    def refresh_steps(self):
        if not self.steps:
            self.step_label.text = "暂无步骤"
            return
        lines = []
        for i, s in enumerate(self.steps, 1):
            lines.append(f"{i}. {json.dumps(s, ensure_ascii=False)}")
        self.step_label.text = "\n".join(lines)

    def add_image_step(self, *a):
        try:
            interval_text = self.interval_input.text.strip()
            interval = float(interval_text) if interval_text else None

            step = {
                "type": "image",
                "template": self.tpl_input.text.strip(),
                "threshold": float(self.threshold_input.text or 0.8),
                "timeout": 5.0,
                "offset": [
                    int(float(self.dx_input.text or 0)),
                    int(float(self.dy_input.text or 0))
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
                "pos": [
                    int(float(self.x_input.text)),
                    int(float(self.y_input.text))
                ],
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
            self.set_status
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