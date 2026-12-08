-- Compose 首次初始化 postgres 卷时创建 pytest 专用库（与开发库 labeltrace 分离）。
-- 已有卷不会重跑；旧环境靠 tests/conftest.py 在跑测时 CREATE DATABASE。
CREATE DATABASE labeltrace_test;
