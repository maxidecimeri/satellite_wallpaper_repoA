"""Win32 signals the ambient layer reads. Read-only probes, no hooks: nothing here sees which keys or buttons were
pressed, it only reads the time of the last input event the session received (GetLastInputInfo) and state Windows
already publishes (notification state, power requests, monitor topology, window rectangles, session/logon time)."""
import ctypes
import ctypes.wintypes as w
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32")
powrprof = ctypes.WinDLL("powrprof")
dwmapi = ctypes.WinDLL("dwmapi")
wtsapi32 = ctypes.WinDLL("wtsapi32")
shcore = ctypes.WinDLL("shcore")

DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)


def set_dpi_aware():
    """Per-monitor v2 so window rectangles and monitor rectangles are physical pixels on every screen."""
    try:
        user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
    except Exception:
        pass


# ---------- idle ----------
class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.UINT), ("dwTime", w.DWORD)]


kernel32.GetTickCount64.restype = ctypes.c_ulonglong


def last_input_tick():
    """Tick (ms, 32-bit, wraps every 49.7 days) of the session's most recent input event."""
    li = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not user32.GetLastInputInfo(ctypes.byref(li)):
        return None
    return li.dwTime


def idle_seconds():
    t = last_input_tick()
    if t is None:
        return 0.0
    now32 = kernel32.GetTickCount64() & 0xFFFFFFFF
    return ((now32 - t) & 0xFFFFFFFF) / 1000.0


def cursor_pos():
    p = w.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


# ---------- monitors ----------
@dataclass
class Monitor:
    device: str
    left: int
    top: int
    right: int
    bottom: int
    primary: bool
    dpi: int

    @property
    def width(self):
        return self.right - self.left

    @property
    def height(self):
        return self.bottom - self.top

    @property
    def rect(self):
        return (self.left, self.top, self.right, self.bottom)


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD),
                ("szDevice", w.WCHAR * 32)]


MonitorEnumProc = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)


def monitors():
    out = []

    def cb(hm, hdc, prc, lp):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        user32.GetMonitorInfoW(hm, ctypes.byref(mi))
        dx, dy = w.UINT(96), w.UINT(96)
        try:
            shcore.GetDpiForMonitor(hm, 0, ctypes.byref(dx), ctypes.byref(dy))
        except Exception:
            pass
        r = mi.rcMonitor
        out.append(Monitor(mi.szDevice, r.left, r.top, r.right, r.bottom, bool(mi.dwFlags & 1), dx.value))
        return True

    user32.EnumDisplayMonitors(None, None, MonitorEnumProc(cb), 0)
    return out


def topology_signature():
    return tuple(sorted((m.device, m.rect, m.dpi) for m in monitors()))


# ---------- Windows-published busy states ----------
QUNS = {1: "not_present", 2: "busy", 3: "d3d_fullscreen", 4: "presentation_mode", 5: "accepts_notifications",
        6: "quiet_time", 7: "app"}


def notification_state():
    """SHQueryUserNotificationState: Windows' own judgement of fullscreen / presentation / locked."""
    v = ctypes.c_int(0)
    if shell32.SHQueryUserNotificationState(ctypes.byref(v)) != 0:
        return None
    return QUNS.get(v.value, str(v.value))


ES_SYSTEM_REQUIRED = 0x1
ES_DISPLAY_REQUIRED = 0x2
ES_AWAYMODE_REQUIRED = 0x40


def execution_state():
    """Aggregate execution state of the system (CallNtPowerInformation SystemExecutionState). ES_DISPLAY_REQUIRED is
    set while any process holds a display power request: media players, browsers playing video, presentation and
    meeting apps. Readable without elevation (powercfg /requests is not)."""
    v = ctypes.c_ulong(0)
    if powrprof.CallNtPowerInformation(16, None, 0, ctypes.byref(v), ctypes.sizeof(v)) != 0:
        return None
    return v.value


class GUID(ctypes.Structure):
    _fields_ = [("Data1", w.DWORD), ("Data2", w.WORD), ("Data3", w.WORD), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, s):
        import uuid
        u = uuid.UUID(s)
        g = cls()
        g.Data1, g.Data2, g.Data3 = u.fields[0], u.fields[1], u.fields[2]
        g.Data4[:] = list(u.bytes[8:])
        return g


GUID_VIDEO_SUBGROUP = "7516b95f-f776-4464-8c53-06167f40cc99"
GUID_VIDEO_POWERDOWN_TIMEOUT = "3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e"
GUID_CONSOLE_DISPLAY_STATE = "6fe69556-704a-47a0-8f24-c28d936fda47"
GUID_ACDC_POWER_SOURCE = "5d3e9a59-e9d5-4b00-a6bd-ff34ff516548"


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte), ("BatteryLifePercent", ctypes.c_ubyte),
                ("SystemStatusFlag", ctypes.c_ubyte), ("BatteryLifeTime", w.DWORD), ("BatteryFullLifeTime", w.DWORD)]


