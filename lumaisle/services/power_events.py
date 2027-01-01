"""Windows 电源广播：系统上报内屏亮度与节电状态，不额外轮询显示器。"""
import ctypes as c
import uuid
from ctypes import wintypes as w

BRIGHTNESS = uuid.UUID('8ffee2c6-2d01-46be-adb9-398addc5b4ff').bytes_le
SAVER = uuid.UUID('e00958c0-c213-4ace-ac77-fecced2eeea5').bytes_le


class PowerEvents:
    def __init__(self):
        self.handles = []
        self.values = {}

    def register(self, hwnd):
        if self.handles:
            return
        lib = c.windll.user32
        register = lib.RegisterPowerSettingNotification
        register.argtypes = [w.HANDLE, c.c_void_p, w.DWORD]
        register.restype = w.HANDLE
        for raw in (BRIGHTNESS, SAVER):
            buf=c.create_string_buffer(raw)
            h=register(hwnd,buf,0)
            if h:
                self.handles.append(h)

    def stop(self):
        for h in self.handles:
            c.windll.user32.UnregisterPowerSettingNotification(w.HANDLE(h))
        self.handles.clear()

    def handle(self, address):
        if not address:
            return None
        data=c.string_at(address,20)
        key=data[:16]
        if key not in (BRIGHTNESS,SAVER) or int.from_bytes(data[16:],'little')!=4:
            return None
        value=c.c_uint32.from_address(address+20).value
        previous=self.values.get(key)
        self.values[key]=value
        if previous is not None and previous!=value:
            if key==BRIGHTNESS and value<=100:
                return 'brightness',value
            if key==SAVER and value<=1:
                return 'saver',value
        return None
