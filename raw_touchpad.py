# raw_touchpad.py ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Exact HID implementation from ichisadashioko/windows-touchpad.
# Phase 1: Device discovery once at startup (GetRawInputDeviceList, ValueCaps/ButtonCaps, PhysicalMin/Max).
# Phase 2: Per WM_INPUT — device lookup, contact count, per-contact X/Y/ContactID, TipSwitch via GetUsages.
# Stroke logic: one tracking_touch_id; DOWN=start, MOVE=extend, UP=end. All in one background thread.

from __future__ import annotations

import ctypes
from ctypes import wintypes
import queue
import threading
from typing import Any, Dict, List, Optional, Tuple

# -----------------------------------------------------------------------------
# Win32 user32
# -----------------------------------------------------------------------------
user32 = ctypes.windll.user32
# 64-bit: WPARAM/LPARAM are 64-bit
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_ulonglong, ctypes.c_ulonglong]
user32.DefWindowProcW.restype = ctypes.c_longlong
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
user32.SetWindowLongPtrW.restype = ctypes.c_void_p
user32.CallWindowProcW = user32.CallWindowProcW
user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, ctypes.c_ulonglong, ctypes.c_ulonglong]
user32.CallWindowProcW.restype = ctypes.c_longlong
RIM_TYPEHID = 2
RID_INPUT = 0x10000003
RIDI_PREPARSEDDATA = 0x20000005
RIDI_DEVICENAME = 0x20000007
RIDEV_INPUTSINK = 0x00000100
WM_INPUT = 0x00FF
WM_QUIT = 0x0012
WM_DESTROY = 0x0002
GWLP_WNDPROC = -4
CS_HREDRAW = 0x0002
CS_VREDRAW = 0x0001
CW_USEDEFAULT = -2147483648
WS_OVERLAPPED = 0x00000000
WM_CREATE = 0x0001


class RAWINPUTDEVICELIST(ctypes.Structure):
    _fields_ = [
        ("hDevice", wintypes.HANDLE),
        ("dwType", wintypes.DWORD),
    ]


def _setup_user32_raw_input_list():
    user32.GetRawInputDeviceList.argtypes = [
        ctypes.POINTER(RAWINPUTDEVICELIST),
        ctypes.POINTER(wintypes.UINT),
        ctypes.c_uint,
    ]
    user32.GetRawInputDeviceList.restype = wintypes.UINT


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
        ("dwFlags", wintypes.DWORD),
        ("hwndTarget", wintypes.HWND),
    ]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwType", wintypes.DWORD),
        ("dwSize", wintypes.DWORD),
        ("hDevice", wintypes.HANDLE),
        ("wParam", wintypes.WPARAM),
    ]


class RAWINPUTHID(ctypes.Structure):
    _fields_ = [
        ("dwSizeHid", wintypes.DWORD),
        ("dwCount", wintypes.DWORD),
        ("bRawData", ctypes.c_ubyte * 1),  # variable length
    ]


class RAWINPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [
            ("hid", RAWINPUTHID),
        ]

    _fields_ = [
        ("header", RAWINPUTHEADER),
        ("data", _U),
    ]


# -----------------------------------------------------------------------------
# hid.dll for HID report parsing
# -----------------------------------------------------------------------------
try:
    hid = ctypes.windll.hid
except OSError:
    hid = None

HidP_Input = 0
RID_HEADER = 0x10000005

# NTSTATUS not in standard wintypes
NTSTATUS = getattr(wintypes, "NTSTATUS", ctypes.c_long)

