from __future__ import annotations

from datetime import datetime, timezone, timedelta, date, time
import requests
import streamlit as st
import folium
from streamlit_folium import st_folium
import pandas as pd
import os
import json
import altair as alt

# Debug logging helper
def debug_log(location, message, data, hypothesis_id=None):
    try:
        log_entry = {
            "sessionId": "debug-session",
            "runId": "run1",
            "hypothesisId": hypothesis_id,
            "location": location,
            "message": message,
            "data": data,
            "timestamp": int(datetime.now().timestamp() * 1000)
        }
        with open("/Volumes/DataDisk/Project/tmp/rough_tidal_calculation/.cursor/debug.log", "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
    except:
        pass

st.set_page_config(page_title="全球潮汐查询服务", layout="wide")

st.title("全球潮汐查询服务")

# --- Sidebar Controls ---
st.sidebar.header("配置")
api_url = st.sidebar.text_input("API 地址", "http://localhost:8000")

# Get current data root from API
if "current_data_root" not in st.session_state:
    st.session_state.current_data_root = ""
    
# Try to fetch current config on page load
if st.session_state.current_data_root == "":
    try:
        resp = requests.get(f"{api_url}/config", timeout=3)
        if resp.status_code == 200:
            config_data = resp.json()
            st.session_state.current_data_root = config_data.get("data_root", "")
    except:
        pass  # Silently fail if API is not available

data_root = st.sidebar.text_input("数据目录", value=st.session_state.current_data_root, help="请输入数据目录的完整路径（例如：/Volumes/DataDisk/Project/data）")
if st.sidebar.button("更新配置"):
    try:
        resp = requests.post(f"{api_url}/config", json={"data_root": data_root}, timeout=5)
        if resp.status_code == 200:
            st.session_state.current_data_root = data_root
            st.sidebar.success("配置已更新")
        else:
            st.sidebar.error(f"配置更新失败: {resp.text}")
    except requests.exceptions.ConnectionError:
        st.sidebar.error(f"无法连接到 API 服务 ({api_url})。请确保后端服务已启动。\n\n启动命令：\n```bash\npython -m tide_service.app.api\n```")
    except requests.exceptions.Timeout:
        st.sidebar.error("API 请求超时，请检查服务是否正常运行")
    except Exception as e:
        st.sidebar.error(f"更新配置时出错: {e}")

mode = st.sidebar.selectbox("计算模式", ["default", "main", "ocean_load"])

st.sidebar.header("时间选择")
# Capture a single timestamp for consistent defaults on each render.
now = datetime.now(timezone.utc)
# Time slider: Select date, then slide for time
selected_date = st.sidebar.date_input("日期 (UTC)", value=now.date())

# Slider for time (0-24h) in minutes
# Custom formatting for slider to show readable time
def format_time(minutes):
    h = minutes // 60
    m = minutes % 60
    return f"{h:02d}:{m:02d}"

time_minutes = st.sidebar.select_slider(
    "时间 (UTC)",
    options=list(range(0, 24 * 60 + 1, 15)),
    value=now.hour * 60 + now.minute - (now.minute % 15),
    format_func=format_time,
    help="拖动选择时间"
)

selected_time = time(hour=time_minutes // 60, minute=time_minutes % 60)
current_timestamp = datetime.combine(selected_date, selected_time).replace(tzinfo=timezone.utc)
# REMOVED: st.sidebar.info(...) - as requested

st.sidebar.header("显示选项")
show_series = st.sidebar.checkbox("显示潮位时序图", value=True)
series_time_range = st.sidebar.slider(
    "时序范围 (小时)",
    min_value=-24,
    max_value=24,
    value=(-6, 12),
    step=1,
    help="拖动滑块选择开始和结束时间（相对于查询时间，负数表示之前）"
)
series_start_hours, series_end_hours = series_time_range

# --- State Management for Location ---
if "lat" not in st.session_state:
    st.session_state.lat = 31.23  # Default near Shanghai
if "lon" not in st.session_state:
    st.session_state.lon = 121.47 # Default near Shanghai
if "history" not in st.session_state:
    st.session_state.history = []

def update_coords_from_input():
    st.session_state.lat = st.session_state.input_lat_key
    st.session_state.lon = st.session_state.input_lon_key

def delete_history_item(index):
    if 0 <= index < len(st.session_state.history):
        st.session_state.history.pop(index)

@st.dialog("详细数据")
def show_details_dialog(details):
    st.json(details)

# --- Main Layout ---
col_map, col_details = st.columns([2, 1])

with col_map:
    st.subheader("地图选点")
    
    # Initialize map centered on China or current selection
    map_center = [st.session_state.lat, st.session_state.lon]
    m = folium.Map(location=map_center, zoom_start=4)
    
    # Add marker for current selection
    folium.Marker(
        [st.session_state.lat, st.session_state.lon], 
        popup=f"当前选择\n时间: {current_timestamp.strftime('%H:%M')} UTC", 
        tooltip="当前选择",
        icon=folium.Icon(color="red", icon="info-sign")
    ).add_to(m)
    
    # Add markers for history
    for idx, item in enumerate(st.session_state.history):
        # Use different color based on status
        icon_color = "blue"
        if not item.get("success", True):
            icon_color = "gray"
        elif item.get("warnings"):
            icon_color = "orange"
        
        height_display = item.get("height_m")
        height_label = "N/A" if height_display is None else f"{height_display:.2f}m"
        folium.Marker(
            [item['lat'], item['lon']],
            popup=f"历史记录 #{idx+1}: {height_label} @ {item.get('time_utc', 'N/A')}",
            tooltip=f"历史记录 #{idx+1}",
            icon=folium.Icon(color=icon_color, icon="cloud")
        ).add_to(m)

    m.add_child(folium.LatLngPopup())
    
    # Add time overlay
    time_str = current_timestamp.strftime('%Y-%m-%d %H:%M')
    title_html = f'''
         <div style="position: fixed; 
         top: 10px; right: 10px; width: 220px; height: 35px; 
         z-index:9999; font-size:16px; font-weight:bold; color:black;
         background-color: white; padding: 5px; border-radius: 5px; border: 2px solid grey;
         text-align: center; line-height: 25px;">
         时间: {time_str}
         </div>
         '''
    m.get_root().html.add_child(folium.Element(title_html))

    # Render map
    map_data = st_folium(m, height=500, width="100%")

    # Handle map click
    if map_data and map_data.get("last_clicked"):
        clicked_lat = map_data["last_clicked"]["lat"]
        clicked_lon = map_data["last_clicked"]["lng"]
        # Update state only if changed significantly to avoid loops
        if abs(clicked_lat - st.session_state.lat) > 0.0001 or abs(clicked_lon - st.session_state.lon) > 0.0001:
            st.session_state.lat = clicked_lat
            st.session_state.lon = clicked_lon
            # Sync inputs
            st.session_state.input_lat_key = clicked_lat
            st.session_state.input_lon_key = clicked_lon
            st.rerun()

with col_details:
    # Use tabs for Query and History
    tab_query, tab_history = st.tabs(["查询", "历史记录"])
    
    with tab_query:
        # Input fields synced with state
        col_input1, col_input2 = st.columns(2)
        with col_input1:
            st.number_input(
                "纬度", 
                min_value=-90.0, 
                max_value=90.0, 
                value=st.session_state.lat, 
                format="%.4f",
                key="input_lat_key",
                on_change=update_coords_from_input
            )
        with col_input2:
            st.number_input(
                "经度", 
                min_value=-180.0, 
                max_value=360.0, 
                value=st.session_state.lon, 
                format="%.4f",
                key="input_lon_key",
                on_change=update_coords_from_input
            )

        if st.button("查询潮位", type="primary", use_container_width=True):
            # Helper to format ISO string
            def _to_iso(dt: datetime) -> str:
                return dt.isoformat().replace("+00:00", "Z")

            try:
                # 1. Single Point Query
                resp = requests.get(
                    f"{api_url}/query",
                    params={
                        "lat": st.session_state.lat,
                        "lon": st.session_state.lon,
                        "time": _to_iso(current_timestamp),
                        "mode": mode,
                    },
                    timeout=10,
                )
                resp.raise_for_status()
                data = resp.json()
                
                st.divider()
                height_val = data['height_m']
                
                # Save to history (always append, no deduplication for now)
                history_item = {
                    "lat": st.session_state.lat,
                    "lon": st.session_state.lon,
                    "time_utc": data['time_utc'],
                    "height_m": height_val,
                    "warnings": data.get("warnings", []),
                    "success": True,
                    "details": data
                }
                # Ensure history list exists
                if "history" not in st.session_state:
                    st.session_state.history = []
                # Add to history
                st.session_state.history.append(history_item)

                if height_val is not None:
                    st.metric("潮位高度", f"{height_val:.3f} m")
                else:
                    st.metric("潮位高度", "N/A", delta_color="off")
                
                if data.get("warnings"):
                    # Use help tooltip for warnings
                    st.warning("⚠️ 查询存在异常，详情请查看历史记录")

                # 2. Time Series Query (if enabled and query successful without warnings)
                # Only show time series chart if query is successful and has no warnings
                has_warnings = bool(data.get("warnings"))
                query_successful = height_val is not None and not has_warnings
                
                # #region agent log
                debug_log("streamlit_app.py:240", "Time series query check", {"show_series": show_series, "height_val": height_val, "has_warnings": has_warnings, "query_successful": query_successful}, "D")
                # #endregion
                
                if show_series and query_successful:
                    timeout_seconds = 60  # Default timeout, will be updated based on times count
                    try:
                        times = []
                        # Calculate start and end times based on the selected range
                        start_time = current_timestamp + timedelta(hours=series_start_hours)
                        end_time = current_timestamp + timedelta(hours=series_end_hours)
                        
                        # Ensure start is before end
                        if start_time > end_time:
                            start_time, end_time = end_time, start_time
                        
                        # Generate time points: one per hour
                        current_time = start_time
                        while current_time <= end_time:
                            times.append(_to_iso(current_time))
                            current_time += timedelta(hours=1)
                        
                        # #region agent log
                        debug_log("streamlit_app.py:289", "Before batch request", {"times_count": len(times), "first_time": times[0] if times else None, "last_time": times[-1] if times else None, "api_url": api_url, "start_hours": series_start_hours, "end_hours": series_end_hours}, "B")
                        # #endregion
                        
                        # Increase timeout based on number of points
                        timeout_seconds = max(30, len(times) * 1.5)
                        
                        # Show loading indicator
                        with st.spinner(f"正在生成时序图（{len(times)} 个时间点）..."):
                            resp_batch = requests.post(
                                f"{api_url}/query/batch",
                                json={
                                    "points": [{"lat": st.session_state.lat, "lon": st.session_state.lon}],
                                    "times": times,
                                    "mode": mode,
                                },
                                timeout=int(timeout_seconds),
                            )
                        resp_batch.raise_for_status()
                        series_data = resp_batch.json()
                        
                        # #region agent log
                        debug_log("streamlit_app.py:263", "After batch response", {"response_status": resp_batch.status_code, "data_count": len(series_data), "first_item": series_data[0] if series_data else None, "sample_heights": [item.get("height_m") for item in series_data[:5]]}, "A")
                        # #endregion
                        
                        # #region agent log
                        parsed_times = []
                        parsed_heights = []
                        for idx, item in enumerate(series_data):
                            try:
                                time_str = item["time_utc"].replace("Z", "+00:00")
                                parsed_time = datetime.fromisoformat(time_str)
                                parsed_times.append(parsed_time)
                                parsed_heights.append(item["height_m"])
                            except Exception as parse_err:
                                debug_log("streamlit_app.py:268", "Time parsing error", {"index": idx, "time_utc": item.get("time_utc"), "error": str(parse_err)}, "C")
                                raise
                        debug_log("streamlit_app.py:275", "Before DataFrame creation", {"parsed_count": len(parsed_times), "none_count": sum(1 for h in parsed_heights if h is None), "sample_heights": parsed_heights[:5]}, "A")
                        # #endregion
                        
                        df_chart = pd.DataFrame({
                            "时间 (UTC)": [datetime.fromisoformat(item["time_utc"].replace("Z", "+00:00")) for item in series_data],
                            "潮位 (m)": [item["height_m"] for item in series_data]
                        })
                        
                        # #region agent log
                        debug_log("streamlit_app.py:280", "After DataFrame creation", {"df_shape": df_chart.shape, "df_columns": list(df_chart.columns), "df_empty": df_chart.empty, "null_count": df_chart["潮位 (m)"].isna().sum()}, "E")
                        # #endregion
                        
                        st.subheader("时序图")
                        # #region agent log
                        debug_log("streamlit_app.py:283", "Before chart render", {"df_size": len(df_chart)}, "E")
                        # #endregion
                        
                        # Create wave-style chart with Altair
                        # Base chart for the tide curve (smooth wave)
                        base = alt.Chart(df_chart).mark_area(
                            interpolate='basis',
                            fillOpacity=0.3,
                            strokeWidth=2,
                            color='#4A90E2'
                        ).encode(
                            x=alt.X('时间 (UTC):T', title='时间 (UTC)', axis=alt.Axis(format='%m-%d %H:%M')),
                            y=alt.Y('潮位 (m):Q', title='潮位 (m)', scale=alt.Scale(zero=True))
                        )
                        
                        # Add the line on top
                        line = alt.Chart(df_chart).mark_line(
                            interpolate='basis',
                            strokeWidth=3,
                            color='#2E5C8A'
                        ).encode(
                            x=alt.X('时间 (UTC):T'),
                            y=alt.Y('潮位 (m):Q')
                        )
                        
                        # Zero height reference line
                        zero_line = alt.Chart(pd.DataFrame({'y': [0]})).mark_rule(
                            strokeDash=[5, 5],
                            strokeWidth=1,
                            color='gray',
                            opacity=0.5
                        ).encode(y='y:Q')
                        
                        # Current query time marker
                        current_time_df = pd.DataFrame({
                            '时间 (UTC)': [current_timestamp],
                            '潮位 (m)': [height_val if height_val is not None else 0.0]
                        })
                        current_marker = alt.Chart(current_time_df).mark_circle(
                            size=100,
                            color='red',
                            stroke='white',
                            strokeWidth=2
                        ).encode(
                            x=alt.X('时间 (UTC):T'),
                            y=alt.Y('潮位 (m):Q')
                        )
                        
                        # Combine all layers
                        chart = (base + line + zero_line + current_marker).properties(
                            width=700,
                            height=400
                        ).configure_view(
                            strokeWidth=0
                        ).configure_axis(
                            gridColor='#e0e0e0',
                            gridOpacity=0.3
                        )
                        
                        st.altair_chart(chart, use_container_width=True)
                        # #region agent log
                        debug_log("streamlit_app.py:340", "After chart render", {}, "E")
                        # #endregion
                    except requests.exceptions.Timeout as e:
                        # #region agent log
                        debug_log("streamlit_app.py:287", "Time series timeout", {"error_type": type(e).__name__, "error_message": str(e), "timeout_seconds": timeout_seconds if 'timeout_seconds' in locals() else 20}, "B")
                        # #endregion
                        st.warning(f"时序图查询超时（请求时间过长）。请尝试减少时序范围或稍后重试。")
                    except requests.exceptions.RequestException as e:
                        # #region agent log
                        debug_log("streamlit_app.py:291", "Time series request exception", {"error_type": type(e).__name__, "error_message": str(e)}, "A")
                        # #endregion
                        st.warning(f"时序图查询失败: {e}")
                    except Exception as e:
                        # #region agent log
                        debug_log("streamlit_app.py:295", "Time series exception", {"error_type": type(e).__name__, "error_message": str(e), "traceback": str(e.__traceback__) if hasattr(e, "__traceback__") else None}, "A")
                        # #endregion
                        st.warning(f"时序图查询失败: {e}")

            except requests.exceptions.RequestException as e:
                st.error(f"API 请求失败: {e}")
                # Log failed attempt
                st.session_state.history.append({
                    "lat": st.session_state.lat,
                    "lon": st.session_state.lon,
                    "time_utc": _to_iso(current_timestamp),
                    "success": False,
                    "error": str(e)
                })
            except Exception as e:
                st.error(f"发生错误: {e}")
                st.session_state.history.append({
                    "lat": st.session_state.lat,
                    "lon": st.session_state.lon,
                    "time_utc": _to_iso(current_timestamp),
                    "success": False,
                    "error": str(e)
                })

    with tab_history:
        if st.session_state.history:
            for i, item in enumerate(reversed(st.session_state.history)):
                real_idx = len(st.session_state.history) - 1 - i
                with st.container():
                    # Main layout: Status+Info (left 70%), Actions (right 30%)
                    col_info, col_actions = st.columns([0.7, 0.3])
                    
                    with col_info:
                        # Status Indicator with tooltip
                        status_label = "✅ 查询正常"
                        status_color = "green"
                        help_text = None
                        
                        if not item.get("success", True):
                            status_label = "❌ 查询失败"
                            status_color = "red"
                            help_text = f"错误: {item.get('error', '未知错误')}"
                        elif item.get("warnings"):
                            status_label = "⚠️ 查询异常"
                            status_color = "orange"
                            help_text = f"警告: {', '.join(item['warnings'])}"
                        
                        st.markdown(f"**:{status_color}[{status_label}]**", help=help_text)
                        
                        # Info text
                        st.caption(
                            f"📍 {item['lat']:.4f}, {item['lon']:.4f} | 🕒 {item.get('time_utc', 'N/A').split('T')[-1].replace('Z','')}"
                        )

                        if item.get("success", True):
                            height_display = item.get("height_m")
                            if height_display is None:
                                st.markdown("**🌊 N/A**")
                            else:
                                st.markdown(f"**🌊 {height_display:.3f} m**")
                    
                    with col_actions:
                        # Buttons stacked or side-by-side?
                        # User asked for "Details" LEFT of "Delete".
                        # Let's put them in nested columns to control layout better
                        c_detail, c_delete = st.columns(2)
                        with c_detail:
                             if item.get("success", True):
                                if st.button("详细", key=f"det_{real_idx}"):
                                    show_details_dialog(item.get("details", {}))
                        with c_delete:
                            if st.button("删除", key=f"del_{real_idx}"):
                                delete_history_item(real_idx)
                                st.rerun()

                    st.divider()
        else:
            st.info("暂无历史记录")
