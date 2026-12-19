# 工单管理：GitHub Issues

使用 GitHub CLI 管理 [Coshining/crystal-fortune](https://github.com/Coshining/crystal-fortune/issues) 的规格和工单。每次会话首次发布前运行 `gh repo view --json nameWithOwner`，核对目标仓库。若为其他仓库，先确认归属，避免误发至上游。

## 操作约定

- 发布规格或任务：中文标题及正文，`gh issue create --title "标题" --body-file <正文文件>`。子任务使用 `--parent <规格编号>`，写清交付行为和可勾选的验收标准。原计划序号仅作标识，关联必须使用实际返回的 GitHub 编号。
- 查阅：`gh issue view <编号> --json number,title,body,labels,comments,blockedBy`，读完正文与评论。用 `gh issue list --state open --label ready-for-agent` 查待办。
- 阻塞：创建时使用 `--blocked-by <编号>`，或 `gh issue edit <子任务> --add-blocked-by <前置任务>`。仅在原生关联不可用时在正文标记 `Part of #编号` 和 `Blocked by: #编号`。
- 开始：核实所有阻塞工单均已关闭。可用 `gh api repos/{owner}/{repo}/issues/<编号> --jq .issue_dependencies_summary.blocked_by` 查询未关闭的阻塞数。父子关系不等于阻塞关系。
- 分类：按[标签映射](triage-labels.md)执行 `gh issue edit <编号> --add-label <标签>` 或 `--remove-label <标签>`。
- 完成：先用 `gh issue comment <编号> --body-file <结果文件>` 记录实施、验证及限制，再运行 `gh issue close <编号>`。不要因完成子任务而关闭父规格。

## 拉取请求

**PRs as a request surface: no.** 仅将 Issue 作为需求入口。Issue 和 PR 共用编号，遇到不明确的编号先用 `gh pr view` 辨别。
