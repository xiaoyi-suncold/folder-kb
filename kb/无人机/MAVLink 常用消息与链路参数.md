# MAVLink 常用消息与链路参数

## 协议版本

| 版本 | 帧头 | 载荷上限 | 校验 | 说明 |
|---|---|---|---|---|
| MAVLink 1 | 6 字节 | 255 字节 | CRC-16/MCRF4XX | 旧版，兼容性好 |
| MAVLink 2 | 10 字节 | 255 字节 | CRC-16/MCRF4XX + 扩展字段 | 支持签名、扩展字段、零截断 |

MAVLink 2 的载荷尾部全零会被截断（zero-trailing truncation），接收端按 `len` 补零。

## 常用消息

| 消息 ID | 名称 | 用途 |
|---|---|---|
| 0 | `HEARTBEAT` | 1 Hz 心跳，携带 type/autopilot/base_mode |
| 1 | `SYS_STATUS` | 电压、电流、剩余电量、传感器健康位 |
| 24 | `GPS_RAW_INT` | 原始 GPS：fix_type、卫星数、HDOP |
| 30 | `ATTITUDE` | 姿态四元数 + 欧拉角 |
| 32 | `LOCAL_POSITION_NED` | 本地 NED 位置与速度 |
| 33 | `GLOBAL_POSITION_INT` | 经纬度（1e7）、相对高度（mm） |
| 74 | `VFR_HUD` | 空速、地速、油门、爬升率 |
| 76 | `COMMAND_LONG` | 长命令（解锁、起飞、RTL） |
| 77 | `COMMAND_ACK` | 命令回执，含 result 码 |
| 253 | `STATUSTEXT` | 飞控文本消息，severity 分级 |

## 链路参数

| 参数 | 含义 | 典型值 |
|---|---|---|
| `SERIAL1_BAUD` | TELEM1 波特率 | 57（=57600） |
| `SERIAL2_BAUD` | TELEM2 波特率 | 921（=921600） |
| `SR1_POSITION` | 位置消息流率 | 2 Hz |
| `SR1_EXTRA1` | ATTITUDE 流率 | 10 Hz |
| `SR1_EXTRA2` | VFR_HUD 流率 | 10 Hz |
| `SR1_EXTRA3` | 其他扩展消息流率 | 2 Hz |

`SRx_*` 控制数传链路的消息下行频率。链路带宽紧张时优先降 `SR1_EXTRA3`。

## 心跳超时

地面站侧通常以 3 秒无 `HEARTBEAT` 判定链路断开。飞控侧 `FS_GCS_ENABLE=1` 时同样按此判定触发失控保护。

## 参考

- MAVLink 消息定义：<https://mavlink.io/en/messages/common.html>
- ArduPilot 串口配置：<https://ardupilot.org/copter/docs/common-serial-options.html>
