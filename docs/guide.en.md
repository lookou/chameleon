# User guide: step by step

This guide is for auditors using the app for the first time. No computer skills needed; just follow the steps. All companies, people and amounts in the pictures are fictional.

> **Three rules first**
> 1. **Never use the app for classified projects.** If it finds a classification marking, it stops at once and clears the results.
> 2. **Restore on the computer you masked on.** By default there's no password, and restoring works only on this computer. To restore on another computer, choose “Set a password” at the first release and keep a copy of it somewhere safe.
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

Once installed, the app works fully offline. The first time you open it, the home page shows **Get started in 3 steps**; just follow it, with nothing to fill in. To switch the interface to English, go to **Settings → 语言 Language → English** and reopen the app.

![Get started](images/en/00-get-started.png)

---

## Step 1 (recommended): practise with the sample project

On the home page, click **Sample project (fictional data, for practice)** at the bottom left. Everything in it is made up, so try every step below without worry. You can regenerate it any time.

![Home](images/en/01-home.png)

---

## Step 2: Open the folder with the originals

It works like opening a folder in any app: **the folder's name becomes the project name**. There's nothing to name and no password to set.

1. On the home page, click **Open folder…** and choose the folder with the originals, or **drag the folder into the window**. For a single file, click **Open file…**; the file's name becomes the project name.
2. The project opens straight away and lists the PDF, Word and Excel files. Originals are read-only; they are never copied or changed.
3. (Optional) Click **Add the audited entity** and type its full name and short name. You can skip this: after processing, the app lists the company names it found, and you choose one with a click.
4. Click **Confirm no classified files, start masking**.

![After opening a folder](images/en/02-start.png)

Opening the same folder again returns you to the same project.

---

## Step 3: Review (the most important step)

The app finds company names, people, amounts, account numbers, phone numbers and more, and replaces them with numbered placeholders such as 【公司0001】. Your job is to **check that the replacements are right and nothing was missed**.

**The line at the very bottom of the window, starting with “Next: …”, tells you what to do now. Just do what it says.**

