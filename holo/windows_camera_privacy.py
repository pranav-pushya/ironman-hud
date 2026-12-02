"""Read the optional Windows camera privacy property without changing it."""

from ctypes import POINTER, Structure, byref, c_ulonglong, c_void_p, sizeof
from ctypes.wintypes import DWORD, LONG, ULONG

from comtypes import COMError, COMMETHOD, GUID, HRESULT, IPersist, IUnknown
from comtypes.client import CreateObject


class IMoniker(IPersist):
    _iid_ = GUID("{0000000F-0000-0000-C000-000000000046}")
    _methods_ = [
        # The four IPersistStream methods precede BindToObject.
        COMMETHOD([], HRESULT, "IsDirty"),
        COMMETHOD([], HRESULT, "Load", ([], c_void_p, "stream")),
        COMMETHOD([], HRESULT, "Save", ([], c_void_p, "stream"), ([], LONG, "clear_dirty")),
        COMMETHOD([], HRESULT, "GetSizeMax", ([], POINTER(c_ulonglong), "size")),
        COMMETHOD([], HRESULT, "BindToObject", (["in"], c_void_p, "context"),
                  (["in"], c_void_p, "left"), (["in"], POINTER(GUID), "iid"),
                  (["out"], POINTER(POINTER(IUnknown)), "object")),
    ]


class IEnumMoniker(IUnknown):
    _iid_ = GUID("{00000102-0000-0000-C000-000000000046}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Next", (["in"], ULONG, "count"),
                  (["out"], POINTER(POINTER(IMoniker)), "moniker"),
                  (["out"], POINTER(ULONG), "fetched")),
        COMMETHOD([], HRESULT, "Skip", (["in"], ULONG, "count")),
    ]


class ICreateDevEnum(IUnknown):
    _iid_ = GUID("{29840822-5B84-11D0-BD3B-00A0C911CE86}")
    _methods_ = [
        COMMETHOD([], HRESULT, "CreateClassEnumerator", (["in"], POINTER(GUID), "category"),
                  (["out"], POINTER(POINTER(IEnumMoniker)), "devices"), (["in"], DWORD, "flags")),
    ]


class IKsControl(IUnknown):
    _iid_ = GUID("{28F54685-06FD-11D2-B27A-00A0C9223196}")
    _methods_ = [
        COMMETHOD([], HRESULT, "KsProperty", (["in"], c_void_p, "property"),
                  (["in"], ULONG, "property_size"), (["in"], c_void_p, "data"),
                  (["in"], ULONG, "data_size"), (["out"], POINTER(ULONG), "returned")),
    ]


class CameraControlProperty(Structure):
    _fields_ = [("property_set", GUID), ("property_id", ULONG), ("operation", ULONG),
                ("value", LONG), ("flags", ULONG), ("capabilities", ULONG), ("_padding", ULONG)]


SYSTEM_DEVICE_ENUM = GUID("{62BE5D10-60EB-11D0-BD3B-00A0C911CE86}")
VIDEO_INPUT_CATEGORY = GUID("{860BB310-5D01-11D0-BD3B-00A0C911CE86}")
BASE_FILTER = GUID("{56A86895-0AD4-11CE-B03A-0020AF0BA770}")
CAMERA_CONTROL = GUID("{C6E13370-30AC-11D0-A18C-00A0C9118956}")
PRIVACY_PROPERTY = 8
PROPERTY_GET = 1


def shutter_reader(index):
    """Use the same DirectShow device ordering as OpenCV's DSHOW backend."""
    try:
        enumerator = CreateObject(SYSTEM_DEVICE_ENUM, interface=ICreateDevEnum)
        devices = enumerator.CreateClassEnumerator(byref(VIDEO_INPUT_CATEGORY), 0)
        if not devices:
            return None
        if index:
            devices.Skip(index)
        moniker, fetched = devices.Next(1)
        if not fetched:
            return None
        camera = moniker.BindToObject(None, None, byref(BASE_FILTER))
        control = camera.QueryInterface(IKsControl)
    except COMError:
        return None

    def read():
        request = CameraControlProperty(CAMERA_CONTROL, PRIVACY_PROPERTY, PROPERTY_GET)
        result = CameraControlProperty()
        try:
            size = control.KsProperty(byref(request), sizeof(request), byref(result), sizeof(result))
        except COMError:
            return None
        if size == sizeof(LONG):
            value = result.property_set.Data1
        elif size >= CameraControlProperty.value.offset + sizeof(LONG):
            value = result.value
        else:
            return None
        return bool(value) if value in (0, 1) else None

    return read if read() is not None else None
