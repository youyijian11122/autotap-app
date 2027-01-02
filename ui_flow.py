import os
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput

import flow_engine as fe


def _inp(text="", w=1):
    return TextInput(
        text=str(text),
        multiline=False,
        size_hint_x=w,
        font_size=sp(13),
        padding=(dp(4), dp(8), dp(4), dp(4)),
    )


def _btn(text, cb=None, w=None, fs=11):
    kw = {"text": text, "on_release": cb, "font_size": sp(fs)}
    if w is not None:
        kw["size_hint_x"] = None
        kw["width"] = dp(w)
    return Button(**kw)


def _lbl(text, w=None, fs=12):
    kw = {"text": text, "font_size": sp(fs), "halign": "left", "valign": "middle"}
    if w is not None:
        kw["size_hint_x"] = None
        kw["width"] = dp(w)
    return Label(**kw)


def _f(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return default


def _i(v, default=0):
    try:
        return int(float(v))
    except Exception:
        return default


def node_summary(node, idx=None):
    a = node.get("action", "click")
    amap = {"click": "点击", "long": "长按", "swipe": "滑动"}
    img = (node.get("image") or "").strip()
    if img:
        pos = f"图:{os.path.basename(img)}"
    else:
        c = node.get("coord") or [0, 0]
        pos = f"坐标({c[0]},{c[1]})"
    sub = len(node.get("sub_flow") or [])
    sub_txt = f" 子{sub}" if sub else ""
    prefix = f"[{idx}] " if idx is not None else ""
    return f"{prefix}{amap.get(a, a)} {pos}{sub_txt}"


def edge_summary(edge, flow):
    w = edge.get("wait_ms", 0)
    cond = edge.get("condition")
    if cond and cond.get("type") == "has_image":
        img = os.path.basename(cond.get("image", ""))
        return f"等待{w}ms | 判断图:{img} (是/否分流)"
    to_id = edge.get("to")
    node = fe.find_node(flow, to_id)
    to_name = "结束"
    if node:
        to_name = node_summary(node)
    return f"等待{w}ms → {to_name}"


# ================= 节点编辑弹窗 =================

class NodeEditPopup(Popup):
    def __init__(self, node, bridge, on_save, on_edit_sub=None, on_delete=None, **kwargs):
        super().__init__(
            title="编辑步骤节点",
            size_hint=(0.95, 0.94),
            **kwargs
        )
        self.node = node
        self.bridge = bridge
        self.on_save = on_save
        self.on_edit_sub = on_edit_sub
        self.on_delete = on_delete

        self.vars = {}
        self.bool_vars = {}

        root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(4))

        scroll = ScrollView(size_hint=(1, 1))
        form = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4), padding=dp(4))
        form.bind(minimum_height=form.setter("height"))
        scroll.add_widget(form)
        root.add_widget(scroll)

        self.form = form
        self._build_form()

        btns = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        if on_edit_sub:
            btns.add_widget(_btn("子流程", self._go_sub, fs=12))
        if on_delete:
            btns.add_widget(_btn("删除", self._do_delete, fs=12))
        btns.add_widget(_btn("取消", lambda *a: self.dismiss(), fs=12))
        btns.add_widget(_btn("保存", self._save, fs=12))
        root.add_widget(btns)

        self.content = root

    def _build_form(self):
        self.form.clear_widgets()
        self.vars.clear()
        self.bool_vars.clear()

        n = self.node
        action = n.get("action", "click")
        image = n.get("image", "")

        # 1. 动作三选一
        row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        row.add_widget(_lbl("动作:", 50))
        self.action_sp = Spinner(
            text={"click": "点击", "long": "长按", "swipe": "滑动"}.get(action, "点击"),
            values=("点击", "长按", "滑动"),
            font_size=sp(12),
        )
        self.action_sp.bind(text=self._on_action_change)
        row.add_widget(self.action_sp)
        row.add_widget(_lbl("名称:", 44))
        self.name_inp = _inp(n.get("name", ""))
        row.add_widget(self.name_inp)
        self.form.add_widget(row)

        # 2. 图片区
        row_img = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        self.img_lbl = _lbl(os.path.basename(image) if image else "无图片(用绝对坐标)", fs=11)
        row_img.add_widget(self.img_lbl)
        row_img.add_widget(_btn("导入图片", self._pick_image, w=70))
        row_img.add_widget(_btn("× 清除", self._clear_image, w=52))
        self.form.add_widget(row_img)

        # 3. 坐标/相对坐标区
        has_img = bool(image)

        if has_img:
            row_t = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
            row_t.add_widget(_lbl("阈值:", 38))
            self.vars["threshold"] = _inp(n.get("threshold", fe.DEFAULT_THRESHOLD))
            row_t.add_widget(self.vars["threshold"])
            row_t.add_widget(_lbl("超时s:", 46))
            self.vars["timeout"] = _inp(n.get("timeout", 5.0))
            row_t.add_widget(self.vars["timeout"])
            self.form.add_widget(row_t)

            off = n.get("offset") or [0, 0]
            row_off = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
            row_off.add_widget(_lbl("相对dx:", 54))
            self.vars["dx"] = _inp(off[0])
            row_off.add_widget(self.vars["dx"])
            row_off.add_widget(_lbl("dy:", 26))
            self.vars["dy"] = _inp(off[1])
            row_off.add_widget(self.vars["dy"])
            self.form.add_widget(row_off)

            if action == "swipe":
                eoff = n.get("end_offset") or [0, -300]
                row_eoff = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
                row_eoff.add_widget(_lbl("终点dx:", 60))
                self.vars["edx"] = _inp(eoff[0])
                row_eoff.add_widget(self.vars["edx"])
                row_eoff.add_widget(_lbl("dy:", 26))
                self.vars["edy"] = _inp(eoff[1])
                row_eoff.add_widget(self.vars["edy"])
                self.form.add_widget(row_eoff)

        else:
            c = n.get("coord") or [400, 300]
            row_c = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
            row_c.add_widget(_lbl("X:", 22))
            self.vars["x"] = _inp(c[0])
            row_c.add_widget(self.vars["x"])
            row_c.add_widget(_lbl("Y:", 22))
            self.vars["y"] = _inp(c[1])
            row_c.add_widget(self.vars["y"])
            self.form.add_widget(row_c)

            if action == "swipe":
                ec = n.get("end_coord") or [c[0], max(0, c[1] - 300)]
                row_ec = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
                row_ec.add_widget(_lbl("终点X:", 46))
                self.vars["ex"] = _inp(ec[0])
                row_ec.add_widget(self.vars["ex"])
                row_ec.add_widget(_lbl("Y:", 22))
                self.vars["ey"] = _inp(ec[1])
                row_ec.add_widget(self.vars["ey"])
                self.form.add_widget(row_ec)

        # 4. 时间参数
        if action in ("click", "long"):
            row_time = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
            row_time.add_widget(_lbl("按住ms:", 62))
            self.vars["hold_ms"] = _inp(n.get("hold_ms", 60 if action == "click" else 800))
            row_time.add_widget(self.vars["hold_ms"])
            self.form.add_widget(row_time)
        else:
            p = n.get("press_ms", 100)
            s = n.get("swipe_ms", 400)
            r = n.get("release_ms", 100)
            row_sw = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
            row_sw.add_widget(_lbl("按下ms:", 58))
            self.vars["press_ms"] = _inp(p)
            row_sw.add_widget(self.vars["press_ms"])
            row_sw.add_widget(_lbl("滑动ms:", 58))
            self.vars["swipe_ms"] = _inp(s)
            row_sw.add_widget(self.vars["swipe_ms"])
            row_sw.add_widget(_lbl("终点停ms:", 64))
            self.vars["release_ms"] = _inp(r)
            row_sw.add_widget(self.vars["release_ms"])
            self.form.add_widget(row_sw)

        # 5. 等待与可选
        row_w = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        row_w.add_widget(_lbl("前等ms:", 58))
        self.vars["wait_before_ms"] = _inp(n.get("wait_before_ms", 0))
        row_w.add_widget(self.vars["wait_before_ms"])
        row_w.add_widget(_lbl("后等ms:", 58))
        self.vars["wait_after_ms"] = _inp(n.get("wait_after_ms", 0))
        row_w.add_widget(self.vars["wait_after_ms"])
        self.form.add_widget(row_w)

        row_opt = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        row_opt.add_widget(_lbl("没图也跳过:", 86))
        cb = CheckBox(active=bool(n.get("optional", False)), size_hint_x=None, width=dp(32))
        self.bool_vars["optional"] = cb
        row_opt.add_widget(cb)
        self.form.add_widget(row_opt)

    def _on_action_change(self, spinner, text):
        # 先保留已填字段，再重建时应用切换
        self._capture_to_node()
        self.node["action"] = {
            "点击": "click", "长按": "long", "滑动": "swipe"
        }.get(text, "click")
        self._build_form()

    def _capture_to_node(self):
        n = self.node
        n["name"] = self.name_inp.text.strip() if hasattr(self, "name_inp") else ""
        sp_txt = self.action_sp.text if hasattr(self, "action_sp") else "点击"
        n["action"] = {"点击": "click", "长按": "long", "滑动": "swipe"}.get(sp_txt, "click")

        g = lambda k: self.vars[k].text.strip() if k in self.vars else ""

        if (n.get("image") or "").strip():
            if "threshold" in self.vars:
                n["threshold"] = _f(g("threshold"), fe.DEFAULT_THRESHOLD)
            if "timeout" in self.vars:
                n["timeout"] = _f(g("timeout"), 5.0)
            if "dx" in self.vars:
                n["offset"] = [_i(g("dx"), 0), _i(g("dy"), 0)]
            if "edx" in self.vars:
                n["end_offset"] = [_i(g("edx"), 0), _i(g("edy"), -300)]
        else:
            if "x" in self.vars:
                n["coord"] = [_i(g("x"), 400), _i(g("y"), 300)]
            if "ex" in self.vars:
                n["end_coord"] = [_i(g("ex"), 400), _i(g("ey"), 100)]

        if n["action"] in ("click", "long"):
            if "hold_ms" in self.vars:
                n["hold_ms"] = _i(g("hold_ms"), 60)
        else:
            if "press_ms" in self.vars:
                n["press_ms"] = _i(g("press_ms"), 100)
                n["swipe_ms"] = _i(g("swipe_ms"), 400)
                n["release_ms"] = _i(g("release_ms"), 100)

        if "wait_before_ms" in self.vars:
            n["wait_before_ms"] = _i(g("wait_before_ms"), 0)
            n["wait_after_ms"] = _i(g("wait_after_ms"), 0)
        if "optional" in self.bool_vars:
            n["optional"] = bool(self.bool_vars["optional"].active)

    def _pick_image(self, *a):
        self._capture_to_node()
        self.img_lbl.text = "正在选图..."

        def cb(path):
            if not path:
                self.img_lbl.text = "未选择图片"
                return
            self.node["image"] = path
            self._build_form()
            self.img_lbl.text = os.path.basename(path)

        self.bridge.pick_image_async(cb)

    def _clear_image(self, *a):
        self._capture_to_node()
        self.node["image"] = ""
        self._build_form()

    def _go_sub(self, *a):
        self._capture_to_node()
        self.dismiss()
        if self.on_edit_sub:
            self.on_edit_sub(self.node)

    def _do_delete(self, *a):
        self.dismiss()
        if self.on_delete:
            self.on_delete(self.node)

    def _save(self, *a):
        self._capture_to_node()
        if self.on_save:
            self.on_save(self.node)
        self.dismiss()


