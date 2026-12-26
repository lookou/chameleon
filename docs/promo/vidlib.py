"""录视频用的小工具：把 QImage 帧写进 ffmpeg、配音（火山引擎豆包 3.0；没有密钥时用 macOS 的 Ting-Ting）、字幕分句、混音。"""
import hashlib
import json
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1] / "build" / "promo"
FFMPEG = os.environ.get("FFMPEG") or str(next(WORK.glob("vid/lib/python3*/site-packages/imageio_ffmpeg/binaries/ffmpeg-*")))
W, H, FPS = 1920, 1080, 20
VOICE = os.environ.get("VOLC_VOICE", "multi_female_zhixingnv_v3_uranus_bigtts")
STYLE = ["语气自然亲切、自信从容，像在给同事介绍一款好用的工具，语速适中，有轻重缓急"]
CACHE = WORK / "voice_cache"


class Pipe:
    def __init__(self, path):
        self.path = path
        self.p = subprocess.Popen([FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                   "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-",
                                   "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", str(path)],
                                  stdin=subprocess.PIPE)
        self.n = 0
        self.last = None

    @property
    def t(self):
        return self.n / FPS

    def write(self, img, times=1):
        from PySide6.QtGui import QImage
        img = img.convertToFormat(QImage.Format_RGB888)
        assert img.width() == W and img.height() == H, (img.width(), img.height())
        b = bytes(img.constBits())[: W * H * 3] if img.bytesPerLine() == W * 3 else b"".join(
            bytes(img.constScanLine(y))[: W * 3] for y in range(H))
        self.last = img
        for _ in range(times):
            self.p.stdin.write(b)
            self.n += 1

    def hold(self, secs):
        if self.last is not None and secs > 0:
            self.write(self.last, max(1, round(secs * FPS)))

    def close(self):
        self.p.stdin.close()
        self.p.wait()


def chunks(text, most=18):
    """把一句配音切成字幕：按标点分，短的并起来，每屏不超过 most 个字；标点换成空格（中文字幕的习惯）。"""
    parts = [p for p in re.split(r"[，。！？；：、,.!?;:]", text) if p.strip()]
    out = []
    for p in parts:
        p = p.strip()
        if out and len(out[-1]) + len(p) + 1 <= most and not out[-1].endswith("？"):
            out[-1] += "　" + p
        else:
            out.append(p)
    return out


class Voice:
    """每句话生成一段配音，记下从第几秒开始。生成过的句子缓存起来，改了别的句子不会重新收费。"""

    def __init__(self, folder, session=None):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        CACHE.mkdir(parents=True, exist_ok=True)
        self.lines = []
        self.session = session

    def _make(self, text, f):
        h = hashlib.sha1(("%s|%s|%s" % (VOICE, STYLE, text)).encode("utf-8")).hexdigest()[:16]
        c = CACHE / (h + ".wav")
        if not c.exists() and not os.environ.get("VOLC_KEY"):
            subprocess.run(["say", "-v", "Ting-Ting", "-r", "200", "-o", str(f), "--data-format=LEI16@22050", text], check=True)
            return
        if not c.exists():
            sys.path.insert(0, str(HERE))
            import volc
            err = None
            for _ in range(3):
                try:
                    volc.tts(text, VOICE, str(c), speed=1.05, instructions=STYLE, session=self.session)
                    err = None
                    break
                except Exception as e:  # 网络偶尔超时：重试
                    err = e
            if err:
                raise err
        f.write_bytes(c.read_bytes())

    def say(self, start, text):
        f = self.dir / ("%03d.wav" % len(self.lines))
        self._make(text, f)
        with wave.open(str(f)) as a:
            dur = a.getnframes() / a.getframerate()
        self.lines.append((start, str(f), text, dur))
        return dur

    def caption_at(self, t):
        """t 秒时该显示的字幕（按字数比例估算每屏的时间）。"""
        for start, _, text, dur in reversed(self.lines):
            if start <= t:
                if t > start + dur + 0.6:
                    return ""
                cs = chunks(text)
                total = sum(len(c) for c in cs) or 1
                k = (t - start) / max(dur, 0.1) * total
                acc = 0
                for c in cs:
                    acc += len(c)
                    if k < acc:
                        return c
                return cs[-1]
        return ""

    def save(self, path):
        Path(path).write_text(json.dumps(self.lines, ensure_ascii=False, indent=1), encoding="utf-8")


def mux(video, lines, out):
    """把配音按时间点混进视频。"""
    args = [FFMPEG, "-y", "-loglevel", "error", "-i", str(video)]
    parts = []
    for i, line in enumerate(lines):
        start, f = line[0], line[1]
        args += ["-i", f]
        ms = int(start * 1000)
        parts.append("[%d:a]aresample=44100,adelay=%d|%d[a%d]" % (i + 1, ms, ms, i))
    mix = "".join("[a%d]" % i for i in range(len(lines)))
    fc = ";".join(parts) + ";%samix=inputs=%d:normalize=0:dropout_transition=0,volume=1.3[aout]" % (mix, len(lines))
    args += ["-filter_complex", fc, "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
             "-movflags", "+faststart", str(out)]
    subprocess.run(args, check=True)


def font(px, bold=False):
    from PySide6.QtGui import QFont
    f = QFont("PingFang SC")
    f.setPixelSize(px)
    f.setBold(bold)
    return f
