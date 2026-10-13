#!/bin/bash
# 把当前提交的版本更新到测试服务器（SSH 别名 mindgap，见 ~/.ssh/config）。
# 服务器上的 /opt/mindgap/bin/release.sh 负责：先备份 → 换新代码 → 依赖有变就重装 → 重启 → 启动失败自动换回旧版本。
# 只发布已提交的内容（git archive HEAD），没提交的改动不会带上去。
set -e
# 这个仓库（englishgap）还没有自己的服务器部署。下面的命令会发到同事项目的 /opt/mindgap，覆盖他的版本，所以先拦住。
# 隔离部署（/opt/englishgap、另一个端口）做好后，把目标改过来再删掉这一段。见 docs/设计方案_v1_语音优先的Iris.md 第 9 节。
if [ "${ALLOW_MINDGAP_DEPLOY:-}" != "1" ]; then
  echo "已拦住：deploy.sh 现在指向同事的 /opt/mindgap。englishgap 的隔离部署还没做，先别发布。" >&2
  exit 1
fi
cd "$(dirname "$0")/.."
if [ -n "$(git status --porcelain)" ]; then
  echo "提醒：有没提交的改动，这次只发布已提交的版本 $(git rev-parse --short HEAD)"
fi
echo "发布 $(git log --oneline -1)"
git archive --format=tar HEAD | ssh -o BatchMode=yes mindgap /opt/mindgap/bin/release.sh
