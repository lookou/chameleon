# Third-party software

The source code in this repository is licensed under Apache-2.0 (see `LICENSE`). The installers also bundle the components below, each under its own license. The full license texts ship with each package and can be found at the links.

## Main app

| Component | License | Notes |
|---|---|---|
| [Qt for Python (PySide6, shiboken6)](https://doc.qt.io/qtforpython-6/licenses.html) and Qt 6 | LGPL-3.0 | Dynamically linked. The installer keeps Qt as separate shared libraries, so users can replace them with their own builds (LGPL §4). |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) and [PDFium](https://pdfium.googlesource.com/pdfium/) | Apache-2.0 / BSD-3-Clause | |
| [cryptography](https://github.com/pyca/cryptography) and OpenSSL | Apache-2.0 or BSD-3-Clause; OpenSSL Apache-2.0 | |
| [openpyxl](https://foss.heptapod.net/openpyxl/openpyxl) | MIT | |
| [xlrd](https://github.com/python-excel/xlrd) | BSD | |
| [keyring](https://github.com/jaraco/keyring) | MIT | |
| [Python](https://docs.python.org/3/license.html) | PSF License | Bundled interpreter |
| [Lucide icons](https://lucide.dev/license) | ISC | Interface icon outlines are based on Lucide |

## Optional OCR add-on (separate download)

| Component | License |
|---|---|
| [RapidOCR](https://github.com/RapidAI/RapidOCR) with PaddleOCR PP-OCRv4 models | Apache-2.0 |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | MIT |
| [OpenCV (headless)](https://github.com/opencv/opencv) | Apache-2.0 |
| [NumPy](https://numpy.org/) | BSD-3-Clause |
| [Shapely](https://github.com/shapely/shapely) and GEOS | BSD-3-Clause / LGPL-2.1 (GEOS, dynamically linked) |
| [pyclipper](https://github.com/fonttools/pyclipper) | MIT |
| [PyYAML](https://pyyaml.org/) | MIT |
| [Pillow](https://python-pillow.org/) | MIT-CMU |
| [six](https://github.com/benjaminp/six), [tqdm](https://github.com/tqdm/tqdm) | MIT / MPL-2.0 and MIT |
