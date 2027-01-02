import os
import json
import time
import threading
import uuid

from kivy.core.image import Image as CoreImage

GRID_W = 240
DEFAULT_THRESHOLD = 0.78


# ================= 数据结构 =================

def new_id(prefix="n"):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def default_node(action="click"):
    node = {
        "id": new_id(),
        "name": "",
        "action": action,           # click / long / swipe
        "image": "",                # 模板路径，空 = 无图用绝对坐标
        "threshold": DEFAULT_THRESHOLD,
        "timeout": 5.0,
        "coord": [400, 300],        # 无图：起点/点击绝对坐标
        "offset": [0, 0],           # 有图：相对图片中心偏移
        "hold_ms": 60 if action == "click" else 800,
        "press_ms": 100,            # 滑动：按下停留
        "swipe_ms": 400,            # 滑动：过程时间
        "release_ms": 100,          # 滑动：终点停留
        "end_coord": None,          # 滑动无图终点坐标
        "end_offset": [0, -300],    # 滑动有图终点相对图片中心偏移
        "optional": False,          # 没找到图是否跳过
        "wait_before_ms": 0,        # 节点前置等待
        "wait_after_ms": 0,         # 节点后置等待
        "sub_flow": [],             # 子流程节点列表
    }
    return node


def default_edge(from_id, to_id, wait_ms=0):
    return {
        "id": new_id("e"),
        "from": from_id,
        "to": to_id,
        "wait_ms": wait_ms,
        "condition": None,
        # condition 例：
        # {
        #   "type": "has_image",
        #   "image": "/path/a.png",
        #   "threshold": 0.78,
        #   "timeout": 3.0,
        #   "true_to": "n_xxx",
        #   "false_to": "n_yyy"
        # }
    }


def default_flow():
    return {
        "version": 1,
        "title": "主流程",
        "start_id": None,
        "nodes": [],
        "edges": [],
        "merge_nodes": [],  # 二合一节点可单独标记
    }


def find_node(flow, node_id):
    for n in flow.get("nodes", []):
        if n.get("id") == node_id:
            return n
    return None


def find_node_by_any_id(flow, node_id):
    n = find_node(flow, node_id)
    if n:
        return n
    for node in flow.get("nodes", []):
        for sub in node.get("sub_flow", []):
            found = find_node({"nodes": sub}, node_id)
            if found:
                return found
    return None


def next_edges(flow, from_id):
    return [e for e in flow.get("edges", []) if e.get("from") == from_id]


