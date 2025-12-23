# MeshCore 离散事件模拟器

基于 SimPy 的 MeshCore Mesh 网络离散事件模拟器。

## 安装

```bash
pip install -r requirements.txt
```

## 运行

```bash
# 单次仿真
python main.py --nodes 10 --time 60000 --period 10000

# 批量参数扫描
python batch_sim.py --test sweep

# 生成可视化图表
python visualize.py
```

## 功能特性

- ✅ 洪泛路由模拟
- ✅ 混合模式（主动发送+转发）
- ✅ 碰撞检测（功率捕获效应）
- ✅ 网络健康评分
- ✅ 批量参数扫描
- ✅ 可视化图表生成

## 目录结构

```
simulator/
├── main.py          # 入口脚本
├── batch_sim.py     # 批量参数扫描
├── visualize.py     # 可视化图表
├── lib/             # 核心库
│   ├── config.py    # 配置模块
│   ├── packet.py    # 数据包结构
│   ├── phy.py       # 物理层模拟
│   ├── mac.py       # MAC层模拟
│   ├── broadcast.py # 广播管道
│   └── node.py      # 节点行为
├── scenarios/       # 场景配置
├── tests/           # 单元测试
└── out/             # 输出结果
```

## 输出图表

- `collision_vs_nodes.png` - 碰撞率 vs 节点数
- `channel_util.png` - 信道利用率
- `health_heatmap.png` - 网络健康热力图
- `delivery.png` - 消息发送效率
