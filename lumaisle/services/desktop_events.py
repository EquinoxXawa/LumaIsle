"""本地设备与资源变化。无探测流量、不取位置；仅比较设备/卷元数据。"""
from __future__ import annotations

import ctypes
import time
import psutil
from PySide6 import QtCore, QtGui

from ..core.bg import run_bg
from ..core.config import cfg


def snapshot(check_space):
    k = ctypes.windll.kernel32
    mask = k.GetLogicalDrives()
    removable, low = {}, {}
    for j in range(26):
        if not mask & (1<<j):
            continue
        root = chr(j+65)+':\\'
        kind = k.GetDriveTypeW(root)
        if kind not in (2,3) or not check_space and kind != 2:
            continue
        try:
            usage = psutil.disk_usage(root)
        except OSError:
            continue
        if kind == 2:
            removable[root] = usage.free,usage.total
        if check_space:
            low[root] = usage.free, usage.percent
    # Windows NCSI 本地汇总信息，不发起额外联网测试或读取 Wi-Fi 位置。
    connected = None
    try:
        if ctypes.windll.iphlpapi.GetNetworkConnectivityHint is not None:
            class Hint(ctypes.Structure):
                _fields_ = [('level',ctypes.c_int),('cost',ctypes.c_int),('bits',ctypes.c_uint32)]
            hint = Hint()
            if ctypes.windll.iphlpapi.GetNetworkConnectivityHint(ctypes.byref(hint)) == 0:
                connected = hint.level
    except (AttributeError,OSError):
        pass
    try:
        battery = psutil.sensors_battery()
    except OSError:
        battery = None
    return connected,removable,low,battery


