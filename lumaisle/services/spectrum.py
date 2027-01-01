"""可见的音乐胶囊按需获取系统输出四段能量。没有麦克风路径，不写文件。"""
import ctypes
import threading
import time


def analyze(samples, rate):
    import numpy as np
    data = np.asarray(samples, dtype=np.float32)
    if data.ndim > 1:
        data = data.mean(axis=1)
    n = len(data)
    if n < 32 or not np.isfinite(data).all():
        return (0.,)*4
    spectrum = np.abs(np.fft.rfft((data-data.mean())*np.hanning(n))) * (4./n)
    edges = [max(1, round(hz*n/rate)) for hz in (30, 180, 800, 3200, 15000)]
    levels = [np.linalg.norm(spectrum[a:b]) for a, b in zip(edges, edges[1:])]
    return tuple(float(v) for v in np.clip((20*np.log10(np.maximum(levels, 1.e-6))+62)/58, 0, 1))


class Spectrum:
    """频谱仅存四个数字。设备切换或读取异常时退回原峰值，稍后重开。"""
    def __init__(self):
        self._stop = threading.Event()
        self._thread = None
        self._latest = (0., None)
        self._retry = 0.

    def enable(self, enabled):
        if not enabled:
            self._stop.set()
            self._latest = (0., None)
        elif time.monotonic() >= self._retry and not (self._thread and self._thread.is_alive()):
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._run, daemon=True, name="LumaSpectrum")
            self._thread.start()

    def read(self):
        stamp, values = self._latest
        if not self._stop.is_set() and time.monotonic()-stamp < .35:
            return values

    def close(self):
        self.enable(False)
        if self._thread:
            self._thread.join(.45)

    def _run(self):
        ole = ctypes.windll.ole32
        # 使用独立 STA。SoundCard 首次导入会尝试初始化 MTA；STA 下其兼容路径不接管
        # 当前线程的 COM 生命周期，避免重复 MTA 初始化的 S_FALSE 被误报为失败。
        initialized = ole.CoInitializeEx(None, 2) in (0, 1)
        try:
            self._capture()
        except Exception:
            self._retry = time.monotonic()+25.
        finally:
            self._latest = (0., None)
            if initialized:
                ole.CoUninitialize()

    def _capture(self):
        from ..live.audio import _pick_device
        import soundcard
        device = _pick_device('loopback', '')
        if not getattr(device, 'isloopback', False) or self._stop.is_set():
            return
        rate = int(getattr(device, 'samplerate', None) or 48000)
        block = round(rate*.04)
        check_at = time.monotonic()+4
        # 驱动缓冲与分析步长分开：为设备切换和 UI 高负载保留余量，仍按 40ms 取样。
        with device.recorder(samplerate=rate, channels=None, blocksize=block*4) as stream:
            while not self._stop.is_set():
                chunk = stream.record(numframes=block)
                if self._stop.is_set():
                    break
                self._latest = (time.monotonic(), analyze(chunk, rate))
                if time.monotonic() >= check_at:
                    if device.id != soundcard.default_speaker().id:
                        break
                    check_at = time.monotonic()+4