# ================= 箭头编辑弹窗 =================

class EdgeEditPopup(Popup):
    def __init__(self, flow, edge, on_save, on_delete=None, **kwargs):
        super().__init__(title="编辑箭头 / 分支", size_hint=(0.95, 0.9), **kwargs)
        self.flow = flow
        self.edge = edge
        self.on_save = on_save
        self.on_delete = on_delete

        nodes = flow.get("nodes", [])
        self.node_options = []
        self.node_map = {}
        for i, n in enumerate(nodes, 1):
            key = f"{i}. {node_summary(n)}"
            self.node_options.append(key)
            self.node_map[key] = n["id"]

        root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(4))
        form = BoxLayout(orientation="vertical", spacing=dp(5))

        # 等待时间
        row1 = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        row1.add_widget(_lbl("箭头等待ms:", 86))
        self.wait_inp = _inp(edge.get("wait_ms", 0))
        row1.add_widget(self.wait_inp)
        form.add_widget(row1)

        # 目标节点（用于普通连接 / 二合一）
        row2 = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        row2.add_widget(_lbl("指向节点:", 66))
        cur_to = edge.get("to")
        cur_to_txt = ""
        for k, nid in self.node_map.items():
            if nid == cur_to:
                cur_to_txt = k
                break
        self.to_sp = Spinner(
            text=cur_to_txt or (self.node_options[0] if self.node_options else "无"),
            values=self.node_options,
            font_size=sp(11),
        )
        row2.add_widget(self.to_sp)
        form.add_widget(row2)

        # 条件分流：一分二
        row3 = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(4))
        row3.add_widget(_lbl("启用判断图(一分二):", 130))
        cond = edge.get("condition") or {}
        cb = CheckBox(active=(cond.get("type") == "has_image"), size_hint_x=None, width=dp(32))
        self.cond_cb = cb
        row3.add_widget(cb)
        form.add_widget(row3)

        row4 = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        self.cond_img_lbl = _lbl(
            os.path.basename(cond.get("image", "")) if cond.get("image") else "未选判断图",
            fs=11,
        )
        row4.add_widget(self.cond_img_lbl)
        row4.add_widget(_btn("选判断图", self._pick_cond_img, w=76))
        form.add_widget(row4)

        row5 = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        row5.add_widget(_lbl("阈值:", 36))
        self.cond_thr = _inp(cond.get("threshold", fe.DEFAULT_THRESHOLD))
        row5.add_widget(self.cond_thr)
        row5.add_widget(_lbl("超时s:", 44))
        self.cond_timeout = _inp(cond.get("timeout", 3.0))
        row5.add_widget(self.cond_timeout)
        form.add_widget(row5)

        row6 = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        row6.add_widget(_lbl("有图去:", 50))
        self.true_sp = Spinner(
            text="选择",
            values=self.node_options or ["无"],
            font_size=sp(11),
        )
        row6.add_widget(self.true_sp)
        form.add_widget(row6)

        row7 = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        row7.add_widget(_lbl("无图去:", 50))
        self.false_sp = Spinner(
            text="选择",
            values=self.node_options or ["无"],
            font_size=sp(11),
        )
        row7.add_widget(self.false_sp)
        form.add_widget(row7)

        # 回填 true/false
        for k, nid in self.node_map.items():
            if cond.get("true_to") == nid:
                self.true_sp.text = k
            if cond.get("false_to") == nid:
                self.false_sp.text = k

        root.add_widget(form)
        root.add_widget(_lbl("提示：多个箭头指向同一个节点 = 二合一；勾选判断图 = 一分二", fs=11))

        btns = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        if on_delete:
            btns.add_widget(_btn("删除箭头", self._do_delete, fs=12))
        btns.add_widget(_btn("取消", lambda *a: self.dismiss(), fs=12))
        btns.add_widget(_btn("保存", self._save, fs=12))
        root.add_widget(btns)

        self.content = root

    def _pick_cond_img(self, *a):
        # 复用入口由 FlowScreen 注入不现实，这里简单不提供异步会复杂；
        # 通过 bridge 挂到 FlowScreen 外部也行，但为了独立，这里只保留已选路径；
        # FlowScreen 会在构造时替换这个方法或提供全局 bridge。
        if hasattr(self, "bridge") and self.bridge:
            def cb(path):
                if path:
                    self.edge.setdefault("condition", {})["image"] = path
                    self.cond_img_lbl.text = os.path.basename(path)
            self.bridge.pick_image_async(cb)

    def _save(self, *a):
        e = self.edge
        e["wait_ms"] = _i(self.wait_inp.text, 0)

        if self.to_sp.text in self.node_map:
            e["to"] = self.node_map[self.to_sp.text]

        if self.cond_cb.active:
            cond = e.get("condition") or {}
            cond["type"] = "has_image"
            cond["threshold"] = _f(self.cond_thr.text, fe.DEFAULT_THRESHOLD)
            cond["timeout"] = _f(self.cond_timeout.text, 3.0)
            if self.true_sp.text in self.node_map:
                cond["true_to"] = self.node_map[self.true_sp.text]
            if self.false_sp.text in self.node_map:
                cond["false_to"] = self.node_map[self.false_sp.text]
            e["condition"] = cond
        else:
            e["condition"] = None

        if self.on_save:
            self.on_save(e)
        self.dismiss()

    def _do_delete(self, *a):
        self.dismiss()
        if self.on_delete:
            self.on_delete(self.edge)


