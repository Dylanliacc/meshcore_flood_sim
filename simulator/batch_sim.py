#!/usr/bin/env python3
"""
MeshCore 模拟器批量仿真脚本
用于参数扫描和网络容量边界测试
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import json
from datetime import datetime

from lib.config import MeshCoreConfig
from main import SimulationStats, run_simulation


def run_parameter_sweep():
    """参数扫描：测试不同节点数和消息频率的组合"""

    print("=" * 70)
    print("MeshCore 网络容量边界测试")
    print("=" * 70)

    # 测试参数
    import concurrent.futures

    # 测试参数
    # 因为并行加速了，我们可以恢复更多的测试点
    node_counts = [5, 10, 20, 30, 50, 75, 100]

    # 消息间隔: 1s, 2s, 5s, 10s, 30s, 60s, 90s, 5min, 10min, 15min
    message_periods = [
        1000,
        2000,
        5000,
        10000,
        30000,
        60000,
        90000,
        300000,
        600000,
        900000,
    ]  # ms

    results = []

    # 构建任务列表
    tasks = []
    for n in node_counts:
        for p in message_periods:
            tasks.append((n, p))

    total_tests = len(tasks)
    finished_count = 0

    print(
        f"\n{'进度':<8} {'节点数':<8} {'间隔(ms)':<10} {'生成':<8} {'发送':<8} {'碰撞':<8} {'丢包率':<10} {'可达率':<10} {'健康':<10} {'信道%':<8}"
    )
    print("-" * 100)

    # 并行执行
    # 使用 ProcessPoolExecutor 利用多核 CPU
    # max_workers 默认是 CPU 核心数
    with concurrent.futures.ProcessPoolExecutor() as executor:
        # 提交所有任务
        future_to_params = {
            executor.submit(run_single_scenario, n, p): (n, p) for n, p in tasks
        }

        # 获取结果
        for future in concurrent.futures.as_completed(future_to_params):
            finished_count += 1
            n, p = future_to_params[future]

            try:
                res = future.result()
                results.append(res)

                # 打印结果行
                progress_str = f"{finished_count}/{total_tests}"
                print(
                    f"{progress_str:<8} {res['nodes']:<8} {res['period']:<10} {res['messages_generated']:<8} "
                    f"{res['packets_sent']:<8} {res['collisions']:<8} "
                    f"{res['loss_rate']:<10.1f} {res['reachability_rate']:<10.1f} {res['health_score']:<4} {res['status']:<4} {res['channel_util']:<8.1f}"
                )

            except Exception as e:
                print(f"{finished_count}/{total_tests} Node:{n} Period:{p} ERROR: {e}")

    print("\n" + "=" * 80)


def run_single_scenario(n_nodes, period):
    """单个场景的仿真任务，用于并行执行"""
    config = MeshCoreConfig()
    config.NR_NODES = n_nodes
    # 仿真时间: 保证至少产生10轮消息，且最少60秒
    sim_duration = max(period * 5, 60000)
    if period > 60000:
        sim_duration = max(period * 3, 300000)

    config.SIM_TIME = int(sim_duration)
    config.MESSAGE_PERIOD = period
    config.AREA_SIZE = 10000
    config.SEED = 42 + n_nodes + period  # 稍微错开随机种子
    config.VERBOSE = False
    config.FLOOD_OPTIMIZATION = "smart"

    stats = run_simulation(config, "grid")

    # 计算指标
    total_lost = (
        stats.total_collisions + stats.total_weak_signal + stats.total_channel_busy
    )

    # 理论接收总数 (包级)
    expected_rx_packets = stats.total_packets_sent * (n_nodes - 1)

    # 丢包率
    loss_rate = 0.0
    if expected_rx_packets > 0:
        loss_rate = stats.total_collisions / max(expected_rx_packets, 1) * 100

    # 信道利用率
    channel_util = 0.0
    if n_nodes > 0:
        channel_util = (stats.total_tx_time / n_nodes) / config.SIM_TIME * 100

    # 可达率 (Message Delivery Ratio)
    total_delivery_opportunities = stats.total_messages_generated * max(n_nodes - 1, 1)
    reachability_rate = 0.0
    if total_delivery_opportunities > 0:
        reachability_rate = (
            stats.total_messages_delivered / total_delivery_opportunities * 100
        )
        if reachability_rate > 100:
            reachability_rate = 100.0

    # 拥塞程度
    total_attempts = stats.total_packets_sent + stats.total_channel_busy
    congestion_level = 0.0
    if total_attempts > 0:
        congestion_level = (
            (stats.total_collisions + stats.total_channel_busy) / total_attempts * 100
        )

    # 健康评分
    health = 100

    if reachability_rate < 80:
        health -= 20
    if reachability_rate < 50:
        health -= 30

    if channel_util > 50:
        health -= 40
    elif channel_util > 20:
        health -= 10

    if loss_rate > 30:
        health -= 10

    health = max(0, health)

    if health >= 80:
        status = "✅"
    elif health >= 50:
        status = "⚠️"
    else:
        status = "🔴"

    return {
        "nodes": n_nodes,
        "period": period,
        "messages_generated": stats.total_messages_generated,
        "packets_sent": stats.total_packets_sent,
        "packets_received": stats.total_packets_received,
        "messages_delivered": stats.total_messages_delivered,
        "collisions": stats.total_collisions,
        "channel_busy": stats.total_channel_busy,
        "loss_rate": loss_rate,
        "health_score": health,
        "channel_util": channel_util,
        "reachability_rate": reachability_rate,
        "congestion_level": congestion_level,
        "status": status,
    }

    # 找出临界点
    print("\n--- 网络容量边界分析 (Collapse Boundary) ---")
    print("条件: 健康分 < 50 (高碰撞 > 30% 或 信道利用率 > 50%)")

    for n in node_counts:
        node_results = [r for r in results if r["nodes"] == n]
        # 按频率从低到高 (period 从大到小) 检查
        # 记得 period 是间隔，越小越频繁
        node_results.sort(key=lambda x: x["period"], reverse=True)

        boundary_found = False
        for r in node_results:
            if r["health_score"] < 50:
                print(
                    f"  [{n} 节点] 崩溃边界: 消息间隔 <= {r['period']/1000}秒 "
                    f"(丢包率: {r['loss_rate']:.1f}%, 利用率: {r['channel_util']:.1f}%)"
                )
                boundary_found = True
                break

        if not boundary_found:
            print(
                f"  [{n} 节点] 在测试范围内未崩溃 (最小间隔 {min(message_periods)/1000}s)"
            )

    # 保存结果
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = f"out/sweep_results_{timestamp}.json"
    os.makedirs("out", exist_ok=True)

    with open(output_file, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\n结果已保存到: {output_file}")

    return results


def run_collision_analysis():
    """碰撞分析：测试不同密度下的碰撞情况"""

    print("\n" + "=" * 70)
    print("碰撞率 vs 节点密度分析")
    print("=" * 70)

    densities = []  # nodes per km²
    collision_rates = []

    for n_nodes in [5, 10, 15, 20, 25, 30, 40, 50]:
        config = MeshCoreConfig()
        config.NR_NODES = n_nodes
        config.SIM_TIME = 30000
        config.MESSAGE_PERIOD = 10000
        config.AREA_SIZE = 5000  # 5km x 5km = 25 km²
        config.SEED = 42
        config.VERBOSE = False

        stats = run_simulation(config, "grid")

        density = n_nodes / 25  # nodes per km²
        total_rx_opportunities = stats.total_packets_sent * (n_nodes - 1)
        collision_rate = stats.total_collisions / max(total_rx_opportunities, 1) * 100

        densities.append(density)
        collision_rates.append(collision_rate)

        print(f"  密度 {density:.1f} 节点/km²: 碰撞率 {collision_rate:.1f}%")

    return densities, collision_rates


def run_hop_limit_test():
    """跳数限制测试：测试线性网络中不同跳数的可达性"""

    print("\n" + "=" * 70)
    print("跳数限制 vs 网络可达性测试 (线性布局)")
    print("=" * 70)

    for hop_limit in [1, 2, 3, 5, 10]:
        config = MeshCoreConfig()
        config.NR_NODES = 10
        config.SIM_TIME = 60000
        config.MESSAGE_PERIOD = 20000
        config.AREA_SIZE = 50000
        config.HOP_LIMIT = hop_limit
        config.SEED = 42
        config.VERBOSE = False

        stats = run_simulation(config, "linear")

        # 只有第一个节点发送，其他节点转发
        reach = stats.total_packets_received / max(stats.total_packets_sent, 1)

        print(
            f"  hop_limit={hop_limit}: 发送 {stats.total_packets_sent}, "
            f"接收 {stats.total_packets_received}, 转发 {stats.total_packets_forwarded}"
        )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="MeshCore 批量仿真")
    parser.add_argument(
        "--test",
        choices=["sweep", "collision", "hop", "all"],
        default="sweep",
        help="测试类型",
    )

    args = parser.parse_args()

    if args.test == "sweep" or args.test == "all":
        run_parameter_sweep()

    if args.test == "collision" or args.test == "all":
        run_collision_analysis()

    if args.test == "hop" or args.test == "all":
        run_hop_limit_test()