def save_flow(flow, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(flow, f, ensure_ascii=False, indent=2)


def load_flow(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or "nodes" not in data:
        raise ValueError("流程文件格式不正确")
    return data


# ================= 图片匹配工具 =================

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


def match_template(screen_bytes, sw, sh, tpl_bytes, tw, th, threshold, abort_cb=None):
    if tw > sw or th > sh or tw <= 0 or th <= 0:
        return None

    tpl = list(tpl_bytes)
    n = tw * th
    max_allowed = max(1, int((1.0 - threshold) * 255.0))
    step = 2 if (sw > 180 or sh > 320) else 1

    best_sad = 10 ** 9
    best_x = best_y = 0

    for y in range(0, sh - th + 1, step):
        if abort_cb and abort_cb():
            return None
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


# ================= 执行器 =================

class FlowRunner(threading.Thread):
    """
    bridge 需要提供：
      screen_width() -> int
      capture_gray(path) -> bool
      tap(x, y, duration_ms) -> bool
      swipe(x1, y1, x2, y2, press_ms, swipe_ms, release_ms) -> bool
      overlay_update_status(text)
      overlay_stop_requested() -> bool
      overlay_consume_start() -> bool
      overlay_clear_stop()
      overlay_set_running(bool)
    """

    def __init__(self, flow, bridge, shot_path, loops=0,
                 default_interval_ms=200, stop_event=None, status_cb=None):
        super().__init__(daemon=True)
        self.flow = flow
        self.bridge = bridge
        self.shot_path = shot_path
        self.loops = int(loops or 0)
        self.default_interval_ms = float(default_interval_ms or 0)
        self.stop_event = stop_event or threading.Event()
        self.status_cb = status_cb
        self.paused_for_overlay = False

    def emit(self, msg):
        if self.status_cb:
            self.status_cb(msg)
        try:
            self.bridge.overlay_update_status(msg)
        except Exception:
            pass

    def abort_now(self):
        if self.stop_event.is_set():
            return True
        try:
            if self.bridge.overlay_stop_requested():
                return True
        except Exception:
            pass
        return False

    def sleep_ms(self, ms):
        end = time.time() + max(0.0, float(ms) / 1000.0)
        while time.time() < end:
            if self.abort_now():
                return False
            time.sleep(0.05)
        return not self.abort_now()

    def run(self):
        try:
            try:
                self.bridge.overlay_set_running(True)
            except Exception:
                pass

            round_idx = 0
            while not self.stop_event.is_set():
                if self._handle_pause_if_needed():
                    break

                round_idx += 1
                if self.loops != 0 and round_idx > self.loops:
                    break

                self.emit(f"第 {round_idx} 轮")
                ok = self.run_flow_graph(self.flow, "主")
                if self.abort_now():
                    continue
                if not ok:
                    self.emit("流程中止")
                    if self.loops != 0:
                        break

                if not self.sleep_ms(self.default_interval_ms):
                    continue
        except Exception as e:
            self.emit(f"运行错误：{type(e).__name__}: {e}")
        finally:
            try:
                self.bridge.overlay_set_running(False)
            except Exception:
                pass
            self.emit("已停止")

    def _handle_pause_if_needed(self):
        """跨应用悬浮窗暂停后等待“开始”"""
        while self.stop_event.is_set() is False:
            try:
                if not self.bridge.overlay_stop_requested():
                    return False
                self.paused_for_overlay = True
                self.emit("已暂停（悬浮窗点开始恢复）")
                try:
                    self.bridge.overlay_clear_stop()
                except Exception:
                    pass
                while not self.stop_event.is_set():
                    if self.bridge.overlay_consume_start():
                        self.paused_for_overlay = False
                        self.emit("继续运行")
                        return False
                    time.sleep(0.2)
                return True
            except Exception:
                return False
        return True

    def run_flow_graph(self, flow, prefix="主"):
        nodes = flow.get("nodes", [])
        if not nodes:
            return True

        start_id = flow.get("start_id") or nodes[0]["id"]
        current_id = start_id
        visited_steps = 0
        max_steps = 500

        while current_id and visited_steps < max_steps:
            if self.abort_now():
                return False
            visited_steps += 1

            node = find_node(flow, current_id)
            if not node:
                self.emit(f"{prefix}: 找不到节点 {current_id}")
                return False

            ok = self.execute_node(node, prefix)
            if not ok:
                if node.get("optional", False):
                    self.emit(f"{prefix}: 节点可选，跳过")
                else:
                    return False

            # 条件分支优先
            edge = self.pick_next_edge(flow, node)
            if edge is None:
                break

            wait_ms = edge.get("wait_ms", 0) or 0
            if not self.sleep_ms(wait_ms):
                return False

            current_id = edge.get("_resolved_to")

        return True

    def pick_next_edge(self, flow, node):
        edges = next_edges(flow, node["id"])
        if not edges:
            return None

        for e in edges:
            cond = e.get("condition")
            if not cond:
                e["_resolved_to"] = e.get("to")
                return e

            if cond.get("type") == "has_image":
                img = cond.get("image", "")
                thr = float(cond.get("threshold", DEFAULT_THRESHOLD))
                timeout = float(cond.get("timeout", 3.0))
                found = self.wait_for_image(img, thr, timeout)
                target = cond.get("true_to") if found else cond.get("false_to")
                if not target:
                    target = e.get("to")
                e["_resolved_to"] = target
                return e

        e = edges[0]
        e["_resolved_to"] = e.get("to")
        return e

    def execute_node(self, node, prefix=""):
        wait_before = node.get("wait_before_ms", 0) or 0
        if wait_before > 0 and not self.sleep_ms(wait_before):
            return False

        action = node.get("action", "click")
        image = (node.get("image") or "").strip()
        self.emit(f"{prefix}: {action} {os.path.basename(image) if image else node.get('coord')}")

        found_center = None
        if image:
            thr = float(node.get("threshold", DEFAULT_THRESHOLD))
            timeout = float(node.get("timeout", 5.0))
            found_center = self.wait_for_image(image, thr, timeout)
            if self.abort_now():
                return False
            if not found_center:
                return False

        if action in ("click", "long"):
            x, y = self.resolve_point(node, found_center, is_end=False)
            hold_ms = int(node.get("hold_ms", 60 if action == "click" else 800))
            if hold_ms < 20:
                hold_ms = 20
            self.bridge.tap(x, y, hold_ms)

        elif action == "swipe":
            x1, y1 = self.resolve_point(node, found_center, is_end=False)
            x2, y2 = self.resolve_point(node, found_center, is_end=True)
            press_ms = int(node.get("press_ms", 100))
            swipe_ms = int(node.get("swipe_ms", 400))
            release_ms = int(node.get("release_ms", 100))
            self.bridge.swipe(x1, y1, x2, y2, press_ms, swipe_ms, release_ms)

        # 子流程
        sub_nodes = node.get("sub_flow") or []
        if sub_nodes:
            sub_flow = {"nodes": sub_nodes, "edges": node.get("sub_edges", []), "start_id": sub_nodes[0]["id"]}
            self.emit(f"{prefix}: 进入子流程({len(sub_nodes)}步)")
            if not self.run_flow_graph(sub_flow, prefix + "-子"):
                return False

        wait_after = node.get("wait_after_ms", 0) or 0
        if wait_after > 0 and not self.sleep_ms(wait_after):
            return False

        return True

    def resolve_point(self, node, found_center, is_end=False):
        image = (node.get("image") or "").strip()
        if image and found_center:
            cx, cy = found_center
            if is_end:
                off = node.get("end_offset") or [0, -300]
            else:
                off = node.get("offset") or [0, 0]
            return int(cx + float(off[0])), int(cy + float(off[1]))

        if is_end:
            ec = node.get("end_coord")
            if ec:
                return int(ec[0]), int(ec[1])
            c = node.get("coord") or [400, 300]
            return int(c[0]), int(c[1])

        c = node.get("coord") or [400, 300]
        return int(c[0]), int(c[1])

    def wait_for_image(self, image_path, threshold, timeout):
        sw_px = self.bridge.screen_width()
        ratio = sw_px / float(GRID_W)

        try:
            tpl_bytes, tw, th = load_template_gray(image_path, ratio)
        except Exception as e:
            self.emit(f"模板错误：{e}")
            return None

        start = time.time()
        while not self.abort_now():
            if not self.bridge.capture_gray(self.shot_path):
                self.emit("截屏失败：请先授权截屏")
                return None

            with open(self.shot_path, "rb") as f:
                screen_bytes = f.read()

            sw = GRID_W
            sh = len(screen_bytes) // sw
            if sh <= 0:
                return None

            found = match_template(
                screen_bytes, sw, sh, tpl_bytes, tw, th, threshold,
                abort_cb=self.abort_now
            )
            if self.abort_now():
                return None
            if found:
                cx_g, cy_g, score = found
                return int(cx_g * ratio), int(cy_g * ratio)

            if timeout <= 0 or time.time() - start >= timeout:
                return None

            time.sleep(0.2)
        return None