# ================= 流程图主视图 =================

class FlowScreen(BoxLayout):
    def __init__(self, flow, bridge, on_exit=None, **kwargs):
        super().__init__(orientation="vertical", padding=dp(5), spacing=dp(4), **kwargs)
        self.bridge = bridge
        self.on_exit = on_exit

        # 栈：(标题, flow_dict)
        root_flow = flow
        if root_flow.get("start_id") is None and root_flow.get("nodes"):
            root_flow["start_id"] = root_flow["nodes"][0]["id"]
        self.flow_stack = [("主流程", root_flow)]

        # 顶部：返回 + 当前层 + 新建一步
        top = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        top.add_widget(_btn("← 返回", self._on_back, w=64, fs=12))
        self.title_lbl = _lbl("流程图：主流程", fs=13)
        top.add_widget(self.title_lbl)
        top.add_widget(_btn("+ 新建一步", self._add_node, w=88, fs=12))
        self.add_widget(top)

        # 流程滚动区
        self.scroll = ScrollView(size_hint=(1, 1))
        self.graph_box = BoxLayout(
            orientation="vertical",
            size_hint_y=None,
            spacing=dp(4),
            padding=dp(4),
        )
        self.graph_box.bind(minimum_height=self.graph_box.setter("height"))
        self.scroll.add_widget(self.graph_box)
        self.add_widget(self.scroll)

        self.status = _lbl("点方框编辑步骤，点箭头编辑连接/分支", fs=11)
        self.status.size_hint_y = None
        self.status.height = dp(22)
        self.add_widget(self.status)

        self.refresh()

    def current_flow(self):
        return self.flow_stack[-1][1]

    def current_title(self):
        return self.flow_stack[-1][0]

    def set_status(self, msg):
        self.status.text = msg

    def refresh(self):
        flow = self.current_flow()
        self.title_lbl.text = f"流程图：{self.current_title()}"
        self.graph_box.clear_widgets()

        nodes = flow.get("nodes", [])
        if not nodes:
            self.graph_box.add_widget(_lbl("暂无步骤，点右上角“+ 新建一步”", fs=12))
            return

        # 按节点顺序画：节点框 -> 它的出箭头
        for i, node in enumerate(nodes, 1):
            box = self._make_node_box(i, node)
            self.graph_box.add_widget(box)

            edges = fe.next_edges(flow, node["id"])
            if edges:
                for e in edges:
                    self.graph_box.add_widget(self._make_edge_row(e))
            else:
                self.graph_box.add_widget(_lbl("  ↓ 无后续箭头", fs=10))

            self.graph_box.add_widget(_lbl("", fs=6))

        # 底部加箭头按钮（支持手动分支/合并）
        if len(nodes) >= 2:
            self.graph_box.add_widget(_btn("+ 添加/调整箭头（分支/合并）", self._add_extra_edge, fs=11))

    def _make_node_box(self, idx, node):
        a = node.get("action", "click")
        amap = {"click": "点击", "long": "长按", "swipe": "滑动"}
        img = (node.get("image") or "").strip()

        line1 = f"步骤 {idx}  【{amap.get(a, a)}】"
        if img:
            line2 = f"图: {os.path.basename(img)}  偏移: {node.get('offset', [0,0])}"
            if a == "swipe":
                line2 += f" → 终点偏移: {node.get('end_offset', [0,-300])}"
        else:
            line2 = f"坐标: {node.get('coord', [0,0])}"
            if a == "swipe":
                line2 += f" → 终点: {node.get('end_coord')}"

        if a in ("click", "long"):
            line3 = f"按住: {node.get('hold_ms', 60)}ms"
        else:
            line3 = f"按下:{node.get('press_ms',100)}ms 滑动:{node.get('swipe_ms',400)}ms 终点停:{node.get('release_ms',100)}ms"

        sub_n = len(node.get("sub_flow") or [])
        if sub_n:
            line3 += f"  | 子流程:{sub_n}步"

        b = Button(
            text=f"{line1}\n{line2}\n{line3}",
            font_size=sp(11),
            size_hint_y=None,
            height=dp(64),
            halign="left",
            valign="middle",
        )
        b.bind(on_release=lambda *a, n=node: self._edit_node(n))
        return b

    def _make_edge_row(self, edge):
        txt = "  ↓ " + edge_summary(edge, self.current_flow())
        b = Button(
            text=txt,
            font_size=sp(11),
            size_hint_y=None,
            height=dp(34),
            halign="left",
            valign="middle",
        )
        b.bind(on_release=lambda *a, e=edge: self._edit_edge(e))
        return b

    def _add_node(self, *a):
        flow = self.current_flow()
        node = fe.default_node("click")
        flow["nodes"].append(node)

        if flow.get("start_id") is None:
            flow["start_id"] = node["id"]

        # 自动把上一个节点连到新节点（如果没有出边）
        if len(flow["nodes"]) >= 2:
            prev = flow["nodes"][-2]
            if not fe.next_edges(flow, prev["id"]):
                flow["edges"].append(fe.default_edge(prev["id"], node["id"], 100))

        self.refresh()
        self._edit_node(node)

    def _edit_node(self, node):
        def on_save(n):
            self.refresh()
            self.set_status(f"已保存步骤: {node_summary(n)}")

        def on_delete(n):
            flow = self.current_flow()
            flow["nodes"] = [x for x in flow["nodes"] if x["id"] != n["id"]]
            flow["edges"] = [e for e in flow["edges"] if e.get("from") != n["id"] and e.get("to") != n["id"]]
            if flow.get("start_id") == n["id"]:
                flow["start_id"] = flow["nodes"][0]["id"] if flow["nodes"] else None
            self.refresh()
            self.set_status("已删除步骤")

        def on_sub(n):
            self._enter_subflow(n)

        pop = NodeEditPopup(
            node,
            self.bridge,
            on_save=on_save,
            on_edit_sub=on_sub,
            on_delete=on_delete,
        )
        pop.open()

    def _edit_edge(self, edge):
        flow = self.current_flow()

        def on_save(e):
            self.refresh()

        def on_delete(e):
            flow["edges"] = [x for x in flow["edges"] if x.get("id") != e.get("id")]
            self.refresh()
            self.set_status("已删除箭头")

        pop = EdgeEditPopup(flow, edge, on_save=on_save, on_delete=on_delete)
        pop.bridge = self.bridge
        pop.open()

    def _add_extra_edge(self, *a):
        flow = self.current_flow()
        if not flow["nodes"]:
            return
        # 从第一个节点添加一条额外箭头，供用户调成一分二/二合一
        from_id = flow["nodes"][0]["id"]
        to_id = flow["nodes"][-1]["id"]
        e = fe.default_edge(from_id, to_id, 0)
        flow["edges"].append(e)
        self.refresh()
        self._edit_edge(e)

    def _enter_subflow(self, node):
        if "sub_flow" not in node or not isinstance(node["sub_flow"], list):
            node["sub_flow"] = []
        if "sub_edges" not in node or not isinstance(node["sub_edges"], list):
            node["sub_edges"] = []

        sub_nodes = node["sub_flow"]
        if not sub_nodes:
            # 默认放一个占位节点，方便马上加步骤
            pass

        sub_flow = {
            "version": 1,
            "title": "子流程",
            "start_id": sub_nodes[0]["id"] if sub_nodes else None,
            "nodes": sub_nodes,
            "edges": node["sub_edges"],
        }
        name = node.get("name") or (os.path.basename(node.get("image", "")) if node.get("image") else "子流程")
        self.flow_stack.append((f"子:{name}", sub_flow))
        self.refresh()
        self.set_status(f"进入子流程：{name}")

    def _on_back(self, *a):
        if len(self.flow_stack) > 1:
            self.flow_stack.pop()
            self.refresh()
            self.set_status("返回上一层流程")
        elif self.on_exit:
            self.on_exit()