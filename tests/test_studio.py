"""Run with python -X utf8 -m unittest discover -s tests -v. Uses only a temporary store."""

import copy
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import studio as s


def fixture():
    p = s.blank("测试记录", "从想法开始", "核对数据")
    p["brief"].update(audience="测试", scenario="本地", promise="可读", seconds=2)
    p["research"] = [
        dict(id="obs", title="资料", url="local", date="2026-01-01", fact="已知", interpretation="推论")
    ]
    p["reference"] = [dict(id="pic", title="图片", url="local", seen="形状", use="比例", rights="自制")]
    p["model"] = dict(
        notes="测试",
        parts=[dict(id=k, label=k, spec="几何", color="#ABCDEF") for k in ["part1", "part2"]],
    )
    p["definition"] = dict(
        position="设计",
        choice="测试",
        limits="无",
        checks=[
            dict(id="r" + str(i), what="测试", parts="part" + str(i), test="可见", evidence="obs")
            for i in [1, 2]
        ],
    )
    p["shots"] = [
        dict(
            id="s" + str(i),
            name="镜头",
            view="全景",
            camera="cam" + str(i),
            action="平移",
            shows="r" + str(i),
            frames=24,
            key=2,
        )
        for i in [1, 2]
    ]
    p["motion"]["notes"] = "测试"
    return p


