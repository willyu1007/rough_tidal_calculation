# 全球潮汐查询轻量服务：实施计划（EOT20）

## 1. 目标与范围
- 目标：基于 EOT20 `ocean/` + `load/` 数据，提供轻量潮位估计查询服务（单点与批量），并配套 Streamlit UI。
- 精度定位：快速、近似，不做天文改正与高精度沿岸校正。

## 2. 已确认的数据约定
- 文件结构：每个分潮一个 NetCDF 文件（如 `M2_ocean_eot20.nc`、`M2_load_eot20.nc`）。
- 变量名：`amplitude` / `phase` / `real` / `imag`。
- 单位：`amplitude/real/imag` 为 `cm`，`phase` 为 `degrees`（可配置）。
- 坐标：`lat` [-90, 90] 升序；`lon` [0, 360] 升序，步长 0.125（含 360）。
- 缺测：`_FillValue=0`，xarray 解码为 `NaN`。
- 默认分潮：全部 ocean 分潮；“主要分量”= `M2/S2/K1/O1/N2/K2/P1/Q1`。
- “包含 load”模式：ocean + load 叠加。
- `/query/batch` 首版即支持。

## 3. 架构与模块
- `data/adapter.py`：从 EOT20 文件映射到内部统一字段。
- `data/loader.py`：xarray 读取、缓存、统一经度、单位转换、构造复数 Z。
- `interpolate.py`：复数插值、窗口扩展、降级策略。
- `engine.py`：时间叠加与频率表配置。
- `api.py`：FastAPI 端点（单点 + 批量）。
- `ui/streamlit_app.py`：模式选择、单点查询、曲线展示。

## 4. 里程碑与交付
### Milestone A：数据适配与单点计算
- 读取 ocean 文件并构造复数 Z（优先 `real/imag`，回退 `amplitude/phase`）。
- 统一单位（cm → m）与经度范围（内部 [0, 360) + 环绕）。
- 单点时间计算可返回非空值。

### Milestone B：插值与降级策略
- 复数插值（Re/Im），避免相位跳变。
- 窗口扩展与降级（双线性/最近邻）。
- 缺测处理与 warnings 输出。

### Milestone C：API 与批量接口
- `GET /query` 与 `POST /query/batch`。
- 支持 mode（默认/主要/含load）与 constituents 覆盖。
- 输入校验（经纬度、时间、时区）。

### Milestone D：UI 与体验
- Streamlit 选择模式 + 经纬度 + 时间。
- 结果展示与 ±24h 曲线。

## 5. 关键实现细节
- 复数潮汐常数：
  - `Z = real + i*imag` 优先。
  - 若缺失 `real/imag`，则 `Z = A * exp(i*phase)`。
- 时间计算：
  - `t = (timestamp_utc - epoch_utc).total_seconds()`。
  - `h(t) = Re(Z * exp(i * ω t))` 后按分潮求和。
- 经度处理：
  - 统一到 `[0, 360)`，`360 -> 0`。
  - 插值时对边界做环绕窗口。
- 模式：
  - 默认：全部 ocean。
  - 主要：主分量 ocean。
  - 含 load：ocean + load。

## 6. 风险与对策
- 变量名差异：适配层可配置映射。
- 缺测过多：窗口扩展 + 降级，必要时返回 null + warnings。
- 性能：xarray 读取 + 缓存 + 预载常用分潮；必要时引入预处理缓存。

## 7. 测试与验证
- 单元测试：插值、时间叠加、经度环绕。
- 快速验证：选取已知点检查周期性与数值范围。

## 8. 需要用户确认（已确认）
- “主要分量”列表。
- “包含 load”叠加方式。
- `/query/batch` 首版支持。