The screen has three parts. Drag the gaps between them to resize:
- **Left**: at the top, **Needs your decision** (only shown when there's something to decide); below it, the file list and each file's status (To review / Possibly missed / Released). Filter with **All / To do / Issues / Done**.
- **Middle**: on the left, the original with every replaced item marked in colour; on the right, the masked version, which is exactly what the AI will see. At the top right, switch between **AI version / Original / Side by side**, and use **− ＋ Fit** to size the page.
- **Right**: **What gets masked**, every name masked anywhere in the project, grouped by type. Click any item to jump to it.

Use **− 100% ＋** at the top right of the window to make the whole screen bigger or smaller (shortcut Ctrl or Cmd with + or −).

### 3.1 Resolve “possibly missed” items first

A **yellow “Possibly missed” box** at the top left means the app found a word that looks like a company short name but wasn't masked. You must resolve it before releasing:
- If it **is** a short name, click **Add as short name**, then **Add and reprocess**.
- If it **isn't** (for example 机械, “machinery”, inside 机械臂, “robot arm”), click **No**.
- Not sure? **Click the word**: the app jumps to where it appears in the original (in Excel, to that cell) so you can see the context. Click again for the next place.
- If **none** of the listed words are short names (account names, ordinary words), click **None of these** in the box to confirm them all at once. You can undo within 8 seconds.

![Possibly missed](images/en/03-review-suspect.png)

![Add as short name](images/en/04-add-term.png)

### 3.2 If you see a name that was missed

Select it with the mouse in the middle area. A **＋ Mask** button appears next to it; click it. You can also click **Add to word list** in the bottom bar. The app reprocesses all files automatically, and you can undo within 8 seconds.

You can also click **＋ Add** on the right, type the name and pick its type. Items you added are marked **New**.

### 3.3 Choose what to mask and how (optional)

By default everything becomes a number, and you don't need to change it. **What gets masked** on the right is a tick-box tree:

- **Ticked = masked, unticked = not masked** (the AI sees the original). Tick a type's row to change the whole type at once; hold Shift and click to tick a range.
- **Method for a whole type**: click the button at the right of the type's row (it says **Numbered** by default) and choose one:

| Method | What the AI sees | Can step 5 restore it? |
|---|---|---|
| Numbered (default) | 【人员0001】 | Yes |
| Partly hidden | 周\*\*, 138\*\*\*\*1234 | No |
| Rough figure (amounts only) | 约53,000 | No |
| Fully hidden | 【人员】 | No |
| Not masked | The original | Not needed; the AI sees it |

- **Method for a single item**: right-click it and choose one. A setting on a single item overrides its type.
- **Find an item**: search by name or number at the top, or filter with **All / Masked / Not masked / New**.
- **Import/Export**: import a list of names from CSV or Excel (type, name, short names…); export the word list (contains originals, keep it on this computer), or the number table (numbers, types and counts only, no originals, safe to share).

After a change all files are processed again, and released files need a new review. Whichever method you choose, the app first numbers everything and checks for leftovers, and only then applies your choice. These settings apply to every file in the project.

### 3.4 Release

When everything looks right, click the blue **Confirm N replacements, release** button at the bottom right (shortcut Ctrl+Enter, or Cmd+Enter on a Mac), then click the next file on the left.

**Release several files at once:** for files that don't matter much and that you've looked over, click **Release in batch (N)…** below the file list on the left and confirm. Files with possible misses or that couldn't be processed aren't released; handle those one by one. The app still runs its final check before releasing.

**At the first release**, the app asks, on the page, for what's still missing. It asks only once:
- **How to unlock for restoring:** the default is **No password**, with nothing to remember, but restoring then works only on this computer. To restore on another computer, choose **Set a password**.
- **Which one is the audited entity** (if you didn't add it at the start): click a name found in the files, or type it. If the files don't belong to one entity, tick the box to skip.

![First release](images/en/05b-first-release.png)

![Ready to release](images/en/05-review-ready.png)

Excel and Word files work the same way, shown as tables or paragraphs:

![Excel review](images/en/06-review-excel.png)

> Tip: press **J / K** to step to the next / previous replacement.

---

## Step 4: Give to the AI

When all files are released, click **② Give to AI** at the top.

This screen also has three parts:
- **Left**: tick the files to send (all are ticked by default).
- **Middle**: **What the AI receives**, everything that will be copied or packaged, word for word: numbers only, no original file names. Look it over before sending.
- **Right**: **Give to the AI**, a note for the AI telling it not to change placeholders like 【公司0001】 and to write calculations as formulas. You can edit it. With **Put it first when copying** ticked, it's included when you copy.

Then either:
- click **Copy, then paste to the AI** at the bottom right and paste into the AI chat, or
- click **Export package…** to get a zip file to upload to the AI.

Every send is logged automatically as a batch, which is used later to check the AI's answer. When the AI has answered, click **Got the AI's answer? Restore it →** at the bottom right.

![Give to AI](images/en/07-give-to-ai.png)

---

## Step 5: Restore the AI's answer

When the AI has answered, click **③ Restore AI answer** at the top.

1. On the left, click **Paste answer** (copy the AI's answer first), or **drag** the Word, Excel or text file the AI returned **into the box on the left**, or click **Choose files…**.
2. The restored text appears in the middle at once, with restored parts in colour. At the top right, switch between **AI version / Restored / Side by side**.
3. Check the **Check result** panel on the left:
   - **Red**: numbers that don't exist in this project, which were left as they are. Usually the AI changed them; compare with the AI's original.
   - **Orange**: numbers that were never sent to the AI. The AI may have made them up; please check.
4. Click **Save to "Restored"** at the bottom right. The file is saved in the project's “已还原” (restored) folder.

![Restore](images/en/08-restore.png)

### 5.1 Restore only part of it (optional)

Everything is restored by default. To share a result without showing some of the content, use **What to restore** on the right:
- untick a type's row to keep that whole type numbered, such as people or amounts; or
- untick a single item. **Restore all** ticks everything again.

Unticked items keep their number. If a formula uses an amount you chose not to restore, the whole formula is left as it is and no result is written.
For a file you already dragged in, change the choice and click **Create the file again with this choice**. It is saved as a new copy; the earlier one stays in the “已还原” (restored) folder.

### 5.2 Calculations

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
- **Remembered passwords**: see how many are stored, or forget them all. Keys for projects without a password are kept.

The activity log records the computer's login name; there's no name to fill in.

![Settings](images/en/10-settings.png)

---

## Scanned PDFs

Scanned PDFs need text recognition before they can be masked. Text recognition (Chinese and English) is built into the app: there are no fonts or add-ons to download, and it runs on your computer.

When a scan comes up, click **Recognize this file** or **Recognize all scans** in the notice. Recognition is CPU-heavy, a few seconds a page, and you can cancel it at any time. Review recognized text carefully against the original image on the left.

---

## Common questions

**I forgot the project password.**
By default there's no password to forget: on this computer the project opens with one click. If you set a password and ticked “Remember”, it's filled in on the same computer. Otherwise the AI's answers can't be restored; open the folder again and mask the files again.

**A project without a password won't open on my new computer.**
Projects without a password can only be restored on the computer and user account that created them. If you need to change computers, choose “Set a password” at the first release next time.

**The AI changed a placeholder (e.g. wrote [公司 0001]).**
The app recognizes common changes and still restores them, with a note in the check result.

**A file is listed under “Issues” and can't be released.**
The red notice in the middle explains why (for example an encrypted PDF, a scan, or leftovers). If it can't be fixed, click **Remove** at the bottom left.

**Where is my data stored?**
In the “审计脱敏” folder in your user folder by default. Move it to an encrypted disk with **Settings → Storage location**. Don't use a cloud-sync folder (iCloud, OneDrive and similar).

**Detection works on Chinese documents.**
The interface is available in English, but the detection rules and built-in lists are written for Simplified Chinese documents.