if hid is not None:
    # HIDP_CAPS: minimal to get NumberInputValueCaps
    class HIDP_CAPS(ctypes.Structure):
        _fields_ = [
            ("Usage", wintypes.USHORT),
            ("UsagePage", wintypes.USHORT),
            ("InputReportByteLength", wintypes.USHORT),
            ("OutputReportByteLength", wintypes.USHORT),
            ("FeatureReportByteLength", wintypes.USHORT),
            ("Reserved", wintypes.USHORT * 17),
            ("NumberLinkCollectionNodes", wintypes.USHORT),
            ("NumberInputButtonCaps", wintypes.USHORT),
            ("NumberInputValueCaps", wintypes.USHORT),
            ("NumberInputDataIndices", wintypes.USHORT),
            ("NumberOutputButtonCaps", wintypes.USHORT),
            ("NumberOutputValueCaps", wintypes.USHORT),
            ("NumberOutputDataIndices", wintypes.USHORT),
            ("NumberFeatureButtonCaps", wintypes.USHORT),
            ("NumberFeatureValueCaps", wintypes.USHORT),
            ("NumberFeatureDataIndices", wintypes.USHORT),
        ]

    # HIDP_VALUE_CAPS: we need UsagePage, LinkCollection, IsRange, Usage (NotRange), LogicalMin, LogicalMax
    class _HIDP_VALUE_CAPS_RANGE(ctypes.Structure):
        _fields_ = [("UsageMin", wintypes.USHORT), ("UsageMax", wintypes.USHORT)]

    class _HIDP_VALUE_CAPS_NOTRANGE(ctypes.Structure):
        _fields_ = [("Usage", wintypes.USHORT), ("Reserved1", wintypes.USHORT)]

    class _HIDP_VALUE_CAPS_U(ctypes.Union):
        _fields_ = [
            ("Range", _HIDP_VALUE_CAPS_RANGE),
            ("NotRange", _HIDP_VALUE_CAPS_NOTRANGE),
        ]

    class HIDP_VALUE_CAPS(ctypes.Structure):
        _fields_ = [
            ("UsagePage", wintypes.USHORT),
            ("ReportID", ctypes.c_ubyte),
            ("IsAlias", ctypes.c_ubyte),
            ("BitField", wintypes.USHORT),
            ("LinkCollection", wintypes.USHORT),
            ("LinkUsage", wintypes.USHORT),
            ("LinkUsagePage", wintypes.USHORT),
            ("IsRange", ctypes.c_ubyte),
            ("HasNull", ctypes.c_ubyte),
            ("Reserved", wintypes.USHORT),
            ("u", _HIDP_VALUE_CAPS_U),
            ("StringMin", wintypes.USHORT),
            ("StringMax", wintypes.USHORT),
            ("DesignatorMin", wintypes.USHORT),
            ("DesignatorMax", wintypes.USHORT),
            ("DataIndexMin", wintypes.USHORT),
            ("DataIndexMax", wintypes.USHORT),
            ("LogicalMin", ctypes.c_short),
            ("LogicalMax", ctypes.c_short),
            ("PhysicalMin", ctypes.c_short),
            ("PhysicalMax", ctypes.c_short),
            ("UnitsExp", wintypes.USHORT),
            ("Units", wintypes.USHORT),
            ("Reserved2", wintypes.USHORT),
            ("Unused", wintypes.USHORT),
        ]

    HidP_GetCaps = hid.HidP_GetCaps
    HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
    HidP_GetCaps.restype = NTSTATUS

    HidP_GetValueCaps = hid.HidP_GetValueCaps
    HidP_GetValueCaps.argtypes = [
        ctypes.c_int,  # ReportType
        ctypes.POINTER(HIDP_VALUE_CAPS),
        ctypes.POINTER(wintypes.USHORT),
        ctypes.c_void_p,
    ]
    HidP_GetValueCaps.restype = NTSTATUS

    HidP_GetUsageValue = hid.HidP_GetUsageValue
    HidP_GetUsageValue.argtypes = [
        ctypes.c_int,
        wintypes.USHORT,
        wintypes.USHORT,
        wintypes.USHORT,
        ctypes.POINTER(wintypes.ULONG),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.ULONG,
    ]
    HidP_GetUsageValue.restype = NTSTATUS

    # Button caps for Tip Switch (digitizer 0x42)
    class _HIDP_BUTTON_CAPS_RANGE(ctypes.Structure):
        _fields_ = [("UsageMin", wintypes.USHORT), ("UsageMax", wintypes.USHORT)]

    class _HIDP_BUTTON_CAPS_NOTRANGE(ctypes.Structure):
        _fields_ = [("Usage", wintypes.USHORT), ("Reserved1", wintypes.USHORT)]

    class _HIDP_BUTTON_CAPS_U(ctypes.Union):
        _fields_ = [
            ("Range", _HIDP_BUTTON_CAPS_RANGE),
            ("NotRange", _HIDP_BUTTON_CAPS_NOTRANGE),
        ]

    class HIDP_BUTTON_CAPS(ctypes.Structure):
        _fields_ = [
            ("UsagePage", wintypes.USHORT),
            ("ReportID", ctypes.c_ubyte),
            ("IsAlias", ctypes.c_ubyte),
            ("BitField", wintypes.USHORT),
            ("LinkCollection", wintypes.USHORT),
            ("LinkUsage", wintypes.USHORT),
            ("LinkUsagePage", wintypes.USHORT),
            ("IsRange", ctypes.c_ubyte),
            ("Reserved", ctypes.c_ubyte * 5),
            ("u", _HIDP_BUTTON_CAPS_U),
        ]

    HidP_GetButtonCaps = hid.HidP_GetButtonCaps
    HidP_GetButtonCaps.argtypes = [
        ctypes.c_int,
        ctypes.POINTER(HIDP_BUTTON_CAPS),
        ctypes.POINTER(wintypes.USHORT),
        ctypes.c_void_p,
    ]
    HidP_GetButtonCaps.restype = NTSTATUS

    HidP_MaxUsageListLength = hid.HidP_MaxUsageListLength
    HidP_MaxUsageListLength.argtypes = [ctypes.c_int, wintypes.USHORT, ctypes.c_void_p]
    HidP_MaxUsageListLength.restype = wintypes.USHORT

    # USAGE = USHORT; returns usages that are "on" for this report
    HidP_GetUsages = hid.HidP_GetUsages
    HidP_GetUsages.argtypes = [
        ctypes.c_int,
        wintypes.USHORT,
        wintypes.USHORT,
        ctypes.POINTER(wintypes.USHORT),
        ctypes.POINTER(wintypes.ULONG),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.ULONG,
    ]
    HidP_GetUsages.restype = NTSTATUS

    NTSTATUS_SUCCESS = 0x0