def recipe():
    return dict(
        parts={i: dict(shapes=[dict(type="box", size=[1, 1, 1])]) for i in ("part1", "part2")},
        cameras={i: {"from": [1, -3, 2], "target": [0, 0, 0]} for i in ("cam1", "cam2")},
    )


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = s.ROOT
        s.ROOT = Path(self.tmp.name)
        self.old = s.STORE
        self.home = s.pl.HOME
        s.pl.HOME = Path(self.tmp.name)
        s.STORE = s.pl.HOME / "work"
        self.d = s.project_path(s.make("初始项目", "从想法开始", "测试", ref="test"))

    def tearDown(self):
        s.ROOT = self.root
        s.STORE = self.old
        s.pl.HOME = self.home
        self.tmp.cleanup()

    def call(self, op, stage="brief", by="本人", **kwargs):
        rev = s.read_all(self.d)[2]
        s.change(self.d, dict(op=op, stage=stage, rev=rev, **kwargs), by)

    def load_fixture(self):
        p = fixture()
        for stage in s.STEPS:
            if s.read_all(self.d)[0][stage] != p[stage]:
                self.call("edit", stage, "Codex", data=p[stage])

    def test_evidence_and_shots(self):
        for mode in ("从想法开始", "从已有资料开始"):
            p = fixture()
            p["brief"]["mode"] = mode
            self.assertEqual(s.pl.check(p), [])
            bad = copy.deepcopy(p)
            bad["shots"][0]["frames"] += 1
            self.assertTrue(any("总帧" in e for e in s.pl.check(bad)))
            p["shots"][0]["key"] = 0
            p["shots"][0]["shows"] = "R404"
            p["definition"]["checks"][0]["evidence"] = "E404"
            p["definition"]["checks"][1]["parts"] = "not-a-part"
            self.assertGreaterEqual(len(s.pl.check(p)), 4)

    def test_revision_invalidates_only_render_parameters(self):
        p = fixture()
        key = s.pl.key(p)
        p["research"][0]["fact"] += "。"
        self.assertEqual(key, s.pl.key(p))
        p["motion"]["amount"] += 1
        self.assertNotEqual(key, s.pl.key(p))
        key = s.pl.key(p)
        p["model"]["parts"][0]["color"] = "#000000"
        self.assertNotEqual(key, s.pl.key(p))

    def test_two_inputs_and_restore(self):
        t = s.make("有资料", "从已有资料开始", ref="input")
        self.assertNotEqual(
            s.state(t)["project"]["brief"]["mode"], s.state("test")["project"]["brief"]["mode"]
        )
        old = s.read_all(self.d)[0]
        self.call("edit", data=fixture()["brief"])
        self.call("restore", index=0)
        self.assertEqual(s.read_all(self.d)[0], old)
        self.assertEqual(len(s.history(self.d)), 3)
        with self.assertRaises(FileExistsError):
            s.make("重复", "从想法开始", ref="test")

    def test_review_and_stale_save(self):
        old = s.read_all(self.d)[2]
        self.load_fixture()
        self.call("approve", "brief")
        self.call("approve", "definition")
        self.assertEqual(s.state("test")["status"]["definition"], "已确认")
        with self.assertRaises(s.Conflict):
            s.change(self.d, dict(op="note", message="旧版", stage="brief", rev=old))
        self.call("request", "research", message="补一个反例")
        idx = len(s.history(self.d)) - 1
        self.assertEqual(s.state("test")["status"]["research"], "待修改")
        self.assertEqual(s.state("test")["status"]["definition"], "需复核")
        self.assertEqual(s.state("test")["status"]["brief"], "已确认")
        with self.assertRaises(ValueError):
            self.call("approve", "brief", "Codex")
        self.call("done", "research", "Codex", index=idx, message="已补充")
        self.assertEqual(s.history(self.d)[-1]["reply"], idx)
        with self.assertRaises(ValueError):
            self.call("done", "research", "Codex", index=idx, message="重复")
        self.call("review", "research", "Codex", message="复查完毕")
        self.assertEqual(s.state("test")["status"]["definition"], "待确认")

    def test_external_sync(self):
        p, h, rev = s.read_all(self.d)
        p["brief"]["goal"] = "磁盘编辑"
        s.write(self.d / "project.json", p)
        self.assertNotEqual(s.state("test")["rev"], rev)
        self.assertEqual(s.state("test")["log"][-1]["by"], "本地文件")

    def test_api_roundtrip(self):
        server = s.ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
        server.local = "127.0.0.1:" + str(server.server_port)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        root = "http://" + server.local

        def query(path, body=None, headers=None):
            r = urllib.request.Request(root + path, data=body, headers=headers or {})
            with urllib.request.urlopen(r, timeout=10) as reply:
                return reply.status, reply.read()

        st = json.loads(query("/api/state?id=test")[1])
        headers = {"Origin": root, "X-Studio": st["token"], "Content-Type": "application/json"}

        def send(op, **body):
            data = dict(id="test", stage="brief", rev=st["rev"], op=op, **body)
            return json.loads(query("/api/change", json.dumps(data).encode(), headers)[1])

        st = send("edit", data=fixture()["brief"])
        st = send("request", message="改变主色")
        idx = len(st["log"]) - 1
        self.assertEqual(st["status"]["brief"], "待修改")
        s.change(
            self.d, dict(stage="brief", op="done", rev=st["rev"], message="完成", index=idx), "Codex"
        )
        with self.assertRaises(urllib.error.HTTPError) as error:
            send("approve")
        self.assertEqual(error.exception.code, 409)
        st = json.loads(query("/api/state?id=test")[1])
        self.assertEqual(st["log"][-1]["reply"], idx)
        q = urllib.parse.urlencode(
            dict(id="test", rev=st["rev"], name="结构说明.md", stage="reference")
        )
        data = "测试资料".encode()
        st = json.loads(query("/api/import?" + q, data, headers)[1])
        url = st["assets"][0]["url"]
        self.assertEqual(query(url)[1], data)
        self.assertEqual(query(url, headers={"Range": "bytes=0-2"}), (206, data[:3]))
        with self.assertRaises(urllib.error.HTTPError):
            query("/api/change", b"{}", {})
        with self.assertRaises(urllib.error.HTTPError):
            query("/files/test/inputs/../project.json")
        self.assertNotIn("snapshot", st["log"][0])
        self.assertEqual(send("restore", index=0)["project"]["brief"]["name"], "初始项目")

    def test_empty_first_run_and_invalid_paths(self):
        s.STORE = s.pl.HOME / "empty"
        state = s.state()
        self.assertEqual(state["projects"], [])
        self.assertEqual(state["takes"], [])
        self.assertFalse(state["showcase"])
        self.assertFalse(state["extended"])
        self.assertFalse(s.STORE.exists())
        for ref in ["..", "../other", "a/b", "a\\b", "con", "com1", "a" * 49]:
            with self.assertRaises(ValueError):
                s.project_path(ref)

    def test_parameter_model_registration_and_duplicate(self):
        self.load_fixture()
        path = self.d / "data.json"
        s.write(path, recipe())
        with self.assertRaises(ValueError):
            self.call("recipe", "model", file=path)
        self.call("recipe", "model", "Codex", file=path)
        p, h, rev = s.read_all(self.d)
        self.assertEqual(p["preset"], "recipe")
        src = s.pl.author_scene(self.d, p)
        self.assertEqual(s.read(src), recipe())
        new = s.clone_project(self.d, rev, "独立项目")
        dst = s.pl.author_scene(new, s.read(new / "project.json"))
        self.assertTrue(dst.exists())
        self.assertFalse(dst.samefile(src))
        p["motion"]["amount"] = 2
        self.assertFalse(s.issues(p))

    def test_invalid_recipe(self):
        for key, value in [
            ("size", [0, 1, 2]),
            ("type", "command"),
            ("script", "ignored"),
            ("at", [1, 2, float("inf")]),
        ]:
            data = recipe()
            data["parts"]["part1"]["shapes"][0][key] = value
            with self.assertRaises(ValueError):
                s.pl.validate_recipe(data, fixture())
        data = recipe()
        del data["cameras"]["cam1"]
        with self.assertRaises(ValueError):
            s.pl.validate_recipe(data, fixture())

    def test_assembly_groups(self):
        import assembly

        p = fixture()
        self.assertEqual(len(assembly.plan(p, None)["groups"]), 2)
        with self.assertRaises(ValueError):
            assembly.plan(p, {"groups": [{"name": "A", "parts": ["part1", "part1"]}]})
        with self.assertRaises(ValueError):
            assembly.plan(p, {"groups": [{"name": "A", "parts": ["part1", "part2"]}], "detail": 1})

    def test_showcase_metadata(self):
        import showcase

        p = fixture()
        s.write(self.d / "project.json", p)
        d = self.d / "renders" / s.pl.key(p)
        d.mkdir(parents=True)
        (d / "film.mp4").write_bytes(b"fixture")
        s.write(d / "film-check.json", dict(frames=48, film=dict(r_frame_rate="24/1")))
        plan = showcase.plan(["test"], False)
        self.assertEqual(plan["seconds"], 2)
        self.assertEqual(plan["chapters"][0]["name"], p["brief"]["name"])
        self.assertRaises(ValueError, s.reel_file, "short", {"folder": ".."})

    def test_html_escaping(self):
        import handoff

        p = fixture()
        p["brief"]["name"] = "<script>alert(1)</script>"
        out = self.d / "renders" / s.pl.key(p)
        markup = handoff.sheet(self.d, p, out, None, markup=True)
        self.assertNotIn("<script>", markup)
        self.assertIn("&lt;script&gt;", markup)

    def test_take_files_and_storyboard_text(self):
        p = fixture()
        s.write(self.d / "project.json", p)
        dest = self.d / "renders" / s.pl.key(p)
        dest.mkdir(parents=True)
        s.write(dest / "spec.json", p)
        (dest / "source.blend").write_bytes(b"test")
        self.assertEqual(len(s.state("test")["takes"][0]["orthos"]), 3)
        import mechanism

        m = mechanism.prepare(p, fixture())
        (dest / "study").mkdir()
        s.write(dest / "study" / "spec.json", m)
        (dest / "study" / "source.blend").write_bytes(b"study")
        v = s.state("test")["takes"][0]
        self.assertEqual(v["study"]["seconds"], 2)
        self.assertIn("/study/", v["study"]["source"])
        new = copy.deepcopy(p["shots"])
        new[1]["name"] = "新的标题"
        self.call("edit", "shots", data=new)
        st = s.state("test")
        self.assertTrue(st["takes"][0]["current"])
        self.assertEqual(st["takes"][0]["shots"][1]["name"], "新的标题")
        self.assertEqual(st["log"][-1]["delta"][0]["before"][1]["name"], p["shots"][1]["name"])
        self.assertEqual(st["log"][-1]["delta"][0]["after"][1]["name"], "新的标题")

    def test_validation_for_review(self):
        self.load_fixture()
        p = fixture()
        p["brief"]["width"] = 319
        self.call("edit", "brief", data=p["brief"])
        with self.assertRaises(ValueError):
            self.call("approve")
        p["definition"]["checks"][1]["evidence"] = "???"
        self.call("edit", "definition", data=p["definition"])
        with self.assertRaises(ValueError):
            self.call("approve", "definition")
        p["shots"][1]["frames"] -= 1
        self.call("edit", "shots", data=p["shots"])
        with self.assertRaises(ValueError):
            self.call("approve", "shots")
        with self.assertRaises(ValueError):
            self.call("restore", index=-1)

    def test_clone_has_no_shared_history_or_assets(self):
        p = fixture()
        s.write(self.d / "project.json", p)
        rev = s.read_all(self.d)[2]
        d = s.clone_project(self.d, rev, "独立项目")
        self.assertNotEqual(d, self.d)
        self.assertEqual(len(s.history(d)), 1)
        self.assertEqual(s.state(d.name)["assets"], [])
        self.assertEqual(s.state(d.name)["project"]["brief"]["name"], "独立项目")
        self.assertEqual(s.state("test")["project"], p)
        self.assertFalse((d / "inputs").exists())
        with self.assertRaises(s.Conflict):
            s.clone_project(self.d, "wrong", "撞版本")

    def test_bound_file_requires_rebind_after_new_colors(self):
        self.load_fixture()
        path = self.d / "copy.blend"
        path.write_bytes(b"Non executable test data")
        self.call("bind", "model", "Codex", file=path)
        p = s.read_all(self.d)[0]
        self.assertFalse(s.issues(p))
        p["model"]["parts"][1]["color"] = "#AACCFF"
        self.assertTrue(any("重新登记" in e for e in s.issues(p)))
        p["bound_controls"] = s.pl.author_controls(p)
        self.assertFalse(s.issues(p))
        p["motion"]["amount"] = 77
        self.assertTrue(s.issues(p))

    def test_mark_a_frame(self):
        p = fixture()
        d = self.d / "renders" / s.pl.key(p)
        (d / "board").mkdir(parents=True)
        (d / "board" / "000002.png").write_bytes(b"fixture")
        (d / "film.mp4").write_bytes(b"fixture")
        s.write(d / "spec.json", p)
        val = dict(take=d.name, study=False, frame=25, medium="film", x=60.134, y=36.25)
        got = s.frame_pin(self.d, p, val)
        self.assertEqual((got["x"], got["shot"], got["fps"]), (60.13, "s2", 24))
        self.assertEqual(s.frame_pin(self.d, p, dict(val, medium="board", frame=2))["shot"], "s1")
        for key, value in [
            ("x", 101),
            ("frame", 0),
            ("frame", 49),
            ("study", True),
            ("medium", "clay"),
            ("medium", "board"),
        ]:
            with self.assertRaises(ValueError):
                s.frame_pin(self.d, p, dict(val, **{key: value}))

    def test_layer_media_pin(self):
        self.load_fixture()
        p = s.read_all(self.d)[0]
        k = s.pl.key(p)
        dest = self.d / "renders" / k
        layers = dest / "layers"
        layers.mkdir(parents=True)
        s.write(dest / "spec.json", p)
        s.write(
            layers / "audit.json",
            dict(
                title="test",
                notes="part",
                surfaces=10,
                triangles=100,
                frame_count=96,
                fps=24,
                layers={"1": {"name": "part1"}},
            ),
        )
        for f in ["layers.blend", "exploded.png", "detail.png", "assembly.mp4"]:
            (layers / f).write_bytes(b"test")
        self.assertNotIn("layers", s.takes(self.d, p)[0])
        s.write(layers / "checked.json", {})
        self.assertEqual(s.takes(self.d, p)[0]["layers"]["parts"], ["part1"])
        val = dict(take=k, study=False, frame=96, medium="assembly", x=71.3, y=26.1)
        self.call("request", "model", pin=val, message="拆解图要修改")
        pin = s.state("test")["log"][-1]["pin"]
        self.assertEqual(pin, dict(val, shot="D01", fps=24))
        for key, value in [
            ("study", True),
            ("frame", 97),
            ("frame", 0),
            ("frame", 31.2),
            ("medium", "../assembly"),
        ]:
            with self.assertRaises(ValueError):
                s.frame_pin(self.d, p, dict(val, **{key: value}))
        (layers / "assembly.mp4").unlink()
        self.assertNotIn("layers", s.takes(self.d, p)[0])
        with self.assertRaises(ValueError):
            s.frame_pin(self.d, p, val)

    def test_request_preserves_pin_during_revision(self):
        p = fixture()
        s.write(self.d / "project.json", p)
        t = s.pl.key(p)
        dest = self.d / "renders" / t
        dest.mkdir(parents=True)
        s.write(dest / "spec.json", p)
        (dest / "preview.mp4").write_bytes(b"fixture")
        val = dict(take=t, study=False, frame=25, medium="preview", x=71.3, y=26.1)
        self.call("request", "motion", pin=val, message="这帧太暗")
        p["motion"]["amount"] = 90
        self.call("edit", "motion", "Codex", data=p["motion"])
        v = s.state("test")
        pin = v["log"][-2]["pin"]
        self.assertEqual(pin, dict(val, shot="s2", fps=24))
        self.assertFalse(v["takes"][0]["current"])
        self.assertEqual(s.frame_pin(self.d, v["project"], pin), pin)
        self.assertEqual(v["status"]["motion"], "待修改")

    def test_preserve_partial(self):
        self.assertTrue(s.issues(s.read_all(self.d)[0]))
        with self.assertRaises(ValueError):
            s.pl.produce(self.d, "preview")
        self.assertFalse(list(s.pl.HOME.rglob("active.json")))
        with self.assertRaises(ValueError):
            self.call("approve", "brief")


if __name__ == "__main__":
    unittest.main()
