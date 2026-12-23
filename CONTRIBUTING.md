# 贡献指南

感谢你愿意改进 WUMI 5.2 特别版！

## 开发流程

1. Fork 本仓库并创建特性分支：`git checkout -b feat/your-feature`
2. 保持改动聚焦，遵循现有代码风格与模块划分
3. 运行测试与语法检查：

```bash
python -m pip install -r requirements.txt
python -m pytest -q tests
python -m compileall -q app run_wumi.py
```

4. 提交 Pull Request，说明改动背景、实现方式与验证结果。

## 注意事项

- 不要提交 `.env`、密钥、Token、Cookie、数据库、日志或真实目标数据；
- 新功能请附带测试用例（`tests/`）；
- 前端改动请执行 `cd frontend && npm run build` 同步 `web/dist/`；
- 提交即表示你同意遵守仓库中的 LICENSE 与 LICENSE-ARTEX 许可条款。
