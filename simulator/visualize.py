#!/usr/bin/env python3
"""
MeshCore 模拟器可视化模块
生成仿真结果的图表
"""
import matplotlib
import matplotlib.pyplot as plt

matplotlib.use("Agg")  # 非GUI后端
import json
import os
from typing import Dict, List, Optional

import numpy as np


def setup_chinese_font():
    """设置中文字体"""
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial Unicode MS", "SimHei"]
    plt.rcParams["axes.unicode_minus"] = False


def plot_network_topology(nodes: List[Dict], output_path: str = "out/topology.png"):
    """
    绘制网络拓扑图

    Args:
        nodes: 节点列表，每个节点包含 'id', 'x', 'y'
        output_path: 输出文件路径
    """
    setup_chinese_font()

    fig, ax = plt.subplots(figsize=(10, 10))

    xs = [n["x"] for n in nodes]
    ys = [n["y"] for n in nodes]
    ids = [n["id"] for n in nodes]

    # 绘制节点
    ax.scatter(xs, ys, s=200, c="steelblue", alpha=0.7, edgecolors="white", linewidth=2)

    # 标注节点ID
    for i, (x, y, node_id) in enumerate(zip(xs, ys, ids)):
        ax.annotate(
            str(node_id),
            (x, y),
            ha="center",
            va="center",
            fontsize=10,
            fontweight="bold",
            color="white",
        )

    ax.set_xlabel("X (m)")
    ax.set_ylabel("Y (m)")
    ax.set_title("Network Topology")
    ax.set_aspect("equal")
    ax.grid(True, alpha=0.3)

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Topology saved to: {output_path}")


def plot_collision_vs_nodes(
    results: List[Dict], output_path: str = "out/collision_vs_nodes.png"
):
    """
    绘制碰撞率 vs 节点数图表

    Args:
        results: 批量测试结果列表
        output_path: 输出文件路径
    """
    setup_chinese_font()

    fig, ax = plt.subplots(figsize=(10, 6))

    # 按消息间隔分组
    periods = sorted(set(r["period"] for r in results))
    colors = plt.cm.viridis(np.linspace(0, 1, len(periods)))

    for period, color in zip(periods, colors):
        period_results = [r for r in results if r["period"] == period]
        period_results.sort(key=lambda x: x["nodes"])

        nodes = [r["nodes"] for r in period_results]
        loss_rates = [r["loss_rate"] for r in period_results]

        label = f"Period={period}ms"
        ax.plot(
            nodes, loss_rates, "o-", color=color, label=label, linewidth=2, markersize=8
        )

    ax.set_xlabel("Number of Nodes")
    ax.set_ylabel("Packet Loss Rate (%)")
    ax.set_title("Collision Rate vs Network Size")
    ax.legend()
    ax.grid(True, alpha=0.3)
    ax.set_ylim(0, 100)

    # 添加危险区域标注
    ax.axhline(y=50, color="orange", linestyle="--", alpha=0.7, label="Warning (50%)")
    ax.axhline(y=80, color="red", linestyle="--", alpha=0.7, label="Critical (80%)")
    ax.fill_between([0, 60], 80, 100, alpha=0.1, color="red")
    ax.fill_between([0, 60], 50, 80, alpha=0.1, color="orange")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Chart saved to: {output_path}")


def plot_channel_utilization(
    results: List[Dict], output_path: str = "out/channel_util.png"
):
    """
    绘制信道利用率图表

    Args:
        results: 批量测试结果列表
        output_path: 输出文件路径
    """
    setup_chinese_font()

    fig, ax = plt.subplots(figsize=(10, 6))

    # 按节点数分组
    node_counts = sorted(set(r["nodes"] for r in results))

    x = np.arange(len(node_counts))
    width = 0.15

    periods = sorted(set(r["period"] for r in results))[:5]  # 只取前5个

    for i, period in enumerate(periods):
        utils = []
        for n in node_counts:
            r = next(
                (r for r in results if r["nodes"] == n and r["period"] == period), None
            )
            utils.append(r["channel_util"] if r else 0)

        offset = (i - len(periods) / 2 + 0.5) * width
        bars = ax.bar(x + offset, utils, width, label=f"{period}ms")

    ax.set_xlabel("Number of Nodes")
    ax.set_ylabel("Channel Utilization (%)")
    ax.set_title("Channel Utilization by Node Count and Message Period")
    ax.set_xticks(x)
    ax.set_xticklabels(node_counts)
    ax.legend(title="Message Period")
    ax.grid(True, alpha=0.3, axis="y")

    # 过载线
    ax.axhline(y=100, color="red", linestyle="--", alpha=0.7)
    ax.text(len(node_counts) - 1, 102, "Overload", color="red", ha="right")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Chart saved to: {output_path}")


