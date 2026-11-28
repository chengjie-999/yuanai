#!/bin/sh
# T28 灰度发布前端入口（2026-11-28 修复）：前端文件操作必须收口到本容器——
# 初版把 stable 初始化放在后端容器（api/main.py），两容器无共享卷，初始化
# 静默落空 → 全体用户走空 stable 目录 → 全部 /assets 404 白屏。此处三件事：
#   1) 每次启动把镜像内新构建同步进共享卷 next（卷持久化会掩盖镜像更新）
#   2) 首次部署初始化 stable（从 next 复制，全体用户兜底可访问）
#   3) ops 命令通道：后端放量/回滚经共享卷写 .ops/*.sh，由本容器执行
#      （文件在哪个容器由哪个容器操作，跨容器不能直接 shutil）
set -e
ROOT=/usr/share/nginx/html

if [ -d /dist-image/next ]; then
  rm -rf "$ROOT/next"
  cp -r /dist-image/next "$ROOT/next"
  echo "[entry] next 已从镜像构建同步"
fi

if [ ! -d "$ROOT/stable" ] && [ -d "$ROOT/next" ]; then
  cp -r "$ROOT/next" "$ROOT/stable"
  echo "[entry] 灰度发布首次初始化：stable 已从 next 复制"
fi

mkdir -p "$ROOT/.ops"
( while :; do
    for f in "$ROOT"/.ops/*.sh; do
      [ -f "$f" ] || continue
      set +e
      sh "$f" > "$f.out" 2>&1
      rc=$?
      set -e
      echo "$rc" > "$f.done"
      rm -f "$f"
    done
    sleep 1
  done ) &

exec nginx -g 'daemon off;'