else:
    HIDP_CAPS = None
    HIDP_VALUE_CAPS = None
    HIDP_BUTTON_CAPS = None
    HidP_GetCaps = None
    HidP_GetValueCaps = None
    HidP_GetButtonCaps = None
    HidP_GetUsageValue = None
    HidP_MaxUsageListLength = None
    HidP_GetUsages = None
    NTSTATUS_SUCCESS = 0

# Usage Page 1 (Generic Desktop), Usage 0x30 (X), 0x31 (Y)
USAGE_PAGE_GENERIC = 0x01
USAGE_X = 0x30
USAGE_Y = 0x31

# Digitizer: Touch Pad, Tip Switch, Contact ID, Contact Count
USAGE_PAGE_DIGITIZER = 0x0D
USAGE_TOUCH_PAD = 0x05
USAGE_TOUCH_SCREEN = 0x04
USAGE_DIGITIZER_TIP_SWITCH = 0x42
USAGE_DIGITIZER_CONTACT_ID = 0x51
USAGE_DIGITIZER_CONTACT_COUNT = 0x54

# -----------------------------------------------------------------------------
# Draw command queue: ('start', nx, ny), ('point', nx, ny), ('end'). Main thread pumps.
# -----------------------------------------------------------------------------
_draw_queue: queue.Queue = queue.Queue()
_raw_thread: Optional[threading.Thread] = None
_raw_hwnd: List[Optional[int]] = [None]
# Phase 1 result: device_name -> { preparsed_bytes, link_collections, contact_count_link }
_device_info_list: Dict[str, Any] = {}
# Phase 2 state: touchId -> (x_pos, y_pos, on_surface); tracking_touch_id for stroke logic
_prev_contacts: Dict[int, Tuple[int, int, bool]] = {}
_tracking_touch_id: List[int] = [-1]  # -1 = no active stroke

