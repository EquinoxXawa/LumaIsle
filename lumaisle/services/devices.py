# -*- coding: utf-8 -*-
"""无线/无线外设电量（只读）：读取 Windows 为蓝牙/HID 设备报告的电量。"""
from __future__ import annotations

import json
import subprocess
import threading
import ctypes
import time

from PySide6 import QtCore

_PS = r"""
$ErrorActionPreference='SilentlyContinue'
$out=@()
$devs=Get-PnpDevice -PresentOnly | Where-Object {
  $_.FriendlyName -and ($_.Class -in @('Bluetooth','HIDClass','Mouse','Keyboard'))
}
foreach($d in $devs){
  $b=$null
  foreach($k in @('{104EA319-6EE2-4701-BD47-8DDBF425BBC2} 2','DEVPKEY_Device_BatteryLevel')){
    $p=Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName $k -ErrorAction SilentlyContinue
    if($p -and $p.Data -ne $null){
      try { $v=[int]$p.Data } catch { continue }
      if($v -ge 0 -and $v -le 100){ $b=$v; break }
    }
  }
  if($b -ne $null){
    $out += [pscustomobject]@{name=[string]$d.FriendlyName; level=$b;
      kind=$(if($d.Class -eq 'Bluetooth'){'蓝牙'}else{'HID'})}
  }
}
ConvertTo-Json -InputObject @($out) -Compress
"""


class DeviceBatteryService(QtCore.QObject):
    updated = QtCore.Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: list[dict] = []
        self._busy = False
        self._interval = 45.0
        self._generation = 0
        self._last = 0.0
        self.should_pause = lambda: False
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(int(self._interval * 1000))
        self._timer.timeout.connect(self.refresh)

    def start(self):
        self.refresh()
        self._timer.start()

    def stop(self):
        self._generation += 1
        self._timer.stop()
        self.items=[]

    def wake(self):
        if not self._timer.isActive():return
        if not self._busy and time.monotonic() - self._last > 12:
            self.refresh()

    def refresh(self):
        if self._busy:
            return
        if self.should_pause():
            return
        self._timer.setInterval(max(15, int(self._interval)) * 1000)
        self._busy = True
        self._last = time.monotonic()
        threading.Thread(target=self._poll, name="lumaisle-devices", daemon=True).start()

    def _poll(self):
        ticket=self._generation
        rows: list[dict] = []
        try:
            r = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _PS],
                capture_output=True, timeout=18, creationflags=0x08000000)
            text = (r.stdout or b"").decode("utf-8", "replace").strip()
            if text:
                data = json.loads(text)
                if isinstance(data, dict):
                    data = [data]
                for x in data or []:
                    try:
                        lvl = int(x.get("level"))
                    except Exception:
                        continue
                    if 0 <= lvl <= 100:
                        rows.append({"name": str(x.get("name") or "无线设备"),
                                     "level": lvl, "kind": str(x.get("kind") or "无线")})
        except Exception:
            rows = []
        # Xbox / XInput 手柄电量（标准接口，不依赖厂商私有协议）
        try:
            xin = ctypes.windll.xinput1_4
            class _BAT(ctypes.Structure):
                _fields_ = [("BatteryType", ctypes.c_ubyte), ("BatteryLevel", ctypes.c_ubyte)]
            levels = {0: 5, 1: 25, 2: 60, 3: 100}
            for slot in range(4):
                bi = _BAT()
                if xin.XInputGetBatteryInformation(slot, 0, ctypes.byref(bi)) == 0:
                    if bi.BatteryType not in (0, 1):
                        lvl = levels.get(bi.BatteryLevel, 50)
                        rows.append({"name": f"Xbox 手柄 {slot + 1}", "level": lvl, "kind": "手柄"})
        except Exception:
            pass
        if ticket!=self._generation:
            self._busy=False
            return
        self.items = rows
        # 有设备 30s 刷新；无设备/失败时指数退避到 5 分钟，减少 PowerShell 启动。
        if rows:
            self._interval = 30.0
        else:
            self._interval = min(300.0, max(60.0, self._interval * 2.0))
        self._busy = False
        self.updated.emit(list(rows))
