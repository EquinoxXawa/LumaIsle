"""Render LumaIsle earcons from scratch (NumPy, offline, no samples).

The short bright contact identifies the material. The number, spacing and
shape of contacts identify the action. 'mist' and 'wood' are stable config
keys and filenames, not names of the former sound designs.
"""
from pathlib import Path
import wave

import numpy as np

RATE = 48000
OUT = Path(__file__).resolve().parents[1] / 'assets' / 'cues'
MS = RATE // 1000

# Gesture scores: offset in ms, instrument, frequency in Hz, decay time in ms,
# relative amplitude. Durations describe exponential decay, NOT note lengths.
# Mist: a drop with a tiny satellite, short air or light catching the rim.
# Wood: the travel, contact and release of a small magnetic mechanism.
SCORES = {
    'mist': {
        'message': [(0, 'drop', 782, 23, 1), (13, 'glint', 1940, 12, .23)],
        'mail': [(0, 'leaf', 2050, 64, .40), (37, 'drop', 701, 25, .65),
                 (96, 'glass', 1110, 50, .83)],
        'done': [(0, 'drop', 694, 33, .86), (88, 'glass', 1041, 65, .80),
                 (114, 'glint', 2086, 39, .21)],
        'need': [(0, 'glass', 942, 35, .84), (167, 'glass', 947, 38, 1)],
        'download': [(0, 'glint', 1744, 18, .42), (34, 'drop', 888, 21, .65),
                     (103, 'seal', 559, 33, 1)],
        'device': [(0, 'key', 710, 13, .51), (29, 'snap', 1150, 13, .50),
                   (54, 'glass', 860, 36, .90)],
        'privacy': [(0, 'seal', 795, 29, .90), (58, 'glint', 1830, 15, .47),
                    (195, 'glass', 914, 52, 1)],
        'proxy': [(0, 'leaf', 1450, 93, .52), (27, 'tap', 622, 16, .57),
                  (70, 'drop', 1060, 19, .87)],
        'translate': [(0, 'glass', 846, 38, .89), (28, 'leaf', 2050, 70, .31),
                      (59, 'glint', 1693, 31, .49)],
    },
    'wood': {
        'message': [(0, 'key', 670, 14, 1), (6, 'snap', 1370, 7, .36)],
        'mail': [(0, 'leaf', 2360, 78, .51), (43, 'snap', 1210, 9, .48),
                 (94, 'key', 826, 22, 1)],
        'done': [(0, 'tap', 602, 19, .72), (60, 'key', 968, 28, .90),
                 (69, 'glint', 1940, 22, .29)],
        'need': [(0, 'key', 885, 18, .86), (146, 'key', 900, 22, 1),
                 (159, 'snap', 1390, 8, .43)],
        'download': [(0, 'snap', 1376, 10, .54), (38, 'seal', 553, 25, .97),
                     (51, 'key', 761, 12, .32)],
        'device': [(0, 'snap', 1150, 11, .77), (28, 'key', 773, 14, .94),
                   (87, 'tap', 1180, 12, .39)],
        'privacy': [(0, 'key', 688, 23, .91), (42, 'snap', 1670, 10, .55),
                    (188, 'seal', 810, 28, 1)],
        'proxy': [(0, 'leaf', 1580, 100, .49), (13, 'snap', 1250, 9, .47),
                  (87, 'snap', 994, 13, .72)],
        'translate': [(0, 'tap', 860, 18, .87), (36, 'snap', 1560, 12, .47),
                      (65, 'leaf', 1750, 48, .28)],
    },
}

# Resonant modes (frequency ratio, pressure, relative decay). Nonharmonic
# components are deliberately short so the upper register doesn't whistle.
MODES = {
    'drop': ((1, 1, 1), (2.03, .38, .56), (2.85, .23, .32), (4.08, .14, .24)),
    'glass': ((1, 1, 1), (2.007, .43, .69), (2.69, .19, .47), (3.91, .12, .19)),
    'glint': ((1, 1, 1), (1.47, .32, .48), (2.1, .13, .33)),
    'key': ((1, 1, 1), (1.63, .52, .7), (2.67, .68, .68), (4.36, .41, .36)),
    'tap': ((1, 1, 1), (1.95, .61, .55), (3.1, .38, .38), (4.4, .28, .35)),
    'snap': ((1, .69, 1), (1.85, .68, .86), (2.43, .63, .46), (3.57, .27, .39)),
    'seal': ((1, 1, 1), (1.51, .43, .56), (2.48, .59, .38), (3.91, .28, .36)),
}
# RMS energy referred to a fixed 400ms window, before limiting.
LEVELS = {'message': -34., 'mail': -31., 'done': -29.7, 'need': -29.,
          'download': -31.7, 'device': -32., 'privacy': -28.4, 'proxy': -33., 'translate': -32.}


