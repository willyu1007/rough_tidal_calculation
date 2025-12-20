# 全球潮汐查询轻量服务：开发需求文档（PRD/SDD）

## 1. 背景与目标

你已下载一套全球潮汐模型数据（目录包含 `ocean/` 与 `load/`），当前希望基于其中 **`ocean/`** 目录的潮汐分潮（harmonic constituents）数据，构建一个轻量级查询服务，用于查询：

- 全球任意经纬度位置（lat, lon）
- 任意时间点（timestamp）
- 输出该位置该时刻的 **潮位（海面高度变化）估计值**

本服务强调：**便捷、可用、响应快**，而非高精度。时间维度直接按谐波函数计算；空间维度使用最近网格点的高度进行 **二次插值**。

---

## 2. 范围定义

### 2.1 In Scope（包含）
- 基于本地离线数据（NetCDF 或等价栅格格式）计算潮位估计
- API 服务（HTTP）：
  - 单点查询（lat/lon + timestamp）
  - 可选：批量查询（多时间点或多坐标）
- 前端：Streamlit 轻量交互界面
- 缓存与预加载策略（提升查询速度）
- 可部署方案：本机/容器（Docker）

### 2.2 Out of Scope（不包含）
- 高精度沿岸校正、潮流（current）输出
- 数据同化、实时观测融合
- 潮汐预报产品级误差评估与校准

---

## 3. 用户与使用场景

### 3.1 目标用户
- 需要快速获取“近似潮位”的研究/工程人员
- 内部工具链或教学演示使用者

### 3.2 典型场景
- 在地图上点选位置，输入时间，立即获得潮位估计值
- 为某条轨迹（经纬度+时间）抽样潮位（可选扩展）

---

## 4. 数据假设与输入格式

### 4.1 数据结构假设
下载数据中至少包含 `ocean/`，其内部按照分潮提供栅格变量：
- 典型分潮：M2, S2, K1, O1（以及可能更多）
- 每个分潮提供：
  - 振幅 `A(lat, lon)`（单位：米）
  - 相位 `φ(lat, lon)`（单位：度 或 弧度；需检测）
- 栅格坐标：
  - `lat`：[-90, 90]
  - `lon`：[0, 360) 或 [-180, 180)（需统一）
- 可能存在掩膜（陆地/缺测）

> 注：实现时需做一层“数据适配器”，把你下载的具体变量名映射成统一内部表示。

### 4.2 时间基准与相位约定
潮位计算采用标准谐波叠加形式（简化）：

\[
h(t) = \sum_{k \in C} A_k \cos(\omega_k t + \theta_k)
\]

其中：
- `A_k`：分潮振幅（空间插值得到）
- `θ_k`：分潮相位（空间插值得到，注意度/弧度与符号约定）
- `ω_k`：分潮角频率（常数表）
- `t`：时间参数（以某参考历元计的秒或小时）

简化目标：不追求严格天文改正与节点因子，仅使用固定频率与数据相位。

---

## 5. 功能需求

### 5.1 核心查询（必须）
**输入**
- 纬度 `lat`（float，-90~90）
- 经度 `lon`（float，-180~180 或 0~360，前端统一）
- 时间 `timestamp`（ISO8601，支持时区；内部统一转 UTC）

**输出**
- `height_m`：估计潮位（米）
- `components_used`：使用的分潮列表
- `method`：插值与计算方法版本
- `warnings`：例如“靠近陆地/缺测，已降级处理”等

### 5.2 空间插值（必须）
- 在 `lat-lon` 栅格上做局部插值：
  - 选取目标点周围最近的若干网格点（建议：4×4 或 3×3）
  - 对每个分潮的 `A` 与 `phase` 分别进行二次插值（2D quadratic）
- 对相位插值需避免 0/360 跳变：
  - 推荐把相位转换为复数形式 `Z = A * exp(i*phase)`
  - 对 `Re(Z)` 与 `Im(Z)` 做插值
  - 最后再恢复到 `A` 与 `phase` 或直接用于时间计算（推荐）

### 5.3 时间计算（必须）
- 将 `timestamp` 转换为相对时间 `t`：
  - `t = (timestamp_utc - epoch_utc).total_seconds()`
- 频率表内置（只需覆盖你选择的分潮集合）
  - 默认：M2, S2, K1, O1（可配置扩展）

### 5.4 缺测/陆地区域处理（必须）
当插值窗口包含缺测（NaN）：
- 策略优先级：
  1) 扩大搜索窗口（例如 4×4 → 6×6）
  2) 退化为双线性插值或最近邻
  3) 仍失败则返回 `null` 并给出 `warnings`

### 5.5 前端（必须）
Streamlit 页面：
- 地图选点（或输入 lat/lon）
- 时间选择器（日期 + 时间）
- 输出：
  - 单值潮位
  - 可选：未来/过去一段时间的曲线（例如 ±24h，按固定步长采样）

### 5.6 批量接口（可选）
- `POST /query/batch`
  - 输入一组点或一组时间
  - 返回数组结果
- 用途：轨迹采样、图表绘制加速

---

## 6. 非功能需求

### 6.1 性能
- 单点查询 P95 < 200ms（本机，数据已预加载/缓存情况下）
- 支持并发：10~50 QPS（轻量服务目标）

### 6.2 可靠性
- 输入校验：lat/lon 范围、时间格式、时区处理
- 容错：缺测、边界经度 wrap、极区边界

### 6.3 可维护性
- 数据适配层：支持替换不同潮汐模型数据（EOT/TPXO/FES）
- 配置化：
  - 分潮集合
  - 频率表
  - 插值窗口大小/降级策略
  - epoch 选择

### 6.4 可部署性
- 本机运行：`python -m app.api`
- Docker 运行：`docker compose up`
- 端口：默认 8000（API）与 8501（Streamlit）

