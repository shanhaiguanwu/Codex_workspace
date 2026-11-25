# FileLens GitHub 提交与 PR 规范

本项目的上游是 [Codex_workspace 的 FileLens 目录](https://github.com/shanhaiguanwu/Codex_workspace/tree/main/FileLens)，合入目标是 `main`。在功能分支提交改动，再通过 Pull Request（PR）合入。一个 PR 对应一个可独立审查的目标，随附实现、相关测试和必要的文档。

AI 代理执行上传时，按第 5 节选择工具。默认使用已授权的 Git 克隆提交和推送，再用 GitHub CLI、连接器或网页创建 PR。

## 1. 准备本地仓库和分支

以下 Git 命令在 **Codex_workspace 仓库根目录**执行。如果本地在 `Preview file` 工作目录开发，而 `git rev-parse --show-toplevel` 提示这里没有仓库，请使用已有的 Codex_workspace 克隆，或在单独目录克隆。创建分支后，将本次计划提交的文件按相对路径同步到克隆的 `FileLens/` 目录。已有文件先比对差异，逐项合入本地改动，避免覆盖上游更新。

```powershell
# 首次使用且本机还没有克隆时执行
git clone https://github.com/shanhaiguanwu/Codex_workspace.git
Set-Location -LiteralPath .\Codex_workspace

# 在仓库根目录检查位置、远端和已有改动
git rev-parse --show-toplevel
git remote -v
git status --short --branch

# 工作区干净后，从最新 main 开工作分支
git switch main
git pull --ff-only origin main
git switch -c docs/filelens-github-workflow
```

上例假定 `origin` 指向上游仓库。已有改动先检查归属并在原分支妥善保存。没有上游写权限时，推送到自己的 fork，开 PR 时将目标仓库设为 `shanhaiguanwu/Codex_workspace`，目标分支选 `main`。

分支名用 `类型/filelens-主题`。常见类型有 `feat`、`fix`、`docs`、`test`、`refactor`、`build`。例如 `fix/filelens-pdf-page-label`。团队已约定的分支名可沿用。

## 2. 组织、验证和提交改动

- 提交标题使用 `类型(FileLens): 具体改动`，例如 `docs(FileLens): 补充 GitHub 提交与 PR 规范`。标题写清做了什么。涉及兼容性、取舍或迁移时，在提交正文补充原因和影响。
- 逐个暂存相关文件，检查是否混入其他子项目、构建产物、OCR 缓存、私人测试资料或凭据。GitHub Release 产物按项目发布流程处理。项目的忽略范围见 [.gitignore](.gitignore)，安装打包见 [release 说明](release/README.md)。
- 根据改动选择验证。文档检查链接、命令路径和示例。WinForms 改动编译并验证受影响的界面入口。OCR 或 Markdown 改动运行相关回归。未跑的关键验证及原因写进 PR。

适用时，在克隆的 `FileLens/` 目录运行以下命令，随后回到仓库根目录。

```powershell
Push-Location -LiteralPath .\FileLens
try {
    .\build.ps1
    .\.venv\Scripts\python.exe -m unittest -v test_ocr test_markdown
} finally {
    Pop-Location
}
```

以下用本规范文件演示暂存、检查和推送。实际提交时替换为本次修改的文件路径和标题。

```powershell
git status --short
git diff --check
git add -- 'FileLens/GitHub提交与PR规范.md'
git diff --cached --check
git diff --cached --stat
git diff --cached
git commit -m "docs(FileLens): 补充 GitHub 提交与 PR 规范"
git push -u origin docs/filelens-github-workflow
```

## 3. 创建 PR 并处理评审

1. 推送后打开 GitHub 仓库，点击 **Compare & pull request**，或在 **Pull requests** 页面选择 **New pull request**。确认 `base` 是上游 `main`，`compare` 是本次功能分支。
2. 标题说明改动目标。在 **Files changed** 检查完整差异、文件范围和有无生成文件；在描述中提供测试结果。界面改动附截图或操作步骤。仍在验证的改动可开 **Draft PR**，准备完成后标为可评审。若合入后应关闭某个 Issue，在描述里加 `Closes #123` 并替换为真实编号。 [GitHub 创建 PR 文档](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/creating-a-pull-request)
3. 处理评审意见时，在同一分支提交并推送，现有 PR 会更新。若与 `main` 冲突，先确认当前是 PR 分支，再运行 `git fetch origin` 和 `git merge origin/main`。逐个解决冲突，暂存已解决的文件并执行 `git merge --continue`，重新验证后推送。若 `origin` 指向 fork，使用指向上游的远端同步 `main`。

### PR 描述模板

```markdown
## 背景

用户遇到的问题或此次改动的目标。

## 改动

- 说明受影响的功能、文件或使用流程。

## 验证

- 已执行的命令或手工步骤，以及实际结果。
- 待验证项和原因（如有）。

## 影响与回退

- 兼容性、安装包或配置影响（如有），以及回退方式。
```

## 4. 合并、同步和回退

- PR 可评审、冲突已解决、评审和检查满足仓库规则后，由有权限的人合并。采用 GitHub 页面提供且符合项目约定的合并方式。若允许 **Squash and merge**，可将同一功能的多次修订合为一条提交，并检查合入标题。 [GitHub 合并 PR 文档](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request)
- 合并后确认 PR 显示 **Merged**。工作区干净时切回本地 `main` 并执行 `git pull --ff-only origin main`，确认能看到合入后的改动。确认功能分支没有其他待提交内容后，可以清理该分支。
- 已合入的改动需要回退时，在 GitHub 用 **Revert** 发起回退 PR（入口可用时），或从最新 `main` 开回退分支并提交反向改动，按同一 PR 流程验证和合入。保留 `main` 的提交历史。

## 5. AI 代理如何选择上传方法

| 当前环境 | 使用方法 |
| --- | --- |
| Git 能访问 GitHub，且已授权推送 | **首选 Git 克隆和功能分支。** 在克隆中检查、提交和推送，再用 GitHub CLI、连接器或网页创建 PR。 |
| `Preview file` 有改动，Git 仓库在另一个目录 | 检查现有克隆的仓库、分支和未提交改动。用干净的功能分支或独立 worktree，按清单合入 `FileLens/` 下的文件。 |
| Git 无法联网，GitHub 连接器或 API 有写权限 | 从远端 `main` 创建功能分支，按第 7 节写入审核过的文件，再开 PR。 |
| 上游禁止推送，但可向已授权的 fork 推送 | 从上游 `main` 建分支，推送到 fork，开跨仓库 PR。 |
| 只有读取权限，或写入授权尚未提供 | 保留本地提交或已审核的差异，准备 PR 草稿并报告阻塞原因和当前进度。 |

先确认任务授权覆盖哪些操作，包括本地提交、推送、开 PR 和合并。对比或同步到本地的任务只做相应的读取和本地操作。已获授权的步骤可直接执行。使用环境已配置的账号、凭据管理器或连接器，凭据留在授权系统中。

## 6. 使用 Git 克隆上传

1. 确认仓库为 `shanhaiguanwu/Codex_workspace`，目标为 `main`。FileLens 的仓库路径以 `FileLens/` 开头。用 `git status --short --branch` 检查当前分支和未提交改动。工作区正在做其他任务时，使用独立 worktree 或干净克隆。
2. 查找同一任务的远端分支和 PR。继续现有 PR 时，在其源分支追加提交。新任务从最新上游 `main` 建功能分支。
3. 从 `Preview file` 带入改动时，逐项比对目标路径。文件在上游和本地都改过时，以共同基线合并或逐项解决冲突。核对新增、修改、删除和重命名各自属于本次任务后，按第 2 节暂存、检查、验证、提交和推送。
4. 从 fork 提交时，确认 `origin` 指向 fork、`upstream` 指向上游。运行 `git fetch upstream`，从 `upstream/main` 建功能分支，推送到 `origin`。开 PR 时目标选上游 `main`，源选 fork 的功能分支。
5. 用网页或连接器开 PR，也可用已登录的 GitHub CLI 执行以下例子。将示例分支、标题替换为实际值，`$prBodyPath` 指向按第 3 节模板准备的临时描述文件。需要草稿时加入 `--draft`。

```powershell
gh pr create --repo shanhaiguanwu/Codex_workspace --base main --head docs/filelens-github-workflow --title "docs(FileLens): 补充 GitHub 提交与 PR 规范" --body-file "$prBodyPath"
```

从 fork 开 PR 时，`--head` 使用 `用户名:分支名`。打开返回的 PR，检查源分支、目标分支、最新提交 SHA 和差异范围。 [GitHub CLI 创建 PR](https://cli.github.com/manual/gh_pr_create)

## 7. 使用 GitHub 连接器或 API 上传

1. 读取上游 `main` 的当前提交 SHA 和目标文件内容，确认路径。新任务据此创建功能分支。已有 PR 时读取其实际源分支及最新提交 SHA。
2. 在功能分支准备合并后的文件。单文件更新时传入该分支上的当前文件 blob SHA，新文件使用创建文件接口。文件 blob SHA 与分支头提交 SHA 分别用于文件更新和分支校验。
3. 相互依赖的多个文件优先作为一个提交写入。以功能分支头的 tree 为基线构造新 tree，以该分支头作为父提交创建 commit，再以非强制方式更新功能分支。连接器支持预期分支头参数时传入该值。只有逐文件接口可用时，先完成分支上的全部更新并复核总差异，再开 PR。 [GitHub 文件内容接口](https://docs.github.com/en/rest/repos/contents) · [GitHub 分支引用接口](https://docs.github.com/en/rest/git/refs)
4. 用连接器的创建 PR 操作，目标设为 `main`，源设为功能分支，填写标题和第 3 节模板。已有同源同目标的 PR 时更新原 PR。若请求超时，先读回分支、提交和 PR 状态，再决定是否重试。

## 8. 失败处理和交付确认

| 情况 | 处理 |
| --- | --- |
| 权限不足或分支规则拦截 | 检查账号、远端和分支。符合条件时改用已授权的 fork，或交接本地差异和 PR 草稿。 |
| 远端分支已推进，或文件 SHA 已过期 | 重新读取远端状态，将本次改动合入最新版本并验证，再正常推送。 |
| 推送或开 PR 超时 | 先核对远端分支头和已有 PR，确认请求是否已生效。确实未完成时再重试。 |
| PR 检查失败或评审要求修改 | 在原功能分支修正，重新验证并推送，检查现有 PR 是否更新。 |
| 已推送后发现误提交敏感资料 | 停止分发并通知仓库维护者和凭据所有者，由有权限的人处理凭据吊销或轮换及远端历史清理。 |

上传完成以远端状态为准。确认远端分支包含预期提交，PR 的 `base` 和 `head` 正确，变更文件符合本次范围。向用户交付仓库、分支、提交 SHA、PR 链接、PR 状态和实际验证结果。只完成本地提交或推送时，明确说明当前进度。
