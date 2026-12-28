# Masking and Restore (脱敏与还原)

An offline desktop tool for auditors who want to use an AI assistant on client documents without giving the AI the client's names, people, amounts or account numbers.

1. **Mask.** Load PDF, Word, Excel and CSV files. The tool replaces sensitive items with numbered placeholders such as `【公司0001】` or `【金额0003】`, and a person reviews every replacement side by side with the original.
2. **Give to AI.** Only reviewed and released text leaves the tool. Each send is logged as a batch.
3. **Restore.** Paste the AI's answer, or drop the Word, Excel or text file it returned. Placeholders turn back into the real names. Numbers the AI invented, or that were never sent, are flagged instead of being silently restored.
   Calculations on masked amounts are done here, not by the AI: the AI writes a formula such as `{{= 【金额0001】-【金额0002】 }}`, and the tool puts the real amounts in and calculates the result on this computer.

Everything runs on the local computer, and nothing is uploaded. The mapping from placeholders to originals is encrypted with a per-project password (Argon2id + AES-256-GCM).

中文说明：[README.zh-CN.md](README.zh-CN.md)

**New here? Read the [step-by-step user guide](docs/guide.en.md)** (中文：[使用指南](docs/guide.zh-CN.md)).

![Review: original and masked version side by side, every replacement listed](docs/images/en/05-review-ready.png)

| Give to AI | Restore and check the AI's answer |
|---|---|
| ![Give to AI](docs/images/en/07-give-to-ai.png) | ![Restore](docs/images/en/08-restore.png) |

> **Scope.** The detection rules and built-in word lists target **Simplified Chinese documents** (Chinese company names, ID numbers, phone numbers and amounts). The interface is available in Chinese and English, and other interface languages can be added (see below). Detection for other document languages is not implemented yet.
>
> **Classified material must never be loaded.** Masking is not declassification. The tool stops a project as soon as it finds a classification marking, but that check is only a last line of defence.

## Features

- **Review in the original's layout.** The original is on the left (PDF page, scanned image, Word paragraphs and tables, or Excel grid) with each detected item marked in colour. The masked result is on the right with placeholders drawn in place, and a list of every replacement sits beside them. A "Text" view shows exactly what the AI will receive.
- **Word lists.** Each project has its own list, and shared groups are available across projects. Built-in groups include central state-owned enterprises, defence groups and banks, plus a "keep" group of public regulators. Lists can be imported and exported as Excel or CSV, with Chinese or English headers.
- **Safety checks.**
  - Projects stop on classification markings.
  - Leftovers are checked again after masking.
  - Names one character away from a listed name are flagged as "possibly missed" and must be resolved by a person.
  - Watermarks are detected and removed from the text.
  - Headers, footers, comments, hidden text and embedded objects are not sent to the AI.
  - Release is per file, and a file whose content changes after release is pulled back.
- **Calculations without sending amounts.** The AI never sees the real amounts, so it is told not to calculate. It writes formulas instead, either `{{= (【金额0003】-【金额0007】)/【金额0003】*100 }}` in text or ordinary cell formulas such as `=C5-C9` in Excel. On restore, the tool substitutes the real amounts and calculates the results, using exact decimal arithmetic. It also lists every calculation, with the real amounts filled in, for the reviewer to check. Only numbers, placeholders, `+ - * /` and brackets are accepted; nothing is executed. If amounts alone don't identify the client, you can instead tick "Keep amounts" and let the AI see them.
- **Choose how each type is masked.** Numbered (the default), partly hidden (`周**`, `138****1234`), a rough figure for amounts (`约53,000`), fully hidden (`【人员】`) or not masked. The **What gets masked** list is a tick-box tree for the whole project: tick or untick a whole type or single items (Shift-click for a range), right-click an item to change its method, search and filter it, add a name, or import and export names. Select text in a file to mask something extra. Only numbered content can be restored. Everything is always numbered and checked for leftovers first; the chosen method is applied last.
- **Review and restore side by side.** View the AI version, the original or both side by side, and zoom the whole screen in or out. Before sending, the middle of step ② shows exactly what the AI will receive, and the note for the AI can be edited. In step ③, paste the answer or drop the AI's files on the left.
- **Choose what is restored.** In the **What to restore** tree, leave whole types or single items as numbers when restoring, for example to share a result without names. A formula that uses a withheld amount is not calculated.
- **Traceability.** For every placeholder you can see its source, the files it appears in, the send batch and how many times it was restored. The activity log contains no original text, so it can go straight into working papers.
- **Scanned PDFs.** Text recognition (RapidOCR / PP-OCRv4, Chinese and English) is built into the installers, so there's nothing extra to download. It runs only on request, in a separate process, and works offline.
- **Made for non-technical users.** No forms or dialogs to start: open a folder (or file) as in VS Code; its name becomes the project name. The only required click is confirming there are no classified files. The audited entity is optional, and the app suggests the company names it found. The password is asked only at the first release and is optional: by default a random key is kept in the system keychain, so restoring works on this computer only. No user name is asked. A “Get started in 3 steps” home page and a fictional sample project to practise on. A plain-language “Next: …” line on every file says what to do. There's a large-text option, and text recognition installs with one click when its package is in Downloads.
- **Interface languages.** Chinese and English, chosen in Settings → Language. Adding a language needs no code (see below).

