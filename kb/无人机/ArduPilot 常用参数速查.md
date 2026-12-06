# ArduPilot 常用参数速查

## 姿态控制环

| 参数 | 含义 | 典型值（中型多旋翼） | 调整方向 |
|---|---|---|---|
| `ATC_RAT_RLL_P` | 横滚角速率 P | 0.135 | 振荡加 D，响应慢加 P |
| `ATC_RAT_RLL_I` | 横滚角速率 I | 0.135 | 常与 P 相同 |
| `ATC_RAT_RLL_D` | 横滚角速率 D | 0.0036 | 过冲加 D，电机发热减 D |
| `ATC_RAT_PIT_P/I/D` | 俯仰同上 | 同上 | 同上 |
| `ATC_RAT_YAW_P` | 偏航角速率 P | 0.18 | 偏航慢可加到 0.25 |
| `ATC_ANG_RLL_P` | 横滚角度 P | 4.5 | 姿态跟随慢加 P |
| `ATC_ANG_PIT_P` | 俯仰角度 P | 4.5 | 同上 |

## 滤波器

| 参数 | 含义 | 典型值 |
|---|---|---|
| `INS_ACCEL_FILTER` | 加速度计低通 | 20 Hz |
| `INS_GYRO_FILTER` | 陀螺仪低通 | 20 Hz |
| `ATC_RAT_RLL_FLTD` | 横滚 D 项低通 | 20 Hz |
| `ATC_RAT_RLL_FLTT` | 横滚目标低通 | 20 Hz |
| `MOT_THST_EXPO` | 油门曲线指数 | 0.65（大桨）/ 0.55（小桨） |

## 定高与定点

| 参数 | 含义 | 典型值 |
|---|---|---|
| `PSC_POSXY_P` | 水平位置 P | 1.0 |
| `PSC_VELXY_P` | 水平速度 P | 2.0 |
| `PSC_VELXY_D` | 水平速度 D | 0.5 |
| `PSC_POSZ_P` | 高度 P | 1.0 |
| `PSC_VELZ_P` | 垂直速度 P | 5.0 |
| `PILOT_VELZ_MAX` | 最大垂直速度 | 250 cm/s |
| `WPNAV_SPEED` | 自动模式水平速度 | 500 cm/s |

## 安全门限

| 参数 | 含义 | 建议 |
|---|---|---|
| `FS_THR_ENABLE` | 油门失控保护 | 1（始终启用） |
| `FS_THR_VALUE` | 触发阈值 PWM | 975 |
| `FS_GCS_ENABLE` | 地面站失联保护 | 1 |
| `FS_OPTIONS` | 保护动作位掩码 | 见官方文档 |
| `BATT_FS_LOW_ACT` | 低电量动作 | 2（返航） |
| `BATT_LOW_VOLT` | 低电量电压 | 按电芯数 × 3.5 V |

## 参考

- ArduPilot 官方参数全表：<https://ardupilot.org/copter/docs/parameters.html>
- 调参流程：<https://ardupilot.org/copter/docs/tuning-process-instructions.html>
