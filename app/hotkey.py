"""全域快捷鍵：在任何程式裡開／關字幕。Windows 是 Ctrl+Alt+Z，macOS 是 ⌃⌥Z（Control＋Option＋Z）。"""
import ctypes
import sys
import threading

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
WM_HOTKEY = 0x0312


def start(callback, vk=ord("Z")):
    if sys.platform == "darwin":
        return _start_mac(callback)
    if sys.platform != "win32":
        return False

    def run():
        user32 = ctypes.windll.user32
        if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, vk):
            return
        from ctypes import wintypes
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY:
                callback()

    threading.Thread(target=run, daemon=True, name="hotkey").start()
    return True


# ---------- macOS：Carbon RegisterEventHotKey（不需要「輔助使用」權限）----------
_mac_refs = []  # 保留 ctypes 物件，避免被回收


def _start_mac(callback):
    """要在主執行緒、QApplication 建立之後呼叫。"""
    try:
        carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
    except OSError:
        return False

    class EventTypeSpec(ctypes.Structure):
        _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]

    class EventHotKeyID(ctypes.Structure):
        _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]

    def fourcc(s):
        return int.from_bytes(s.encode(), "big")

    handler_t = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

    def on_event(_call, _event, _data):
        try:
            callback()
        except Exception:
            pass
        return 0

    carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
    carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, handler_t, ctypes.c_ulong, ctypes.POINTER(EventTypeSpec),
                                           ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, EventHotKeyID, ctypes.c_void_p,
                                           ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    target = carbon.GetApplicationEventTarget()
    handler = handler_t(on_event)
    spec = EventTypeSpec(fourcc("keyb"), 5)  # kEventClassKeyboard, kEventHotKeyPressed
    href = ctypes.c_void_p()
    if carbon.InstallEventHandler(target, handler, 1, ctypes.byref(spec), None, ctypes.byref(href)) != 0:
        return False
    KVK_ANSI_Z, CONTROL_KEY, OPTION_KEY = 6, 0x1000, 0x0800
    kref = ctypes.c_void_p()
    if carbon.RegisterEventHotKey(KVK_ANSI_Z, CONTROL_KEY | OPTION_KEY, EventHotKeyID(fourcc("LSub"), 1), target, 0,
                                  ctypes.byref(kref)) != 0:
        return False
    _mac_refs.extend([carbon, handler, spec, href, kref])
    return True
