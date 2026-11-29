"""打包相关：自检能跑通、版本号只有一处、安装包配置不带测试和用户数据。"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent      # 项目根目录


def test_selftest_passes(tmp_path):
    out = tmp_path / "自检.txt"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    r = subprocess.run([sys.executable, "-m", "chameleon", "--selftest", str(out)], env=env, timeout=300, cwd=HERE)
    text = out.read_text(encoding="utf-8")
    assert r.returncode == 0, text
    assert "全部通过" in text and "失败" not in text


def test_version_single_source():
    from chameleon.version import VERSION
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)
    from chameleon.app import shell as S
    assert S.VERSION == VERSION
    for f in (x for x in HERE.glob("chameleon/**/*.py") if x.name != "version.py"):
        assert not re.search(r'^VERSION\s*=', f.read_text(encoding="utf-8"), re.M), f


def test_spec_excludes_tests_and_data():
    spec = (HERE / "packaging" / "tuomin.spec").read_text(encoding="utf-8")
    datas = re.search(r"datas=\[(.*?)\],\n", spec, re.S).group(1)
    assert "assets" in datas and "LICENSE" in datas and ".xlsx" not in datas and ".csv" not in datas
    assert "tests" not in datas and '"tests"' in spec


def test_root_is_clean():
    """项目根目录只放说明、许可和配置；代码在 chameleon/。"""
    allowed = {"LICENSE", "NOTICE", "README.md", "README.zh-CN.md", "pyproject.toml", ".gitignore"}
    import subprocess as sp
    r = sp.run(["git", "ls-files", "--others", "--cached", "--exclude-standard"], cwd=HERE, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("不是 git 仓库")
    top = {p.split("/")[0] for p in r.stdout.split("\n") if p and "/" not in p}
    assert top <= allowed, top - allowed


def test_icons_exist():
    for f in ("chameleon/app/assets/app.png", "packaging/icon/app.icns", "packaging/icon/app.ico"):
        assert (HERE / f).stat().st_size > 1000, f


# ---------------------------------------------------------------- 存储位置
def _home_at(monkeypatch, tmp_path, where):
    from chameleon import storage
    monkeypatch.setattr(storage, "config_dir", lambda: tmp_path / "配置")
    monkeypatch.delenv("TUOMIN_HOME", raising=False)
    storage.set_base(where)
    return storage


def test_storage_pointer_and_cloud(monkeypatch, tmp_path):
    st = _home_at(monkeypatch, tmp_path, tmp_path / "甲" / "审计脱敏")
    from chameleon import tuomin as T
    from chameleon import lexicon as L
    assert T.base() == L.home() == tmp_path / "甲" / "审计脱敏"
    assert st.cloud_hint("/Users/x/Library/Mobile Documents/com~apple~CloudDocs/审计脱敏") == "Mobile Documents"
    assert st.cloud_hint(r"C:\Users\x\OneDrive - 某所\审计脱敏") == "OneDrive"
    assert st.cloud_hint(tmp_path) is None
    assert st.target_for(tmp_path / "空") == tmp_path / "空" / "审计脱敏"      # 不存在的文件夹：在里面建
    (tmp_path / "空2").mkdir()
    assert st.target_for(tmp_path / "空2") == tmp_path / "空2"


def test_move_storage_copies_verifies_and_rekeys(monkeypatch, tmp_path, fake_keychain):
    from PySide6.QtWidgets import QApplication, QMessageBox
    QApplication.instance() or QApplication([])
    old = tmp_path / "旧" / "审计脱敏"
    _home_at(monkeypatch, tmp_path, old)
    from chameleon import tuomin as T
    from chameleon import lexicon as L
    from chameleon.app import shell
    from chameleon.app import keychain
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    L.add("公司", "上海明诺贸易有限公司", ["明诺"])
    p = T.create(old / "项目甲")
    from chameleon import engine as E
    p.save_vault(E.Vault(), "pw-1234567890")
    assert keychain.put(p.root, "pw-1234567890")
    h = shell.Home()
    h.go(2)
    s = h.settings_page if hasattr(h, "settings_page") else h.findChild(shell.SettingsPage)
    assert s.move_btn.isEnabled()
    new_parent = tmp_path / "加密盘"
    s.change_location(new_parent, confirm=False)          # 不确认 = 默认同意，包括删除旧文件夹
    new = new_parent / "审计脱敏"
    assert T.base() == new and (new / "项目甲" / "保险库" / "map.enc").is_file()
    assert [r[1] for r in L.user_rows()] == ["上海明诺贸易有限公司"]
    assert keychain.get(new / "项目甲") == "pw-1234567890" and not keychain.get(old / "项目甲")
    assert not old.exists()
    assert [x.root.name for x in T.projects()] == ["项目甲"]


def test_move_storage_refuses_bad_targets(monkeypatch, tmp_path):
    old = tmp_path / "旧" / "审计脱敏"
    st = _home_at(monkeypatch, tmp_path, old)
    old.mkdir(parents=True)
    (old / "a.txt").write_text("x")
    import pytest
    with pytest.raises(st.Error):
        st.copy_all(old, old / "子")
    busy = tmp_path / "有东西"
    busy.mkdir()
    (busy / "b.txt").write_text("y")
    with pytest.raises(st.Error):
        st.copy_all(old, busy)
    assert (old / "a.txt").exists() and (busy / "b.txt").exists()        # 失败时两边都不动


def test_friendly_errors():
    import errno
    from chameleon import errors
    assert "Excel" in errors.friendly(PermissionError(13, "x"))
    assert "空间" in errors.friendly(OSError(errno.ENOSPC, "x"))
    assert "移动" in errors.friendly(FileNotFoundError(2, "x"))
    m = errors.friendly(ValueError("北京虚构公司"))
    assert "ValueError" in m and "虚构" not in m              # 不带错误内容


# ---------------------------------------------------------------- 示例项目
def test_sample_project(monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox
    QApplication.instance() or QApplication([])
    from chameleon import sample as SP
    import test_app as A
    from chameleon.app import shell
    h = shell.Home()
    h.sample()
    w = h.win
    assert w is not None and SP.exists()
    A.wait(w)
    rs = list(w.results.values())
    assert len(rs) == 4 and all(r["status"] == "ok" for r in rs), [(r.get("key"), r.get("reason")) for r in rs]
    text = "\n".join(r["masked"] for r in rs)
    assert SP.FULL not in text and SP.ALIAS not in text and "周明远" not in text
    assert "中国证券监督管理委员会" in text                       # 内置保留分组
    sus = sum((r.get("suspects") or [] for r in rs), [])
    assert "启岳" in text or sus                               # 故意漏掉的简称：要么提示，要么仍在原文里待人工处理
    h.back()
    # 不是本软件生成的同名文件夹：不动
    import shutil
    shutil.rmtree(SP.root())
    SP.root().mkdir(parents=True)
    (SP.root() / "别人的.txt").write_text("x")
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: None)
    h.sample(regenerate=True)
    assert h.win is None and (SP.root() / "别人的.txt").exists()


def test_mistyped_code_masked_whole():
    from chameleon import engine as E
    m = E.Masker([], E.Vault())
    o = m.mask("统一社会信用代码:91330110MA2XYZ7Q8K（Z 不是合法字符）")
    assert "MA2" not in o and "91330110" not in o and not m.residual(o)
    assert m.mask("ISO9001 认证") == "ISO9001 认证"


def test_auto_names_drop_lead_in_text():
    from chameleon import engine as E
    got = {n for _, n in E.collect("主要客户为宁波恒川机电有限公司，占比较高。\n关联交易\n实际控制人周某控制的杭州启明投资管理有限公司本年拆借")}
    assert {"宁波恒川机电有限公司", "杭州启明投资管理有限公司"} <= got
    assert not any(n.startswith(("主要", "关联", "实际")) for n in got)
    for keep in ("向阳科技有限公司", "和信会计师事务所", "中信证券股份有限公司", "为民服务有限公司"):
        assert E.cut_lead(keep) == keep


def test_requirement_files_are_ascii():
    """pip reads these with the system code page on Windows (cp1252, cp936…): non-ASCII text breaks the build."""
    root = Path(__file__).resolve().parent.parent
    for f in list((root / "requirements").glob("*.txt")) + [root / "packaging" / "constraints.txt"]:
        f.read_bytes().decode("ascii")
