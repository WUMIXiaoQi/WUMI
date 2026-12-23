---
name: nosql
description: NoSQL 注入测试。识别用户输入进入 MongoDB/DocumentDB 等查询构造，检测 $gt/$ne/$where 等操作符注入。
---

# NoSQL Injection

> 本技能为占位版本，完整内容待补充。

## 核心要点

- 识别 JSON 查询语法暴露点（MongoDB、CouchDB、DocumentDB）
- 操作符注入：`$gt`、`$ne`、`$exists`、`$where`、`$regex`
- 参数注入：把 `user=admin` 换成 `user[$ne]=1` 或 `user={"$gt":""}` 绕过认证
- `$where` 可执行 JS，看是否可 RCE

## 场景路由

| 现象 | 方向 |
|---|---|
| MongoDB / JSON 查询语法暴露 | NoSQL Injection |
| 登录表单返回数据库查询错误 | 操作符注入 |
