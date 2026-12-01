"""打开即用：像 VS Code 一样打开文件夹或文件，不弹对话框；需要的输入到用的那一刻才问。全部为虚构数据。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from chameleon import tuomin as T
from chameleon.app import keychain, shell
from test_tuomin import LINES, pdf
from test_ui import PW, app, wait  # noqa: F401


@pytest.fixture(autouse=True)
def no_dialogs(monkeypatch):
    """这些流程里不许弹出任何对话框。"""
    def boom(*a, **k):
        raise AssertionError("弹出了对话框")
    monkeypatch.setattr(QDialog, "exec", boom)
    for n in ("information", "warning", "question", "critical"):
        monkeypatch.setattr(QMessageBox, n, boom)


@pytest.fixture
def home():
    h = shell.Home()
    h.show()
    yield h
    if h.win:
        h.win.close()
    h.close()


def folder(tmp_path, name="年报资料"):
    d = tmp_path / name
    d.mkdir(parents=True)
    pdf(d / "a.pdf", LINES)
    return d


def resolve_suspects(w):
    for r in w.results.values():
        for x in list(r.get("suspects") or []):
            w.ignore_suspect(x)


def test_first_launch_shows_guide_not_dialog(home):
    assert home.empty.isVisible() and home.empty.buttons
    assert not hasattr(shell, "Welcome")


def test_open_folder_starts_only_after_confirm(home, tmp_path, monkeypatch):
    src = folder(tmp_path)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(src))
    home.open_dir()
    w = home.win
    assert w.p.root.name == "年报资料" and w.p.draft and not w.ready
    assert [f.name for f in w.files] == ["a.pdf"] and w.state(w.files[0]) == "todo"
    assert w.worker is None and not w.results and w.stack.currentWidget() is w.startcard
    assert not (w.p.root / "操作日志.jsonl").exists()
    w.startcard.go()
    wait(w)
    assert w.ready and w.state(w.files[0]) == "wait"
    log = (w.p.root / "操作日志.jsonl").read_text(encoding="utf-8")
    assert '"declared_not_secret": true' in log


def test_open_file_names_project_after_file(home, tmp_path, monkeypatch):
    pdf(tmp_path / "科目余额表.pdf", LINES)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(tmp_path / "科目余额表.pdf"), ""))
    home.open_file()
    assert home.win.p.root.name == "科目余额表"


def test_bad_source_is_refused_inline(home, tmp_path):
    (tmp_path / "绝密文件").mkdir()
    home.open_source(tmp_path / "绝密文件")
    assert home.win is None and not (T.base() / "绝密文件").exists()


def test_first_release_asks_only_what_is_missing_and_defaults_to_no_password(home, tmp_path, fake_keychain):
    home.open_source(folder(tmp_path))
    w = home.win
    w.startcard.go()
    wait(w)
    assert not w.b_entity.isHidden() and "北京华澄精密制造有限公司" in w.b_entity.text.text()   # 文件里找到的名称
    resolve_suspects(w)
    w.list.setCurrentRow(0)
    w.release_current()
    assert not w.gate.isHidden() and "2 件事" in w.gate.title.text()
    w.gate.go()
    assert "请点一个名称" in w.gate.tip.text()                    # 被审计单位：点一个、填一个，或说明不属于某家
    w.gate.none.setChecked(True)
    w.gate.go()
    assert w.gate.isHidden() and w.state(w.files[0]) == "done"
    assert w.p.vault.exists() and w.p.device_key and keychain.get(w.p.root)      # 不设密码：本机密钥
    assert keychain.get(w.p.root) not in (w.p.root / "操作日志.jsonl").read_text(encoding="utf-8")
    p = w.p
    w.close()
    home.open(p)                                                  # 重新打开：点一下
    assert home.unlock.saved
    home.unlock.go()
    assert home.win and home.win.pw == keychain.get(p.root)
    home.win.close()
    keychain.forget(p.root)                                       # 换了电脑 / 账号：打不开，并说明原因
    home.open(p)
    assert home.unlock.lost and not home.unlock.ok.isEnabled()


def test_own_password_rules_and_asked_once(home, tmp_path, fake_keychain):
    home.open_source(folder(tmp_path))
    w = home.win
    w.startcard.entity.full.setText("北京华澄精密制造有限公司")
    w.startcard.entity.alias.setText("华澄精密，华澄")
    w.startcard.go()
    wait(w)
    pdf(tmp_path / "年报资料" / "b.pdf", ["本期与华澄精密的往来款项已核对,其余说明文字内容"])
    w.scan()
    wait(w)
    resolve_suspects(w)
    w.list.setCurrentRow(0)
    w.release_current()
    assert w.gate.ent.isHidden() and not w.gate.pwbox.isHidden()     # 填过被审计单位：只问密码
    w.gate.own.setChecked(True)
    w.gate.pw.setText("short")
    w.gate.go()
    assert "至少 10 位" in w.gate.tip.text()
    w.gate.pw.setText(PW)
    w.gate.pw2.setText(PW + "x")
    w.gate.go()
    assert "不一致" in w.gate.tip.text()
    w.gate.pw2.setText(PW)
    w.gate.keep.setChecked(False)
    w.gate.go()
    assert w.pw == PW and not w.p.device_key and not keychain.get(w.p.root)
    w.list.setCurrentRow(1)
    w.release_current()
    assert w.gate.isHidden() and all(w.state(f) == "done" for f in w.files)   # 第二次不再问


def test_entity_suggestion_adds_term_and_reprocesses(home, tmp_path):
    home.open_source(folder(tmp_path))
    w = home.win
    w.startcard.go()
    wait(w)
    w.ask_entity()
    assert not w.gate.isHidden() and w.gate.ok.text() == "保存" and w.gate.pwbox.isHidden()
    w.gate.pick("北京华澄精密制造有限公司")
    assert w.gate.entity.alias.text() == "华澄精密制造"
    w.gate.go()
    wait(w)
    assert ("公司", "北京华澄精密制造有限公司", ["华澄精密制造"]) in w.p.own_terms()
    assert w.b_entity.isHidden()


def test_draft_listed_and_untouched_draft_removed(home, tmp_path):
    home.open_source(folder(tmp_path, "甲"))
    home.win.close()                                              # 没点开始就返回：不留空项目
    assert not (T.base() / "甲").exists()
    home.open_source(folder(tmp_path, "乙"))
    home.win.startcard.go()
    wait(home.win)
    home.win.close()
    ps = T.projects()
    assert [p.root.name for p in ps] == ["乙"] and ps[0].draft
    home.open(ps[0])                                              # 草稿：没有加密的东西，直接进
    assert home.unlock is None and home.win and not home.win.ready


def test_quick_never_asks_password(home, tmp_path, monkeypatch):
    home.quick()
    w = home.win
    assert w.p.quick and not w.ready
    w.add([str(folder(tmp_path))])
    w.startcard.entity.full.setText("北京华澄精密制造有限公司")
    w.startcard.entity.alias.setText("华澄精密，华澄")
    w.startcard.go()
    wait(w)
    resolve_suspects(w)
    w.list.setCurrentRow(0)
    w.release_current()
    assert w.gate.isHidden() and w.state(w.files[0]) == "done"
    # 关闭快速处理会丢掉还原能力：这一句确认是防丢数据，不是填表，保留
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)


def test_forget_all_keeps_device_keys(home, tmp_path):
    from chameleon.app.shell import SettingsPage
    a = T.create(T.base() / "甲")
    a.set_info(key="device")
    keychain.put(a.root, "device-key")
    b = T.create(T.base() / "乙")
    keychain.put(b.root, PW)
    for p in (a, b):
        p.vault.parent.mkdir(exist_ok=True)
        p.vault.write_bytes(b"x")
    SettingsPage(home).forget_all(confirm=False)
    assert keychain.get(a.root) == "device-key" and not keychain.get(b.root)
