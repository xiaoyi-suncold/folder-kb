# RTK 与 GNSS 定位配置

## 定位等级

| 类型 | 精度（水平） | 初始化时间 | 依赖 |
|---|---|---|---|
| 单点 GNSS | 1.5–3 m | 秒级 | 无 |
| SBAS | 0.8–1.5 m | 秒级 | 星基增强 |
| DGPS | 0.5–1 m | 秒级 | 基站差分码 |
| RTK Float | 0.1–0.5 m | 数十秒 | 基站 + 载波浮点解 |
| RTK Fixed | 0.01–0.03 m + 1 ppm | 数十秒到数分钟 | 基站 + 载波固定解 |

起飞前必须确认 `GPS_RAW_INT.fix_type = 6`（RTK Fixed）才能跑高精度航线。fix_type 对照：0=无定位，1=无差分，2=2D，3=3D，4=DGPS，5=RTK Float，6=RTK Fixed。

## ArduPilot 关键参数

| 参数 | 含义 | 建议值 |
|---|---|---|
| `GPS_TYPE` | 主 GPS 驱动 | 1=自动，9=UAVCAN，按硬件定 |
| `GPS_TYPE2` | 副 GPS 驱动 | 与主 GPS 一致 |
| `GPS_INJECT_TO` | 注入 GPS 编号 | 1（注入主 GPS） |
| `EK3_SRC1_*` | 位置/速度/航向源选择 | 见官方 EKF 源表 |
| `AHRS_EKF_TYPE` | 主滤波器 | 3（EKF3） |
| `EK3_ENABLE` | 启用 EKF3 | 1 |
| `GPS_HDOP_GOOD` | HDOP 判定阈值 | 140（=1.4） |
| `ARMING_CHECK` | 解锁前检查位掩码 | 1（全检） |

## 基站配置（地面端）

| 项 | 要求 |
|---|---|
| 架设位置 | 视野开阔、无多路径反射面 |
| 对中整平 | 气泡居中误差 < 1° |
| 天线高 | 量到天线参考点，输入准确 |
| 坐标已知时 | 直接输入已知坐标，省去长时间自收敛 |
| 自收敛时 | 无已知坐标需观察 10–30 min 直至固定解稳定 |

## 常见问题

| 症状 | 原因 | 处理 |
|---|---|---|
| 长时间只到 Float 不 Fixed | 卫星数少 / 多路径 / 电离层活跃 | 等时段、换点、加卫星系统（GPS+BDS+GLO+GAL） |
| 起飞后立刻掉到单点 | 电台链路断，差分数据收不到 | 查数传电台、天线朝向、频点冲突 |
| 高程持续缓慢漂移 | 基站自收敛未完成就开工 | 等收敛完成或输入已知坐标 |
| 航向不稳 | 双天线基线太短 | 基线加长到 ≥ 1 m，或改用磁罗盘融合 |

## 定位精度判据

作业前自检三项：

- `GPS_RAW_INT.num_sats` ≥ 20（多星座）
- `GPS_RAW_INT.fix_type` = 6
- `GPS_RAW_INT.h_acc` ≤ 30 mm（RTK Fixed 典型 10–20 mm）

## 参考

- ArduPilot GPS/RTK：<https://ardupilot.org/copter/docs/common-gps-how-it-works.html>
- EKF 源选择：<https://ardupilot.org/copter/docs/common-ekf-sources.html>
