# User guide: step by step

This guide is for auditors using the app for the first time. No computer skills needed; just follow the steps. All companies, people and amounts in the pictures are fictional.

> **Three rules first**
> 1. **Never use the app for classified projects.** If it finds a classification marking, it stops at once and clears the results.
> 2. **Keep each project's password safe.** It's needed to restore the AI's answer; if it's lost, nothing can be restored. The app remembers it on this computer by default, but write it down somewhere safe too.
> 3. **Only content from the “可给AI” (for AI) step may go to the AI.** Originals and restored files contain the real names; never send them.

---

## Step 0: Install

**Mac**
1. Double-click the downloaded `Chameleon-<version>-mac-….dmg`.
2. Drag the app into Applications.
3. The first time you open it, macOS says it can't verify the developer, because the app isn't signed with an Apple Developer ID yet. You only need to do this once:
   - **macOS 15 or later:** double-click the app once and click **Done** in the message. Then open **System Settings → Privacy & Security**, scroll to the bottom, click **Open Anyway** and enter your Mac password.
   - **macOS 14 or earlier:** in Applications, **right-click the app → Open → Open**.

   After that, double-click as usual. To see your macOS version, click the Apple menu → **About This Mac**.

**Windows**
1. Double-click `…-setup.exe` and click Next until done. No administrator rights are needed.
2. If you see “Windows protected your PC”, click **More info → Run anyway**.

Once installed, the app works fully offline. A short guide appears the first time you open it. To switch the interface to English, go to **Settings → 语言 Language → English** and reopen the app.

---

## Step 1 (recommended): practise with the sample project

On the home page, click **Sample project (fictional data, for practice)** at the bottom left. Everything in it is made up, so try every step below without worry. You can regenerate it any time.

![Home](images/en/01-home.png)

---

## Step 2: Create a project

One project = one folder (or one file).

1. Click **New project**, or simply **drag the folder with the originals into the window**.
2. Fill in three things:
   - **Where are the originals**: a folder or a single file. Originals are read-only; they are never copied or changed.
   - **Audited entity**: full name and short name. These names are always masked.
   - **Project password**: at least 10 characters, typed twice. “Remember the password on this computer” is ticked by default.
3. Tick “I confirm: this project contains no classified files” and click **Create and start masking**.

![New project](images/en/02-new-project.png)

---

## Step 3: Review (the most important step)

The app finds company names, people, amounts, account numbers, phone numbers and more, and replaces them with numbered placeholders such as 【公司0001】. Your job is to **check that the replacements are right and nothing was missed**.

**Above every file there is a blue line starting with “Next: …”. Just do what it says.**

The screen has three parts:
- **Left**: the file list and each file's status (To review / Possibly missed / Released).
- **Middle**: on the left, the original with every replaced item marked in colour; on the right, the masked version, which is exactly what the AI will see.
- **Right**: “Detected items”, every replacement grouped by type. Click any item to jump to it.

### 3.1 Resolve “possibly missed” items first

A **yellow “Possibly missed” box** means the app found a word that looks like a company short name but wasn't masked. You must resolve it before releasing:
- If it **is** a short name, click **Add as short name**, then **Add and reprocess**.
- If it **isn't** (for example 机械, “machinery”, inside 机械臂, “robot arm”), click **No**.

![Possibly missed](images/en/03-review-suspect.png)

![Add as short name](images/en/04-add-term.png)

### 3.2 If you see a name that was missed

Select it with the mouse in the middle area and click **Add to word list** at the bottom left. The app reprocesses all files automatically. You can undo within 8 seconds.

### 3.3 Release

When everything looks right, click the blue **Confirm N replacements, release** button at the bottom right (shortcut Ctrl+Enter, or Cmd+Enter on a Mac), then click the next file on the left.

![Ready to release](images/en/05-review-ready.png)

Excel and Word files work the same way, shown as tables or paragraphs:

![Excel review](images/en/06-review-excel.png)

> Tip: press **J / K** to step to the next / previous replacement.

---

## Step 4: Give to the AI

When all files are released, click **② Give to AI** at the top.