class DesktopEvents(QtCore.QObject):
    changed = QtCore.Signal(str,str,str,object)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.timer = QtCore.QTimer(self,interval=600,timeout=self.poll)
        self.running = self.busy = False
        self.last_space = self.last_check = -100.
        self.states = {}
        self.disk_low = set()
        self.keys = {}
        self.pressure = {}
        self.warnings = set()
        self.last_weather = {}
        self.last_mail = {}
        self.due = None

    def start(self):
        self.running = True
        self.timer.start()
        self.poll()
        app = QtGui.QGuiApplication.instance()
        app.screenAdded.connect(self._added)
        app.screenRemoved.connect(self._removed)

    def stop(self):
        self.running = False
        self.timer.stop()
        app = QtGui.QGuiApplication.instance()
        if app:
            app.screenAdded.disconnect(self._added)
            app.screenRemoved.disconnect(self._removed)

    def _added(self, screen):
        size = screen.size()*screen.devicePixelRatio()
        rate = screen.refreshRate()
        self.changed.emit('display','已连接显示器',f'{screen.model() or screen.name()} · {size.width()} × {size.height()}'
                          +(f' · {rate:.1f} Hz' if rate>0 else ''),None)

    def _removed(self, screen):
        self.changed.emit('display','已断开显示器',screen.model() or screen.name(),None)

    def poll(self):
        if self.due and time.time()>=self.due[0]:
            _, text = self.due
            self.due = None
            self.changed.emit('reminder','到时间了',text,None)
        if not cfg.get('signals.enabled',True):
            return
        if cfg.get('signals.keyboard',False):
            for key,name in ((20,'Caps Lock'),(144,'Num Lock'),(145,'Scroll Lock')):
                value = bool(ctypes.windll.user32.GetKeyState(key)&1)
                if self.keys.get(key,value) != value:
                    self.changed.emit('keyboard',name,name+(' 已开启' if value else ' 已关闭'),None)
                self.keys[key] = value
        else:
            self.keys.clear()
        now=time.monotonic()
        if self.busy or now-self.last_check<5:
            return
        self.busy = True
        self.last_check = now
        full = now-self.last_space>=60
        if full:
            self.last_space = now
        run_bg(snapshot,full,on_done=self._done,on_error=lambda _:self._done(None))

    def _done(self,row):
        self.busy = False
        if not self.running or row is None:
            return
        level,drives,low,battery=row
        if level in (1,2,3,4):
            old=self.states.get('net')
            if old is not None and old!=level:
                text={1:'网络已断开',2:'仅本地连接',3:'互联网已连接',4:'网络访问受限'}
                if level:
                    self.changed.emit('network',text[level],'Windows 网络连接状态已变化',None)
            self.states['net']=level
        previous=self.states.get('drives',drives)
        for root in drives.keys()-previous.keys():
            free,total=drives[root]
            self.changed.emit('storage','移动存储已连接',f'{root[:2]}   可用 {free/2**30:.1f} / {total/2**30:.1f} GB',root)
        for root in previous.keys()-drives.keys():
            self.changed.emit('storage','移动存储已移除',root[:2],None)
        self.states['drives']=drives
        for root,(free,pct) in low.items():
            if pct<90 or free>8*2**30:
                self.disk_low.discard(root)
            if pct>=95 and free<5*2**30 and root not in self.disk_low:
                self.disk_low.add(root)
                self.changed.emit('storage','磁盘空间不足',f'{root[:2]}   剩余 {free/2**30:.1f} GB',root)
        if battery:
            old = self.states.get('battery',battery)
            self.states['battery']=battery
            label = ''
            if old.power_plugged != battery.power_plugged:
                label = '已接入电源' if battery.power_plugged else '正在使用电池'
            elif old.percent<100<=battery.percent:
                label = '电池已充满'
            elif not battery.power_plugged and old.percent>20>=battery.percent:
                label = '电池电量不足'
            if label:
                text=f'剩余电量 {battery.percent:.0f}%'
                if battery.secsleft>0:
                    text+=f' · 预计可用 {battery.secsleft//60} 分钟'
                self.changed.emit('power',label,text,battery.percent/100.)

    def radio(self,state):
        if state.get('wifi_available'):
            ssid=state.get('wifi_ssid') or ''
            new=(state.get('wifi_on'),ssid)
            if self.states.get('wifi',new)!=new:
                strength=state.get('wifi_signal')
                self.changed.emit('wifi','Wi-Fi 已开启' if new[0] else 'Wi-Fi 已关闭',
                                  (ssid+(f' · {strength}%' if strength else '')) or '无线开关状态已变化',None)
            self.states['wifi']=new

    def perf(self,state):
        now=time.monotonic()
        for key,name in [('cpu','CPU'),('mem_pct','内存'),('gpu','GPU')]:
            value=state.get(key)
            if value is None or value<95:
                self.pressure.pop(key,None)
                if value is not None and value<85:
                    self.warnings.discard(key)
                continue
            start,last=self.pressure.get(key,(now,now))
            if now-last>12:
                start=now
            self.pressure[key]=(start,now)
            if now-start>=30 and key not in self.warnings:
                self.warnings.add(key)
                self.changed.emit('resource',name+' 持续高负载',f'占用 {value:.0f}% · 已持续至少 30 秒',None)

    def weather(self,state):
        if not state.get('ok') or state.get('stale'):
            return
        city=state.get('city') or state.get('name') or ''
        now=time.time()
        near=[h for h in state.get('hourly',[]) if now<h.get('time',0)<=now+3*3600]
        rain=max((h.get('pop') or 0 for h in near),default=0)
        temp=state.get('temp')
        old=self.last_weather.get(city)
        self.last_weather[city]=(rain,temp,now)
        if not old or now-old[2]>4*3600:
            return
        if old[0]<.7<=rain:
            self.changed.emit('weather','降水概率升高',f'{city} · 未来 3 小时预报降水概率达 {rain:.0%}',None)
        elif temp is not None and old[1] is not None and temp<=old[1]-5:
            self.changed.emit('weather','气温下降',f'{city} · {old[1]:.0f}° → {temp:.0f}°',None)

    def mail(self,result):
        for row in result.get('results',[]):
            user=row.get('user'),row.get('host')
            status=bool(row.get('error'))
            if self.last_mail.get(user,False)!=status:
                self.changed.emit('error' if status else 'mail','邮箱连接异常' if status else '邮箱已恢复连接',
                                  '请检查网络和邮箱授权状态' if status else '已恢复未读检查',None)
            self.last_mail[user]=status