HID_DEBUG = False
_wm_input_count: List[int] = [0]


# Link collection: has X,Y, ContactID, TipSwitch; physical rect from PhysicalMin/Max (not hardcoded).
def _parse_connected_input_devices() -> None:
    """Phase 1: run once at startup. Build _device_info_list keyed by device name."""
    global _device_info_list
    _device_info_list = {}
    if hid is None:
        return
    _setup_user32_raw_input_list()
    num_devices = wintypes.UINT(0)
    n = user32.GetRawInputDeviceList(None, ctypes.byref(num_devices), ctypes.sizeof(RAWINPUTDEVICELIST))
    if n == 0xFFFFFFFF or num_devices.value == 0:
        return
    dev_list = (RAWINPUTDEVICELIST * num_devices.value)()
    n = user32.GetRawInputDeviceList(ctypes.byref(dev_list), ctypes.byref(num_devices), ctypes.sizeof(RAWINPUTDEVICELIST))
    if n == 0xFFFFFFFF:
        return
    for i in range(num_devices.value):
        if dev_list[i].dwType != RIM_TYPEHID:
            continue
        h_dev = dev_list[i].hDevice
        # Preparsed data
        size = wintypes.UINT(0)
        user32.GetRawInputDeviceInfoW(h_dev, RIDI_PREPARSEDDATA, None, ctypes.byref(size))
        if size.value == 0:
            continue
        preparsed = (ctypes.c_ubyte * size.value)()
        if user32.GetRawInputDeviceInfoW(h_dev, RIDI_PREPARSEDDATA, ctypes.byref(preparsed), ctypes.byref(size)) != size.value:
            continue
        caps = HIDP_CAPS()
        if HidP_GetCaps(ctypes.byref(preparsed), ctypes.byref(caps)) != NTSTATUS_SUCCESS:
            continue
        if caps.NumberInputButtonCaps == 0:
            continue
        # Device name
        size = wintypes.UINT(0)
        user32.GetRawInputDeviceInfoW(h_dev, RIDI_DEVICENAME, None, ctypes.byref(size))
        if size.value == 0:
            continue
        name_buf = (ctypes.c_wchar * (size.value // 2 + 1))()
        if user32.GetRawInputDeviceInfoW(h_dev, RIDI_DEVICENAME, ctypes.byref(name_buf), ctypes.byref(size)) == 0xFFFFFFFF:
            continue
        device_name = (name_buf.value or "").strip()
        # Value caps: X, Y (PhysicalMin/Max), ContactID, ContactCount per link
        n_val = caps.NumberInputValueCaps
        if n_val == 0:
            continue
        value_caps = (HIDP_VALUE_CAPS * max(n_val, 32))()
        n_us = wintypes.USHORT(n_val)
        if HidP_GetValueCaps(HidP_Input, value_caps, ctypes.byref(n_us), ctypes.byref(preparsed)) != NTSTATUS_SUCCESS:
            continue
        by_link: Dict[int, Dict[str, Any]] = {}
        contact_count_link: Optional[int] = None
        for j in range(n_val):
            vc = value_caps[j]
            if vc.IsRange:
                continue
            link = vc.LinkCollection
            if link not in by_link:
                by_link[link] = {"has_x": False, "has_y": False, "has_contact_id": False, "has_tip_switch": False, "phys_left": 0, "phys_right": 0, "phys_top": 0, "phys_bottom": 0}
            if vc.UsagePage == USAGE_PAGE_GENERIC and vc.u.NotRange.Usage == USAGE_X:
                by_link[link]["has_x"] = True
                by_link[link]["phys_left"] = vc.PhysicalMin
                by_link[link]["phys_right"] = vc.PhysicalMax
            elif vc.UsagePage == USAGE_PAGE_GENERIC and vc.u.NotRange.Usage == USAGE_Y:
                by_link[link]["has_y"] = True
                by_link[link]["phys_top"] = vc.PhysicalMin
                by_link[link]["phys_bottom"] = vc.PhysicalMax
            elif vc.UsagePage == USAGE_PAGE_DIGITIZER and vc.u.NotRange.Usage == USAGE_DIGITIZER_CONTACT_ID:
                by_link[link]["has_contact_id"] = True
            elif vc.UsagePage == USAGE_PAGE_DIGITIZER and vc.u.NotRange.Usage == USAGE_DIGITIZER_CONTACT_COUNT:
                contact_count_link = link
        # Button caps: TipSwitch per link
        n_btn = caps.NumberInputButtonCaps
        btn_caps = (HIDP_BUTTON_CAPS * max(n_btn, 8))()
        n_btn_us = wintypes.USHORT(n_btn)
        if HidP_GetButtonCaps(HidP_Input, btn_caps, ctypes.byref(n_btn_us), ctypes.byref(preparsed)) != NTSTATUS_SUCCESS:
            continue
        for j in range(n_btn):
            bc = btn_caps[j]
            if bc.UsagePage == USAGE_PAGE_DIGITIZER and not bc.IsRange and bc.u.NotRange.Usage == USAGE_DIGITIZER_TIP_SWITCH:
                link = bc.LinkCollection
                if link in by_link:
                    by_link[link]["has_tip_switch"] = True
        link_collections = []
        for link_id, info in sorted(by_link.items()):
            if info.get("has_x") and info.get("has_y") and info.get("has_contact_id") and info.get("has_tip_switch"):
                link_collections.append({
                    "link_id": link_id,
                    "phys_left": info["phys_left"],
                    "phys_right": info["phys_right"],
                    "phys_top": info["phys_top"],
                    "phys_bottom": info["phys_bottom"],
                })
        if not link_collections or contact_count_link is None:
            continue
        preparsed_copy = bytes(preparsed)
        _device_info_list[device_name] = {
            "preparsed": preparsed_copy,
            "link_collections": link_collections,
            "contact_count_link": contact_count_link,
        }


def _get_device_name(h_device: int) -> Optional[str]:
    """Get raw input device name from handle (call from HID thread)."""
    size = wintypes.UINT(0)
    user32.GetRawInputDeviceInfoW(wintypes.HANDLE(h_device), RIDI_DEVICENAME, None, ctypes.byref(size))
    if size.value == 0:
        return None
    name_buf = (ctypes.c_wchar * (size.value // 2 + 1))()
    if user32.GetRawInputDeviceInfoW(wintypes.HANDLE(h_device), RIDI_DEVICENAME, ctypes.byref(name_buf), ctypes.byref(size)) == 0xFFFFFFFF:
        return None
    return (name_buf.value or "").strip()


def _handle_wm_input(lparam: int) -> None:
    """Phase 2: per WM_INPUT — device lookup, contact count, per-contact X/Y/ContactID/TipSwitch, stroke logic."""
    size = wintypes.UINT(0)
    user32.GetRawInputData(ctypes.c_void_p(lparam), RID_INPUT, None, ctypes.byref(size), ctypes.sizeof(RAWINPUTHEADER))
    if size.value == 0 or size.value >= 4096:
        return
    buf = (ctypes.c_ubyte * size.value)()
    got = user32.GetRawInputData(
        ctypes.c_void_p(lparam), RID_INPUT, ctypes.byref(buf), ctypes.byref(size), ctypes.sizeof(RAWINPUTHEADER)
    )
    if got != size.value:
        return
    raw = ctypes.cast(ctypes.byref(buf), ctypes.POINTER(RAWINPUT)).contents
    if raw.header.dwType != RIM_TYPEHID:
        return
    device_name = _get_device_name(raw.header.hDevice)
    if not device_name or device_name not in _device_info_list:
        return
    dev = _device_info_list[device_name]
    preparsed = dev["preparsed"]
    link_collections = dev["link_collections"]
    contact_count_link = dev["contact_count_link"]
    report_len = raw.data.hid.dwSizeHid
    off = ctypes.sizeof(RAWINPUTHEADER) + 8
    report_ptr = ctypes.addressof(buf) + off
    report_ptr_void = ctypes.c_void_p(report_ptr)
    preparsed_buf = (ctypes.c_ubyte * len(preparsed)).from_buffer_copy(preparsed)
    if hid is None or report_len <= 0:
        return
    num_contacts_val = wintypes.ULONG(0)
    if HidP_GetUsageValue(
        HidP_Input, USAGE_PAGE_DIGITIZER, contact_count_link, USAGE_DIGITIZER_CONTACT_COUNT,
        ctypes.byref(num_contacts_val), ctypes.byref(preparsed_buf), report_ptr_void, report_len,
    ) != NTSTATUS_SUCCESS:
        return
    num_contacts = num_contacts_val.value
    tracking_id = _tracking_touch_id[0]
    seen_touch_ids = set()
    for idx in range(min(int(num_contacts), len(link_collections))):
        coll = link_collections[idx]
        link_id = coll["link_id"]
        phys_l, phys_r = coll["phys_left"], coll["phys_right"]
        phys_t, phys_b = coll["phys_top"], coll["phys_bottom"]
        range_x = max(1, phys_r - phys_l)
        range_y = max(1, phys_b - phys_t)
        val_x = wintypes.ULONG(0)
        val_y = wintypes.ULONG(0)
        if HidP_GetUsageValue(HidP_Input, USAGE_PAGE_GENERIC, link_id, USAGE_X, ctypes.byref(val_x), ctypes.byref(preparsed_buf), report_ptr_void, report_len) != NTSTATUS_SUCCESS:
            continue
        if HidP_GetUsageValue(HidP_Input, USAGE_PAGE_GENERIC, link_id, USAGE_Y, ctypes.byref(val_y), ctypes.byref(preparsed_buf), report_ptr_void, report_len) != NTSTATUS_SUCCESS:
            continue
        x_pos, y_pos = val_x.value, val_y.value
        touch_id_val = wintypes.ULONG(0)
        if HidP_GetUsageValue(HidP_Input, USAGE_PAGE_DIGITIZER, link_id, USAGE_DIGITIZER_CONTACT_ID, ctypes.byref(touch_id_val), ctypes.byref(preparsed_buf), report_ptr_void, report_len) != NTSTATUS_SUCCESS:
            continue
        touch_id = int(touch_id_val.value)
        seen_touch_ids.add(touch_id)
        max_btns = HidP_MaxUsageListLength(HidP_Input, USAGE_PAGE_DIGITIZER, ctypes.byref(preparsed_buf))
        is_on_surface = False
        if max_btns > 0:
            usage_buf = (wintypes.USHORT * max_btns)()
            usage_len = wintypes.ULONG(max_btns)
            if HidP_GetUsages(HidP_Input, USAGE_PAGE_DIGITIZER, link_id, usage_buf, ctypes.byref(usage_len), ctypes.byref(preparsed_buf), report_ptr_void, report_len) == NTSTATUS_SUCCESS:
                for k in range(usage_len.value):
                    if usage_buf[k] == USAGE_DIGITIZER_TIP_SWITCH:
                        is_on_surface = True
                        break
        prev = _prev_contacts.get(touch_id)
        if prev is None:
            event = "DOWN" if is_on_surface else None
        else:
            px, py, p_on = prev
            if not p_on and is_on_surface:
                event = "DOWN"
            elif p_on and is_on_surface and (x_pos != px or y_pos != py):
                event = "MOVE"
            elif p_on and is_on_surface:
                event = "MOVE_UNCHANGED"
            elif p_on and not is_on_surface:
                event = "UP"
            else:
                event = None
        _prev_contacts[touch_id] = (x_pos, y_pos, is_on_surface)
        if not is_on_surface:
            try:
                del _prev_contacts[touch_id]
            except KeyError:
                pass
        nx = max(0.0, min(1.0, (x_pos - phys_l) / range_x))
        ny = max(0.0, min(1.0, (y_pos - phys_t) / range_y))
        if event == "DOWN":
            if tracking_id == -1:
                _tracking_touch_id[0] = touch_id
                _draw_queue.put(("start", nx, ny))
                _draw_queue.put(("point", nx, ny))
        elif event == "MOVE" or event == "MOVE_UNCHANGED":
            if tracking_id == touch_id:
                _draw_queue.put(("point", nx, ny))
        elif event == "UP":
            if tracking_id == touch_id:
                _tracking_touch_id[0] = -1
                _draw_queue.put(("end", None, None))
    if tracking_id != -1 and tracking_id not in seen_touch_ids:
        _tracking_touch_id[0] = -1
        _draw_queue.put(("end", None, None))


def get_draw_command_nonblocking() -> Optional[Tuple[str, Optional[float], Optional[float]]]:
    """Main thread: get next draw command or None. ('start'|'point', nx, ny) or ('end', None, None)."""
    try:
        return _draw_queue.get_nowait()
    except queue.Empty:
        return None


def clear_draw_queue() -> None:
    """Discard pending draw commands (e.g. when exiting draw mode)."""
    try:
        while True:
            _draw_queue.get_nowait()
    except queue.Empty:
        pass
    _tracking_touch_id[0] = -1
    _prev_contacts.clear()


kernel32 = ctypes.windll.kernel32


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", ctypes.c_ulonglong),
        ("lParam", ctypes.c_ulonglong),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


# WNDCLASSW (not in wintypes on all Python versions). Use longlong for 64-bit WPARAM/LPARAM/LRESULT.
WNDPROC = ctypes.CFUNCTYPE(ctypes.c_longlong, wintypes.HWND, wintypes.UINT, ctypes.c_ulonglong, ctypes.c_ulonglong)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", ctypes.c_void_p),
        ("hCursor", ctypes.c_void_p),
        ("hbrBackground", ctypes.c_void_p),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


def _raw_input_thread() -> None:
    """Phase 1 once, then create window, register in WM_CREATE, run message loop (Phase 2 on each WM_INPUT)."""
    _setup_user32_raw_input_list()
    _parse_connected_input_devices()
    wc = WNDCLASSW()
    wc.style = CS_HREDRAW | CS_VREDRAW

    def _wndproc(hwnd, msg, wparam, lparam):
        if msg == WM_CREATE:
            rid = RAWINPUTDEVICE()
            rid.usUsagePage = USAGE_PAGE_DIGITIZER
            rid.usUsage = USAGE_TOUCH_PAD
            rid.dwFlags = RIDEV_INPUTSINK
            rid.hwndTarget = hwnd
            if user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE)) == 0:
                pass
        if msg == WM_INPUT:
            _wm_input_count[0] += 1
            if HID_DEBUG:
                print(f"[HID] WM_INPUT #{_wm_input_count[0]}")
            try:
                _handle_wm_input(lparam)
            except Exception as e:
                if HID_DEBUG:
                    print(f"[HID] handle error: {e}")
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    wc.lpfnWndProc = WNDPROC(_wndproc)
    wc.cbClsExtra = 0
    wc.cbWndExtra = 0
    wc.hInstance = kernel32.GetModuleHandleW(None)
    wc.hIcon = None
    wc.hCursor = None
    wc.hbrBackground = None
    wc.lpszMenuName = None
    wc.lpszClassName = "TrackDrawRawInput"
    if user32.RegisterClassW(ctypes.byref(wc)) == 0:
        return
    hwnd = user32.CreateWindowExW(
        0,
        "TrackDrawRawInput",
        None,
        WS_OVERLAPPED,
        0, 0, 0, 0,
        None,
        None,
        wc.hInstance,
        None,
    )
    if not hwnd:
        return
    _raw_hwnd[0] = int(hwnd)
    msg = MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    user32.UnregisterClassW("TrackDrawRawInput", wc.hInstance)
    _raw_hwnd[0] = None


def _overlay_wndproc(hwnd, msg, wparam, lparam):
    """Subclass proc: handle WM_INPUT (trackpad touch), chain rest to original."""
    if msg == WM_INPUT:
        _handle_wm_input(lparam)
    return user32.CallWindowProcW(
        ctypes.c_void_p(_overlay_old_wndproc), hwnd, msg, wparam, lparam
    )


def get_overlay_hwnd(tk_window) -> int:
    """Get real HWND for a Tk window (Windows may wrap it; try GetParent if needed)."""
    try:
        wid = tk_window.winfo_id()
        if wid:
            h = wintypes.HWND(wid)
            parent = user32.GetParent(h)
            if parent:
                return int(parent)  # use parent if Tk returned a wrapper
            return int(wid)
    except Exception:
        pass
    return 0


def register_overlay_for_raw_input(hwnd: int) -> bool:
    """
    Register the overlay window for Raw Input and subclass it to receive WM_INPUT.
    This way we get WHERE on the trackpad the user is touching (absolute X,Y).
    Returns True if successful.
    """
    global _overlay_old_wndproc, _overlay_wndproc_ref
    if hwnd is None or hwnd == 0:
        return False
    h = wintypes.HWND(hwnd)
    _overlay_wndproc_ref = WNDPROC(_overlay_wndproc)
    old = user32.SetWindowLongPtrW(h, GWLP_WNDPROC, ctypes.cast(_overlay_wndproc_ref, ctypes.c_void_p))
    if old is None or old == 0:
        return False
    _overlay_old_wndproc = old
    devices = (RAWINPUTDEVICE * 3)()
    for i, (page, usage) in enumerate((
        (USAGE_PAGE_DIGITIZER, USAGE_TOUCH_PAD),
        (USAGE_PAGE_DIGITIZER, USAGE_TOUCH_SCREEN),
        (0x00, 0x00),
    )):
        devices[i].usUsagePage = page
        devices[i].usUsage = usage
        devices[i].dwFlags = RIDEV_INPUTSINK
        devices[i].hwndTarget = h
    if user32.RegisterRawInputDevices(ctypes.byref(devices), 3, ctypes.sizeof(RAWINPUTDEVICE)) == 0:
        user32.SetWindowLongPtrW(h, GWLP_WNDPROC, ctypes.c_void_p(_overlay_old_wndproc))
        _overlay_old_wndproc = None
        return False
    return True


def unregister_overlay_raw_input(hwnd: int) -> None:
    """Restore overlay window's original wndproc (call when exiting draw mode)."""
    global _overlay_old_wndproc
    if hwnd is None or hwnd == 0 or _overlay_old_wndproc is None:
        return
    user32.SetWindowLongPtrW(wintypes.HWND(hwnd), GWLP_WNDPROC, ctypes.c_void_p(_overlay_old_wndproc))
    _overlay_old_wndproc = None


def start_raw_touchpad() -> bool:
    """Start the raw touchpad reader thread (fallback when overlay registration not used). Returns True if started."""
    global _raw_thread
    if _raw_thread is not None and _raw_thread.is_alive():
        return True
    _raw_thread = threading.Thread(target=_raw_input_thread, daemon=True)
    _raw_thread.start()
    import time
    time.sleep(0.3)
    return _raw_hwnd[0] is not None


def stop_raw_touchpad() -> None:
    """Stop the raw touchpad thread (post WM_QUIT to its window)."""
    clear_draw_queue()
    hwnd = _raw_hwnd[0]
    if hwnd is not None:
        user32.PostMessageW(wintypes.HWND(hwnd), WM_QUIT, 0, 0)
