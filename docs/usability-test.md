# Usability test kit (2–3 auditors, about 40 minutes each)

For the person running the sessions. The task cards (in Chinese) are read aloud or handed to the participant. Everything uses the built-in **示例项目（虚构数据）**: no client files are needed, and none should be used.

## Before each session
1. Install the latest package (`.dmg` or `…-setup.exe`) on the participant's own computer, or a spare one.
2. Do **not** open the app first. The participant should see the "三步上手" home page as a first-time user would.
3. Have a blank text file ready to play "the AI". Paste the prepared answer (below) when the participant reaches task 5.
4. Explain: "We are testing the software, not you. Please think aloud. I won't help unless you're stuck for 2 minutes."

## Task cards (read to the participant)

| # | 任务卡 | Success = | Watch for |
|---|---|---|---|
| 1 | 第一次打开软件，把主持人给的文件夹（虚构资料）打开，开始脱敏。 | Opens the folder (button or drag); clicks 确认不含涉密文件，开始脱敏. No form filled in. | Finds 打开文件夹 without help? Understands the folder name became the project name? Fills in the optional entity, or relies on the suggestion? |
| 2 | 打开“示例项目”，看看软件把哪些内容换掉了。 | Opens the sample project, finds 检测到的内容. | Finds the sample button? Understands left = original, middle = masked? |
| 3 | 有一个公司简称没被换掉，找出来并处理。 | Adds 启岳 as an alias (加为简称), or via 加入词库. | Notices the 可能漏掉 box? Knows what 简称 means here? |
| 4 | 四份文件都检查后放行，然后把它们交给 AI。 | All 4 released (2 PDF, 1 Excel, 1 Word); copy or export done; batch recorded. In a new (non-sample) project, the first release shows the in-page card; the participant keeps 不设密码 or sets one knowingly. | Hesitation at the release button? Understands why the button is blocked while 可能漏掉 is open? Understands "只在这台电脑上还原"? |
| 5 | AI 给了回答（主持人提供），把它还原成真实名称并保存。 | Restored text saved; notices the unknown placeholder warning. | Finds step ③? Understands the red "编号本项目里没有" message? |
| 6 | 经理问：“周明远这个名字有没有发给过 AI？”请回答。 | Opens 记录与追溯, searches 周明远, reads the 外发 column. | Finds the trace button? Trusts the answer? |
| 7 | 把公司常用客户名单（主持人提供 Excel）导入词库。 | Import preview read, imported into a group. | Understands 分组 / 替换 vs 保留? |
| 8 | （可选，装了文字识别组件时）把主持人给的扫描件加进项目，让软件识别，然后对照原图复核。 | Starts recognition, checks the 版面 view against the scan, resolves the one-character typo under 可能漏掉. | Understands recognition is optional and slow? Looks at the original image, or trusts the text? |

**The AI answer for task 5** (paste as-is. It contains one placeholder that doesn't exist on purpose):
```
【公司0001】本年收入增长较快，主要客户【公司0003】占比 23.4%。
建议关注实际控制人【人员0001】控制的【公司0005】资金拆借事项，以及【公司0099】的往来。
```
(Placeholder numbers may differ slightly. Use ones visible in the participant's 替换清单.)

**The scan for task 8.** Print a page of fictional text that includes one word-list company name with one character changed (e.g. 启丘智能), scan it to PDF, and hand it over on a USB stick.

**The Excel file for task 7.** Make one with fictional names, columns 全称 / 简称, about 5 rows, plus one duplicate and one blank row.

## Measures (write down per task)
- Completed: yes / with a hint / no.
- Time taken.
- Errors: wrong button, wrong step, misunderstanding.
- Quotes: anything the participant says about confusion or trust.

## After the tasks (5 questions, score 1–5)
1. 我能放心地把这个软件处理过的文件交给 AI。
2. 我知道每一步该做什么，不用别人教。
3. 发现漏掉的名称时，补救很容易。
4. 还原结果我信得过。
5. 我愿意在日常项目里用它。

Then ask: "最让你犹豫的一步是哪一步？" and "如果只能改一个地方，你改什么？"

## Targets
- Tasks 1–5 completed without hints by at least 2 of 3 participants.
- Task 3 (a missed short name) found within 3 minutes.
- No participant believes a file was sent when it wasn't, or the reverse.
- Average score ≥ 4 on questions 1 and 4. These are about trust, which matters most for this tool.

## After the sessions
Send the notes (no client data) back for P6 fixes. Common findings worth looking for: wording that auditors read differently than intended, buttons people expected somewhere else, and steps they tried to skip.
