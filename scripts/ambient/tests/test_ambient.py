import json, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(ROOT))
from scripts.ambient import guards, settings as st, imagery

NOW = datetime(2026, 11, 27, 22, 0, tzinfo=timezone(timedelta(hours=-5)))
CLEAR = {"idle_s": 400, "quns": "accepts_notifications", "exec_state": 0, "screensaver": False, "remote": False,
         "fullscreen": [], "watched_processes": []}
SESSION = {"locked": False, "display_on": True, "suspended": None, "since_wake_s": 10_000}
SET = dict(st.DEFAULTS, auto_enabled=True, idle_seconds=300)


def block(**kw):
    p = dict(CLEAR); s = dict(SESSION); cfg = dict(SET)
    for k, v in kw.items():
        (p if k in p else s if k in s else cfg)[k] = v
    return guards.blockers(p, cfg, s)


class GateTests(unittest.TestCase):
    def test_clear(self):
        self.assertEqual(block(), [])

    def test_each_signal_blocks(self):
        for kw in [dict(idle_s=299), dict(auto_enabled=False), dict(locked=True), dict(display_on=False),
                   dict(suspended="suspended until next login"), dict(since_wake_s=120), dict(quns="busy"),
                   dict(quns="d3d_fullscreen"), dict(quns="presentation_mode"), dict(quns="not_present"),
                   dict(quns="quiet_time"), dict(exec_state=0x2), dict(exec_state=0x80000002), dict(screensaver=True),
                   dict(remote=True), dict(fullscreen=[{"exe": "vlc.exe", "class": "x"}]),
                   dict(watched_processes=["cpthost.exe"])]:
            with self.subTest(kw=kw):
                self.assertTrue(block(**kw), kw)

    def test_unreadable_probe_blocks(self):
        # A signal Windows would not give us counts as 'cannot tell', which means no activation.
        for k in ("idle_s", "quns", "exec_state", "remote", "fullscreen", "watched_processes"):
            with self.subTest(k=k):
                self.assertTrue(block(**{k: None}))

    def test_system_required_alone_does_not_block(self):
        # Background downloads and the like hold ES_SYSTEM_REQUIRED; only display requests mean someone is watching.
        self.assertEqual(block(exec_state=0x1), [])

    def test_display_required_check_can_be_disabled(self):
        self.assertEqual(block(exec_state=0x2, suppress_on_display_required=False), [])

    def test_display_unknown_is_allowed(self):
        self.assertEqual(block(display_on=None), [])


class SettingsTests(unittest.TestCase):
    def test_suspend_timed(self):
        s = st.suspend({}, "30m", NOW, "1:1")
        self.assertIsNotNone(st.suspension(s, NOW + timedelta(minutes=29), "1:1"))
        self.assertIsNone(st.suspension(s, NOW + timedelta(minutes=31), "1:1"))
        s = st.suspend({}, "1h", NOW, "1:1")
        self.assertIsNotNone(st.suspension(s, NOW + timedelta(minutes=59), "1:1"))
        self.assertIsNone(st.suspension(s, NOW + timedelta(minutes=61), "1:1"))

    def test_suspend_until_login(self):
        s = st.suspend({}, "login", NOW, "1:111")
        self.assertIsNotNone(st.suspension(s, NOW + timedelta(days=3), "1:111"))
        self.assertIsNone(st.suspension(s, NOW, "1:222"))

    def test_resume_and_replace(self):
        s = st.suspend({}, "login", NOW, "1:1")
        s = st.suspend(s, "30m", NOW, "1:1")
        self.assertNotIn("suspended_logon", s)
        self.assertEqual(st.resume(s), {})

    def test_overrides_layer_over_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            cfg, state = Path(d, "rc.json"), Path(d, "st.json")
            cfg.write_text(json.dumps({"ambient": {"idle_seconds": 240, "auto_enabled": False}}))
            st.save_state({"auto_enabled": True, "junk": 1}, state)
            e = st.effective(cfg, state)
            self.assertEqual((e["idle_seconds"], e["auto_enabled"]), (240, True))
            self.assertNotIn("junk", json.loads(state.read_text()))

    def test_hotkeys(self):
        self.assertEqual(st.parse_hotkey("ctrl+alt+shift+f12"), (0x7, 0x7B))
        self.assertEqual(st.parse_hotkey("Win+Shift+A"), (0xC, ord("A")))
        for bad in ("f12", "ctrl+", "hyper+a", "ctrl+f99"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                st.parse_hotkey(bad)


class ImageryTests(unittest.TestCase):
    def test_satellite_falls_back_through_published_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            mp4 = Path(d, "x.b.mp4"); mp4.write_bytes(b"0")
            we = Path(d, "config.json")
            we.write_text(json.dumps({"u": {"general": {"wallpaperconfig": {"selectedwallpapers": {
                "Monitor2": {"file": str(Path(d, "gone.a.mp4"))}}}}}}))
            surf = Path(d, "surfaces.json")
            surf.write_text(json.dumps({"surfaces": [{"id": "p", "device": "\\\\.\\DISPLAY3", "we_monitor": 2}],
                                        "satellite_surface": "p"}))
            class M: device = "\\\\.\\DISPLAY3"; rect = (0, 0, 1080, 1920)
            lf, imagery.LIVE_FOCUS = imagery.LIVE_FOCUS, Path(d, "live_focus.json")
            pp, imagery.PROD_POINTER = imagery.PROD_POINTER, Path(d, "none.txt")
            try:
                imagery.LIVE_FOCUS.write_text(json.dumps({"mp4": str(mp4)}))
                (src,) = imagery.resolve([M], surf, we)
                self.assertEqual((src.kind, src.origin, Path(src.path)), ("video", "live_focus", mp4))
                imagery.LIVE_FOCUS.unlink()
                (src,) = imagery.resolve([M], surf, we)
                self.assertEqual(src.kind, "none")   # nothing valid: the viewer keeps its last imagery
            finally:
                imagery.LIVE_FOCUS, imagery.PROD_POINTER = lf, pp


if __name__ == "__main__":
    unittest.main()
