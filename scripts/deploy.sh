#!/bin/bash
# 把当前提交的版本更新到测试服务器上 englishgap 自己的隔离部署（SSH 别名 mindgap，见 ~/.ssh/config）。
# 服务器上的 /opt/englishgap/bin/release.sh 负责：先备份 → 换新代码 → 依赖有变就重装 → 重启 → 启动失败自动换回旧版本。
# 只发布已提交的内容（git archive HEAD），没提交的改动不会带上去。
# 访问：https://47.96.26.185:8000（Nginx 监听内网 172.17.173.148:8000 → 本机 127.0.0.1:8001）。
# 同一台服务器上同事的 mindgap 在 /opt/mindgap、443 端口，这个脚本不碰它。
set -e
cd "$(dirname "$0")/.."
if [ -n "$(git status --porcelain -- app static requirements.txt)" ]; then
  echo "提醒：app / static 有没提交的改动，这次只发布已提交的版本 $(git rev-parse --short HEAD)"
fi
echo "发布 $(git log --oneline -1)"
git archive --format=tar HEAD | ssh -o BatchMode=yes mindgap /opt/englishgap/bin/release.sh