---

## 7. 系统架构

### 7.1 组件
1) **Data Loader（数据加载/适配）**
- 负责读取 `ocean/` 数据文件，建立：
  - 分潮 → 复数潮汐常数栅格 `Z_k(lat, lon)`
- 支持 lazy-loading 或预加载
- 支持 通过配置本地路径读取本地文件

2) **Interpolator（空间插值）**
- 输入：目标 lat/lon + 分潮栅格
- 输出：目标点的 `Z_k`（复数）

3) **Tide Engine（时间叠加计算）**
- 输入：`timestamp`、`Z_k`、`ω_k`
- 输出：`height_m`

4) **API（FastAPI）**
- 对外 HTTP 查询服务

5) **UI（Streamlit）**
- 调用 API 或直接调用 tide engine（建议通过 API 统一逻辑）

### 7.2 推荐技术栈
- Python 3.11+
- 数据读取：xarray + netCDF4/h5netcdf
- 数值：numpy, scipy（插值/多项式拟合）
- API：FastAPI + uvicorn
- UI：streamlit
- 缓存：functools.lru_cache / cachetools（内存级）
- 容器：Docker

---

## 8. API 设计

### 8.1 单点查询
**GET** `/query`
- Params:
  - `lat` float
  - `lon` float
  - `time` string (ISO8601)
  - `constituents` optional string (comma-separated) e.g. `M2,S2,K1,O1`
- Response (JSON):
```json
{
  "lat": 1.3521,
  "lon": 103.8198,
  "time_utc": "2025-12-19T10:00:00Z",
  "height_m": 0.83,
  "components_used": ["M2","S2","K1","O1"],
  "method": {
    "spatial": "local_quadratic_on_complex",
    "time": "harmonic_sum_fixed_freq",
    "epoch": "2000-01-01T00:00:00Z"
  },
  "warnings": []
}
```

### 8.2 批量查询（可选）
**POST** `/query/batch`
- Body:
```json
{
  "points": [{"lat":..., "lon":...}, ...],
  "time": "..."
}
```

---

## 9. 插值与计算细节（实现约束）

### 9.1 复数形式插值（推荐）
对于每个分潮：
- 从数据读取 `A` 与 `phase`
- 统一相位单位为弧度
- 构造 `Z = A * exp( i * phase )`
- 在空间上分别对 `Re(Z)`、`Im(Z)`做二次插值
- 得到目标点 `Z*`

### 9.2 潮位计算（简化）
设 `Z* = A* e^{i φ*}`，则：
- `h_k(t) = Re( Z* * exp(i ω_k t) )`
- `h(t) = Σ h_k(t)`

注意：
- `ω_k` 单位为 rad/s，与 `t` 单位匹配
- epoch 统一为 UTC

---

## 10. 目录与代码结构建议

```
tide_service/
  app/
    api.py              # FastAPI routes
    engine.py           # harmonic sum
    interpolate.py      # spatial interpolation
    data/
      adapter.py        # maps dataset -> internal variables
      loader.py         # xarray open + caching
    config.py           # pydantic settings
  ui/
    streamlit_app.py
  data/                 # 挂载你的 ocean/ 目录（不入 git）
  tests/
    test_engine.py
    test_interpolate.py
  docker/
    Dockerfile
    docker-compose.yml
  pyproject.toml
  README.md
```

---

## 11. 里程碑与验收标准

### Milestone A：数据可读与单点计算
- 验收：
  - 能加载至少 4 个分潮（M2/S2/K1/O1）
  - 给定 lat/lon/time 返回非空值
  - 处理经度 wrap 与时区输入

### Milestone B：插值稳定性与降级策略
- 验收：
  - 近岸/缺测区域能给出 warnings
  - 插值失败可降级到双线性或最近邻
  - 对相位跳变无明显数值尖峰（复数插值）

### Milestone C：服务化与 UI
- 验收：
  - FastAPI 可用，Swagger 可测试
  - Streamlit UI 可完成选点与时间查询
  - 曲线采样（可选）可展示 ±24h 潮位曲线

---

## 12. 风险与对策

1) **数据变量命名不一致**
- 对策：实现 adapter 映射层；启动时打印“检测到的分潮与变量名”。

2) **相位约定不一致（正负号、历元差）**
- 对策：提供 `phase_sign` 与 `epoch` 配置；用少量已知点做 sanity check（例如检查潮位范围与周期性）。

3) **陆地掩膜导致插值窗口缺点过多**
- 对策：自适应扩大窗口 + 降级插值；必要时直接返回空值并提示。

4) **性能问题（每次都从磁盘读取）**
- 对策：xarray open_dataset + chunking + 预加载关键变量到内存；或将分潮 `Z_k` 序列化为更快的格式（zarr/npz）作为后续优化。

---

## 13. 配置项（建议）

- `DATA_ROOT`: 你的数据根目录（包含 ocean/）
- `CONSTITUENTS`: 默认分潮集合
- `EPOCH_UTC`: 默认历元
- `LON_RANGE`: `[-180,180]` 或 `[0,360)`
- `INTERP_WINDOW`: 3 或 4（表示 NxN）
- `FALLBACK_METHODS`: ["quadratic", "bilinear", "nearest"]
- `MAX_WINDOW`: 最大扩窗大小

---

## 14. 附：最小可行实现（MVP）清单

- [ ] 读取一个分潮文件，提取 A 与 phase
- [ ] 统一相位单位与经度范围
- [ ] 构造复数潮汐常数栅格 Z
- [ ] 目标点插值获得 Z*
- [ ] 叠加 4 个分潮得到 h(t)
- [ ] FastAPI `/query`
- [ ] Streamlit 输入+展示

---

（完）
