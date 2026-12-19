#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs reports
exec >>logs/archive.log 2>&1
trap 'echo "归档失败，检查分支权限或上游变更"' ERR
[[ $GITHUB_REF == "refs/heads/$ARCHIVE_BRANCH" && ! -L reports ]]

# 只暂存本次制品中符合归档键的报告，绝不提交工作区其他文件。
for file in outbox/*.md; do
  name=${file##*/}
  [[ $name =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}-daily\.md$ ]]
  [[ -s $file && ! -L $file && ! -L reports/$name ]]
  cp -- "$file" "reports/$name"
  git add -- "reports/$name"
done
if ! git diff --cached --quiet -- reports/; then
  git -c user.name='github-actions[bot]' \
      -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
      commit -q -m '归档水晶佩戴建议' -- reports/
  git push -q origin "HEAD:refs/heads/$ARCHIVE_BRANCH" 2>/dev/null
fi
echo '报告已归档'
