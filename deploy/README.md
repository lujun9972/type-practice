# 部署 — OrangePi (orangepi@192.168.31.25)

目标布局：`~/github/type-practice`（`~/github` 是 `/mnt/sd` 挂载，非系统盘）。
运行方式：systemd user service（`type-practice.service`），端口与坑见 unit 文件头注释。

## 首次部署

1. **同步项目与素材**（素材 = `backend/data/`，287M 级别）：

   ```bash
   rsync -a --exclude=node_modules --exclude=.venv --exclude=.git \
     --exclude=__pycache__ --exclude=run/ \
     ./ orangepi@192.168.31.25:~/github/type-practice/
   ```

2. **建 venv 并装依赖**（目标机 Python 3.10：`anki` 提供 `cp310-abi3` wheel，glibc ≥2.35 即可；绕过 `requires-python>=3.11` 手装依赖清单）：

   ```bash
   ssh orangepi@192.168.31.25
   cd ~/github/type-practice/backend
   python3 -m venv .venv
   .venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
     "fastapi>=0.115.0" "uvicorn[standard]>=0.34.0" "pydantic>=2.0" \
     "httpx>=0.28.0" "python-multipart>=0.0.9" "anki==26.09.4" \
     "beautifulsoup4>=4.12" "chardet>=6.0" "readability-lxml>=0.8.4"
   ```

3. **装 unit 并启动**（`run/` 目录须先存在——unit 的日志 append 到 `run/app.log`，目录缺失 = 启动失败）：

   ```bash
   mkdir -p ~/github/type-practice/run
   cp deploy/type-practice.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now type-practice
   ```

4. **验证**（完成标准：三者全通）：

   ```bash
   curl http://192.168.31.25:8000/api/health   # {"status":"ok"}
   curl -o /dev/null -w '%{http_code}\n' http://192.168.31.25:8000/   # 200
   tail ~/github/type-practice/run/app.log
   ```

## 更新已有部署

```bash
rsync <同首次> && ssh orangepi@192.168.31.25 'systemctl --user restart type-practice'
```

依赖有变时重跑首次部署第 2 步；前端有变先本机 `npm run build --prefix frontend` 再 rsync（dist 由后端 serve）。