## Install

Download the installer for your system from the releases page:
- **macOS 12 or later:** open the `.dmg` and drag the app to Applications. The app isn't signed with an Apple Developer ID yet, so the first launch needs one extra step; see the [user guide](docs/guide.en.md#step-0-install).
- **Windows:** run `…-setup.exe`; no administrator rights are needed.

No Python is required, and once installed the app runs fully offline.

### Run from source (Python 3.9+)

```bash
python3 -m venv .venv
.venv/bin/pip install --only-binary :all: -r requirements/base.txt
.venv/bin/python -m chameleon
```

On Windows, use `py -m venv .venv` and `.venv\Scripts\python`. A command-line interface (`python -m chameleon new|run|release|restore|survey …`) is described in the Chinese README.

## Development

```bash
.venv/bin/pip install -r requirements/dev.txt
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest
```

All tests use fictional data in temporary folders. They never touch the real data folder, the system keychain or real client files.

```
chameleon/              the application (Python package; python -m chameleon)
  __main__.py           entry point: app, --selftest, command line
  engine.py             detection, masking, restore, encryption
  sheets.py words.py watermark.py   Excel, Word, watermark handling
  tuomin.py             projects, release, send log, command line
  restore.py records.py restore and audit trail
  lexicon.py builtin_terms.py       word-list groups and built-in lists
  ocr.py ocr_helper.py  text recognition (bundled helper in a separate process; signed add-on updates)
  i18n.py locales/      interface languages
  app/                  PySide6 interface
tests/                  pytest suite (fictional data only)
docs/                   design notes, usability kit, related work, third-party licenses
packaging/              installers, the bundled OCR helper, add-on signing (see packaging/README.md)
requirements/           base, dev, build and OCR dependency lists
pyproject.toml          package metadata and test settings
```

### Adding an interface language

Source strings are Chinese. Each other language is one JSON file in `chameleon/locales/`:

```bash
python -m chameleon.i18n template fr   # creates chameleon/locales/fr.json with every string to translate
# translate the values; keep %s %d {} placeholders and \n as they are
python -m chameleon.i18n check fr      # reports missing, stale and placeholder-mismatched entries
```

The new language appears in Settings → Language automatically. Only interface text is translated. Placeholder types inside `【公司0001】`, project folder names on disk, and detection rules are data and stay unchanged.

### Building installers

See [packaging/README.md](packaging/README.md). The installers include the OCR helper. The optional OCR add-on, for updating it separately, is signed with an Ed25519 release key that is kept outside this repository. The app contains only the public key (`packaging/ocr_pubkey.txt`), so forks must generate their own key with `packaging/make_signing_key.py`.

## Security notes

- The placeholder mapping is always encrypted. Projects without a password use a random key kept in the system keychain, so they can only be restored on the same computer and user account. Projects with a password can be restored anywhere, but if the password is lost the AI's answers can no longer be restored.
- Originals, word lists, review lists and restored files are plain text on disk. Keep the data folder on an encrypted disk, not in a cloud-sync folder; the app warns when it looks like one.
- Placeholders hide names and numbers, but context can still identify a client: industry, unusual events, or real amounts if you turn amount masking off. Review what you send.

## License

[Apache License 2.0](LICENSE). The installers also bundle third-party components under their own licenses (Qt/PySide6 under LGPL-3.0, dynamically linked); see [docs/third-party-licenses.md](docs/third-party-licenses.md).