def plot_reachability_heatmap(
    results: List[Dict], output_path: str = "out/reachability_heatmap.png"
):
    """
    绘制可达率热力图

    Args:
        results: 批量测试结果列表
        output_path: 输出文件路径
    """
    setup_chinese_font()

    node_counts = sorted(set(r["nodes"] for r in results))
    periods = sorted(set(r["period"] for r in results), reverse=True)

    # 创建可达率矩阵
    reachability_matrix = np.zeros((len(periods), len(node_counts)))

    for i, period in enumerate(periods):
        for j, n in enumerate(node_counts):
            r = next(
                (r for r in results if r["nodes"] == n and r["period"] == period), None
            )
            if r and "reachability_rate" in r:
                reachability_matrix[i, j] = r["reachability_rate"]
            elif r:
                # 向后兼容：如果没有 reachability_rate 字段，则计算
                total_rx_opportunities = r["packets_sent"] * max(r["nodes"] - 1, 1)
                if total_rx_opportunities > 0:
                    reachability_matrix[i, j] = (
                        r["packets_received"] / total_rx_opportunities * 100
                    )

    fig, ax = plt.subplots(figsize=(10, 8))

    # 绿色=高可达，红色=低可达
    im = ax.imshow(reachability_matrix, cmap="RdYlGn", aspect="auto", vmin=0, vmax=100)

    # 设置刻度
    ax.set_xticks(np.arange(len(node_counts)))
    ax.set_yticks(np.arange(len(periods)))
    ax.set_xticklabels(node_counts)
    ax.set_yticklabels([f"{p/1000:.0f}s" for p in periods])

    ax.set_xlabel("Number of Nodes")
    ax.set_ylabel("Message Period")
    ax.set_title("Reachability Rate Heatmap (%)")

    # 添加数值标注
    for i in range(len(periods)):
        for j in range(len(node_counts)):
            rate = reachability_matrix[i, j]
            color = "white" if rate < 50 else "black"
            ax.text(
                j,
                i,
                f"{rate:.0f}",
                ha="center",
                va="center",
                color=color,
                fontsize=9,
                fontweight="bold",
            )

    # 颜色条
    cbar = plt.colorbar(im, ax=ax, shrink=0.8)
    cbar.set_label("Reachability Rate (%)")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Reachability heatmap saved to: {output_path}")


def plot_congestion_heatmap(
    results: List[Dict], output_path: str = "out/congestion_heatmap.png"
):
    """
    绘制阻塞程度热力图

    Args:
        results: 批量测试结果列表
        output_path: 输出文件路径
    """
    setup_chinese_font()

    node_counts = sorted(set(r["nodes"] for r in results))
    periods = sorted(set(r["period"] for r in results), reverse=True)

    # 创建阻塞程度矩阵
    congestion_matrix = np.zeros((len(periods), len(node_counts)))

    for i, period in enumerate(periods):
        for j, n in enumerate(node_counts):
            r = next(
                (r for r in results if r["nodes"] == n and r["period"] == period), None
            )
            if r and "congestion_level" in r:
                congestion_matrix[i, j] = r["congestion_level"]
            elif r:
                # 向后兼容：如果没有 congestion_level 字段，则计算
                total_rx_opportunities = r["packets_sent"] * max(r["nodes"] - 1, 1)
                total_blocked = r["collisions"] + r.get("channel_busy", 0)
                if total_rx_opportunities > 0:
                    congestion_matrix[i, j] = (
                        total_blocked / total_rx_opportunities * 100
                    )

    fig, ax = plt.subplots(figsize=(10, 8))

    # 绿色=低阻塞，红色=高阻塞 (反转颜色)
    im = ax.imshow(congestion_matrix, cmap="RdYlGn_r", aspect="auto", vmin=0, vmax=100)

    # 设置刻度
    ax.set_xticks(np.arange(len(node_counts)))
    ax.set_yticks(np.arange(len(periods)))
    ax.set_xticklabels(node_counts)
    ax.set_yticklabels([f"{p/1000:.0f}s" for p in periods])

    ax.set_xlabel("Number of Nodes")
    ax.set_ylabel("Message Period")
    ax.set_title("Congestion Level Heatmap (%)")

    # 添加数值标注
    for i in range(len(periods)):
        for j in range(len(node_counts)):
            level = congestion_matrix[i, j]
            color = "white" if level > 50 else "black"
            ax.text(
                j,
                i,
                f"{level:.0f}",
                ha="center",
                va="center",
                color=color,
                fontsize=9,
                fontweight="bold",
            )

    # 颜色条
    cbar = plt.colorbar(im, ax=ax, shrink=0.8)
    cbar.set_label("Congestion Level (%)")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Congestion heatmap saved to: {output_path}")


