# 打包与分发

最终用户拿到的是安装包，不需要 Python。安装包只含程序本身，不含任何客户文件、词库或测试数据。安装后全程离线。

| 平台 | 产物 | 大小（约） |
|---|---|---|
| macOS | `dist/脱敏与还原-版本-mac-架构.dmg`（拖进“应用程序”） | 33 MB（装好后 86 MB） |
| Windows | `dist/脱敏与还原-版本-win-x64-setup.exe`，另有免安装 zip | 待实测 |

版本号只在 [version.py](../version.py) 里改。

## macOS
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements/base.txt -r requirements/build.txt -c packaging/constraints.txt
bash packaging/build_mac.sh
```
在哪种芯片的 Mac 上打，就出哪种架构的包（`x86_64` 或 `arm64`）。Intel 包在 Apple 芯片的 Mac 上也能用（经 Rosetta 转译，会慢一些）。需要 macOS 12 以上。

**签名。** 没有 Apple 开发者证书时只做临时签名，别的 Mac 第一次打开会提示“无法验证开发者”。解决办法：
- macOS 14 及以前：在“应用程序”里右键点该程序 →“打开”→“打开”；
- macOS 15 及以后：先双击一次，再到“系统设置 → 隐私与安全性”最下面点“仍要打开”；
- 或由 IT 执行：`xattr -dr com.apple.quarantine "/Applications/脱敏与还原.app"`。

有证书时（Apple Developer Program 年费 99 美元）：
```bash
xcrun notarytool store-credentials 审计脱敏 --apple-id … --team-id …   # 只做一次
MAC_SIGN_IDENTITY="Developer ID Application: 单位名称 (TEAMID)" MAC_NOTARY_PROFILE=审计脱敏 bash packaging/build_mac.sh
```
签名并公证后，用户双击就能打开，没有任何提示。

## Windows
在一台 Windows 10/11 电脑上（装好 Python 3.9 以上，可选装 [Inno Setup 6](https://jrsoftware.org/isinfo.php)）双击 `packaging\build_win.bat`。
- 有 Inno Setup：生成 `…-setup.exe`。默认装到当前用户目录，**不需要管理员权限**；可选桌面快捷方式；卸载时不删用户的项目和词库。
- 没有 Inno Setup：只生成免安装 zip，解压后双击 `脱敏与还原.exe`。

**签名。** 不签名时，第一次运行 Windows SmartScreen 可能提示“已保护你的电脑”，点“更多信息 → 仍要运行”。有代码签名证书时设置 `WIN_SIGN_PFX`、`WIN_SIGN_PASSWORD` 环境变量即可自动签名。

## 云端打包（可选）
代码放到 GitHub 后，在 Actions 里手动运行 `build`（[.github/workflows/build.yml](../.github/workflows/build.yml)），会先跑全部测试，再分别打出 Windows、macOS Intel、macOS Apple 芯片的安装包。只上传代码，不要上传任何客户文件。

## 自检
每次打包都会自动运行打好的程序做一遍自检，任何一项失败都不会生成安装包。用户电脑上也可以自己跑（IT 排查用）：
```
macOS:   "/Applications/脱敏与还原.app/Contents/MacOS/脱敏与还原" --selftest ~/Desktop/自检.txt
Windows: "%LOCALAPPDATA%\Programs\脱敏与还原\脱敏与还原.exe" --selftest %USERPROFILE%\Desktop\自检.txt
```
自检用虚构数据，在临时文件夹里依次检查：读 PDF、读写 Excel、多进程、映射表加解密、还原、系统钥匙串（只读，不写入）、主窗口。不碰用户的“审计脱敏”文件夹，不联网。

## 出错时
打包后的程序没有命令行窗口。未处理的错误会记在 `审计脱敏/日志/错误日志.txt`，只记程序出错的位置，不记文件内容、名称或密码，可以直接发给维护人员。

## 用户数据在哪里
程序只装程序。项目、词库、设置、映射表都在用户文件夹下的 `审计脱敏`（或项目自选位置），升级或卸载都不动它们。

## 文字识别组件（装在程序里）和 OCR 组件包（单独更新用）
主安装包自带文字识别：`build_mac.sh` / `build_win.py` 第 0 步用 `make_ocr_addon.py --no-pack` 打出 `dist/ocr`（不需要私钥），再装进程序（Mac：`.app/Contents/Resources/ocr`，逐个临时签名；Windows：程序旁边的 `ocr\`）。安装包自检会真的识别一张示例图，识别不了就不出安装包。`REUSE_OCR=1` 直接用已有的 `dist/ocr`（省几分钟）。
另外可以打签名的 OCR 组件包，用来以后单独更新识别组件（设 `OCR_ADDON=1`，需要私钥）；装了组件包时程序优先用它，卸载后回到自带的。
- **签名**：组件包里的 `manifest.json` 列出每个文件的 sha256，`manifest.sig` 是发布方私钥（Ed25519）对它的签名。主程序只带公钥 `packaging/ocr_pubkey.txt`，安装时验签名、核对文件一个不多一个不少、逐个核对 sha256，再跑组件自检。所以组件包和主程序**互不依赖、先后不限**：同一平台、接口版本（`ocr.PROTOCOL`）相同的签名组件包，新旧主程序都能装
- **密钥只生成一次**：`python packaging/make_signing_key.py`，私钥默认存 `~/.tuomin-release/ocr_sign_key.pem`（权限 600，不进仓库、不进安装包），公钥追加到 `packaging/ocr_pubkey.txt`（要提交进仓库）。私钥请另外加密备份；丢了只能换新密钥，已发出去的主程序不认新密钥签的组件包。可用 `TUOMIN_SIGN_PASS` 给私钥加密码
- 在另一台电脑（例如 Windows）上打组件包：把私钥拷过去，设 `TUOMIN_SIGN_KEY=私钥路径`。GitHub 云端打包：把私钥全文存为仓库 Secret `OCR_SIGN_KEY`（有密码再存 `OCR_SIGN_PASS`）时另打组件包；没设也照样把识别组件装进主程序
- `OCR_ADDON=1` 时第 0 步另打组件包 `dist/审计脱敏OCR组件-版本-平台.zip`；没有私钥会停下并提示
- 改了 `ocr_helper` 的输入输出格式时把 `ocr.PROTOCOL` 加一；旧组件有问题要停用时调高 `ocr.ADDON_MIN`
- 打组件包的环境：`pip install --no-deps rapidocr_onnxruntime==1.4.4`，再 `pip install --only-binary=:all: -r requirements/ocr.txt`（用 headless 版 OpenCV，不要装 opencv-python，它自带的 Qt 会和 PySide6 冲突）
- 单独打组件包：`python packaging/make_ocr_addon.py`（打完自动自检）。Mac 和 Windows 各在自己的电脑上打一份
- 组件包只在要单独更新识别组件时发布；用户在“设置 → 文字识别 → 更新组件…”选择它
