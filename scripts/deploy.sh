#!/bin/bash
# 把当前提交的版本更新到测试服务器（SSH 别名 mindgap，见 ~/.ssh/config）。
# 服务器上的 /opt/mindgap/bin/release.sh 负责：先备份 → 换新代码 → 依赖有变就重装 → 重启 → 启动失败自动换回旧版本。
# 只发布已提交的内容（git archive HEAD），没提交的改动不会带上去。
set -e
cd "$(dirname "$0")/.."
if [ -n "$(git status --porcelain)" ]; then
  echo "提醒：有没提交的改动，这次只发布已提交的版本 $(git rev-parse --short HEAD)"
fi
echo "发布 $(git log --oneline -1)"
git archive --format=tar HEAD | ssh -o BatchMode=yes mindgap /opt/mindgap/bin/release.sh