def plot_health_heatmap(
    results: List[Dict], output_path: str = "out/health_heatmap.png"
):
    """
    绘制网络健康评分热力图 (保留向后兼容)

    Args:
        results: 批量测试结果列表
        output_path: 输出文件路径
    """
    setup_chinese_font()

    node_counts = sorted(set(r["nodes"] for r in results))
    periods = sorted(set(r["period"] for r in results), reverse=True)

    # 创建健康评分矩阵
    health_matrix = np.zeros((len(periods), len(node_counts)))

    for i, period in enumerate(periods):
        for j, n in enumerate(node_counts):
            r = next(
                (r for r in results if r["nodes"] == n and r["period"] == period), None
            )
            health_matrix[i, j] = r["health_score"] if r else 0

    fig, ax = plt.subplots(figsize=(10, 8))

    im = ax.imshow(health_matrix, cmap="RdYlGn", aspect="auto", vmin=0, vmax=100)

    # 设置刻度
    ax.set_xticks(np.arange(len(node_counts)))
    ax.set_yticks(np.arange(len(periods)))
    ax.set_xticklabels(node_counts)
    ax.set_yticklabels([f"{p}ms" for p in periods])

    ax.set_xlabel("Number of Nodes")
    ax.set_ylabel("Message Period")
    ax.set_title("Network Health Score Heatmap")

    # 添加数值标注
    for i in range(len(periods)):
        for j in range(len(node_counts)):
            score = health_matrix[i, j]
            color = "white" if score < 50 else "black"
            ax.text(
                j,
                i,
                f"{int(score)}",
                ha="center",
                va="center",
                color=color,
                fontsize=9,
                fontweight="bold",
            )

    # 颜色条
    cbar = plt.colorbar(im, ax=ax, shrink=0.8)
    cbar.set_label("Health Score")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Heatmap saved to: {output_path}")


def plot_message_delivery(results: List[Dict], output_path: str = "out/delivery.png"):
    """
    绘制消息发送率图表

    Args:
        results: 批量测试结果列表
        output_path: 输出文件路径
    """
    setup_chinese_font()

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))

    # 左图：生成 vs 发送
    for period in [30000, 10000, 2000]:
        period_results = [r for r in results if r["period"] == period]
        period_results.sort(key=lambda x: x["nodes"])

        nodes = [r["nodes"] for r in period_results]
        generated = [r["messages_generated"] for r in period_results]
        sent = [r["packets_sent"] for r in period_results]

        ax1.plot(nodes, generated, "o--", label=f"Generated ({period}ms)", alpha=0.7)
        ax1.plot(nodes, sent, "s-", label=f"Sent ({period}ms)", alpha=0.9)

    ax1.set_xlabel("Number of Nodes")
    ax1.set_ylabel("Count")
    ax1.set_title("Messages Generated vs Packets Sent")
    ax1.legend(fontsize=8)
    ax1.grid(True, alpha=0.3)

    # 右图：发送效率
    for period in [30000, 10000, 2000]:
        period_results = [r for r in results if r["period"] == period]
        period_results.sort(key=lambda x: x["nodes"])

        nodes = [r["nodes"] for r in period_results]
        efficiency = [
            r["packets_sent"] / max(r["messages_generated"], 1) * 100
            for r in period_results
        ]

        ax2.plot(nodes, efficiency, "o-", label=f"{period}ms", linewidth=2)

    ax2.set_xlabel("Number of Nodes")
    ax2.set_ylabel("Send Efficiency (%)")
    ax2.set_title("Message Send Efficiency")
    ax2.legend()
    ax2.grid(True, alpha=0.3)
    ax2.set_ylim(0, 120)
    ax2.axhline(y=100, color="green", linestyle="--", alpha=0.5)

    plt.tight_layout()
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Chart saved to: {output_path}")


def generate_all_charts(results_file: str = None):
    """
    生成所有图表

    Args:
        results_file: 结果JSON文件路径，如果为None则使用最新的
    """
    # 找到最新的结果文件
    if results_file is None:
        out_dir = "out"
        if not os.path.exists(out_dir):
            print("No results found. Run batch_sim.py first.")
            return

        files = [f for f in os.listdir(out_dir) if f.startswith("sweep_results_")]
        if not files:
            print("No sweep results found. Run: python batch_sim.py --test sweep")
            return

        files.sort(reverse=True)
        results_file = os.path.join(out_dir, files[0])

    print(f"Loading results from: {results_file}")

    with open(results_file, "r") as f:
        results = json.load(f)

    print(f"Found {len(results)} test results")
    print("\nGenerating charts...\n")

    # 生成所有图表
    plot_collision_vs_nodes(results)
    plot_channel_utilization(results)
    plot_reachability_heatmap(results)  # 新增：可达率热力图
    plot_congestion_heatmap(results)  # 新增：阻塞程度热力图
    plot_health_heatmap(results)  # 保留：综合健康评分
    plot_message_delivery(results)

    print("\nAll charts generated!")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate simulation charts")
    parser.add_argument(
        "--file", "-f", type=str, default=None, help="Results JSON file path"
    )

    args = parser.parse_args()
    generate_all_charts(args.file)
