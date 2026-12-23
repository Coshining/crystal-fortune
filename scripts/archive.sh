#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs
exec >>logs/archive.log 2>&1
trap 'echo "归档失败：第 $LINENO 行，检查 reports 分支权限或上游变更"' ERR
# 兼容只重跑旧工作流的归档任务：旧 ARCHIVE_BRANCH 指的是代码分支。
branch=${DEFAULT_BRANCH:-${ARCHIVE_BRANCH:-}}
[[ -n $branch && $branch != reports && $GITHUB_REF == "refs/heads/$branch" && ! -L reports ]]
mkdir -p reports
ref=refs/heads/reports
mode=${1:-save}
case $mode in
  load)
    # 生成任务完整检出所有分支，随后已移除凭据。
    [[ $(git rev-parse --is-shallow-repository) == false ]]
    if git show-ref --verify --quiet refs/remotes/origin/reports; then
      git restore --source=refs/remotes/origin/reports --worktree -- reports/
    fi
    echo '已读取归档'
    exit 0 ;;
  save) ;;
  *) exit 2 ;;
esac

# 独立索引只记录报告，既不切换运行代码，也不把主分支文件带进归档。
export GIT_INDEX_FILE="$PWD/logs/archive.index"
parents=()
remote=$(git ls-remote --heads origin "$ref")
if [[ -n $remote ]]; then
  git fetch -q --no-tags origin "$ref"
  previous=$(git rev-parse FETCH_HEAD)
  parents=(-p "$previous")
  git read-tree "$previous"
else
  git read-tree --empty
  for legacy in reports/*.md; do
    [[ -f $legacy ]] || continue
    [[ ! -L $legacy && ${legacy##*/} =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}-(daily|weekly|monthly)\.md$ ]]
    git add -- "$legacy"
  done
fi
mkdir pending
for file in outbox/*.md; do
  name=${file##*/}
  [[ $name =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}-(daily|weekly|monthly)\.md$ ]]
  [[ -s $file && ! -L $file && ! -L reports/$name ]]
  if ! git ls-files --error-unmatch -- "reports/$name" >/dev/null 2>&1; then
    cp -- "$file" "pending/$name"
  fi
  cp -- "$file" "reports/$name"
  git add -- "reports/$name"
done
tree=$(git write-tree)
if [[ -n $remote && $tree == "$(git rev-parse "$previous^{tree}")" ]]; then
  revision=$previous
else
  revision=$(git -c user.name='github-actions[bot]' \
    -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
    commit-tree "$tree" "${parents[@]}" -m '归档水晶佩戴建议')
  git push -q origin "$revision:$ref" 2>/dev/null
fi
echo '报告已归档'
echo "revision=$revision" >> "$GITHUB_OUTPUT"
