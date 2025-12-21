# 全球潮汐查询轻量服务（EOT20）

基于 EOT20 `ocean/` + `load/` 数据的轻量潮位估算服务，提供 FastAPI 接口与 Streamlit UI。

## 1. 安装依赖
```bash
python -m pip install -r requirements.txt
```

## 2. 数据准备

### 2.1 下载数据
EOT20 数据可以从以下地址下载：

**数据下载地址**：https://www.seanoe.org/data/00683/79489/

下载后解压，数据文件为 NetCDF 格式（.nc），包含 17 个分潮的 ocean 和 load 数据。

### 2.2 数据目录结构
将 EOT20 数据放置为以下结构（推荐）：
```
<DATA_ROOT>/
  ocean_tides/
    M2_ocean_eot20.nc
    S2_ocean_eot20.nc
    K1_ocean_eot20.nc
    O1_ocean_eot20.nc
    ...
  load_tides/
    M2_load_eot20.nc
    S2_load_eot20.nc
    K1_load_eot20.nc
    O1_load_eot20.nc
    ...
```

**注意**：EOT20 模型提供 17 个分潮：2N2, J1, K1, K2, M2, M4, MF, MM, N2, O1, P1, Q1, S1, S2, SA, SSA, T2。建议至少下载主要的 4 个分潮（M2, S2, K1, O1）以获得基本的潮位估算能力。

## 3. 环境配置
复制示例配置并按需修改：
```bash
cp config/.env.example config/.env
```

手动导出环境变量（项目不会自动加载 .env）：
```bash
set -a
source config/.env
set +a
```

常用变量：
- `DATA_ROOT`：数据根目录（包含 `ocean_tides/` 与 `load_tides/`）
- `OCEAN_DIR` / `LOAD_DIR`：可选，直接指定 ocean/load 目录
- `PHASE_UNIT`：`degrees` / `radians` / `auto`
- `INTERP_WINDOW` / `MAX_WINDOW`：插值窗口大小
- `EPOCH_UTC`：计算历元

## 4. 运行 API
```bash
uvicorn tide_service.app.api:app --host 0.0.0.0 --port 8000
```

## 5. 运行 UI
```bash
streamlit run tide_service/ui/streamlit_app.py
```

## 6. API 示例
单点查询：
```bash
curl "http://localhost:8000/query?lat=1.3521&lon=103.8198&time=2025-12-19T10:00:00Z&mode=default"
```

批量查询：
```bash
curl -X POST "http://localhost:8000/query/batch" \
  -H "Content-Type: application/json" \
  -d '{
    "points": [{"lat": 1.3521, "lon": 103.8198}],
    "times": ["2025-12-19T10:00:00Z", "2025-12-19T12:00:00Z"],
    "mode": "ocean_load"
  }'
```

## 7. 模式说明
- `default`：全部 ocean 分潮
- `main`：主要分量（M2/S2/K1/O1/N2/K2/P1/Q1）
- `ocean_load`：ocean + load 叠加

