---
name: unauthorized-services
description: 未授权访问常见服务检测。Redis、MongoDB、Docker、Kubernetes、Elasticsearch 等无认证访问与利用。
---

# Unauthorized Access Common Services

> 本技能为占位版本，完整内容待补充。

## 核心要点

- 常见无认证服务：Redis(6379)、MongoDB(27017)、Docker(2375/2376)、K8s(10250/6443)、Elasticsearch(9200)、RabbitMQ(15672/5672)
- 未授权访问 → 数据读取 / 命令执行（Redis 写公钥、crontab、SSH）
- 服务版本与默认配置判断

## 场景路由

| 现象 | 方向 |
|---|---|
| 暴露的高危端口 | 未授权访问检测 |
| 公网 Docker/K8s API | 未授权操作尝试 |
