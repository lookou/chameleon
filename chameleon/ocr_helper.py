"""文字识别组件（正式安装包自带，也可用签名组件包单独更新）。单独一个进程运行，不进主程序。

从标准输入读任务，逐页把结果写到标准输出（一行一个 JSON）。不写任何文件，不联网。
模型是 PaddleOCR 的 PP-OCRv4 中文模型（ONNX，随组件打包）。

用法：
  ocr_helper --version
  ocr_helper --selftest
  echo '{"tasks": [["a.pdf", 0]], "threads": 2, "dpi": 150}' | ocr_helper
输出每页：{"pdf": …, "page": 0, "lines": [[文字, [x0, y0, x1, y1], 置信度], …]}，坐标是 PDF 点、左上角为原点。
"""
import json
import os
import sys

PROTOCOL = "1"            # 和主程序之间的协议版本
HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))


def engine(threads=2):
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=threads, inter_op_num_threads=1)


def recognize(eng, img, scale):
    res, _ = eng(img)
    out = []
    for box, text, score in res or []:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        out.append([text, [round(min(xs) / scale, 2), round(min(ys) / scale, 2),
                           round(max(xs) / scale, 2), round(max(ys) / scale, 2)], round(float(score), 4)])
    return out


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def selftest():
    """识别组件自带的一张虚构图片。"""
    import cv2
    path = next((p for p in (os.path.join(HERE, "ocr_selftest.png"), os.path.join(HERE, "_internal", "ocr_selftest.png"),
                             os.path.join(HERE, "..", "packaging", "ocr_selftest.png")) if os.path.isfile(p)), None)
    if not path:
        return {"ok": False, "error": "缺少自检图片"}
    img = cv2.imread(path)                      # BGR，和识别库要的一样
    text = "".join(x[0] for x in recognize(engine(), img, 1.0))
    ok = "审计" in text and "2025" in text
    return {"ok": ok, "chars": len(text)}


def main():
    if "--version" in sys.argv:
        emit({"version": PROTOCOL, "model": "PP-OCRv4"})
        return 0
    if "--selftest" in sys.argv:
        try:
            r = selftest()
        except Exception as e:
            r = {"ok": False, "error": type(e).__name__}
        emit(r)
        return 0 if r["ok"] else 1
    job = json.loads(sys.stdin.read() or "{}")
    import pypdfium2 as pdfium
    eng = engine(int(job.get("threads", 2)))
    scale = float(job.get("dpi", 150)) / 72
    docs = {}
    for pdf, page in job.get("tasks", []):
        try:
            if pdf not in docs:
                docs[pdf] = pdfium.PdfDocument(pdf)
            img = docs[pdf][page].render(scale=scale).to_numpy()
            emit({"pdf": pdf, "page": page, "lines": recognize(eng, img, scale)})
        except Exception as e:
            emit({"pdf": pdf, "page": page, "error": type(e).__name__})
    emit({"done": True})
    return 0


if __name__ == "__main__":
    sys.exit(main())
