# PID 调参流程与振荡诊断

## 顺序

调参必须按固定顺序，跳步会导致后面反复推翻前面的结论：

1. **滤波**：先定 `INS_GYRO_FILTER` / `INS_ACCEL_FILTER`，噪声不降下来 P 永远调不稳。
2. **角速率环**：`ATC_RAT_RLL/PIT_P` → `D` → `I`，用快速摆动看响应。
3. **角度环**：`ATC_ANG_RLL/PIT_P`，用悬停微扰看姿态跟随。
4. **高度环**：`PSC_POSZ_P` / `PSC_VELZ_P`，用油门阶跃看超调。
5. **位置环**：`PSC_POSXY_P` / `PSC_VELXY_P`，用打杆平移看停位。

## 振荡频率对照

看日志 FFT 或示波器波形，按频率判断是哪一环：

| 振荡频率 | 归属 | 处理 |
|---|---|---|
| > 100 Hz | 电机/桨/结构共振 | 不是 PID 问题，加减振、换桨、查机臂刚性 |
| 30–80 Hz | 角速率 D 项过高 / 滤波不足 | 降 `ATC_RAT_*_D`，降滤波截止频率 |
| 8–20 Hz | 角速率 P 项过高 | 降 P，适当加 D |
| 2–5 Hz | 角度环或高度环 | 降 `ATC_ANG_*_P` 或 `PSC_*_P` |
| < 1 Hz | 位置环 / 传感器漂移 | 查 GPS、光流、气压计 |

## 典型症状

| 症状 | 首要怀疑 | 动作 |
|---|---|---|
| 悬停左右轻晃（1–3 Hz） | 角速率 P 偏高 | P 降 20% |
| 快速打杆后回中过冲 | D 不足 | D 加 20–30% |
| 打杆响应迟滞 | P 不足 | P 加 20% |
| 定点漂移一圈一圈 | 磁罗盘干扰 | 重做 compassmot，远离电源线 |
| 高度缓慢下沉 | 气压计受桨气流影响 | 加海绵罩，或改用激光/超声波定高 |
| 电机烫手 | D 过高或滤波不足 | 降 D，查 `MOT_THST_EXPO` |

## 自动调参

ArduPilot 的 `AUTOTUNE` 模式按 `AUTOTUNE_AXES` 选轴，`AUTOTUNE_AGGR` 选激进程度（0.05 温和 / 0.10 中等 / 0.15 激进）。首次建议 0.05，且必须在无风、开阔场地、电池充足时跑。

## 验证

调完必须回放日志验证三项：

- `ATT.DesRoll` 与 `ATT.Roll` 的跟踪误差 RMS < 2°
- 悬停段 `RCOU.C1` 到 `C4` 的 PWM 波动 < 30
- 无 `VIBE` 超限告警（`VIBE.VibeX/Y/Z` < 30 m/s²）

## 参考

- ArduPilot 调参流程：<https://ardupilot.org/copter/docs/tuning-process-instructions.html>
- 自动调参：<https://ardupilot.org/copter/docs/autotune.html>
