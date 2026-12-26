"""火山引擎（豆包）语音合成 3.0，HTTP 流式（用 curl 发请求，这台机器上 Python 自带的 SSL 握手不稳定）。
密钥只从环境变量 VOLC_KEY 读取，不写进任何文件。"""
import base64
import json
import os
import subprocess
import sys
import urllib.parse
import uuid
import wave

URL = "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/%s/streaming"


def tts(text, voice, out, speed=1.0, instructions=None, rate=24000, session=None):
    """out 以 .wav 结尾时取 PCM 包成 WAV（好算时长），否则 MP3。"""
    wav = str(out).endswith(".wav")
    fmt = {"format": "pcm", "sample_rate": rate} if wav else {"format": "mp3", "sample_rate": rate, "bit_rate": 160000}
    body = {"text": text, "output_format": fmt, "voice_settings": {"speed": speed}}
    if instructions:
        body["voice_settings"]["instructions"] = instructions
    if session:
        body["session_id"] = session
    r = subprocess.run(["curl", "-s", "--max-time", "120", "-X", "POST", URL % urllib.parse.quote(voice, safe=""),
                        "-H", "X-Api-Key: " + os.environ["VOLC_KEY"], "-H", "Content-Type: application/json",
                        "-H", "X-Request-Id: " + str(uuid.uuid4()), "--data-binary", "@-"],
                       input=json.dumps(body).encode("utf-8"), capture_output=True)
    if r.returncode:
        raise RuntimeError("curl exit %d" % r.returncode)
    audio = bytearray()
    for line in r.stdout.splitlines():
        if not line.strip():
            continue
        ev = json.loads(line)
        if ev.get("event") == "error" or "error" in ev:
            raise RuntimeError(json.dumps(ev.get("error"), ensure_ascii=False))
        if "audio" in ev:
            audio += base64.b64decode(ev["audio"])
    if not audio:
        raise RuntimeError("no audio")
    if wav:
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(audio))
    else:
        with open(out, "wb") as f:
            f.write(audio)
    return out


if __name__ == "__main__":
    voice, text, out = sys.argv[1], sys.argv[2], sys.argv[3]
    try:
        print(tts(text, voice, out, speed=1.05, instructions=["语气自然亲切、自信从容，像在给同事介绍一款好用的工具"]))
    except Exception as e:
        print("FAIL", voice, e)