def texture(rng, n, center, spread):
    hz = np.fft.rfftfreq(n, 1/RATE)
    band = np.exp(-.5*((hz-center)/spread)**2) * np.minimum(1., hz/650)**2
    noise = np.fft.irfft(np.fft.rfft(rng.normal(size=n))*band, n=n)
    return noise / max(noise.std(), 1e-9)


def contact(rng, material, freq, decay):
    if material == 'leaf':
        # A folded paper sound: two soft pressure crests, no pitch.
        n = MS*decay
        u = np.linspace(0., 1., n)
        flutter = (.68+.32*np.cos(11*u)) * np.sin(np.pi*u)**1.35
        return texture(rng, n, freq, 850)*flutter*.43
    t = np.arange(MS*decay*6)/RATE
    attack = {'glass': .005, 'drop': .0031, 'glint': .0032, 'seal': .0026}.get(material, .0017)
    body = np.zeros_like(t)
    for ratio, gain, length in MODES[material]:
        # Only water has a tiny curved pressure change in its first 12 ms.
        cycle = freq*ratio*t
        if material == 'drop':
            cycle -= freq*ratio*.0018*(1-np.exp(-t/.009))
        body += gain*np.exp(-t*1000/(length*decay))*np.sin(2*np.pi*cycle+rng.uniform(-1.2,1.2))
    # A brief low-mid contact gives each strike weight without a lingering bass pad.
    if material not in ('glint', 'snap'):
        mass = 403. + 18*np.sin(freq*.06)
        depth = .51 if material in ('glass', 'drop') else .78
        body += depth*np.sin(2*np.pi*mass*t)*np.exp(-t/(.019 if material=='glass' else .011))
    amount = {'snap': .46, 'key': .32, 'tap': .22, 'seal': .17, 'drop': .065}.get(material, .042)
    air = texture(rng, len(t), 2390 if material != 'glint' else 3200, 980)
    body += air*amount*np.exp(-t/.006)
    body *= np.sin(np.minimum(1.,t/attack)*np.pi/2)**2
    # Gentle compression of the contact only; keep its definition at low volumes.
    return np.tanh(body*1.1)


def render(bank, event):
    rng = np.random.default_rng(int.from_bytes((bank+event).encode(), 'little'))
    layers = [(offset, gain*contact(rng, shape, freq, decay))
              for offset, shape, freq, decay, gain in SCORES[bank][event]]
    samples = np.zeros(max(offset*MS+len(layer) for offset, layer in layers)+MS*16)
    for offset, layer in layers:
        start = MS*(offset+2)
        samples[start:start+len(layer)] += layer
    # Tight, dry image. No room wash, sub-bass pad or delayed duplicate.
    freq = np.fft.rfftfreq(len(samples), 1/RATE)
    filt = 1 / np.sqrt(1+(350/np.maximum(freq, 1))**8)
    filt /= np.sqrt(1+(freq/4850)**10)
    filt *= 1-.19*np.exp(-.5*((freq-3280)/580)**2)
    samples = np.fft.irfft(np.fft.rfft(samples)*filt, n=len(samples))
    energy = 10**(LEVELS[event]/20)*np.sqrt(.4*RATE)
    # Limit the steepest transition as well as the absolute peak. Preserve the
    # contact texture, rather than hard clipping individual samples.
    samples *= min(energy/max(1e-8, np.linalg.norm(samples)), .246/max(abs(samples)),
                   .052/max(abs(np.diff(samples))))
    samples[:MS] = 0
    samples[MS:2*MS] *= np.sin(np.linspace(0, np.pi/2, MS))**2
    samples[-MS*15:] *= np.cos(np.linspace(0, np.pi/2, MS*15))**2
    return np.rint(samples*32767).astype('<i2')


def build(dest):
    dest.mkdir(exist_ok=True, parents=True)
    for bank, events in SCORES.items():
        for key in events:
            name = key if bank == 'mist' else f'{bank}-{key}'
            with wave.open(str(dest/f'{name}.wav'), 'wb') as wav:
                wav.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
                wav.writeframes(render(bank, key).tobytes())


if __name__ == '__main__':
    build(OUT)