1. Tick the files to send (all are ticked by default).
2. Then either:
   - click **Copy selection** and paste it into the AI chat, or
   - click **Export package…** to get a zip file to upload to the AI.
3. The first time, also copy the text under **Attach this text when sending to the AI** (the export package already includes it). It tells the AI not to change placeholders like 【公司0001】.

Every send is logged automatically as a batch, which is used later to check the AI's answer.

![Give to AI](images/en/07-give-to-ai.png)

---

## Step 5: Restore the AI's answer

When the AI has answered, click **③ Restore AI answer** at the top.

1. **Paste** the AI's answer on the left, or **drag in** the Word, Excel or text file the AI returned.
2. The restored text appears on the right at once, with restored parts in colour.
3. Check the **Check result** panel:
   - **Red**: numbers that don't exist in this project, which were left as they are. Usually the AI changed them; compare with the AI's original.
   - **Orange**: numbers that were never sent to the AI. The AI may have made them up; please check.
4. Click **Save restored result**. The file is saved in the project's “已还原” (restored) folder.

![Restore](images/en/08-restore.png)

### 5.1 Calculations

The AI can't see the real amounts, so the text you attach tells it not to calculate. It writes formulas instead, such as `{{= 【金额0001】-【金额0002】 }}`. When you restore, the app puts the real amounts in and calculates the result on your computer.

- The result appears in the restored text, highlighted in blue.
- **Calculations** in the Check result panel lists every result, with the formula and the real amounts underneath. Click one to jump to it.
- A formula that can't be calculated (for example, division by 0) is shown in red as “can't calculate”. The app never guesses.
- If the AI wrote a formula without `{{= }}`, the app still calculates it for you to compare, marked “(for reference)”, but leaves the text unchanged.
- In an Excel file the AI returns, ordinary formulas such as `=C5-C9` work as usual. Excel recalculates them with the real amounts when you open the file.

Check important figures against your working papers, as you would for any AI output.

> **Restore in the same project you masked in.** Every project numbers from 0001, so using the wrong project restores another company's names.

---

## Step 6 (when needed): Records and tracing

Click **Records and tracing** at the top right of a project:
- **Replacement list**: what each placeholder stands for, where it came from, which files it's in, which batch sent it to the AI, and how often it was restored.
- **Activity log**: who did what to which file, and when. It contains only numbers and counts, no original text, so you can export it straight into your working papers.

![Records and tracing](images/en/09-records.png)

---

## Settings: bigger text, language, passwords

Click **Settings** at the bottom left of the home page:
- **Text size**: choose **Large** if the text is too small.
- **语言 Language**: Chinese or English; takes effect after reopening the app.
- **Your name**: recorded in the activity log (who released what).
- **Remembered passwords**: see how many are stored, or forget them all.

![Settings](images/en/10-settings.png)

---

## Scanned PDFs (optional)

Scanned PDFs need text recognition before they can be masked. This feature isn't installed by default because it's large (about 300 MB).

When you need it, click **Install text recognition…** in the scan notice. If the add-on package (`Chameleon-OCR-addon-….zip`) is in your Downloads or Desktop folder, the app finds it automatically; just click **Install**. Then click **Recognize this file**. Review recognized text carefully against the original image on the left.

---

## Common questions

**I forgot the project password.**
If “Remember password” was ticked, the project opens without it on the same computer. Otherwise the AI's answers can't be restored; create a new project and mask the files again.

**The AI changed a placeholder (e.g. wrote [公司 0001]).**
The app recognizes common changes and still restores them, with a note in the check result.

**A file shows “Problems” and can't be released.**
The red notice in the middle explains why (for example an encrypted PDF, a scan, or leftovers). If it can't be fixed, click **Remove** at the bottom left.

**Where is my data stored?**
In the “审计脱敏” folder in your user folder by default. Move it to an encrypted disk with **Settings → Storage location**. Don't use a cloud-sync folder (iCloud, OneDrive and similar).

**Detection works on Chinese documents.**
The interface is available in English, but the detection rules and built-in lists are written for Simplified Chinese documents.