def display_off_timeout_s():
    """The active scheme's 'turn off display after' for the current power source, in seconds (0 = never). Read only."""
    scheme = ctypes.POINTER(GUID)()
    if powrprof.PowerGetActiveScheme(None, ctypes.byref(scheme)) != 0:
        return None
    try:
        sps = SYSTEM_POWER_STATUS()
        kernel32.GetSystemPowerStatus(ctypes.byref(sps))
        read = powrprof.PowerReadDCValueIndex if sps.ACLineStatus == 0 else powrprof.PowerReadACValueIndex
        v = w.DWORD(0)
        sub, setting = GUID.parse(GUID_VIDEO_SUBGROUP), GUID.parse(GUID_VIDEO_POWERDOWN_TIMEOUT)
        if read(None, scheme, ctypes.byref(sub), ctypes.byref(setting), ctypes.byref(v)) != 0:
            return None
        return int(v.value)
    finally:
        kernel32.LocalFree(scheme)


SPI_GETSCREENSAVERRUNNING = 0x0072


def screensaver_running():
    v = w.BOOL(0)
    user32.SystemParametersInfoW(SPI_GETSCREENSAVERRUNNING, 0, ctypes.byref(v), 0)
    return bool(v.value)


SM_REMOTESESSION = 0x1000
SM_REMOTECONTROL = 0x2001


def remote_session():
    """True for an RDP session, or when this session is being shadowed through Remote Desktop Services."""
    return bool(user32.GetSystemMetrics(SM_REMOTESESSION)) or bool(user32.GetSystemMetrics(SM_REMOTECONTROL))


# ---------- windows ----------
EnumWindowsProc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
DWMWA_CLOAKED = 14
GW_OWNER = 4


def window_class(h):
    b = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, b, 256)
    return b.value


def window_rect(h):
    r = w.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def window_pid(h):
    pid = w.DWORD(0)
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def cloaked(h):
    v = w.DWORD(0)
    dwmapi.DwmGetWindowAttribute(h, DWMWA_CLOAKED, ctypes.byref(v), ctypes.sizeof(v))
    return v.value != 0


def foreground_window():
    return user32.GetForegroundWindow()


# Shell surfaces that legitimately span a monitor and are never "a fullscreen app".
SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "SatAmbientView",
                 "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow", "TopLevelWindowForOverflowXamlIsland"}

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def process_image_name(pid):
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = w.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return buf.value.rsplit("\\", 1)[-1].lower()
        return None
    finally:
        kernel32.CloseHandle(h)


def fullscreen_windows(own_pid=None):
    """Visible, uncloaked, non-minimised top-level windows whose rectangle covers a whole monitor (borderless or
    exclusive fullscreen: video players, browsers in F11/video fullscreen, games, slideshows). A maximised window
    stops at the taskbar, so it does not match."""
    mons = [m.rect for m in monitors()]
    hits = []

    def cb(h, lp):
        if not user32.IsWindowVisible(h) or user32.IsIconic(h) or cloaked(h):
            return True
        cls = window_class(h)
        if cls in SHELL_CLASSES:
            return True
        pid = window_pid(h)
        if own_pid and pid == own_pid:
            return True
        l, t, r, b = window_rect(h)
        for (ml, mt, mr, mb) in mons:
            if l <= ml and t <= mt and r >= mr and b >= mb:
                hits.append({"hwnd": h, "class": cls, "pid": pid, "exe": process_image_name(pid), "rect": (l, t, r, b)})
                break
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return hits


TH32CS_SNAPPROCESS = 0x2


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", w.DWORD),
                ("szExeFile", w.WCHAR * 260)]


kernel32.CreateToolhelp32Snapshot.restype = w.HANDLE


def running_process_names():
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    names = set()
    if snap in (None, w.HANDLE(-1).value):
        return names
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            names.add(pe.szExeFile.lower())
            ok = kernel32.Process32NextW(snap, ctypes.byref(pe))
    finally:
        kernel32.CloseHandle(snap)
    return names


# ---------- session ----------
WTS_CURRENT_SERVER_HANDLE = None
WTSSessionInfo = 24


class WTSINFOW(ctypes.Structure):
    _fields_ = [("State", ctypes.c_int), ("SessionId", w.DWORD), ("IncomingBytes", w.DWORD), ("OutgoingBytes", w.DWORD),
                ("IncomingFrames", w.DWORD), ("OutgoingFrames", w.DWORD), ("IncomingCompressedBytes", w.DWORD),
                ("OutgoingCompressedBytes", w.DWORD), ("WinStationName", w.WCHAR * 32), ("Domain", w.WCHAR * 17),
                ("UserName", w.WCHAR * 21), ("ConnectTime", ctypes.c_longlong), ("DisconnectTime", ctypes.c_longlong),
                ("LastInputTime", ctypes.c_longlong), ("LogonTime", ctypes.c_longlong), ("CurrentTime", ctypes.c_longlong)]


def logon_id():
    """Stable identifier of this logon: session id plus logon FILETIME. Changes on every new sign-in."""
    sid = w.DWORD(0)
    kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(), ctypes.byref(sid))
    buf = ctypes.c_void_p()
    n = w.DWORD(0)
    if wtsapi32.WTSQuerySessionInformationW(WTS_CURRENT_SERVER_HANDLE, sid.value, WTSSessionInfo, ctypes.byref(buf), ctypes.byref(n)):
        try:
            info = ctypes.cast(buf, ctypes.POINTER(WTSINFOW)).contents
            return f"{sid.value}:{info.LogonTime}"
        finally:
            wtsapi32.WTSFreeMemory(buf)
    return f"{sid.value}:unknown"
