import ctypes as c
import pathlib
import uuid

class GUID(c.Structure):
    _fields_ = [("a",c.c_uint32),("b",c.c_uint16),("c",c.c_uint16),("d",c.c_ubyte*8)]

def guid(s):
    return GUID.from_buffer_copy(uuid.UUID(s).bytes_le)

def method(obj, index, restype, *args):
    table = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p))).contents
    return c.WINFUNCTYPE(restype, c.c_void_p, *args)(table[index])

dll = c.WinDLL(str(pathlib.Path(__file__).parent.parent / "FileLensShell.dll"))
get_factory = dll.DllGetClassObject
get_factory.argtypes = [c.POINTER(GUID), c.POINTER(GUID), c.POINTER(c.c_void_p)]
get_factory.restype = c.c_long
clsid = guid("950bf11a-8710-4830-87c6-cf8171e63071")
factory_iid = guid("00000001-0000-0000-c000-000000000046")
command_iid = guid("a08ce4d0-fa25-44ab-b57c-c7b1c323e0b9")
factory = c.c_void_p()
assert get_factory(c.byref(clsid), c.byref(factory_iid), c.byref(factory)) == 0
command = c.c_void_p()
create = method(factory, 3, c.c_long, c.c_void_p, c.POINTER(GUID), c.POINTER(c.c_void_p))
assert create(factory, None, c.byref(command_iid), c.byref(command)) == 0
title = c.c_void_p()
get_title = method(command, 3, c.c_long, c.c_void_p, c.POINTER(c.c_void_p))
assert get_title(command, None, c.byref(title)) == 0
assert c.wstring_at(title) == "使用 FileLens 预览"
c.windll.ole32.CoTaskMemFree(c.c_void_p(title.value))
icon = c.c_void_p()
get_icon = method(command, 4, c.c_long, c.c_void_p, c.POINTER(c.c_void_p))
assert get_icon(command, None, None) < 0
assert get_icon(command, None, c.byref(icon)) == 0
resource = c.wstring_at(icon)
assert resource.endswith("FileLensShell.dll,-101"), resource
c.windll.ole32.CoTaskMemFree(c.c_void_p(icon.value))
large, small = c.c_void_p(), c.c_void_p()
extract = c.windll.shell32.ExtractIconExW
extract.argtypes = [c.c_wchar_p, c.c_int, c.POINTER(c.c_void_p), c.POINTER(c.c_void_p), c.c_uint]
assert extract(resource.rsplit(",", 1)[0], -101, c.byref(large), c.byref(small), 1) > 0
assert large.value and small.value
c.windll.user32.DestroyIcon.argtypes = [c.c_void_p]
c.windll.user32.DestroyIcon(large)
c.windll.user32.DestroyIcon(small)
state = c.c_int(-1)
get_state = method(command, 7, c.c_long, c.c_void_p, c.c_int, c.POINTER(c.c_int))
assert get_state(command, None, 0, c.byref(state)) == 0
assert state.value == 0  # ECS_ENABLED before selection arrives
# IShellItemArray.GetCount is the eighth vtable entry.
count_value = 1
GETCOUNT = c.WINFUNCTYPE(c.c_long, c.c_void_p, c.POINTER(c.c_uint32))
@GETCOUNT
def count(this, value):
    value[0] = count_value
    return 0
table = (c.c_void_p * 8)()
table[7] = c.cast(count, c.c_void_p).value
array = c.pointer(c.cast(table, c.POINTER(c.c_void_p)))
assert get_state(command, c.cast(array, c.c_void_p), 0, c.byref(state)) == 0
assert state.value == 0  # ECS_ENABLED
count_value = 2
assert get_state(command, c.cast(array, c.c_void_p), 0, c.byref(state)) == 0
assert state.value == 2  # ECS_HIDDEN
method(command, 2, c.c_ulong)(command)
method(factory, 2, c.c_ulong)(factory)
assert dll.DllCanUnloadNow() == 0
print("COM icon path, embedded large/small icons, title, selection and unload checks passed")
