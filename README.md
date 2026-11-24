# 异构智能体遥操作平台

从 [project-demo-page](https://github.com/xander-2077/project-demo-page) fork 而来。首页汇总现有遥操项目、采集回放和仿真智能体实验，主入口是 **Kinova Gen3 + LinkerHand L10 联合遥操**。

## 启动

在已配置的机器上，把仓库克隆到现有遥操工作区（含 `research_ui` 和 `teleop_capture`）内，在仓库根目录运行：

```bash
python server.py
```

需要 Python 3.10 或更新版本。打开 [本地工作台](http://127.0.0.1:8080/)。端口可用 `--port` 调整。仓库放在其他位置时，用 `--workspace <遥操工作区>` 指定工作区，用 `--research-workspace <研究工作区>` 指定已有仿真产物的位置。默认仿真产物来自遥操工作区同级的 `261023_SharpaDex_hand`。直接打开 `index.html` 可浏览项目与仓库链接，本机入口通过 Python 服务工作。

## 页面入口

| 项目 | 行为 |
| --- | --- |
| Kinova Gen3 + L10 联合遥操 | PICO 追踪器控制 Gen3，SenseGlove Nova2 控制 L10。可在页面打开现有 DEX 科研观测台、原操作手册及 LeRobot v3 示教回放。 |
| Nova2 → L10 | 链接现有私有仓库的跨项目调用文档。操作和触觉反馈由原工程负责。 |
| PICO → Gen3 / Nova2 → Gen3 | 打开公开的 PICO 仿真仓库，或阅读现有 Nova2 方案的本机离线验收。 |
| 相机 / 手套 → L20 | 打开现有 MuJoCo 仿真遥操仓库。 |
| G1 SuperMimic / Wuji Hand2 | 打开本机已有的动作跟踪和方块重定向视频。对应的是已训练或续训的仿真闭环策略。 |
| L10 接触转移与重抓 | 打开已有的 MuJoCo 实验记录，涵盖规则闭环控制、接触反馈和动作候选排序。 |
| SharpaDex 接触预测 | 打开已有的离线预测对照报告。模型输出后续接触预测。 |

联合遥操的动作指令来自操作者，观测、采集和回放复用原系统。已确认的自主闭环策略运行在仿真中，其中 L10 试验是单手任务。现有联合臂手记录是人工示教。

观测台从工作区加载现有只读服务，默认进入历史回放。LeRobot 回放打开工作区的 `exports/saved-data.html`，跟随已有本机副本。文档、实验记录和视频都从本机路径打开，仓库只包含入口代码。

## 原模板入口

G1 保留选择功能，并可跳转到独立的 SuperMimic 仿真项目卡片。B2 + Z1 保留原模板的真机启动方式。在具备项目、桌面终端和现场条件的 Linux 操作机上，按下 B2 + Z1 的「进入遥操」会用固定命令请求启动原系统：

```bash
cd ~/Code/Deploy/Z1/z1_control_dds
bash scripts/start_teleop_tmux.sh --skip-service --mode live --b2-interface enp110s0 --record
```

请从打开的终端核对启动结果。结束遥操时在 receiver 窗格按 Ctrl+C，关闭网页不会结束该程序。

## 验证

```bash
python -m unittest -v
node --check app.js
```

HTTP 测试使用临时文件和模拟启动函数。工作台仅监听回环地址，启动接口校验同源请求并只接收固定入口。
