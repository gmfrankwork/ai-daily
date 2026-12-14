## 变更 / Summary

## 测试 / How tested

- [ ] `uv run python -m compileall -q pipeline scripts`
- [ ] `uv run python -m pipeline publish --no-push --yes`（未设置 `DEEPSEEK_API_KEY`）

## 说明 / Notes

- 未包含密钥。未提交 `site/`、`data/raw/`、`data/cache/`。
- No secrets. `site/`, `data/raw/`, and `data/cache/` are not committed.
