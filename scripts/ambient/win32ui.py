"""Window plumbing shared by host and viewer: correctly typed (64-bit safe) prototypes, a window-class helper,
kill-on-close job objects, and the WM_COPYDATA command channel."""
import ctypes
import ctypes.wintypes as w
import json

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", w.UINT), ("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HICON), ("hCursor", w.HANDLE),
                ("hbrBackground", w.HBRUSH), ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR),
                ("hIconSm", w.HICON)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", w.HDC), ("fErase", w.BOOL), ("rcPaint", w.RECT), ("fRestore", w.BOOL),
                ("fIncUpdate", w.BOOL), ("rgbReserved", ctypes.c_byte * 32)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD),
                ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
                ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD),
                ("biClrImportant", w.DWORD)]


class COPYDATASTRUCT(ctypes.Structure):
    _fields_ = [("dwData", ctypes.c_size_t), ("cbData", w.DWORD), ("lpData", ctypes.c_void_p)]


def _p(fn, res, *args):
    fn.restype = res
    fn.argtypes = list(args)


_p(user32.RegisterClassExW, w.ATOM, ctypes.POINTER(WNDCLASSEXW))
_p(user32.CreateWindowExW, w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
   ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
_p(user32.DefWindowProcW, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_p(user32.DestroyWindow, w.BOOL, w.HWND)
_p(user32.ShowWindow, w.BOOL, w.HWND, ctypes.c_int)
_p(user32.SetWindowPos, w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT)
_p(user32.PostMessageW, w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_p(user32.SendMessageW, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_p(user32.SendMessageTimeoutW, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT,
   ctypes.POINTER(ctypes.c_size_t))
_p(user32.GetMessageW, w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
_p(user32.TranslateMessage, w.BOOL, ctypes.POINTER(w.MSG))
_p(user32.DispatchMessageW, LRESULT, ctypes.POINTER(w.MSG))
_p(user32.PostQuitMessage, None, ctypes.c_int)
_p(user32.SetTimer, ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p)
_p(user32.KillTimer, w.BOOL, w.HWND, ctypes.c_size_t)
_p(user32.BeginPaint, w.HDC, w.HWND, ctypes.POINTER(PAINTSTRUCT))
_p(user32.EndPaint, w.BOOL, w.HWND, ctypes.POINTER(PAINTSTRUCT))
_p(user32.InvalidateRect, w.BOOL, w.HWND, ctypes.c_void_p, w.BOOL)
_p(user32.UpdateWindow, w.BOOL, w.HWND)
_p(user32.FindWindowW, w.HWND, w.LPCWSTR, w.LPCWSTR)
_p(user32.SetCursor, w.HANDLE, w.HANDLE)
_p(user32.RegisterHotKey, w.BOOL, w.HWND, ctypes.c_int, w.UINT, w.UINT)
_p(user32.UnregisterHotKey, w.BOOL, w.HWND, ctypes.c_int)
_p(user32.RegisterPowerSettingNotification, w.HANDLE, w.HANDLE, ctypes.c_void_p, w.DWORD)
_p(user32.GetForegroundWindow, w.HWND)
_p(user32.IsWindow, w.BOOL, w.HWND)
_p(gdi32.SetDIBitsToDevice, ctypes.c_int, w.HDC, ctypes.c_int, ctypes.c_int, w.DWORD, w.DWORD, ctypes.c_int,
   ctypes.c_int, w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.UINT)
_p(gdi32.GetStockObject, w.HGDIOBJ, ctypes.c_int)
_p(kernel32.GetModuleHandleW, w.HMODULE, w.LPCWSTR)
_p(kernel32.CreateMutexW, w.HANDLE, ctypes.c_void_p, w.BOOL, w.LPCWSTR)
_p(kernel32.CreateJobObjectW, w.HANDLE, ctypes.c_void_p, w.LPCWSTR)
_p(kernel32.SetInformationJobObject, w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
_p(kernel32.AssignProcessToJobObject, w.BOOL, w.HANDLE, w.HANDLE)
_p(kernel32.OpenProcess, w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
_p(kernel32.WaitForSingleObject, w.DWORD, w.HANDLE, w.DWORD)
_p(kernel32.CloseHandle, w.BOOL, w.HANDLE)
_p(kernel32.TerminateJobObject, w.BOOL, w.HANDLE, w.UINT)

WM_DESTROY, WM_CLOSE, WM_PAINT, WM_ERASEBKGND, WM_TIMER = 0x2, 0x10, 0xF, 0x14, 0x113
WM_SETCURSOR, WM_MOUSEACTIVATE, WM_NCHITTEST, WM_DISPLAYCHANGE, WM_DPICHANGED = 0x20, 0x21, 0x84, 0x7E, 0x2E0
WM_SETTINGCHANGE, WM_COPYDATA, WM_HOTKEY, WM_POWERBROADCAST, WM_WTSSESSION_CHANGE = 0x1A, 0x4A, 0x312, 0x218, 0x2B1
WM_MOUSEMOVE, WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x200, 0x20A, 0x20E
WM_BUTTONDOWNS = {0x201, 0x204, 0x207, 0x20B}   # L, R, M, X button down
WM_APP = 0x8000
MA_NOACTIVATEANDEAT = 4
WS_POPUP = 0x80000000
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TRANSPARENT = 0x8, 0x80, 0x08000000, 0x20
HWND_TOPMOST = w.HWND(-1)
SWP_NOACTIVATE, SWP_SHOWWINDOW, SWP_NOOWNERZORDER = 0x10, 0x40, 0x200
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SMTO_ABORTIFHUNG = 0x2

CMD_MAGIC = 0x53415441  # 'SATA'


def make_class(name, proc, background_black=True):
    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = proc
    wc.hInstance = kernel32.GetModuleHandleW(None)
    wc.lpszClassName = name
    wc.hbrBackground = gdi32.GetStockObject(4) if background_black else None  # BLACK_BRUSH
    if not user32.RegisterClassExW(ctypes.byref(wc)):
        err = ctypes.get_last_error()
        if err != 1410:  # ERROR_CLASS_ALREADY_EXISTS
            raise OSError(err, f"RegisterClassExW({name})")
    return wc


def pump():
    msg = w.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    return msg.wParam


# ---------- job objects: children die with their parent ----------
class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", w.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                 "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def kill_on_close_job():
    job = kernel32.CreateJobObjectW(None, None)
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    return job


def assign(job, popen):
    try:
        return bool(kernel32.AssignProcessToJobObject(job, w.HANDLE(int(popen._handle))))
    except Exception:
        return False


# ---------- command channel ----------
HOST_CLASS = "SatAmbientHost"
VIEW_CLASS = "SatAmbientView"


def send_command(cmd, timeout_ms=5000, **kw):
    """Synchronously deliver a JSON command to the running host. Returns the host's integer reply, or None if no
    host is running / it did not answer in time."""
    hwnd = user32.FindWindowW(HOST_CLASS, None)
    if not hwnd:
        return None
    payload = json.dumps({"cmd": cmd, **kw}).encode("utf-8")
    buf = ctypes.create_string_buffer(payload)
    cds = COPYDATASTRUCT(CMD_MAGIC, len(payload), ctypes.cast(buf, ctypes.c_void_p))
    res = ctypes.c_size_t(0)
    ok = user32.SendMessageTimeoutW(hwnd, WM_COPYDATA, 0, ctypes.addressof(cds), SMTO_ABORTIFHUNG, timeout_ms,
                                    ctypes.byref(res))
    return int(res.value) if ok else None


def read_command(lparam):
    cds = ctypes.cast(lparam, ctypes.POINTER(COPYDATASTRUCT)).contents
    if cds.dwData != CMD_MAGIC or cds.cbData > 65536:
        return None
    try:
        return json.loads(ctypes.string_at(cds.lpData, cds.cbData).decode("utf-8"))
    except Exception:
        return None
