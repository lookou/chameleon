#!/bin/bash
# macOS 打包：生成 dist/审计脱敏与还原.app 和 dist/审计脱敏与还原-版本-mac-架构.dmg
# 用法：在项目根目录运行  bash packaging/build_mac.sh
# 需要：.venv（pip install -r requirements/base.txt -r requirements/build.txt -c packaging/constraints.txt）
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || { echo "没有 .venv，请先：python3 -m venv .venv && .venv/bin/pip install -r requirements/base.txt -r requirements/build.txt -c packaging/constraints.txt"; exit 1; }

NAME=$($PY -c "from chameleon.version import APP_NAME; print(APP_NAME)")
VER=$($PY -c "from chameleon.version import VERSION; print(VERSION)")
ARCH=$(uname -m)
APP="dist/$NAME.app"
DMG="dist/$NAME-$VER-mac-$ARCH.dmg"

echo "== 0/5 OCR 组件包（可选安装的文字识别，需要签名私钥；SKIP_OCR=1 跳过）"
# 组件包单独签名，主程序只带公钥：两者互不依赖，跳过组件包不影响主程序接受以后发布的组件包
[ -s packaging/ocr_pubkey.txt ] || { echo "没有 packaging/ocr_pubkey.txt：先运行 $PY packaging/make_signing_key.py"; exit 1; }
if [ "${SKIP_OCR:-0}" = "1" ]; then
  echo "跳过组件包"
else
  $PY packaging/make_ocr_addon.py
fi

echo "== 1/5 图标"
[ -f packaging/icon/app.icns ] || $PY packaging/make_icon.py

echo "== 2/5 PyInstaller"
rm -rf "build/$NAME" "dist/$NAME" "$APP"
$PY -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build packaging/tuomin.spec
rm -rf "dist/$NAME"          # .app 里已经有一份，删掉中间产物

echo "== 3/5 签名（没有开发者证书时用临时签名，首次打开需右键→打开）"
# 有 Apple 开发者证书时：MAC_SIGN_IDENTITY="Developer ID Application: …"，可再设 MAC_NOTARY_PROFILE 做公证
IDENTITY="${MAC_SIGN_IDENTITY:--}"
if [ "$IDENTITY" = "-" ]; then
  codesign --force --deep --sign - "$APP"
else
  codesign --force --deep --options runtime --timestamp --entitlements packaging/entitlements.plist --sign "$IDENTITY" "$APP"
fi
codesign --verify --deep --strict "$APP" && echo "签名校验通过（$IDENTITY）"

echo "== 4/5 自检（虚构数据，临时文件夹）"
REPORT=$(mktemp -t tuomin-selftest)
"$APP/Contents/MacOS/$NAME" --selftest "$REPORT" >/dev/null 2>&1 || { cat "$REPORT"; echo "自检失败，不生成安装包"; exit 1; }
cat "$REPORT"

echo "== 5/5 DMG"
STAGE=$(mktemp -d)
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/应用程序"
rm -f "$DMG"
hdiutil create -quiet -volname "$NAME $VER" -srcfolder "$STAGE" -fs HFS+ -format UDZO -imagekey zlib-level=9 "$DMG"
rm -rf "$STAGE"
if [ "$IDENTITY" != "-" ]; then
  codesign --sign "$IDENTITY" --timestamp "$DMG"
  if [ -n "${MAC_NOTARY_PROFILE:-}" ]; then      # xcrun notarytool store-credentials 先存好
    xcrun notarytool submit "$DMG" --keychain-profile "$MAC_NOTARY_PROFILE" --wait
    xcrun stapler staple "$DMG"
  fi
fi
du -sh "$APP" "$DMG"
shasum -a 256 "$DMG" | tee "$DMG.sha256"
echo "完成：$DMG"
